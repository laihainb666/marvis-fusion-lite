#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""纯 Python 实现的车道池：WorkBuddy/CodeBuddy (wbp)、ZCode (zcode)、IMA (ima)、OpenCode 免费/自选池。
全部只用标准库；绝不主动发后台测试对话；只有用户真实请求或手动/自动续期才访问上游。
"""
import hashlib
import json
import os
import re
import threading
import time
import uuid

from common import (
    atomic_write_json, http_json, http_open, iter_sse_data, openai_chunk,
    openai_messages_to_anthropic, openai_tools_to_anthropic, read_body_bytes,
    read_json, sse_pack, text_of_content, anthropic_to_openai_json,
)

WBP_CN_MODELS = [
    'auto', 'hy4std', 'hy4flash', 'hy4flash-free', 'hy4-preview', 'hy3', 'hy3-x', 'space-bunny',
    'hy4.1-flash', 'hy4-1-flash', 'hy41flash',
    'deepseek-v4.1-flash', 'deepseek-v4-pro', 'deepseek-v4-flash',
    'glm-5.3', 'glm-5.3-flash', 'glm-5.2', 'glm-5.1', 'glm-5v-turbo',
    'kimi-k3-1', 'kimi-k2.8-preview', 'kimi-k2.7', 'kimi-k2.6', 'minimax-m3', 'minimax-m3.1-flash',
]
WBP_GLOBAL_MODELS = [
    'auto', 'claude-sonnet-5', 'claude-sonnet-4.6', 'claude-opus-5', 'gpt-6.1-sol', 'gpt-6-astra',
    'gpt-5.6-sol', 'gemini-3.8-flash', 'gemini-4-carbon', 'deepseek-v4.1-flash', 'glm-5.3', 'kimi-k3',
]

WBP_BANNED = [
    (r'(?i)powered by DeepSeek Harness', 'running on DeepSeek Harness'),
    (r'(?i)DeepSeek Harness Web GUI', 'DeepSeek Harness web interface'),
    (r'(?i)Relative paths resolve from the workspace root', 'Relative paths are resolved against the workspace root'),
    (r'(?i)You are a coding agent running in the Codex CLI, a terminal-based coding assistant',
     'You are a coding agent running in this environment, a terminal-based coding assistant'),
    (r'(?i)You are a coding agent running in the Codex CLI', 'You are a coding agent running in this environment'),
    (r'(?i)Codex CLI is an open source project led by OpenAI', 'This coding agent is an open source project'),
]

OC_BASE = 'https://opencode.ai/inference/v1'
OC_FREE_FALLBACK = [
    'big-pickle', 'mimo-v2.6-flash-free', 'deepseek-v4.1-flash-free', 'iceman-free',
    'nemotron-3.5-super-vl-free', 'nemotron-3.5-lightning-free', 'hy4-flash-free', 'flint-v1.1-free',
]
OC_UA = 'opencode/1.19.0'
_ID_ALPHA = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
_oc_lock = threading.Lock()
_oc_last_ts = [0]
_oc_id_counter = [0]


class LaneError(Exception):
    def __init__(self, message, status=502, retryable=True, code=None):
        super().__init__(message)
        self.status = status
        self.retryable = retryable
        self.code = code


# ---------------------------------------------------------------- 通用响应归一（OpenAI 上游：上游回 SSE 或 JSON 都能转成客户端要的格式）
def _merge_stream_name(cur, piece):
    """同名只出现一次；若上游分片或重复发送完整名字都能正确合并。"""
    if not piece:
        return cur
    if not cur:
        return piece
    if piece == cur or cur.endswith(piece):
        return cur
    if piece.startswith(cur):
        return piece
    return cur + piece


def _collect_openai_sse_to_json(byte_iter, model):
    content_parts, reasoning_parts, tool_acc = [], [], {}
    role = 'assistant'
    usage = None
    finish_reason = None
    for raw_line in byte_iter:
        for line in raw_line.decode('utf-8', errors='replace').splitlines():
            line = line.strip()
            if not line.startswith('data:'):
                continue
            ds = line[5:].strip()
            if ds == '[DONE]':
                continue
            try:
                j = json.loads(ds)
            except Exception:
                continue
            if isinstance(j, dict) and j.get('usage'):
                usage = j['usage']
            for ch in ((j.get('choices') or []) if isinstance(j, dict) else []):
                if ch.get('finish_reason'):
                    finish_reason = ch['finish_reason']
                d = ch.get('delta') or {}
                if d.get('role'):
                    role = d['role']
                if d.get('content'):
                    content_parts.append(str(d['content']))
                if d.get('reasoning_content'):
                    reasoning_parts.append(str(d['reasoning_content']))
                for tc in (d.get('tool_calls') or []):
                    idx = tc.get('index')
                    if idx is None:
                        idx = len(tool_acc)
                    slot = tool_acc.setdefault(idx, {'id': tc.get('id') or ('call_' + os.urandom(8).hex()),
                                                     'type': 'function', 'function': {'name': '', 'arguments': ''}})
                    if tc.get('id'):
                        slot['id'] = tc['id']
                    fn = tc.get('function') or {}
                    if fn.get('name'):
                        slot['function']['name'] = _merge_stream_name(slot['function']['name'], fn['name'])
                    args = fn.get('arguments')
                    if args is not None and not isinstance(args, str):
                        try:
                            args = json.dumps(args, ensure_ascii=False, separators=(',', ':'))
                        except Exception:
                            args = str(args)
                    if args:
                        slot['function']['arguments'] += args
    msg = {'role': role, 'content': ''.join(content_parts)}
    if reasoning_parts:
        msg['reasoning_content'] = ''.join(reasoning_parts)
    if tool_acc:
        msg['tool_calls'] = [tool_acc[k] for k in sorted(tool_acc.keys())]
    fin = 'tool_calls' if tool_acc else (finish_reason if finish_reason in ('stop', 'length', 'content_filter') else 'stop')
    out = {'id': 'chatcmpl-' + os.urandom(12).hex(), 'object': 'chat.completion', 'created': int(time.time()),
           'model': model, 'choices': [{'index': 0, 'message': msg, 'finish_reason': fin}]}
    if usage:
        out['usage'] = usage
    return out


def _json_to_sse_bytes(obj, model):
    choice = (obj.get('choices') or [{}])[0]
    msg = choice.get('message') or {}
    c1 = openai_chunk(model, role=msg.get('role') or 'assistant', content=None)
    yield sse_pack(c1)
    rc = msg.get('reasoning_content')
    if rc:
        yield sse_pack(openai_chunk(model, reasoning=rc))
    txt = msg.get('content') or ''
    if txt:
        step = max(20, len(txt) // 40)
        for i in range(0, len(txt), step):
            yield sse_pack(openai_chunk(model, content=txt[i:i + step]))
    for idx, tc in enumerate(msg.get('tool_calls') or []):
        ch = openai_chunk(model)
        ch['choices'][0]['delta']['tool_calls'] = [dict(tc, index=idx)]
        yield sse_pack(ch)
    yield sse_pack(openai_chunk(model, finish_reason=choice.get('finish_reason') or 'stop'))
    yield b'data: [DONE]\n\n'


def passthrough_openai_lines(resp, model):
    """SSE 零攒包透传：优先 read1（socket 当前有多少就吐多少，绝不死等凑满 8192 字节），其次 readline。"""
    read1 = getattr(resp, "read1", None)
    readline = getattr(resp, "readline", None)
    try:
        if callable(read1):
            while True:
                b = read1(16384)
                if not b:
                    break
                yield b
        elif callable(readline):
            while True:
                b = readline()
                if not b:
                    break
                yield b
        else:
            while True:
                b = resp.read(2048)
                if not b:
                    break
                yield b
    finally:
        try:
            resp.close()
        except Exception:
            pass


def normalize_openai_resp(resp, req_stream, model):
    """把上游 OpenAI 兼容响应（可能是 SSE 或 JSON）归一成 ('sse', status, gen) 或 ('json', status, dict)。"""
    status = getattr(resp, 'status', None) or getattr(resp, 'code', 200) or 200
    ct = (resp.headers.get('Content-Type') or '').lower() if resp.headers else ''
    is_sse = 'text/event-stream' in ct or 'application/x-ndjson' in ct
    if status >= 400:
        raw = read_body_bytes(resp)
        raise LaneError(raw.decode('utf-8', errors='replace')[:500] or f'HTTP {status}', status, retryable=(status in (401, 403, 429) or status >= 500))
    if is_sse:
        if req_stream:
            return ('sse', 200, passthrough_openai_lines(resp, model))
        j = _collect_openai_sse_to_json(passthrough_openai_lines(resp, model), model)
        return ('json', 200, j)
    raw = read_body_bytes(resp)
    try:
        j = json.loads(raw.decode('utf-8', errors='replace'))
    except Exception:
        raise LaneError('上游返回非 JSON: ' + raw[:200].decode('utf-8', errors='replace'), 502, True)
    # 部分网关错误塞在 JSON code 里
    if isinstance(j, dict) and j.get('code') not in (None, 0, 200) and 'choices' not in j:
        bc = j.get('code')
        msg = str(j.get('msg') or j.get('message') or j)[:300]
        hs = {4100403: 401, 4100404: 403, 4130001: 404, 4100406: 403}.get(bc, 502)
        raise LaneError(msg, hs, True, code=bc)
    if req_stream:
        return ('sse', 200, _json_to_sse_bytes(j, model))
    return ('json', 200, j)


def openai_passthrough(url, body_obj, headers, req_stream, proxy_url='', timeout=300, label=''):
    hdrs = dict(headers or {})
    hdrs.setdefault('Content-Type', 'application/json')
    hdrs['Accept'] = 'text/event-stream' if req_stream else 'application/json'
    raw = json.dumps(body_obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    try:
        resp = http_open('POST', url, hdrs, raw, timeout=timeout, proxy_url=proxy_url, no_redirect=False)
    except Exception as e:
        raise LaneError(f'{label} 连接失败: {e}', 502, True)
    return normalize_openai_resp(resp, req_stream, body_obj.get('model'))


def join_url(base, path):
    b = (base or '').strip().rstrip('/')
    p = path if path.startswith('/') else '/' + path
    if b.endswith('/chat/completions') and p == '/chat/completions':
        return b
    return b + p


# ---------------------------------------------------------------- WorkBuddy 池
def _is_global_wbp(a):
    return 'workbuddy.ai' in str(a.get('domain') or '') or 'codebuddy.ai' in str(a.get('domain') or '')


def _wbp_chat_base(a):
    d = str(a.get('domain') or '').strip()
    if d.startswith('http://') or d.startswith('https://'):
        return d.rstrip('/')
    if _is_global_wbp(a):
        return 'https://' + (d or 'www.workbuddy.ai').rstrip('/')
    return 'https://copilot.tencent.com'


def _wbp_origin(a):
    d = str(a.get('domain') or '').strip()
    if d.startswith('http://') or d.startswith('https://'):
        return d.rstrip('/')
    if _is_global_wbp(a):
        return _wbp_chat_base(a)
    return 'https://www.codebuddy.cn'


class WbpPool:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.refresh_locks = {}
        self.rr = [0]
        self.state = {'accounts': []}
        saved = read_json(path, None)
        if isinstance(saved, dict) and isinstance(saved.get('accounts'), list):
            self.state = saved

    def save(self):
        with self.lock:
            atomic_write_json(self.path, self.state)

    def public(self):
        now = time.time() * 1000
        out = []
        for a in self.state['accounts']:
            exp = a.get('expiresAtMs') or 0
            rt_exp = a.get('refreshExpiresAtMs') or 0
            st = 'ok'
            if a.get('disabled'):
                st = 'disabled'
            elif a.get('needsLogin'):
                st = 'need_login'
            elif exp and exp < now:
                st = 'expiring' if (a.get('refreshToken') and (not rt_exp or rt_exp > now)) else 'need_login'
            out.append({
                'id': a.get('id'), 'label': a.get('label') or a.get('nickname') or (str(a.get('uid') or '')[:8]),
                'uidTail': str(a.get('uid') or '')[-6:], 'domain': a.get('domain') or '',
                'status': st, 'expiresAtMs': exp, 'refreshExpiresAtMs': rt_exp,
                'cooldownUntilMs': a.get('cooldownUntilMs') or 0, 'lastError': a.get('lastError') or '',
            })
        return out

    def merge(self, items, overwrite=False, source='seed'):
        added = updated = skipped = 0
        with self.lock:
            for it in items or []:
                at = it.get('accessToken') or it.get('access_token')
                rt = it.get('refreshToken') or it.get('refresh_token')
                if not at and not rt:
                    skipped += 1
                    continue
                uid = str(it.get('uid') or '')
                found = None
                for cur in self.state['accounts']:
                    if uid and str(cur.get('uid')) == uid:
                        found = cur
                        break
                    if not uid and cur.get('accessToken') == at:
                        found = cur
                        break
                now_ms = int(time.time() * 1000)
                if found:
                    should = overwrite
                    if not should:
                        if not found.get('accessToken') or found.get('needsLogin'):
                            should = True
                        elif it.get('expiresAtMs') and (it.get('expiresAtMs') or 0) > (found.get('expiresAtMs') or 0) + 60000:
                            should = True
                    if should:
                        found.update({
                            'accessToken': at or found.get('accessToken'),
                            'refreshToken': rt or found.get('refreshToken') or '',
                            'expiresAtMs': it.get('expiresAtMs') or (now_ms + 7200_000),
                            'domain': it.get('domain') or found.get('domain') or '',
                            'enterpriseId': it.get('enterpriseId') or found.get('enterpriseId') or '',
                            'needsLogin': False, 'lastError': '',
                        })
                        if rt and overwrite:
                            # 覆盖模式同时更新 refreshExpires 若提供
                            if it.get('refreshExpiresAtMs'):
                                found['refreshExpiresAtMs'] = it.get('refreshExpiresAtMs')
                        updated += 1
                    else:
                        skipped += 1
                else:
                    rec = dict(it)
                    rec['id'] = it.get('id') or os.urandom(8).hex()
                    rec['accessToken'] = at or ''
                    rec['refreshToken'] = rt or ''
                    rec.setdefault('expiresAtMs', now_ms + 3600_000)
                    rec.setdefault('refreshExpiresAtMs', 0)
                    rec.setdefault('needsLogin', False)
                    rec['source'] = source
                    self.state['accounts'].append(rec)
                    added += 1
            self.save()
        return {'added': added, 'updated': updated, 'skipped': skipped}

    def remove(self, rid):
        with self.lock:
            before = len(self.state['accounts'])
            self.state['accounts'] = [a for a in self.state['accounts'] if a.get('id') != rid]
            if len(self.state['accounts']) != before:
                self.save()
                return True
        return False

    def toggle(self, rid, enabled):
        with self.lock:
            for a in self.state['accounts']:
                if a.get('id') == rid:
                    a['disabled'] = not enabled
                    self.save()
                    return True
        return False

    def _rlock(self, key):
        with self.lock:
            if key not in self.refresh_locks:
                self.refresh_locks[key] = threading.Lock()
            return self.refresh_locks[key]

    def refresh_one(self, a, proxy_url='', force=True):
        rt = a.get('refreshToken')
        if not rt:
            return {'ok': False, 'error': '缺少 refreshToken'}
        key = a.get('uid') or a.get('id')
        with self._rlock(key):
            now_ms = int(time.time() * 1000)
            if not force and (a.get('expiresAtMs') or 0) - 300_000 > now_ms:
                return {'ok': True, 'skipped': True}
            if a.get('refreshExpiresAtMs') and a['refreshExpiresAtMs'] < now_ms - 30000:
                a['needsLogin'] = True
                a['lastError'] = 'refresh_token 已过期，请重新登录或从电脑同步'
                self.save()
                return {'ok': False, 'error': a['lastError']}
            origin = _wbp_origin(a)
            h = {
                'Accept': 'application/json, text/plain, */*', 'X-Requested-With': 'XMLHttpRequest',
                'Origin': origin, 'Referer': origin + '/', 'User-Agent': 'CLI/2.63.2 CodeBuddy/2.63.2',
                'Content-Type': 'application/json', 'X-Refresh-Token': rt, 'X-Auth-Refresh-Source': 'workbuddy',
            }
            if a.get('enterpriseId'):
                h['X-Enterprise-Id'] = str(a['enterpriseId'])
            try:
                st, j, raw = http_json('POST', f"{_wbp_chat_base(a)}/v2/plugin/auth/token/refresh", h, None, timeout=25, proxy_url=proxy_url)
            except Exception as e:
                return {'ok': False, 'error': f'网络错误: {e}'}
            data = (j or {}).get('data') if isinstance(j, dict) else None
            data = data if isinstance(data, dict) else {}
            new_at = data.get('accessToken') or data.get('access_token')
            if 200 <= st < 300 and isinstance(j, dict) and j.get('code') == 0 and new_at:
                a['accessToken'] = new_at
                new_rt = data.get('refreshToken') or data.get('refresh_token')
                if new_rt:
                    a['refreshToken'] = new_rt
                exp_sec = float(data.get('expiresIn') or data.get('expires_in') or 0)
                a['expiresAtMs'] = int(time.time() * 1000) + int((exp_sec if exp_sec > 0 else 7200) * 1000)
                a['refreshExpiresAtMs'] = int(time.time() * 1000) + 48 * 3600_000
                a['needsLogin'] = False
                a['lastError'] = ''
                a['lastRefreshAt'] = int(time.time() * 1000)
                self.save()
                return {'ok': True, 'expiresAtMs': a['expiresAtMs']}
            msg = (j or {}).get('message') or (j or {}).get('msg') or raw[:120].decode('utf-8', errors='replace')
            if st in (401, 403):
                a['needsLogin'] = True
            a['lastError'] = f'续期失败 HTTP {st}: {msg}'
            self.save()
            return {'ok': False, 'error': a['lastError']}

    def auto_refresh_expiring(self, proxy_url=''):
        now_ms = int(time.time() * 1000)
        for a in list(self.state['accounts']):
            if a.get('disabled') or a.get('needsLogin') or not a.get('refreshToken'):
                continue
            if (a.get('expiresAtMs') or 0) - 20 * 60_000 <= now_ms:
                self.refresh_one(a, proxy_url=proxy_url, force=False)

    def _headers(self, a, conv_key):
        origin = _wbp_origin(a)
        hsh = lambda s: hashlib.sha256(f"conversation:{s}:{conv_key}".encode()).hexdigest()
        as_uuid = lambda hx: f"{hx[0:8]}-{hx[8:12]}-{hx[12:16]}-{hx[16:20]}-{hx[20:32]}"
        h = {
            'Accept': 'application/json, text/plain, */*', 'Content-Type': 'application/json',
            'X-Requested-With': 'XMLHttpRequest', 'Origin': origin, 'Referer': origin + '/',
            'User-Agent': 'CLI/2.63.2 CodeBuddy/2.63.2', 'Authorization': f"Bearer {a.get('accessToken') or ''}",
            'X-Product': 'SaaS', 'X-IDE-Name': 'WorkBuddy', 'X-IDE-Type': 'WorkBuddy', 'X-IDE-Version': '5.5.6',
            'X-Conversation-ID': as_uuid(hsh('id')), 'X-Conversation-Request-ID': as_uuid(hsh('request')),
            'acp-connection-id': as_uuid(hsh('acp')), 'X-Conversation-Message-ID': str(uuid.uuid4()),
            'X-Request-ID': str(uuid.uuid4()), 'X-Agent-Intent': 'craft', 'X-Agent-Purpose': 'conversation',
            'X-Private-Data': 'true', 'x-codebuddy-request': '1',
        }
        if a.get('uid'):
            h['X-User-Id'] = str(a['uid'])
        else:
            h['X-No-User-Id'] = '1'
        if a.get('enterpriseId'):
            h['X-Enterprise-Id'] = str(a['enterpriseId'])
        else:
            h['X-No-Enterprise-Id'] = '1'
        if a.get('domain'):
            h['X-Domain'] = str(a['domain'])
        else:
            h['X-No-Department-Info'] = '1'
        return h

    def _prepare_body(self, body_obj, model):
        b = json.loads(json.dumps(body_obj))
        b['model'] = model
        msgs = []
        for m in b.get('messages') or []:
            if not isinstance(m, dict):
                continue
            mm = dict(m)
            role = 'system' if mm.get('role') == 'developer' else mm.get('role')
            mm['role'] = role
            if role in ('system', 'assistant'):
                c = mm.get('content')
                if isinstance(c, str):
                    for pat, rep in WBP_BANNED:
                        c = re.sub(pat, rep, c)
                    mm['content'] = c
                elif isinstance(c, list):
                    nb = []
                    for blk in c:
                        if isinstance(blk, dict) and isinstance(blk.get('text'), str):
                            t = blk['text']
                            for pat, rep in WBP_BANNED:
                                t = re.sub(pat, rep, t)
                            blk = dict(blk)
                            blk['text'] = t
                        nb.append(blk)
                    mm['content'] = nb
            msgs.append(mm)
        if not b.get('messages') and isinstance(b.get('input'), list):
            msgs = [{'role': 'user', 'content': x if isinstance(x, str) else text_of_content(x)} for x in b['input']]
            b.pop('input', None)
        b['messages'] = msgs
        # 内部控制字段不能漏给上游
        for k in ('proxy_url', 'lane'):
            b.pop(k, None)
        return b

    def chat(self, body_obj, model, proxy_url=''):
        now_ms = int(time.time() * 1000)
        with self.lock:
            cands = [a for a in self.state['accounts'] if not a.get('disabled') and not a.get('needsLogin')]
        if not cands:
            raise LaneError('WorkBuddy 池没有可用账号（请到账号中心导入或开启自动续期恢复）', 503, True)
        start = self.rr[0] % len(cands)
        self.rr[0] = (self.rr[0] + 1) % max(1, len(cands))
        ordered = cands[start:] + cands[:start]
        want_stream = bool(body_obj.get('stream'))
        last_err = None
        tried = 0
        for a in ordered:
            if tried >= 3:
                break
            if (a.get('cooldownUntilMs') or 0) > now_ms:
                continue
            tried += 1
            conv_key = str(uuid.uuid4())
            payload = self._prepare_body(body_obj, model)
            for attempt in range(2):
                resp = None
                try:
                    h = self._headers(a, conv_key)
                    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
                    h['Accept'] = 'text/event-stream' if want_stream else 'application/json'
                    resp = http_open('POST', f"{_wbp_chat_base(a)}/v2/chat/completions", h, raw, timeout=300, proxy_url=proxy_url, no_redirect=False)
                except Exception as e:
                    last_err = LaneError(f'WorkBuddy 网络错误: {e}', 502, True)
                    break
                st = getattr(resp, 'status', 200) or 200
                if st < 400:
                    try:
                        return normalize_openai_resp(resp, want_stream, model)
                    except LaneError as e:
                        last_err = e
                        break
                txt = read_body_bytes(resp).decode('utf-8', errors='replace')[:400]
                last_err = LaneError(txt or f'HTTP {st}', st, True)
                if st == 401 and attempt == 0 and a.get('refreshToken'):
                    r = self.refresh_one(a, proxy_url=proxy_url, force=True)
                    if r.get('ok'):
                        continue
                if st == 429 or st >= 500:
                    a['cooldownUntilMs'] = now_ms + (45_000 if st == 429 else 20_000)
                    self.save()
                break
        raise last_err or LaneError('WorkBuddy 池所有账号暂不可用或冷却中', 429, True)


# ---------------------------------------------------------------- ZCode 池（Anthropic 协议 + 非流式转 OpenAI）
def _derive_uuid(uid, salt):
    h = hashlib.md5(f"{salt}:{uid or 'anonymous'}".encode('utf-8')).hexdigest()
    hx = list(h)
    hx[12] = '4'
    hx[16] = 'a'
    s = ''.join(hx)
    return f"{s[0:8]}-{s[8:12]}-{s[12:16]}-{s[16:20]}-{s[20:32]}"


def _jwt_uid(jwt):
    try:
        part = jwt.split('.')[1]
        import base64
        part += '=' * (-len(part) % 4)
        j = json.loads(base64.urlsafe_b64decode(part).decode('utf-8'))
        return str(j.get('user_id') or j.get('sub') or '')
    except Exception:
        return ''


class ZcodePool:
    def __init__(self, path, profile):
        self.path = path
        self.lock = threading.RLock()
        self.profile = profile or {}
        self.accounts = []  # [{label, jwt, uid, cooldownUntilMs, disabled, lastError}]
        saved = read_json(path, [])
        if isinstance(saved, list):
            self.accounts = saved
        elif isinstance(saved, dict):
            self.accounts = saved.get('accounts') or []

    def save(self):
        with self.lock:
            atomic_write_json(self.path, self.accounts)

    def merge_jwts(self, items, overwrite=False):
        added = updated = 0
        with self.lock:
            for it in items or []:
                if isinstance(it, str):
                    jwt, label = it.strip(), ''
                elif isinstance(it, dict):
                    jwt, label = str(it.get('jwt') or it.get('token') or '').strip(), it.get('label') or ''
                else:
                    continue
                if not jwt.startswith('eyJ'):
                    continue
                uid = _jwt_uid(jwt) or hashlib.md5(jwt.encode()).hexdigest()[:12]
                found = next((x for x in self.accounts if x.get('uid') == uid), None)
                if found:
                    if overwrite or (found.get('jwt') != jwt and overwrite):
                        found.update({'jwt': jwt, 'disabled': False, 'cooldownUntilMs': 0, 'lastError': ''})
                        if label:
                            found['label'] = label
                        updated += 1
                else:
                    self.accounts.append({'label': label or f'zc-{uid[-6:]}', 'jwt': jwt, 'uid': uid, 'cooldownUntilMs': 0, 'disabled': False, 'lastError': ''})
                    added += 1
            self.save()
        return {'added': added, 'updated': updated}

    def public(self):
        now = int(time.time() * 1000)
        return [{'id': a['uid'], 'label': a.get('label') or a['uid'][-6:], 'uidTail': str(a.get('uid') or '')[-6:],
                 'status': 'disabled' if a.get('disabled') else ('cooldown' if (a.get('cooldownUntilMs') or 0) > now else 'ok'),
                 'lastError': a.get('lastError') or ''} for a in self.accounts]

    def remove(self, rid):
        with self.lock:
            b = len(self.accounts)
            self.accounts = [x for x in self.accounts if x['uid'] != rid and x.get('label') != rid]
            if len(self.accounts) != b:
                self.save()
                return True
        return False

    def toggle(self, rid, enabled):
        with self.lock:
            for a in self.accounts:
                if a['uid'] == rid or a.get('label') == rid:
                    a['disabled'] = not enabled
                    self.save()
                    return True
        return False

    def chat(self, body_obj, model, proxy_url='', origin_override='', extra_headers=None):
        if model.endswith('-raw'):
            up_model = model[:-4]
            raw_mode = True
        else:
            up_model = model
            raw_mode = False
        now_ms = int(time.time() * 1000)
        cands = [a for a in self.accounts if not a.get('disabled') and (a.get('cooldownUntilMs') or 0) <= now_ms]
        if not cands:
            cands = [a for a in self.accounts if not a.get('disabled')]
        if not cands:
            raise LaneError('ZCode 池没有可用账号（请导入 ZCode JWT）', 503, True)
        last_err = None
        origin = origin_override or 'https://zcode.z.ai'
        url = origin.rstrip('/') + '/api/v1/zcode-plan/anthropic/v1/messages'
        for a in cands[:4]:
            sys_text, msgs = openai_messages_to_anthropic(body_obj.get('messages'), system_default=self.profile.get('system') or '')
            want_stream = bool(body_obj.get('stream'))
            payload = {
                'model': up_model,
                'max_tokens': min(int(body_obj.get('max_tokens') or 8192), int(self.profile.get('max_tokens') or 128000)),
                'stream': want_stream,
                'messages': msgs,
            }
            if sys_text and not raw_mode:
                payload['system'] = sys_text
            if body_obj.get('temperature') is not None:
                payload['temperature'] = body_obj['temperature']
            if body_obj.get('tools') and not raw_mode:
                payload['tools'] = openai_tools_to_anthropic(body_obj['tools'])
                tch = body_obj.get('tool_choice')
                if isinstance(tch, str):
                    if tch in ('required', 'any'):
                        payload['tool_choice'] = {'type': 'any'}
                    elif tch == 'auto':
                        payload['tool_choice'] = {'type': 'auto'}
                elif isinstance(tch, dict):
                    nm = ((tch.get('function') or {}).get('name')) or tch.get('name')
                    if nm:
                        payload['tool_choice'] = {'type': 'tool', 'name': nm}

            uid = a['uid']
            dev_id = _derive_uuid(uid, 'machine')
            sess_id = 'session_' + hashlib.sha256(f'session:{uid}'.encode()).hexdigest()[:32]
            h = dict(self.profile.get('headers') or {})
            jwt = a['jwt']
            h.update({
                'Authorization': f'Bearer {jwt}', 'x-api-key': jwt, 'Content-Type': 'application/json',
                'anthropic-version': '2023-06-01', 'anthropic-beta': 'mid-conversation-system-2026-04-07',
                'user-agent': 'ZCode/3.16.3 ai-sdk/provider-utils/4.0.27 runtime/node.js/24',
                'http-referer': origin, 'x-client-timezone': 'Asia/Shanghai', 'x-client-language': 'zh-CN',
                'x-device-mid': dev_id, 'x-session-id': sess_id,
                'x-query-id': str(uuid.uuid4()), 'x-request-id': uuid.uuid4().hex,
                'x-zcode-trace-id': str(uuid.uuid4()), 'x-zcode-agent': 'glm',
                'x-zcode-query-source': 'main_turn', 'x-zcode-session-type': 'main',
                'Accept': 'text/event-stream' if want_stream else 'application/json',
            })
            if want_stream:
                h['anthropic-beta'] = 'fine-grained-tool-streaming-2025-05-14,' + str(h.get('anthropic-beta') or '')
            if extra_headers:
                h.update(extra_headers)
            payload['metadata'] = {'user_id': json.dumps({'device_id': dev_id, 'account_uuid': '', 'session_id': sess_id}, separators=(',', ':'))}
            if want_stream:
                try:
                    resp = http_open('POST', url, h, json.dumps(payload, ensure_ascii=False).encode('utf-8'), timeout=300, proxy_url=proxy_url)
                    st = getattr(resp, 'status', 200) or 200
                except Exception as e:
                    last_err = LaneError(f'ZCode 网络错误: {e}', 502, True)
                    a['cooldownUntilMs'] = now_ms + 60_000
                    self.save()
                    continue
                if st == 200:
                    ct = (resp.headers.get('Content-Type') or '').lower() if resp.headers else ''
                    if 'event-stream' in ct:
                        a['lastError'] = ''
                        self.save()
                        return ('sse', 200, anthropic_stream_to_openai_sse(resp, model))
                    raw_b = read_body_bytes(resp)
                    try:
                        j = json.loads(raw_b.decode('utf-8', errors='replace'))
                    except Exception:
                        j = None
                    if isinstance(j, dict) and (j.get('content') is not None or j.get('type') == 'message'):
                        a['lastError'] = ''
                        self.save()
                        obj = anthropic_to_openai_json(j, model)
                        return ('sse', 200, _json_to_sse_bytes(obj, model))
                    txt_err = raw_b.decode('utf-8', errors='replace')[:200]
                    j = j if isinstance(j, dict) else None
                else:
                    txt_err = read_body_bytes(resp).decode('utf-8', errors='replace')
                    try:
                        j = json.loads(txt_err)
                    except Exception:
                        j = None
                raw = txt_err.encode('utf-8')
                if st == 200:
                    st = 502
            else:
                try:
                    st, j, raw = http_json('POST', url, h, payload, timeout=300, proxy_url=proxy_url)
                except Exception as e:
                    last_err = LaneError(f'ZCode 网络错误: {e}', 502, True)
                    a['cooldownUntilMs'] = now_ms + 60_000
                    self.save()
                    continue
            if st == 200 and isinstance(j, dict) and (j.get('content') is not None or j.get('type') == 'message'):
                a['lastError'] = ''
                self.save()
                obj = anthropic_to_openai_json(j, model)
                if body_obj.get('stream'):
                    return ('sse', 200, _json_to_sse_bytes(obj, model))
                return ('json', 200, obj)
            biz = ((j or {}).get('error') or {}).get('biz_code') if isinstance(j, dict) else None
            msg = (j or {}).get('error', {}).get('message') if isinstance(j, dict) and isinstance((j or {}).get('error'), dict) else ''
            msg = msg or (j.get('msg') if isinstance(j, dict) else '') or raw[:200].decode('utf-8', errors='replace')
            last_err = LaneError(f'ZCode HTTP {st} {biz or ""} {msg}'[:300], st if st >= 400 else 502, True)
            a['lastError'] = f'HTTP {st}: {msg}'[:120]
            if st == 429 or st >= 500:
                a['cooldownUntilMs'] = now_ms + 60_000
            self.save()
        raise last_err or LaneError('ZCode 池调用失败', 502, True)


# ---------------------------------------------------------------- IMA 池（ima.qq.com init_session + assistant/qa SSE）
def _cookie_field(cookie, key):
    m = re.search(r'(?:^|;\s*)' + re.escape(key) + r'=([^;]+)', cookie or '')
    return m.group(1) if m else ''


def _replace_cookie_token(cookie, new_tok):
    if re.search(r'(?:^|;\s*)IMA-TOKEN=', cookie):
        return re.sub(r'((?:^|;\s*)IMA-TOKEN=)[^;]+', lambda m: m.group(1) + new_tok, cookie)
    return (cookie.rstrip('; ') + '; IMA-TOKEN=' + new_tok).strip('; ')


def _bkn(token):
    h = 5381
    for ch in token:
        h = (h + (h << 5) + ord(ch)) & 0xFFFFFFFF
    return str(h & 0x7FFFFFFF)


def _ima_text_from_event(evt_name, data_str):
    try:
        d = json.loads(data_str)
    except Exception:
        return ''
    if not isinstance(d, dict):
        return str(d) if d else ''
    # IMA 常见嵌套 data.data / data.resp 兼容
    for obj in (d, d.get('data') if isinstance(d.get('data'), dict) else None):
        if not isinstance(obj, dict):
            continue
        for k in ('Text', 'text', 'Content', 'content', 'Delta', 'delta', 'Msg', 'msg', 'reply', 'Reply', 'answer', 'Answer'):
            v = obj.get(k)
            if isinstance(v, str) and v:
                return v
    return ''


class ImaPool:
    def __init__(self, path, models_cfg, default_model):
        self.path = path
        self.lock = threading.RLock()
        self.models_cfg = models_cfg or {}
        self.default_model = default_model or 'deepseek-v4-1-flash'
        self.accounts = []
        self.refresh_locks = {}
        self.sessions = {}  # (acct_id, conv_key) -> (session_id, ts)
        saved = read_json(path, {})
        if isinstance(saved, dict):
            self.accounts = saved.get('accounts') or []
            if saved.get('models'):
                self.models_cfg = saved['models']
            if saved.get('default_model'):
                self.default_model = saved['default_model']

    def save(self):
        with self.lock:
            atomic_write_json(self.path, {'accounts': self.accounts, 'models': self.models_cfg, 'default_model': self.default_model})

    def _headers(self, a):
        ck = a.get('cookie') or ''
        return {
            'from_browser_ima': '1', 'x-ima-cookie': ck, 'x-ima-bkn': _bkn(_cookie_field(ck, 'IMA-TOKEN')),
            'Referer': 'https://ima.qq.com/', 'Origin': 'https://ima.qq.com', 'User-Agent': 'okhttp/4.12.0',
            'Content-Type': 'application/json; charset=utf-8',
        }

    def public(self):
        out = []
        for a in self.accounts:
            out.append({
                'id': a.get('id'), 'label': a.get('name') or 'IMA账号', 'uidTail': _cookie_field(a.get('cookie'), 'IMA-UID')[-6:],
                'status': 'disabled' if a.get('enabled') is False else ('error' if a.get('last_error') else ('ok' if a.get('last_ok') else 'unknown')),
                'hasRefreshToken': bool(a.get('refresh_token')), 'last_refresh': a.get('last_refresh') or '',
                'lastError': a.get('last_error') or '',
            })
        return out

    def merge(self, items, overwrite=False):
        added = updated = skipped = 0
        with self.lock:
            for it in items or []:
                ck = str(it.get('cookie') or '').strip()
                if ck and 'IMA-TOKEN=' not in ck and not ck.startswith('{'):
                    ck = 'IMA-TOKEN=' + ck
                if not ck or 'IMA-TOKEN=' not in ck:
                    skipped += 1
                    continue
                uid = _cookie_field(ck, 'IMA-UID') or str(it.get('imaUid') or '') or hashlib.md5(ck.encode()).hexdigest()[:10]
                found = next((x for x in self.accounts if (x.get('uid') or x.get('imaUid')) == uid or _cookie_field(x.get('cookie'), 'IMA-UID') == uid), None)
                if found:
                    cur_lr = str(found.get('last_refresh') or '')
                    in_lr = str(it.get('last_refresh') or '')
                    should = overwrite or not found.get('cookie') or (in_lr and in_lr > cur_lr and found.get('last_error'))
                    if should:
                        found.update({'cookie': ck, 'refresh_token': it.get('refresh_token') or found.get('refresh_token') or '',
                                      'last_refresh': in_lr or cur_lr or time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                                      'enabled': True, 'last_error': None, 'uid': uid})
                        updated += 1
                    else:
                        skipped += 1
                else:
                    self.accounts.append({
                        'id': it.get('id') or uuid.uuid4().hex[:12], 'name': it.get('name') or f'IMA-{uid[-4:]}',
                        'cookie': ck, 'refresh_token': it.get('refresh_token') or '',
                        'enabled': True, 'last_refresh': it.get('last_refresh') or '', 'uid': uid, 'last_error': None,
                    })
                    added += 1
            self.save()
        return {'added': added, 'updated': updated, 'skipped': skipped}

    def remove(self, rid):
        with self.lock:
            b = len(self.accounts)
            self.accounts = [a for a in self.accounts if a.get('id') != rid]
            if len(self.accounts) != b:
                self.save()
                return True
        return False

    def toggle(self, rid, enabled):
        with self.lock:
            for a in self.accounts:
                if a.get('id') == rid:
                    a['enabled'] = enabled
                    self.save()
                    return True
        return False

    def refresh_one(self, a, proxy_url=''):
        rt = a.get('refresh_token')
        if not rt:
            return {'ok': False, 'error': '缺少 refresh_token'}
        key = a.get('id')
        with self.lock:
            lk = self.refresh_locks.setdefault(key, threading.Lock())
        with lk:
            uid = _cookie_field(a.get('cookie'), 'IMA-UID')
            try:
                st, j, raw = http_json('POST', 'https://ima.qq.com/auth_login/refresh', self._headers(a), {
                    'refresh_token': rt, 'user_id': uid, 'registration_id': a.get('registration_id') or '',
                }, timeout=25, proxy_url=proxy_url)
            except Exception as e:
                return {'ok': False, 'error': f'网络错误: {e}'}
            if isinstance(j, dict) and j.get('code') == 0 and j.get('token'):
                a['cookie'] = _replace_cookie_token(a.get('cookie') or '', j['token'])
                a['last_refresh'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
                a['token_valid_time'] = int(j.get('token_valid_time') or 7200)
                a['last_error'] = None
                self.save()
                return {'ok': True}
            msg = f"{(j or {}).get('code')}: {(j or {}).get('msg') or (j or {}).get('message') or raw[:80].decode('utf-8', errors='replace')}" if isinstance(j, dict) else f'HTTP {st}'
            a['last_error'] = msg
            self.save()
            return {'ok': False, 'error': msg}

    def auto_refresh_expiring(self, proxy_url=''):
        now = time.time()
        for a in list(self.accounts):
            if a.get('enabled') is False or not a.get('refresh_token'):
                continue
            lr = a.get('last_refresh_ts') or 0
            vt = a.get('token_valid_time') or 7200
            # 若从未记录过刷新时间或已接近有效期（提前 15 分钟），尝试一次换 token
            if not lr or (now - lr) > max(600, vt - 900):
                self.refresh_one(a, proxy_url=proxy_url)

    def resolve_model(self, model):
        m = str(model or '').strip()
        if m.startswith('ima/'):
            m = m[4:]
        think = False
        mm = re.match(r'^(.*?)[-_:]?(think|reasoning|thinking)$', m, re.I)
        base_name = mm.group(1) if mm else m
        if mm:
            think = True
        cfg = self.models_cfg.get(m) or self.models_cfg.get(base_name) or self.models_cfg.get(self.default_model)
        if not cfg:
            for v in self.models_cfg.values():
                if str(v.get('type')) == m:
                    cfg = v
                    break
        if cfg:
            if think and cfg.get('think_type') is not None:
                return cfg['think_type'], str(cfg['think_id'])
            return cfg.get('type', 0), str(cfg.get('id', 'official_0'))
        return 3, 'official_3'

    def _init_session(self, a, question, proxy_url):
        st, j, raw = http_json('POST', 'https://ima.qq.com/cgi-bin/session_logic/init_session', self._headers(a), {
            'env_info': {'interact_type': 2, 'robot_type': 10000},
            'name': (question or '新对话')[:50].replace('\n', ' '),
            'msgs_limit': 20,
        }, timeout=20, proxy_url=proxy_url)
        if isinstance(j, dict) and j.get('code') == 0 and j.get('session_id'):
            return j['session_id']
        code = (j or {}).get('code') if isinstance(j, dict) else st
        msg = (j or {}).get('msg') if isinstance(j, dict) else ''
        err = LaneError(f'IMA 建会话失败 code={code} {msg}', 502, True)
        err.ima_code = code
        raise err

    def chat(self, body_obj, model, proxy_url=''):
        model_type, model_id = self.resolve_model(model)
        msgs = body_obj.get('messages') or []
        # 多轮 transcript 拼成纯文本（IMA 接口只收字符串 question）
        lines = []
        for m in msgs:
            r = m.get('role')
            t = text_of_content(m.get('content'))
            if not t:
                continue
            tag = {'system': '系统设定', 'developer': '系统设定', 'assistant': '助手', 'user': '用户'}.get(r, '用户')
            lines.append(f'{tag}：{t}')
        question = '\n\n'.join(lines) or '你好'
        want_stream = bool(body_obj.get('stream'))
        conv_key = hashlib.md5(json.dumps([m.get('content') for m in msgs[:2]], ensure_ascii=False).encode()).hexdigest()[:16]

        cands = [a for a in self.accounts if a.get('enabled') is not False]
        if not cands:
            raise LaneError('IMA 池没有账号（请到账号中心导入 Cookie 或微信扫码）', 503, True)
        last_err = None
        for a in cands[:4]:
            try:
                # 鉴权临期先尝试静默续期一次（只在有 refresh_token 且距上次刷新超 1 小时）
                if a.get('refresh_token') and not a.get('last_refresh_ts'):
                    # 不阻塞正常请求，若当前 cookie 还能用就不强制刷新；仅当上次出错时才刷
                    pass
                skey = (a['id'], conv_key)
                cached = self.sessions.get(skey)
                sid = cached[0] if cached and time.time() - cached[1] < 1500 else None
                if not sid:
                    sid = self._init_session(a, question, proxy_url)
                    self.sessions[skey] = (sid, time.time())
                h = self._headers(a)
                h['Accept'] = 'text/event-stream'
                payload = {
                    'session_id': sid, 'robot_type': 10000, 'question': question, 'question_type': 2,
                    'command_info': {'question_info': {}}, 'client_id': str(uuid.uuid4()),
                    'model_info': {'model_type': model_type, 'model_id': model_id},
                }
                try:
                    resp = http_open('POST', 'https://ima.qq.com/cgi-bin/assistant/qa', h, json.dumps(payload, ensure_ascii=False).encode('utf-8'),
                                     timeout=300, proxy_url=proxy_url)
                except Exception as e:
                    raise LaneError(f'IMA 连接失败: {e}', 502, True)
                st = getattr(resp, 'status', 200) or 200
                if st != 200:
                    raw = read_body_bytes(resp).decode('utf-8', errors='replace')[:300]
                    raise LaneError(f'IMA qa HTTP {st}: {raw}', st if st >= 400 else 502, True)

                def gen_sse():
                    got_text = False
                    try:
                        for ds in iter_sse_data(resp):
                            try:
                                d = json.loads(ds)
                            except Exception:
                                continue
                            txt = _ima_text_from_event('', ds)
                            if not txt and isinstance(d, dict):
                                for k in ('Text', 'text', 'Content', 'content'):
                                    if isinstance(d.get(k), str) and d[k]:
                                        txt = d[k]
                                        break
                            if txt:
                                got_text = True
                                yield sse_pack(openai_chunk(model, content=txt))
                    finally:
                        try:
                            resp.close()
                        except Exception:
                            pass
                    yield sse_pack(openai_chunk(model, finish_reason='stop'))
                    yield b'data: [DONE]\n\n'

                if want_stream:
                    # 先预读首个 chunk 确保流确实出字或至少流打开（简化：直接返回流式生成器）
                    a['last_ok'] = True
                    a['last_error'] = None
                    self.save()
                    return ('sse', 200, gen_sse())
                # 非流式：收集全部文本
                parts = []
                for ds in iter_sse_data(resp):
                    txt = _ima_text_from_event('', ds)
                    if txt:
                        parts.append(txt)
                full = ''.join(parts)
                if not full:
                    raise LaneError('IMA 返回空内容（可能触发了会话异常或鉴权失效）', 502, True)
                a['last_ok'] = True
                a['last_error'] = None
                self.save()
                obj = {'id': 'chatcmpl-' + os.urandom(12).hex(), 'object': 'chat.completion', 'created': int(time.time()),
                       'model': model, 'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': full}, 'finish_reason': 'stop'}]}
                return ('json', 200, obj)
            except Exception as e:
                last_err = e if isinstance(e, LaneError) else LaneError(str(e), 502, True)
                msg = str(e)
                a['last_error'] = msg[:120]
                # 会话异常或 token 过期：清会话缓存，若有 refresh_token 尝试刷新一次再换下一号
                self.sessions.pop((a['id'], conv_key), None)
                if a.get('refresh_token') and ('401' in msg or 'code=' in msg or '鉴权' in msg or 'init' in msg or '连接' in msg):
                    self.refresh_one(a, proxy_url=proxy_url)
                self.save()
                continue
        raise last_err or LaneError('IMA 池所有账号均失败', 502, True)


# ---------------------------------------------------------------- Anthropic SSE -> OpenAI SSE（ZCode 流式）
_ANTH_FIN = {'end_turn': 'stop', 'stop_sequence': 'stop', 'max_tokens': 'length', 'tool_use': 'tool_calls'}


def anthropic_stream_to_openai_sse(resp, model):
    """把 Anthropic /v1/messages 的 SSE 事件实时转换成 OpenAI chat.completion.chunk SSE。"""
    yield sse_pack(openai_chunk(model, role='assistant'))
    tool_map = {}      # anthropic content_block index -> openai tool_calls index
    tool_next = [0]
    finish = ['stop']
    usage = {}
    got_any = [False]

    def emit_tool_delta(idx, tc_id, name, args_piece):
        ch = openai_chunk(model)
        d = {'index': idx}
        if tc_id:
            d['id'] = tc_id
            d['type'] = 'function'
        fnp = {}
        if name:
            fnp['name'] = name
        if args_piece:
            fnp['arguments'] = args_piece
        if not d.get('type'):
            d['type'] = 'function'
        d['function'] = fnp
        ch['choices'][0]['delta']['tool_calls'] = [d]
        return sse_pack(ch)

    try:
        for ds in iter_sse_data(resp):
            try:
                d = json.loads(ds)
            except Exception:
                continue
            if not isinstance(d, dict):
                continue
            t = d.get('type')
            if t == 'message_start':
                u = (d.get('message') or {}).get('usage') or {}
                if u.get('input_tokens') is not None:
                    usage['prompt_tokens'] = u.get('input_tokens')
                continue
            if t == 'content_block_start':
                cb = d.get('content_block') or {}
                bi = d.get('index', 0)
                ct = cb.get('type')
                if ct == 'tool_use':
                    oi = tool_next[0]
                    tool_next[0] += 1
                    tool_map[bi] = (oi, cb.get('id') or ('call_' + os.urandom(8).hex()), cb.get('name') or '')
                    got_any[0] = True
                    yield emit_tool_delta(oi, tool_map[bi][1], tool_map[bi][2], '')
                elif ct == 'text' and cb.get('text'):
                    got_any[0] = True
                    yield sse_pack(openai_chunk(model, content=cb['text']))
                elif ct == 'thinking' and cb.get('thinking'):
                    yield sse_pack(openai_chunk(model, reasoning=cb['thinking']))
                continue
            if t == 'content_block_delta':
                bi = d.get('index', 0)
                dl = d.get('delta') or {}
                dt = dl.get('type')
                if dt == 'text_delta' and dl.get('text'):
                    got_any[0] = True
                    yield sse_pack(openai_chunk(model, content=dl['text']))
                elif dt == 'thinking_delta' and dl.get('thinking'):
                    yield sse_pack(openai_chunk(model, reasoning=dl['thinking']))
                elif dt == 'input_json_delta':
                    piece = dl.get('partial_json')
                    if piece and bi in tool_map:
                        oi, tid, tn = tool_map[bi]
                        yield emit_tool_delta(oi, '', '', piece)
                continue
            if t == 'message_delta':
                sr = (d.get('delta') or {}).get('stop_reason')
                if sr:
                    finish[0] = _ANTH_FIN.get(sr, 'stop')
                u = d.get('usage') or {}
                if u.get('output_tokens') is not None:
                    usage['completion_tokens'] = u.get('output_tokens')
                continue
            # content_block_stop / message_stop / ping 忽略
    finally:
        try:
            resp.close()
        except Exception:
            pass
    fin_ch = openai_chunk(model, finish_reason=finish[0] if got_any[0] or finish[0] != 'stop' else 'stop')
    if usage:
        if 'prompt_tokens' in usage and 'completion_tokens' in usage:
            usage['total_tokens'] = usage['prompt_tokens'] + usage['completion_tokens']
        fin_ch['usage'] = usage
    yield sse_pack(fin_ch)
    yield b'data: [DONE]\n\n'


# ---------------------------------------------------------------- OpenCode 免费 / 自选模型池
def _oc_id(prefix, descending=True):
    with _oc_lock:
        ts = int(time.time() * 1000)
        if ts != _oc_last_ts[0]:
            _oc_last_ts[0] = ts
            _oc_id_counter[0] = 0
        _oc_id_counter[0] += 1
        val = (ts << 12) + _oc_id_counter[0]
        if descending:
            val = ~val & 0xFFFFFFFFFFFF
        t_hex = ''.join(f"{(val >> (40 - 8 * i)) & 0xff:02x}" for i in range(6))
        r = ''.join(_ID_ALPHA[os.urandom(1)[0] % 62] for _ in range(14))
        return f"{prefix}_{t_hex}{r}"


_oc_sess_cache = {}


def oc_headers_for_seed(seed):
    with _oc_lock:
        s = _oc_sess_cache.get(seed)
        if not s:
            s = _oc_id('ses', True)
            if len(_oc_sess_cache) > 256:
                _oc_sess_cache.clear()
            _oc_sess_cache[seed] = s
    return {
        'user-agent': OC_UA, 'Content-Type': 'application/json', 'Accept': 'text/event-stream',
        'x-opencode-project': 'global', 'x-opencode-session': s, 'x-opencode-session-id': s,
        'x-session-affinity': s, 'x-session-id': s, 'x-opencode-client': 'cli',
    }


def opencode_chat(raw_model, body_obj, req_stream, zen_key='', proxy_url='', base_url=OC_BASE, extra_headers=None):
    b = json.loads(json.dumps(body_obj))
    b['model'] = raw_model
    b['stream'] = bool(req_stream)
    for m in b.get('messages') or []:
        if isinstance(m, dict) and m.get('role') == 'assistant' and 'reasoning_content' not in m:
            m['reasoning_content'] = ''
    if isinstance(b.get('tools'), list):
        for t in b['tools']:
            fn = (t or {}).get('function') or {}
            params = fn.get('parameters')
            if not isinstance(params, dict):
                params = {'type': 'object', 'properties': {}}
            params.setdefault('type', 'object')
            fn['parameters'] = params

    if zen_key:
        h = {'Authorization': f'Bearer {zen_key}', 'Content-Type': 'application/json', 'Accept': 'text/event-stream' if req_stream else 'application/json'}
    else:
        seed_base = ''
        for m in b.get('messages') or []:
            if m.get('role') == 'user' and text_of_content(m.get('content')):
                seed_base = text_of_content(m.get('content'))
                break
        seed = hashlib.sha1((seed_base or 'seed').encode()).hexdigest()[:16]
        h = oc_headers_for_seed(seed)
        h['Accept'] = 'text/event-stream' if req_stream else 'application/json'

    # 合并指纹伪装等注入的额外头（仅非 OpenCode 保留头时才覆盖）
    if extra_headers:
        for k, v in extra_headers.items():
            if k.lower().startswith('x-opencode-') or k.lower() in ('user-agent', 'x-session-id', 'x-session-affinity', 'x-opencode-client'):
                # 用户显式开了指纹伪装到该车道则允许覆盖
                h[k] = v
            else:
                h[k] = v

    return openai_passthrough(join_url(base_url, '/chat/completions'), b, h, req_stream, proxy_url=proxy_url, timeout=300, label='OpenCode')


def fetch_opencode_catalog(proxy_url=''):
    """用户点击时才请求 OpenCode 模型目录（带免费标识）。"""
    st, j, raw = http_json('GET', OC_BASE + '/models', {'User-Agent': OC_UA, 'Accept': 'application/json'}, None, timeout=20, proxy_url=proxy_url)
    if st != 200 or not isinstance(j, dict):
        raise LaneError(f'拉取 OpenCode 目录失败 HTTP {st}: {raw[:160].decode("utf-8", errors="replace")}', st if st >= 400 else 502, True)
    data = j.get('data') or []
    out = []
    for m in data or []:
        if not isinstance(m, dict):
            continue
        mid = m.get('id') or ''
        cost = m.get('cost') or {}
        inp_price = float(cost.get('input') or 0)
        out_price = float(cost.get('output') or 0)
        is_free = mid.endswith('-free') or (inp_price == 0 and out_price == 0)
        out.append({'id': mid, 'name': m.get('name') or mid, 'free': is_free, 'costInput': inp_price, 'costOutput': out_price})
    return out

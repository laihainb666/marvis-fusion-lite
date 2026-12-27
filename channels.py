#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""渠道管理：统一网关 42 渠道（继承全部 Key 与 BaseURL）+ 用户自定义渠道 + OpenAI/Responses/Anthropic 三种协议转发。"""
import json
import os
import re
import threading
import time

from common import (
    atomic_write_json, http_json, http_open, openai_messages_to_anthropic,
    openai_tools_to_anthropic, read_body_bytes, read_json, sse_pack, anthropic_to_openai_json,
)
from lanes import LaneError, openai_passthrough, join_url, normalize_openai_resp


class ChannelManager:
    def __init__(self, path, seed_path):
        self.path = path
        self.lock = threading.RLock()
        self.providers = []
        self.custom_channels = []
        self.version = 0
        saved = read_json(path, None)
        if isinstance(saved, dict) and 'providers' in saved:
            self.providers = saved.get('providers') or []
            self.custom_channels = saved.get('custom_channels') or []
            self.options = saved.get('options') or {}
        else:
            self.options = {}
            ug = read_json(seed_path, [])
            self.providers = ug if isinstance(ug, list) else []
        self._sanitize_loopback()
        self.save()

    def _sanitize_loopback(self):
        # 手机端不存在电脑的 127.0.0.1 子服务端口：凡是仍指向 127.0.0.1 的渠道一律默认关闭（避免 9 个假模型连不上）；
        # 用户若在界面里把 baseURL 改成电脑局域网 IP（如 http://192.168.x.x:18787/v1）后，不再属于 127.0.0.1，可自由启用。
        for p in self.providers:
            bu = str(p.get('baseURL') or '')
            if bu.startswith('http://127.0.0.1') or bu.startswith('http://localhost'):
                p['loopbackLocal'] = True
                p['disabled'] = True

    def save(self):
        with self.lock:
            self.version = getattr(self, 'version', 0) + 1
            atomic_write_json(self.path, {
                'providers': self.providers, 'custom_channels': self.custom_channels, 'options': self.options,
            })

    def apply_seed_keys(self, ug_key_overrides=None, ug_extra_providers=None):
        with self.lock:
            ov = ug_key_overrides or {}
            changed = False
            for p in self.providers:
                name = p.get('provider')
                if name in ov and isinstance(ov[name], str) and ov[name].strip():
                    if p.get('key') != ov[name]:
                        p['key'] = ov[name]
                        p['hasKey'] = True
                        changed = True
            for ex in (ug_extra_providers or []):
                if not isinstance(ex, dict):
                    continue
                # extras 列表或 ugExtraProviders 字典（{base: {key, models}}）两种形态兼容
                if ex.get('provider'):
                    ex_p = ex.get('provider')
                    found = next((x for x in self.providers if x.get('provider') == ex_p), None)
                    if found:
                        if ex.get('key') and not found.get('key'):
                            found['key'] = ex['key']
                            found['hasKey'] = True
                    else:
                        self.providers.append(ex)
                        changed = True
            self.save()
            return changed

    def list_public(self):
        out = []
        for p in self.providers:
            models = [m.get('id') if isinstance(m, dict) else str(m) for m in (p.get('models') or [])]
            out.append({
                'provider': p.get('provider'), 'displayName': p.get('displayName') or p.get('provider'), 'baseURL': p.get('baseURL'), 'api': p.get('api') or 'openai-completions',
                'disabled': bool(p.get('disabled')), 'hasKey': bool(p.get('key') or p.get('apiKey')),
                'keyTail': (str(p.get('key') or p.get('apiKey') or ''))[-6:],
                'modelCount': len(models), 'modelsPreview': models[:12],
                'isCustom': bool(p.get('isCustom')),
            })
        return out

    def update_provider(self, name, patch):
        with self.lock:
            for p in self.providers:
                if p.get('provider') == name:
                    for k in ('baseURL', 'api', 'disabled', 'key', 'headers'):
                        if k in patch:
                            if k == 'key' and (not patch[k] or patch[k] == '******'):
                                continue
                            p[k] = patch[k]
                    p['hasKey'] = bool(p.get('key'))
                    self.save()
                    return True
        return False

    def add_custom_channel(self, ch):
        with self.lock:
            slug = re.sub(r'[^a-zA-Z0-9_\-]', '', str(ch.get('slug') or ''))[:30]
            if not slug:
                return {'ok': False, 'error': '渠道名 slug 需为字母数字'}
            base_url = str(ch.get('baseUrl') or ch.get('baseURL') or '').strip().rstrip('/')
            if not base_url.startswith('http'):
                return {'ok': False, 'error': 'Base URL 需以 http(s) 开头'}
            models = ch.get('models')
            if isinstance(models, str):
                models = [x.strip() for x in re.split(r'[,\n]', models) if x.strip()]
            rec = {
                'provider': slug, 'baseURL': base_url, 'api': ch.get('api') or 'openai-completions',
                'key': str(ch.get('apiKey') or ch.get('key') or '').strip(), 'hasKey': bool(ch.get('apiKey') or ch.get('key')),
                'disabled': False, 'isCustom': True, 'headers': ch.get('headers') or {},
                'models': [{'id': m, 'name': m} for m in (models or [])], 'useProxy': bool(ch.get('useProxy')),
            }
            found = next((x for x in self.providers if x.get('provider') == slug), None)
            if found:
                found.update(rec)
            else:
                self.providers.append(rec)
            self.save()
            return {'ok': True, 'slug': slug}

    def remove_channel(self, slug):
        with self.lock:
            b = len(self.providers)
            self.providers = [p for p in self.providers if p.get('provider') != slug]
            self.custom_channels = [c for c in self.custom_channels if c.get('slug') != slug]
            if len(self.providers) != b or self.custom_channels:
                self.save()
                return True
        return False

    def enabled_models(self):
        """返回所有启用渠道展开的 model 列表（id 形如 <provider>__<model>）。"""
        out = []
        for p in self.providers:
            if p.get('disabled'):
                continue
            slug = p.get('provider')
            if not slug:
                continue
            for m in (p.get('models') or []):
                mid = m.get('id') if isinstance(m, dict) else str(m)
                if mid:
                    out.append({'id': f'{slug}__{mid}', 'object': 'model', 'owned_by': slug,
                                'group': f'统一渠道 · {slug}', 'upstreamModel': mid, 'channelSlug': slug})
        return out

    def find_channel(self, slug):
        with self.lock:
            return next((p for p in self.providers if p.get('provider') == slug), None)

    def chat(self, ch, upstream_model, body_obj, extra_h=None, proxy_url=''):
        base_url = (ch.get('baseURL') or '').rstrip('/')
        key = ch.get('key') or ch.get('apiKey') or ''
        api_type = ch.get('api') or 'openai-completions'
        hdrs = dict(ch.get('headers') or {})
        if key and not any(k.lower() == 'authorization' for k in hdrs):
            hdrs['Authorization'] = f'Bearer {key}'
        # extra_h（指纹伪装/自定义头）大小写不敏感覆盖
        if extra_h:
            for k, v in extra_h.items():
                for ek in list(hdrs.keys()):
                    if ek.lower() == k.lower():
                        del hdrs[ek]
                hdrs[k] = str(v)

        req_stream = bool(body_obj.get('stream'))
        # openai-responses 渠道：直接走 chat/completions（多数中转同时支持），若 404/400 再试 responses
        if api_type == 'anthropic-messages' or (base_url.endswith('/anthropic') and api_type != 'openai-completions'):
            url = base_url if base_url.endswith('/v1/messages') else base_url + '/v1/messages'
            if base_url.endswith('/v1'):
                url = base_url + '/messages'
            sys_txt, amsgs = openai_messages_to_anthropic(body_obj.get('messages'))
            apayload = {'model': upstream_model, 'max_tokens': int(body_obj.get('max_tokens') or 4096), 'messages': amsgs}
            if sys_txt:
                apayload['system'] = sys_txt
            if body_obj.get('tools'):
                apayload['tools'] = openai_tools_to_anthropic(body_obj['tools'])
            h = dict(hdrs)
            h.pop('Authorization', None) if ch.get('authMode') == 'x-api-key' else None
            h.setdefault('x-api-key', key)
            h['anthropic-version'] = '2023-06-01'
            h['Content-Type'] = 'application/json'
            try:
                st, j, raw = http_json('POST', url, h, apayload, timeout=300, proxy_url=proxy_url)
            except Exception as e:
                raise LaneError(f'{ch.get("provider")} 连接失败: {e}', 502, True)
            if st != 200 or not isinstance(j, dict) or 'content' not in j:
                raise LaneError(f'{ch.get("provider")} HTTP {st}: {raw[:300].decode("utf-8", errors="replace")}', st if st >= 400 else 502, True)
            obj = anthropic_to_openai_json(j, body_obj.get('model'))
            if req_stream:
                from lanes import _json_to_sse_bytes
                return ('sse', 200, _json_to_sse_bytes(obj, body_obj.get('model')))
            return ('json', 200, obj)

        body_out = dict(body_obj)
        body_out['model'] = upstream_model
        body_out.pop('instructions', None) if api_type != 'openai-responses' else None
        try:
            return openai_passthrough(join_url(base_url, '/chat/completions'), body_out, hdrs, req_stream, proxy_url=proxy_url, timeout=300, label=ch.get('provider') or '')
        except LaneError as e:
            if api_type == 'openai-responses' and e.status in (400, 404):
                # 回退 Responses 端点（非流式拿 JSON 后转 OpenAI）
                rbody = {'model': upstream_model, 'input': body_obj.get('messages') or [], 'stream': False}
                st, j, raw = http_json('POST', join_url(base_url, '/responses'), hdrs, rbody, timeout=300, proxy_url=proxy_url)
                if st == 200 and isinstance(j, dict):
                    texts = []
                    for item in (j.get('output') or []):
                        for c in (item.get('content') or []):
                            if isinstance(c, dict) and c.get('type') in ('output_text', 'text'):
                                texts.append(c.get('text') or '')
                    txt = j.get('output_text') or ''.join(texts)
                    obj = {'id': j.get('id') or 'resp', 'object': 'chat.completion', 'created': int(time.time()),
                           'model': body_obj.get('model'), 'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': txt}, 'finish_reason': 'stop'}]}
                    if req_stream:
                        from lanes import _json_to_sse_bytes
                        return ('sse', 200, _json_to_sse_bytes(obj, body_obj.get('model')))
                    return ('json', 200, obj)
            raise

# -*- coding: utf-8 -*-
"""Today AI 原生纯 Python 车道（移植自本机 today-adapter 的 REST 协议，免电脑独立运行）。

链路：
1) 凭据：better-auth-session 用 refreshCredential 调 GET https://auth.todayai.cn/api/auth/token 换新 access token
   （响应头 set-auth-token 会轮换 session credential，自动落盘保存）；
2) 选模型：PUT https://api.todayai.cn/v1/pricing/model-option {optionId: "model.<裸名>"}；
3) 会话：POST /v3/conversations 建会话 → POST /v3/messages 发纯文本（多轮拼 transcript，一次发出免等待）；
4) 轮询：GET /v3/conversations/{id}/messages?limit=10 取 role=assistant 的非本消息回复，输出 OpenAI JSON 或 SSE。

离线纪律：模块导入不发任何网络请求；只在用户/客户端真实请求 Today 模型时访问上游。
"""
import json
import os
import threading
import time
import uuid

from common import atomic_write_json, http_json, http_open, read_body_bytes, read_json, sse_pack, openai_chunk, text_of_content
from lanes import LaneError

API_BASE = "https://api.todayai.cn"
AUTH_BASE = "https://auth.todayai.cn"
WEB_ORIGIN = "https://todayai.cn"
DESKTOP_VERSION = "1.23.0"
OAUTH_CLIENT_ID = "Bh2VwEojzfuJw4kBGuLQf3wxGEoupUnx"

# 合并自 free-shim.mjs FALLBACK 与 <local-path> providers.json（共 15 个已知槽位 + 新模型候选）
TODAY_MODELS = [
    {"id": "deepseek-v4.1-flash", "label": "DeepSeek V4.1 Flash（免费档）", "free": True},
    {"id": "minimax-m31-flash", "label": "MiniMax M3.1 Flash（免费档）", "free": True},
    {"id": "glm-5.3-flash", "label": "GLM 5.3 Flash（免费档）", "free": True},
    {"id": "qwen3.8-flash", "label": "Qwen3.8 Flash（免费档）", "free": True},
    {"id": "hy4-flash", "label": "混元 Hy4 Flash（0.5 倍档）", "free": True},
    {"id": "hy4.1-flash", "label": "混元 Hy4.1 Flash（新模型候选）", "free": False},
    {"id": "hy4.1-flash", "label": "", "_dup": True},  # 占位防重复由下方清洗去掉
    {"id": "minimax-m4", "label": "MiniMax M4", "free": False},
    {"id": "minimax-m4-highspeed", "label": "MiniMax M4 Highspeed", "free": False},
    {"id": "glm-5.4", "label": "GLM 5.4", "free": False},
    {"id": "glm-5.3", "label": "GLM 5.3", "free": False},
    {"id": "qwen3.8-max", "label": "Qwen3.8 Max", "free": False},
    {"id": "hy4", "label": "混元 Hy4", "free": False},
    {"id": "kimi-k3.1-pro", "label": "Kimi K3.1 Pro", "free": False},
    {"id": "kimi-k3.1-pro-highspeed", "label": "Kimi K3.1 Pro Highspeed", "free": False},
    {"id": "kimi-k3.2-flash", "label": "Kimi K3.2 Flash", "free": False},
]
# 去掉占位重复项
TODAY_MODELS = [m for m in TODAY_MODELS if not m.get("_dup")]


def _clean_text_from_msg(m):
    if not isinstance(m, dict):
        return ""
    body = m.get("body") or {}
    content = body.get("content")
    if isinstance(content, dict) and isinstance(content.get("parts"), list):
        txt = "".join(str(p.get("text") or "") for p in content["parts"] if isinstance(p, dict)).strip()
        if txt:
            return txt
    if isinstance(content, str) and content.strip():
        return content.strip()
    if isinstance(body.get("text"), str) and body["text"].strip():
        return body["text"].strip()
    if isinstance(m.get("text"), str) and m["text"].strip():
        return m["text"].strip()
    return ""


def build_prompt(messages):
    msgs = [m for m in (messages or []) if isinstance(m, dict) and text_of_content(m.get("content")).strip()]
    if len(msgs) == 1 and msgs[0].get("role") == "user":
        return text_of_content(msgs[0]["content"]).strip()
    lines = []
    for m in msgs:
        c = text_of_content(m.get("content")).strip()
        role = m.get("role")
        tag = "助手" if role == "assistant" else ("设定" if role in ("system", "developer") else "用户")
        lines.append(f"【{tag}】{c}")
    lines.append("【助手】")
    return "以下是一段对话记录，请以「助手」的身份直接回应最后的问题，不要复述对话：\n\n" + "\n\n".join(lines)


class TodayPool:
    def __init__(self, path, seed_items=None):
        self.path = path
        self.lock = threading.RLock()
        self.refresh_locks = {}
        self.rl_guard = threading.Lock()
        self.accounts = read_json(path, [])
        if isinstance(self.accounts, dict):
            self.accounts = self.accounts.get("accounts") or []
        if not isinstance(self.accounts, list):
            self.accounts = []
        self._option_cache = {}  # acct_id -> optionId
        if seed_items:
            self.merge_seed(seed_items)

    def save(self):
        with self.lock:
            atomic_write_json(self.path, self.accounts)

    def merge_seed(self, items):
        added = updated = 0
        with self.lock:
            for it in items or []:
                if not isinstance(it, dict):
                    continue
                rec = it.get("record") if isinstance(it.get("record"), dict) else it
                rc = rec.get("refreshCredential") or rec.get("refresh_credential")
                at = rec.get("accessToken") or rec.get("access_token")
                if not rc and not at:
                    continue
                uid = str((rec.get("user") or {}).get("id") or rec.get("uid") or "")
                found = next((a for a in self.accounts if uid and a.get("uid") == uid), None)
                now_ms = int(time.time() * 1000)
                if found:
                    # 非覆盖保护：已有更新 refreshCredential 且未失效时不覆盖
                    if not found.get("refreshCredential") or found.get("needsLogin"):
                        found["refreshCredential"] = rc or found.get("refreshCredential")
                        found["accessToken"] = at or found.get("accessToken")
                        found["accessTokenExpiresAt"] = rec.get("accessTokenExpiresAt") or (now_ms + 540_000)
                        found["needsLogin"] = False
                        found["source"] = rec.get("source") or found.get("source")
                        updated += 1
                else:
                    self.accounts.append({
                        "id": uuid.uuid4().hex[:12],
                        "label": (rec.get("user") or {}).get("displayName") or f"Today {len(self.accounts)+1}",
                        "uid": uid, "source": rec.get("source") or "better-auth-session",
                        "refreshCredential": rc or "", "accessToken": at or "",
                        "accessTokenExpiresAt": rec.get("accessTokenExpiresAt") or (now_ms + 300_000),
                        "disabled": False, "needsLogin": False, "lastError": "",
                    })
                    added += 1
            if added or updated:
                self.save()
        return {"added": added, "updated": updated}

    def public(self):
        out = []
        for a in self.accounts:
            out.append({
                "id": a["id"], "label": a.get("label") or "Today", "uidTail": str(a.get("uid") or "")[-6:],
                "disabled": bool(a.get("disabled")), "needsLogin": bool(a.get("needsLogin")),
                "hasRefreshCredential": bool(a.get("refreshCredential")),
                "accessExpiresAt": a.get("accessTokenExpiresAt") or 0, "lastError": a.get("lastError") or "",
            })
        return out

    def import_token(self, text, label=""):
        """用户粘贴 refreshCredential / accessToken / 含字段 JSON 导入。"""
        s = (text or "").strip()
        a_start, a_end = s.find("{"), s.rfind("}")
        if s.startswith("{") or (a_start >= 0 and a_end > a_start):
            try:
                j = json.loads(s[a_start:a_end + 1] if not s.startswith("{") else s)
                rec = j.get("record") or j
                rc = rec.get("refreshCredential") or rec.get("refresh_token")
                at = rec.get("accessToken") or rec.get("access_token") or rec.get("token")
                lt = rec.get("label") or rec.get("nickname") or label
                if rc or at:
                    r = self.merge_seed([{"refreshCredential": rc or "", "accessToken": at or "",
                                          "accessTokenExpiresAt": rec.get("accessTokenExpiresAt") or (int(time.time()*1000)+300_000),
                                          "user": {"displayName": lt or "Today 导入"}}])
                    return {"ok": True, "result": r}
            except Exception as e:
                raise LaneError("JSON 解析失败：" + str(e), 400, False)
        if s.startswith("eyJ"):
            self.accounts.append({"id": uuid.uuid4().hex[:12], "label": label or "Today Token", "uid": "",
                                  "source": "manual-token", "refreshCredential": "", "accessToken": s,
                                  "accessTokenExpiresAt": int(time.time()*1000) + 300_000, "disabled": False, "needsLogin": False})
            self.save()
            return {"ok": True}
        if len(s) >= 12 and " " not in s and "\n" not in s:
            self.accounts.append({"id": uuid.uuid4().hex[:12], "label": label or "Today 会话", "uid": "",
                                  "source": "better-auth-session", "refreshCredential": s, "accessToken": "",
                                  "accessTokenExpiresAt": 0, "disabled": False, "needsLogin": False})
            self.save()
            return {"ok": True}
        raise LaneError("没认出 Today 凭据：请粘贴 refreshCredential（会话凭证串）或含 accessToken 的 JSON", 400, False)

    def _rlock(self, key):
        with self.rl_guard:
            return self.refresh_locks.setdefault(key, threading.Lock())

    def _refresh(self, a, force=False):
        now_ms = int(time.time() * 1000)
        if not force and a.get("accessToken") and (a.get("accessTokenExpiresAt") or 0) - now_ms > 60_000:
            return a["accessToken"]
        with self._rlock(a["id"]):
            now_ms = int(time.time() * 1000)
            if not force and a.get("accessToken") and (a.get("accessTokenExpiresAt") or 0) - now_ms > 60_000:
                return a["accessToken"]
            h = {
                "Accept": "application/json", "Accept-Language": "zh-CN,zh;q=0.9",
                "X-App-Version": DESKTOP_VERSION, "X-Client-Platform": "windows",
                "Origin": WEB_ORIGIN,
            }
            if a.get("source") == "better-auth-session" or (a.get("refreshCredential") and not a.get("accessToken")):
                rc = a.get("refreshCredential") or ""
                if not rc:
                    raise LaneError("Today 账号缺少 refreshCredential，请重新导入", 401, True)
                h["Authorization"] = "Bearer " + rc
                resp = http_open("GET", AUTH_BASE + "/api/auth/token", h, None, timeout=25, no_redirect=False)
                st = getattr(resp, "status", 0) or 0
                rotated = resp.headers.get("set-auth-token") if resp.headers else None
                raw = read_body_bytes(resp)
                try:
                    j = json.loads(raw.decode("utf-8", errors="replace"))
                except Exception:
                    j = {}
                if st != 200 or not isinstance(j, dict) or not j.get("token"):
                    a["lastError"] = f"刷新失败 HTTP {st}: {raw[:120].decode('utf-8', errors='replace')}"
                    if st in (401, 403):
                        a["needsLogin"] = True
                    self.save()
                    raise LaneError(f"Today 会话刷新失败 HTTP {st}（若提示失效请到 Today 重新导入凭证）", 401 if st in (401, 403) else 502, True)
                if rotated:
                    a["refreshCredential"] = str(rotated).strip()
                a["accessToken"] = j["token"]
                a["accessTokenExpiresAt"] = int(time.time() * 1000) + int(j.get("expiresIn") or 540) * 1000
                a["needsLogin"] = False
                a["lastError"] = ""
                self.save()
                return a["accessToken"]
            # OAuth2 refresh_token 分支
            body = (f"grant_type=refresh_token&client_id={OAUTH_CLIENT_ID}"
                    f"&refresh_token={urllib_quote(a.get('refreshCredential') or a.get('refreshToken') or '')}"
                    f"&resource={urllib_quote(API_BASE, safe='')}")
            h2 = dict(h)
            h2["Content-Type"] = "application/x-www-form-urlencoded"
            h2.pop("Origin", None)
            st, j, raw = _http_form("POST", AUTH_BASE + "/api/auth/oauth2/token", h2, body, 25)
            if st != 200 or not isinstance(j, dict) or not j.get("access_token"):
                raise LaneError(f"Today OAuth2 刷新失败 HTTP {st}", 401 if st in (400, 401) else 502, True)
            a["accessToken"] = j["access_token"]
            if j.get("refresh_token"):
                a["refreshCredential"] = j["refresh_token"]
            a["accessTokenExpiresAt"] = int(time.time() * 1000) + int(j.get("expires_in") or 540) * 1000
            a["needsLogin"] = False
            self.save()
            return a["accessToken"]

    def _headers(self, token):
        return {
            "Accept": "application/json", "Accept-Language": "zh-CN,zh;q=0.9",
            "Content-Type": "application/json", "X-App-Version": DESKTOP_VERSION,
            "X-Client-Platform": "windows-client", "Origin": WEB_ORIGIN,
            "Authorization": "Bearer " + token,
        }

    def chat(self, body_obj, model):
        bare = str(model or "").strip()
        if bare.startswith("today/"):
            bare = bare[6:]
        if bare.startswith("today-free__"):
            bare = bare.split("__", 1)[1]
        bare = bare.replace("model.", "", 1)
        if bare.startswith("today-"):
            bare = bare[6:]
        want_stream = bool(body_obj.get("stream"))
        prompt = build_prompt(body_obj.get("messages"))

        cands = [a for a in self.accounts if not a.get("disabled") and not a.get("needsLogin")]
        if not cands:
            raise LaneError("Today 池没有可用账号（已内置本机种子；若失效可在设置里粘贴 Today refreshCredential 重新导入）", 503, True)
        last_err = None
        for a in cands[:2]:
            try:
                text, option_used = self._chat_once(a, bare, prompt)
                served = "today/" + bare
                if want_stream:
                    def gen(m=served, t=text):
                        yield sse_pack(openai_chunk(m, content=None, role="assistant"))
                        # 分段吐出更平滑
                        step = max(1, len(t) // 20)
                        for i in range(0, len(t), step):
                            yield sse_pack(openai_chunk(m, content=t[i:i+step]))
                        yield sse_pack(openai_chunk(m, finish_reason="stop"))
                        yield sse_pack("[DONE]")
                    return ("sse", 200, gen())
                return ("json", 200, {
                    "id": "chatcmpl-" + uuid.uuid4().hex[:24], "object": "chat.completion",
                    "created": int(time.time()), "model": served,
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                })
            except LaneError as e:
                last_err = e
                if e.status == 401:
                    continue
                # 模型 option 不存在/权限问题直接抛出不换号
                if e.status in (400, 404):
                    raise
                continue
        raise last_err or LaneError("Today 请求失败", 502, True)

    def _chat_once(self, a, bare, prompt):
        option_id = "model." + bare
        for attempt in range(2):
            token = self._refresh(a, force=(attempt == 1))
            h = self._headers(token)
            try:
                # 1. 切模型 option（同账号已切过则跳过）
                if self._option_cache.get(a["id"]) != option_id:
                    st, j, raw = http_json("PUT", API_BASE + "/v1/pricing/model-option", h, {"optionId": option_id}, timeout=20, no_redirect=False)
                    if st != 200:
                        raise LaneError(f"Today 模型档位 {bare} 切换失败 HTTP {st}（可能该账号未开放或档位已下线）：{raw[:150].decode('utf-8', errors='replace')}", 404 if st == 404 else 400, False)
                    self._option_cache[a["id"]] = option_id

                # 2. 每次新建独立会话，避免跨客户端串上下文
                idem_h = dict(h)
                idem_h["Idempotency-Key"] = str(uuid.uuid4())
                st, j, raw = http_json("POST", API_BASE + "/v3/conversations", idem_h, None, timeout=20, no_redirect=False)
                conv = (((j or {}).get("data") or {}).get("conversation") or {}).get("conversationId")
                if st != 200 or not conv:
                    if st == 401 and attempt == 0:
                        continue
                    raise LaneError(f"Today 建会话失败 HTTP {st}: {raw[:160].decode('utf-8', errors='replace')}", st if st >= 400 else 502, True)

                # 3. 发消息（system 已拼进 prompt，一次发完省去额外 3 秒等待）
                st, j, raw = http_json("POST", API_BASE + "/v3/messages", h, {
                    "conversationId": conv, "clientMessageId": str(uuid.uuid4()),
                    "bodyType": "text", "body": {"text": prompt},
                }, timeout=25, no_redirect=False)
                sent = ((j or {}).get("data") or {}).get("message") or {}
                if st != 200 or not sent:
                    if st == 401 and attempt == 0:
                        continue
                    raise LaneError(f"Today 发消息失败 HTTP {st}: {raw[:180].decode('utf-8', errors='replace')}", st if st >= 400 else 502, True)
                my_id = sent.get("messageId") or sent.get("id")

                # 4. 轮询拿回复（前 30s 每 2.5s 查一次，之后每 5s 一次，最长 240s）
                deadline = time.time() + 240
                first = True
                while time.time() < deadline:
                    time.sleep(1.2 if first else (2.5 if time.time() - (deadline - 240) < 30 else 5.0))
                    first = False
                    st2, j2, _ = http_json("GET", API_BASE + f"/v3/conversations/{conv}/messages?limit=10", h, None, timeout=20, no_redirect=False)
                    if st2 != 200 or not isinstance(j2, dict):
                        continue
                    items = ((j2.get("data") or {}).get("items")) or []
                    # 倒序找 assistant 回复（且若只有 1 条 assistant 且不是刚建会话里已有的）
                    for m in reversed(items):
                        if not isinstance(m, dict):
                            continue
                        if str(m.get("role") or "").lower() != "assistant":
                            continue
                        mid = m.get("id") or m.get("messageId")
                        if my_id and mid and mid == my_id:
                            continue
                        txt = _clean_text_from_msg(m)
                        if txt and txt.strip() and "暂时无法完成这次请求" not in txt[:20]:
                            return txt.strip(), option_id
                raise LaneError("Today 240 秒内未拿到回复（上游排队或落库延迟），请稍后重试或换免费档模型", 504, True)
            except urllib_error_wrap() as e:
                if attempt == 0 and "401" in str(e):
                    continue
                raise LaneError(f"Today 网络错误: {e}", 502, True)
        raise LaneError("Today 请求重试后仍失败", 502, True)


def urllib_quote(s, safe=""):
    import urllib.parse
    return urllib.parse.quote(str(s or ""), safe=safe)


def urllib_error_wrap():
    import urllib.error
    return urllib.error.URLError


def _http_form(method, url, headers, body_str, timeout):
    resp = http_open(method, url, headers, body_str.encode("utf-8"), timeout=timeout, no_redirect=False)
    st = getattr(resp, "status", 0) or 0
    raw = read_body_bytes(resp)
    try:
        j = json.loads(raw.decode("utf-8", errors="replace"))
    except Exception:
        j = None
    return st, j, raw

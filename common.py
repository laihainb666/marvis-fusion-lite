#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用纯标准库工具：HTTP/HTTPS 长连接池（keep-alive 复用 TLS，流式 read1 零攒包）、SSE 解析、OpenAI/Anthropic 格式互转。"""
import gzip
import http.client
import json
import os
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

SSL_CTX = ssl.create_default_context()


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# ---------------- HTTP/1.1 Keep-Alive 连接池（纯标准库 http.client） ----------------
_POOL_LOCK = threading.Lock()
_POOL_IDLE = {}
_POOL_MAX_IDLE = 8
_POOL_IDLE_TTL = 75.0
_STALE_EXC = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError,
              http.client.RemoteDisconnected, http.client.BadStatusLine, ssl.SSLEOFError)


def _pool_get(key, host, port, is_ssl, timeout):
    now = time.time()
    with _POOL_LOCK:
        lst = _POOL_IDLE.get(key) or []
        while lst:
            conn, ts = lst.pop()
            if now - ts > _POOL_IDLE_TTL:
                try:
                    conn.close()
                except Exception:
                    pass
                continue
            try:
                conn.timeout = timeout
                if conn.sock is not None:
                    conn.sock.settimeout(timeout)
                    try:
                        conn.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    except Exception:
                        pass
            except Exception:
                pass
            return conn, True
    if is_ssl:
        class _NDHTTPS(http.client.HTTPSConnection):
            def connect(self):
                super().connect()
                try:
                    self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                except Exception:
                    pass
        conn = _NDHTTPS(host, port, timeout=timeout, context=SSL_CTX)
    else:
        class _NDHTTP(http.client.HTTPConnection):
            def connect(self):
                super().connect()
                try:
                    self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                except Exception:
                    pass
        conn = _NDHTTP(host, port, timeout=timeout)
    return conn, False


def _pool_put(key, conn):
    try:
        if getattr(conn, "sock", None) is None:
            return
        with _POOL_LOCK:
            lst = _POOL_IDLE.setdefault(key, [])
            if len(lst) < _POOL_MAX_IDLE:
                lst.append((conn, time.time()))
            else:
                conn.close()
    except Exception:
        try:
            conn.close()
        except Exception:
            pass


class PooledHTTPResponse:
    """兼容 urllib 响应接口（status/headers/read/read1/readline/close），读完 EOF 后把连接还回池。"""
    def __init__(self, conn, resp, key):
        self._conn = conn
        self._r = resp
        self._key = key
        self._done = False
        self.status = getattr(resp, "status", 200)
        self.code = self.status
        self.headers = resp.headers
        self.reason = getattr(resp, "reason", "")

    def _finish(self, reusable):
        if self._done:
            return
        self._done = True
        c, self._conn = self._conn, None
        if c is None:
            return
        if reusable:
            _pool_put(self._key, c)
        else:
            try:
                c.close()
            except Exception:
                pass

    def _closed(self):
        try:
            return self._r.isclosed()
        except Exception:
            return True

    def read(self, n=None):
        try:
            data = self._r.read() if (n is None or n < 0) else self._r.read(n)
            if self._closed() or not data:
                self._finish(not getattr(self._r, "will_close", True) and self._closed())
            return data
        except Exception:
            self._finish(False)
            raise

    def read1(self, n=16384):
        try:
            if hasattr(self._r, "read1"):
                b = self._r.read1(n)
            else:
                b = self._r.read(n)
            if not b:
                self._finish(not getattr(self._r, "will_close", True))
            elif self._closed():
                self._finish(not getattr(self._r, "will_close", True))
            return b
        except Exception:
            self._finish(False)
            raise

    def readline(self, limit=-1):
        try:
            b = self._r.readline() if (limit is None or limit < 0) else self._r.readline(limit)
            if not b:
                self._finish(not getattr(self._r, "will_close", True))
            return b
        except Exception:
            self._finish(False)
            raise

    def close(self):
        if not self._done:
            self._finish(False)


def _urllib_open(method, url, hdrs, body, timeout, proxy_url, no_redirect):
    handlers = [urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url} if proxy_url else {})]
    if no_redirect:
        handlers.append(NoRedirectHandler())
    handlers.append(urllib.request.HTTPSHandler(context=SSL_CTX))
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    try:
        return opener.open(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        return e


def _raw_pooled_request(method, url, hdrs, body, timeout):
    u = urllib.parse.urlsplit(url)
    is_ssl = (u.scheme == "https")
    host = u.hostname
    port = u.port or (443 if is_ssl else 80)
    path = u.path or "/"
    if u.query:
        path += "?" + u.query
    key = (u.scheme, host, port)
    req_headers = dict(hdrs)
    req_headers.setdefault("Connection", "keep-alive")
    req_headers.setdefault("Host", u.netloc)
    last_exc = None
    for attempt in (0, 1):
        conn, reused = _pool_get(key, host, port, is_ssl, timeout)
        try:
            conn.request(method, path, body=body, headers=req_headers)
            r = conn.getresponse()
            return PooledHTTPResponse(conn, r, key)
        except _STALE_EXC as e:
            last_exc = e
            try:
                conn.close()
            except Exception:
                pass
            if reused and attempt == 0:
                continue
            raise
        except Exception:
            try:
                conn.close()
            except Exception:
                pass
            raise
    raise last_exc or RuntimeError("pooled request failed")


def http_open(method, url, headers=None, body=None, timeout=300, proxy_url="", no_redirect=True):
    """发起 HTTP(S) 请求（keep-alive 池复用 TLS 连接，流式支持 read1 零攒包）。
    绝不读取环境变量代理（避免沙箱/系统代理串改上游请求）；仅在显式传入 proxy_url 或极端情况下回落 urllib。
    返回响应对象（status/headers/read/read1/readline/close），调用方负责 .close()。"""
    hdrs = dict(headers or {})
    if isinstance(body, str):
        body = body.encode("utf-8")
    try:
        cur_url, cur_method, cur_body = url, method.upper(), body
        cur_hdrs = dict(hdrs)
        for _hop in range(6):
            if proxy_url:
                resp = _urllib_open(cur_method, cur_url, cur_hdrs, cur_body, timeout, proxy_url, no_redirect)
            else:
                try:
                    resp = _raw_pooled_request(cur_method, cur_url, cur_hdrs, cur_body, timeout)
                except Exception:
                    if cur_hdrs.get("Connection", "").lower() == "keep-alive":
                        cur_hdrs["Connection"] = "close"
                    resp = _urllib_open(cur_method, cur_url, cur_hdrs, cur_body, timeout, "", no_redirect)
            st = getattr(resp, "status", None) or getattr(resp, "code", 0) or 0
            if no_redirect or st not in (301, 302, 303, 307, 308):
                return resp
            loc = resp.headers.get("Location") if resp.headers else None
            if not loc:
                return resp
            try:
                resp.close()
            except Exception:
                pass
            cur_url = urllib.parse.urljoin(cur_url, loc)
            if st == 303 or (st in (301, 302) and cur_method == "POST"):
                cur_method = "GET"
                cur_body = None
                for k in ("Content-Type", "Content-Length"):
                    cur_hdrs.pop(k, None)
        return resp
    except urllib.error.HTTPError as e:
        return e


def read_body_bytes(resp, limit=16 * 1024 * 1024):
    try:
        enc = (resp.headers.get("Content-Encoding") or "").lower() if resp.headers else ""
        data = resp.read(limit)
        if "gzip" in enc and data[:2] == b"\x1f\x8b":
            try:
                data = gzip.decompress(data)
            except Exception:
                pass
        return data
    finally:
        try:
            resp.close()
        except Exception:
            pass


def http_json(method, url, headers=None, obj=None, timeout=30, proxy_url="", no_redirect=True):
    body = None
    hdrs = dict(headers or {})
    if obj is not None:
        body = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    resp = http_open(method, url, hdrs, body, timeout=timeout, proxy_url=proxy_url, no_redirect=no_redirect)
    status = getattr(resp, "status", None) or getattr(resp, "code", 0) or 0
    raw = read_body_bytes(resp)
    try:
        j = json.loads(raw.decode("utf-8", errors="replace"))
    except Exception:
        j = None
    return status, j, raw


def iter_sse_data(resp):
    """逐块读流并切分出 SSE 的 data 字符串（read1 零攒包；兼容 \\r\\n 与单行多 data）。generator，结束时关闭 resp。"""
    buf = b""
    read1 = getattr(resp, "read1", None)
    reader = read1 if callable(read1) else resp.read
    try:
        while True:
            chunk = reader(16384) if callable(read1) else reader(4096)
            if not chunk:
                break
            buf += chunk
            while True:
                m = None
                for sep in (b"\r\n\r\n", b"\n\n"):
                    idx = buf.find(sep)
                    if idx >= 0 and (m is None or idx < m[0]):
                        m = (idx, len(sep))
                if not m:
                    if len(buf) > 4 * 1024 * 1024:
                        buf = b""
                    break
                block = buf[:m[0]].decode("utf-8", errors="replace")
                buf = buf[m[1]:]
                datas = [ln.strip("\r")[5:].lstrip(" ") for ln in block.splitlines()
                         if ln.strip("\r").startswith("data:")]
                if datas:
                    yield "\n".join(datas)
        if buf.strip():
            datas = [ln[5:].lstrip(" ") for ln in buf.decode("utf-8", errors="replace").splitlines()
                     if ln.startswith("data:")]
            if datas:
                yield "\n".join(datas)
    finally:
        try:
            resp.close()
        except Exception:
            pass


def sse_pack(obj):
    if isinstance(obj, str):
        return ("data: " + obj + "\n\n").encode("utf-8")
    return ("data: " + json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n\n").encode("utf-8")


def openai_chunk(model, content=None, finish_reason=None, role=None, reasoning=None):
    delta = {}
    if role:
        delta["role"] = role
    if content is not None:
        delta["content"] = content
    if reasoning:
        delta["reasoning_content"] = reasoning
    return {"id": "chatcmpl-" + os.urandom(12).hex(), "object": "chat.completion.chunk", "created": int(time.time()),
            "model": model, "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}]}


def text_of_content(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, str):
                parts.append(b)
            elif isinstance(b, dict):
                if b.get("type") in ("text", "input_text", "output_text", None) and isinstance(b.get("text"), str):
                    parts.append(b["text"])
        return "\n".join(parts)
    return "" if content is None else str(content)


def anthropic_to_openai_json(env, model):
    """把 Anthropic /v1/messages 的非流式 JSON 响应转成 OpenAI chat.completion JSON。"""
    content = env.get("content") or []
    texts, reasoning, tools = [], [], []
    for b in content:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "text":
            texts.append(str(b.get("text") or ""))
        elif t == "thinking":
            reasoning.append(str(b.get("thinking") or ""))
        elif t == "tool_use":
            tools.append({
                "id": b.get("id") or ("call_" + os.urandom(8).hex()),
                "type": "function",
                "function": {"name": b.get("name") or "tool", "arguments": json.dumps(b.get("input") or {}, ensure_ascii=False)},
            })
    msg = {"role": "assistant", "content": "".join(texts)}
    if reasoning:
        msg["reasoning_content"] = "".join(reasoning)
    if tools:
        msg["tool_calls"] = tools
    sr = env.get("stop_reason")
    fin = {"end_turn": "stop", "stop_sequence": "stop", "max_tokens": "length", "tool_use": "tool_calls"}.get(sr, "stop")
    return {
        "id": env.get("id") or ("chatcmpl-" + os.urandom(12).hex()),
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "message": msg, "finish_reason": fin}],
        "usage": {
            "prompt_tokens": (env.get("usage") or {}).get("input_tokens", 0),
            "completion_tokens": (env.get("usage") or {}).get("output_tokens", 0),
        },
    }


def openai_messages_to_anthropic(messages, max_tokens=8192, system_default=""):
    """OpenAI messages -> Anthropic (system_str, anthropic_messages)。
    合并连续同角色消息（Anthropic 要求 user/assistant 严格交替；并行工具的多条 tool 结果并入同一个 user 消息）。"""
    sys_parts = []
    out = []

    def push(role, blocks):
        if not blocks:
            blocks = [{"type": "text", "text": ""}]
        if out and out[-1]["role"] == role:
            merged = out[-1]["content"] + blocks
            if role == "user":
                # tool_result 块必须排在同一条 user 消息的最前面
                tr = [b for b in merged if isinstance(b, dict) and b.get("type") == "tool_result"]
                rest = [b for b in merged if not (isinstance(b, dict) and b.get("type") == "tool_result")]
                merged = tr + rest
            out[-1]["content"] = merged
        else:
            if role == "user":
                tr = [b for b in blocks if isinstance(b, dict) and b.get("type") == "tool_result"]
                rest = [b for b in blocks if not (isinstance(b, dict) and b.get("type") == "tool_result")]
                blocks = tr + rest
            out.append({"role": role, "content": blocks})

    for m in messages or []:
        if not isinstance(m, dict):
            continue
        r = m.get("role")
        if r in ("system", "developer"):
            t = text_of_content(m.get("content"))
            if t:
                sys_parts.append(t)
            continue
        if r == "tool":
            push("user", [{"type": "tool_result", "tool_use_id": m.get("tool_call_id") or "",
                           "content": text_of_content(m.get("content"))}])
            continue
        if r not in ("user", "assistant"):
            r = "user"
        blocks = []
        c = m.get("content")
        if isinstance(c, str):
            if c:
                blocks.append({"type": "text", "text": c})
        elif isinstance(c, list):
            for b in c:
                if isinstance(b, dict):
                    if b.get("type") == "text" or "text" in b:
                        blocks.append({"type": "text", "text": str(b.get("text") or "")})
                    elif b.get("type") == "image_url":
                        u = ((b.get("image_url") or {}).get("url")) or ""
                        if u.startswith("data:") and ";base64," in u:
                            mt, b64 = u[5:].split(";base64,", 1)
                            blocks.append({"type": "image", "source": {"type": "base64", "media_type": mt, "data": b64}})
        for tc in (m.get("tool_calls") or []):
            fn = (tc.get("function") or {})
            args = fn.get("arguments")
            if isinstance(args, str):
                try:
                    inp = json.loads(args or "{}")
                except Exception:
                    inp = {}
            elif isinstance(args, dict):
                inp = args
            else:
                inp = {}
            blocks.append({"type": "tool_use", "id": tc.get("id") or ("toolu_" + os.urandom(8).hex()),
                           "name": fn.get("name") or "tool", "input": inp if isinstance(inp, dict) else {"value": inp}})
        if out and out[-1]["role"] == r and r == "assistant" and not blocks:
            continue
        push(r, blocks)
    # 首条必须是 user
    if out and out[0]["role"] == "assistant":
        out.insert(0, {"role": "user", "content": [{"type": "text", "text": "继续"}]})
    return ("\n\n".join(sys_parts) or system_default), out


def openai_tools_to_anthropic(tools):
    out = []
    for t in tools or []:
        fn = (t or {}).get("function") or (t if isinstance(t, dict) and t.get("name") else {}) or {}
        name = fn.get("name")
        if not name:
            continue
        params = fn.get("parameters") or {"type": "object", "properties": {}}
        if isinstance(params, dict) and not params:
            params = {"type": "object", "properties": {}}
        if isinstance(params, dict) and "type" not in params:
            params = {**params, "type": "object"}
        out.append({"name": name, "description": fn.get("description") or "", "input_schema": params})
    return out


def atomic_write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = f"{path}.tmp-{os.getpid()}-{threading.get_ident()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default

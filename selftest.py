#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 融合网关（Python 版）离线隔离自检：
- 在本机回环启动模拟上游（OpenAI 兼容 / WorkBuddy / 电脑同步服务）与真实 server.py 子进程。
- 子进程内安装 socket.getaddrinfo 哨兵：禁止解析任何非 127.0.0.1/localhost 的域名，确保 100% 零外网流量、零马维斯真实请求。
"""
import http.server
import json
import os
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p

PORT_HUB = _free_port()
PORT_MOCK = _free_port()
PORT_PC = _free_port()
BASE = f"http://127.0.0.1:{PORT_HUB}"

mock_state = {"requests": [], "pc_token": "pc-secret-tok", "wbp_token": "at-good-token"}


class MockHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _reply(self, code, obj, ctype="application/json"):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except Exception:
            pass

    def do_GET(self):
        if self.path.startswith("/export"):
            tok = ""
            if "token=" in self.path:
                tok = self.path.split("token=", 1)[1].split("&", 1)[0]
            if tok != mock_state["pc_token"]:
                return self._reply(401, {"ok": False, "error": "同步 Token 不正确"})
            return self._reply(200, {
                "marvis": [], "ima": [],
                "wbp": [{"label": "PC-SYNC-NEW", "uid": "pc-new-uid-001", "accessToken": "wbp-pc-at", "refreshToken": "wbp-pc-rt",
                         "domain": "www.codebuddy.cn", "expiresAtMs": int(time.time() * 1000) + 7200_000, "refreshExpiresAtMs": int(time.time() * 1000) + 86400_000}],
                "zcode": [], "ugKeyOverrides": {}, "ugExtraProviders": [],
            })
        return self._reply(404, {"err": "nf"})

    def do_POST(self):
        ln = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(ln) if ln else b""
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            body = {}
        hdrs = {k.lower(): v for k, v in self.headers.items()}
        mock_state["requests"].append({"path": self.path, "h": hdrs, "b": body})

        if self.path == "/v2/plugin/auth/token/refresh":
            assert hdrs.get("x-refresh-token") == "wbp-exp-rt", hdrs
            return self._reply(200, {"code": 0, "data": {"accessToken": "at-after-refresh", "refreshToken": "rt-rotated", "expiresIn": 7200}})

        if self.path == "/v2/chat/completions":
            auth = hdrs.get("authorization") or ""
            if auth.endswith("at-expired"):
                return self._reply(401, {"code": 401, "msg": "token expired"})
            assert hdrs.get("x-ide-type") == "WorkBuddy", hdrs
            content_all = json.dumps(body.get("messages"), ensure_ascii=False)
            assert "powered by DeepSeek Harness" not in content_all, "防 11128 清洗未生效"
            txt = "WBP_REPLY_OK"
        else:
            m = str(body.get("model") or "")
            if "503model" in m:
                return self._reply(503, {"error": {"message": "mock overloaded"}})
            txt = f"MOCK_REPLY[{m}]"
        want_stream = bool(body.get("stream"))
        if want_stream:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()
            mid = f"chatcmpl-{int(time.time()*1000)}"
            for piece in (txt[:4], txt[4:]):
                ch = {"id": mid, "object": "chat.completion.chunk", "created": int(time.time()), "model": body.get("model"),
                      "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}]}
                self.wfile.write(("data: " + json.dumps(ch, ensure_ascii=False) + "\n\n").encode("utf-8"))
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        else:
            self._reply(200, {"id": "chatcmpl-mock", "object": "chat.completion", "created": int(time.time()), "model": body.get("model"),
                              "choices": [{"index": 0, "message": {"role": "assistant", "content": txt}, "finish_reason": "stop"}]})


class Srv(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def run_child_with_sentinel():
    import socket as _s
    _orig = _s.getaddrinfo
    blocked = []
    def guard(host, *a, **kw):
        if host not in ("127.0.0.1", "localhost", "::1", None):
            blocked.append(str(host))
            raise RuntimeError(f"[SENTINEL] 测试环境禁止连接外部域名: {host}")
        return _orig(host, *a, **kw)
    _s.getaddrinfo = guard
    # 同时拦截 socket 直接 connect 非回环 IPv4
    _orig_connect = _s.socket.connect
    def connect_guard(self, addr):
        ip = addr[0] if isinstance(addr, tuple) else str(addr)
        if not (ip.startswith("127.") or ip == "::1"):
            blocked.append(ip)
            raise RuntimeError(f"[SENTINEL] 测试环境禁止连接外部 IP: {ip}")
        return _orig_connect(self, addr)
    _s.socket.connect = connect_guard

    sys.path.insert(0, ROOT)
    os.chdir(ROOT)
    import runpy
    runpy.run_path(os.path.join(ROOT, "server.py"), run_name="__main__")


def http_req(path, method="GET", body=None, key=None, timeout=20, headers=None):
    url = BASE + path
    hdrs = {"Content-Type": "application/json"}
    if key:
        hdrs["Authorization"] = "Bearer " + key
    if headers:
        hdrs.update(headers)
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with op.open(req, timeout=timeout) as r:
            raw = r.read()
            ct = r.headers.get("Content-Type") or ""
            if "event-stream" in ct:
                return r.status, raw.decode("utf-8"), ct
            try:
                return r.status, json.loads(raw.decode("utf-8")), ct
            except Exception:
                return r.status, raw.decode("utf-8", errors="replace"), ct
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            j = json.loads(raw)
        except Exception:
            j = raw
        return e.code, j, "application/json"


def main():
    tmp = tempfile.mkdtemp(prefix="fusion-py-test-")
    os.makedirs(os.path.join(tmp, "data"), exist_ok=True)
    # v2.7：脱敏公开包种子为空时，自动生成纯合成的测试夹具（假号/假 Key），不依赖任何真实凭证
    import base64 as _b64
    _fixture_env = {}
    try:
        _acc0 = json.load(open(os.path.join(ROOT, "inherited-accounts.json"), encoding="utf-8"))
        _has_real_seed = len(_acc0.get("marvis") or []) >= 1 and len(_acc0.get("ugKeyOverrides") or {}) >= 42
    except Exception:
        _has_real_seed = False
    if not _has_real_seed:
        _fx = os.path.join(tmp, "fixtures")
        os.makedirs(_fx, exist_ok=True)
        _now = int(time.time() * 1000)
        def _b64u(b):
            return _b64.urlsafe_b64encode(b).decode("ascii").rstrip("=")
        _ug_src = json.load(open(os.path.join(ROOT, "ug-seed.json"), encoding="utf-8"))
        _provs = [x.get("provider") for x in _ug_src if isinstance(x, dict) and x.get("provider")]
        _overrides = {p: ("seed-test-key-%02d" % i) for i, p in enumerate(_provs)}
        _jwt = lambda uid: "eyJhbGciOiJIUzI1NiJ9." + _b64u(json.dumps({"user_id": uid, "sub": uid, "exp": int(_now / 1000) + 86400}).encode()) + ".seed"
        _acc = {
            "version": 2, "exportedAt": "SELFTEST-SYNTHETIC-FIXTURE",
            "marvis": [{"openid": "oSEED_MARVIS_FIXTURE_01", "accessToken": "at-seed-fix", "refreshToken": "rt-seed-fix", "loginType": "1",
                        "guid": "a" * 32, "nickname": "种子夹具号", "source": "seed", "expiresAt": _now + 7200_000, "disabled": False, "needsLogin": False, "cooldownUntil": 0}],
            "ima": [{"name": "SEED-IMA-FIX", "cookie": "ima_cookie=seed_fixture", "refresh_token": "ima-rt-fix", "last_refresh": 0, "imaUid": "seed-ima-uid"}],
            "zcode": [{"label": "SEED-ZC-%d" % i, "jwt": _jwt("seed-zcode-%d" % i), "uid": "seed-zcode-%d" % i, "source": "seed"} for i in range(3)],
            "wbp": [{"id": "seedwbp%02d" % i, "label": "SEED-WBP-%d" % i, "nickname": "夹具%d" % i, "uid": "seed-wbp-uid-%d" % i,
                     "domain": "www.codebuddy.cn", "enterpriseId": "", "accessToken": "wbp-seed-at-%d" % i, "refreshToken": "wbp-seed-rt-%d" % i,
                     "expiresAtMs": _now + 7200_000, "refreshExpiresAtMs": _now + 86400_000} for i in range(3)],
            "today": [{"environment": "prod", "source": "seed", "accessToken": "today-seed-at", "accessTokenExpiresAt": _now + 7200_000,
                       "refreshCredential": "today-seed-rt", "user": {"id": "seed-today-user"}, "schemaVersion": 2}],
            "ugExtraProviders": [{"provider": "zai-bigmodel", "baseURL": "https://open.bigmodel.cn/api/coding/paas/v4", "api": "openai-completions",
                                  "key": "seed-test-key-extra", "hasKey": True, "disabled": False, "headers": {}, "models": [{"id": "GLM-5.3", "name": "GLM-5.3"}]}],
            "ugKeyOverrides": _overrides,
        }
        _seed_fx = os.path.join(_fx, "inherited-accounts.json")
        json.dump(_acc, open(_seed_fx, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump(_ug_src, open(os.path.join(_fx, "ug-seed.json"), "w", encoding="utf-8"), ensure_ascii=False)
        try:
            _im0 = json.load(open(os.path.join(ROOT, "ima-models-seed.json"), encoding="utf-8"))
        except Exception:
            _im0 = {"models": {}, "default_model": ""}
        json.dump(_im0, open(os.path.join(_fx, "ima-models-seed.json"), "w", encoding="utf-8"), ensure_ascii=False)
        json.dump({}, open(os.path.join(_fx, "zcode-profile.json"), "w", encoding="utf-8"))
        _fixture_env = {"FUSION_PY_SEED_FILE": _seed_fx, "FUSION_PY_UG_SEED_FILE": os.path.join(_fx, "ug-seed.json"),
                        "FUSION_PY_IMA_SEED_FILE": os.path.join(_fx, "ima-models-seed.json"), "FUSION_PY_ZCODE_PROFILE": os.path.join(_fx, "zcode-profile.json")}

    # 预写 hub-config 关闭自动续期（测试全程禁外网）
    cfg = {"autoRenew": {"marvis": False, "ima": False, "wbp": False}, "apiKey": "test-key-123456"}
    json.dump(cfg, open(os.path.join(tmp, "data", "hub-config.json"), "w", encoding="utf-8"))
    # 主进程单元测试导入 mv_core 时也指向临时目录，避免污染源码目录 data/
    os.environ["MARVIS_GW_DATA_DIR"] = os.path.join(tmp, "unit-mv")

    m_srv = Srv(("127.0.0.1", PORT_MOCK), MockHandler)
    p_srv = Srv(("127.0.0.1", PORT_PC), MockHandler)
    threading.Thread(target=m_srv.serve_forever, daemon=True).start()
    threading.Thread(target=p_srv.serve_forever, daemon=True).start()

    env = dict(os.environ)
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "NODE_OPTIONS"):
        env.pop(k, None)
    env.update({"PORT": str(PORT_HUB), "HOST": "127.0.0.1", "FUSION_PY_DATA_DIR": os.path.join(tmp, "data"), "PYTHONUNBUFFERED": "1"})
    env.update(_fixture_env)
    log_path = os.path.join(tmp, "server-stdout.log")
    lf = open(log_path, "w", encoding="utf-8")

    # 用 -c 包装运行子进程并注入 DNS 哨兵
    wrapper = r'''
import socket as _s, sys, os
_orig = _s.getaddrinfo
def guard(host, *a, **kw):
    if host not in ("127.0.0.1", "localhost", "::1", None):
        raise RuntimeError("SENTINEL BLOCKED DNS: " + str(host))
    return _orig(host, *a, **kw)
_s.getaddrinfo = guard
_oc = _s.socket.connect
def cg(self, addr):
    ip = addr[0] if isinstance(addr, tuple) else str(addr)
    if not (ip.startswith("127.") or ip == "::1"):
        raise RuntimeError("SENTINEL BLOCKED IP: " + ip)
    return _oc(self, addr)
_s.socket.connect = cg
sys.path.insert(0, %r)
os.chdir(%r)
import server
# 测试专用：替换马维斯上游传输为纯本地 FakeResp，并将实际收到的 body/extra_headers 落盘供断言（零外网）
import json as _json
_mv_call_file = os.path.join(os.environ["FUSION_PY_DATA_DIR"], "mv_mock_calls.jsonl")
class _FakeResp:
    def __init__(self, data):
        self.status = 200
        self.headers = {"Content-Type": "application/json"}
        self._b = data
        self._off = 0
    def read(self, n=None):
        chunk = self._b[self._off:] if n is None else self._b[self._off:self._off+n]
        self._off += len(chunk)
        return chunk
    def close(self):
        pass
def _fake_mv_pool(b, stream, extra_headers=None, **_kw):
    with open(_mv_call_file, "a", encoding="utf-8") as _f:
        _f.write(_json.dumps({"b": b, "eh": extra_headers or {}, "stream": bool(stream)}, ensure_ascii=False) + "\n")
    _msgs = b.get("messages") or []
    _has_tool_result = any(isinstance(m, dict) and m.get("role") == "tool" for m in _msgs)
    if b.get("tools") and not _has_tool_result:
        _tc = [{"id": "call_a1", "type": "function", "function": {"name": "get_weather", "arguments": "{\"city\":\"北京\"}"}},
               {"id": "call_b2", "type": "function", "function": {"name": "get_time", "arguments": "{}"}}]
        j = {"id": "chatcmpl-mv", "object": "chat.completion", "created": 1700000000, "model": b.get("model"),
             "choices": [{"index": 0, "message": {"role": "assistant", "content": "", "tool_calls": _tc}, "finish_reason": "tool_calls"}],
             "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8}}
    else:
        j = {"id": "chatcmpl-mv", "object": "chat.completion", "created": 1700000000, "model": b.get("model"),
             "choices": [{"index": 0, "message": {"role": "assistant", "content": "MV_MOCK_OK"}, "finish_reason": "stop"}],
             "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8}}
    return _FakeResp(_json.dumps(j, ensure_ascii=False).encode("utf-8")), b.get("model"), {"openid": "mock-openid-0001"}
server.mv_core.chat_with_pool = _fake_mv_pool
# v2.2：扫码登录轮询传输 Mock（ptqrshow 返回本地假 PNG 字节+qrsig，ptqrlogin 返回本地 GBK 等待码，绝不触外网）
import qr_login as _ql
_orig_mv_http = server.mv_core.http_request
class _FakeH(dict):
    def get_all(self, k):
        v = self.get(k)
        return v if isinstance(v, list) else ([v] if v else [])
class _FakeHttpR:
    def __init__(self, body, headers=None, status=200):
        self.status = status
        self._b = body if isinstance(body, bytes) else str(body).encode("utf-8")
        self.headers = _FakeH(headers or {})
    def read(self, n=None):
        return self._b
    def close(self):
        pass
def _fake_mv_http(method, url, headers=None, body_bytes=None, timeout=300):
    if "ptqrshow" in url:
        return _FakeHttpR(b"\x89PNG\r\n\x1a\n" + b"0"*300, {"Set-Cookie": ["qrsig=FAKE_QRSIG_LOCAL_123"]})
    if "ptqrlogin" in url:
        return _FakeHttpR("ptuiCB('66','0','','0','二维码未失效')".encode("gbk"))
    return _orig_mv_http(method, url, headers, body_bytes, timeout)
server.mv_core.http_request = _fake_mv_http
# Today 车道本地 Mock：落盘收到的模型名供断言路由正确
_today_call_file = os.path.join(os.environ["FUSION_PY_DATA_DIR"], "today_mock_calls.jsonl")
def _fake_today_chat(self, b, model):
    with open(_today_call_file, "a", encoding="utf-8") as _tf:
        _tf.write(_json.dumps({"model": model, "stream": bool(b.get("stream"))}, ensure_ascii=False) + "\n")
    return ("json", 200, {"id": "chatcmpl-today-mock", "object": "chat.completion", "created": 1700000000,
                          "model": "today/" + str(model).replace("today/", ""),
                          "choices": [{"index": 0, "message": {"role": "assistant", "content": "TODAY_MOCK_REPLY"}, "finish_reason": "stop"}]})
import today_lane as _tl
server.today_lane.TodayPool.chat = _fake_today_chat
server.main()
''' % (ROOT, ROOT)

    # v2.2 前置：qr_login 纯函数解析 + 模拟腾讯回调完成全流程扫码换票（全部进程内 Mock）
    import qr_login as ql
    import mv_core as _mvc
    _u0 = ql.ptqrtoken_from_qrsig('abcqrsig')
    _cb66 = ql.parse_ptui_cb("ptuiCB('66','0','','0','二维码未失效')")
    _cb67 = ql.parse_ptui_cb("ptuiCB('67','0','','0','已扫码')")
    _cb0 = ql.parse_ptui_cb("ptuiCB('0','0','https://ssl.ptlogin2.qq.com/check_sig?ptsigx=123&a=b','0','登录成功')")
    _w405 = ql.parse_wx_lp('{"wx_errcode":405,"wx_code":""}')
    _wok = ql.parse_wx_lp('{"wx_errcode":404,"wx_code":"WXCODE888"}')
    _c_loc, _s_loc = ql.find_code_in_location('https://yybadaccess.3g.qq.com/marvis_client_login/marvis_oauth?login_type=QC&code=CODEABC99&state=st1', '')
    _c_js, _ = ql.find_code_in_location('', "location.replace('https://yybadaccess.3g.qq.com/marvis_client_login/marvis_oauth?code=JSCODE77&state=x')")
    print(('[PASS] ' if (_cb66['code'] == '66' and _cb67['code'] == '67' and _cb0['url'].startswith('https://ssl.ptlogin2.qq.com/check_sig')
           and _w405['errcode'] == 405 and _wok['code'] == 'WXCODE888' and _c_loc == 'CODEABC99' and _s_loc == 'st1' and _c_js == 'JSCODE77'
           and isinstance(_u0, int) and _u0 > 0) else '[FAIL] ') + 'qr_login 纯解析器（ptqrtoken/ptuiCB/微信长轮询/Location 与 JS 提 code）', flush=True)
    if not (_cb66['code'] == '66' and _wok['code'] == 'WXCODE888' and _c_loc == 'CODEABC99' and _c_js == 'JSCODE77'):
        sys.exit('qr_login parser unit failed')

    # 全流程模拟：构造内存会话 -> _qq_poll_once 收到 code=0 -> _qq_finish_login -> 假 check_sig + 假 302 code -> 假 exchange_code -> 自动入库成功
    _res_start = {}
    _orig_http = _mvc.http_request
    _orig_exch = _mvc.exchange_code
    _orig_up = _mvc.upsert_account
    _orig_pub = _mvc.public_account
    try:
        class _FH(dict):
            def get_all(self, k):
                v = self.get(k)
                return v if isinstance(v, list) else ([v] if v else [])
        class _FR:
            def __init__(self, b, h=None, st=200):
                self.status = st; self._b = b if isinstance(b, bytes) else str(b).encode(); self.headers = _FH(h or {})
            def read(self, n=None): return self._b
            def close(self): pass
        def _sim_http(method, url, headers=None, body_bytes=None, timeout=300):
            if 'ptqrshow' in url:
                return _FR(b'\x89PNG\r\n\x1a\n' + b'1'*200, {'Set-Cookie': ['qrsig=SIM_QRSIG_777']})
            if 'ptqrlogin' in url:
                return _FR("ptuiCB('0','0','https://ssl.ptlogin2.qq.com/check_sig?ptsigx=abc','0','ok')".encode('gbk'))
            if 'check_sig' in url:
                return _FR('', {'Set-Cookie': ['p_skey=PSKEY99', 'skey=SKEY99']})
            if 'graph.qq.com/oauth2.0/authorize' in url:
                ck = (headers or {}).get('Cookie', '')
                assert 'p_skey=PSKEY99' in ck, 'QQ 登录 cookie 未透传'
                return _FR('', {'Location': 'https://yybadaccess.3g.qq.com/marvis_client_login/marvis_oauth?login_type=QC&code=SIMCODE55&state=abc'}, 302)
            return _FR('{}')
        _mvc.http_request = _sim_http
        _mvc.exchange_code = lambda code, lt, guid, state='': {'openid': 'oSIMULATED99', 'accessToken': 'tok_' + code, 'refreshToken': 'rt1', 'loginType': '1', 'guid': guid, 'expiresAt': 0}
        _mvc.upsert_account = lambda raw, fixed_guid=None: {'id': 'simacct1', **raw, 'guid': fixed_guid or raw.get('guid')}
        _mvc.public_account = lambda a: {'id': a['id'], 'guid': a.get('guid'), 'openidMasked': 'oSIM***99'}
        _sim_sid = 'simqtestsid'
        _res_start = ql.start('QC', guid='sim-guid-000000000000000000000001')
        act = ql._qq_poll_once(_sim_sid if False else _res_start['sessionId'])
        _st_final = ql.get_status(_res_start['sessionId'])
        _sim_ok = (act == 'success' and _st_final.get('status') == 'success' and (_st_final.get('account') or {}).get('id') == 'simacct1'
                   and _st_final.get('account', {}).get('guid') == _res_start.get('guid'))
        print(('[PASS] ' if _sim_ok else '[FAIL] ') + 'QQ 扫码全流程模拟（ptqrshow→扫码成功回调→Cookie透传→302取code→guid换票→自动入库）', flush=True)
        if not _sim_ok:
            sys.exit('qq full flow unit failed: ' + str(_st_final)[:200])
    finally:
        _mvc.http_request = _orig_http
        _mvc.exchange_code = _orig_exch
        _mvc.upsert_account = _orig_up
        _mvc.public_account = _orig_pub
        ql.SESSIONS.pop(_res_start.get('sessionId'), None)
        with _mvc._lock:
            _mvc.pending_logins.clear() if False else None

    # ── 超级大增强 · 进程内真实 mv_core.chat_with_pool 单测（上游 http_request 纯本地 Fake）──
    import mv_core as _mc
    _o_hr = _mc.http_request
    _o_mp = _mc.mint_ticket_pair
    _o_gap = _mc.cfg.get("minGapMs")
    try:
        _mc.cfg["minGapMs"] = 0
        _mc.mint_ticket_pair = lambda bus, oid: ("c" * 36, "u" * 504)
        _captured = []
        class _HR:
            def __init__(self, status, obj):
                self.status = status; self._b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.headers = {"Content-Type": "application/json"}; self._used = False
            def read(self, n=None):
                if self._used and n is not None: return b""
                self._used = True; return self._b
            def close(self): pass
        _mode = {"kind": "clean", "n": 0}
        def _fake_hr(method, url, headers=None, body_bytes=None, timeout=300):
            body = json.loads(body_bytes.decode("utf-8"))
            _captured.append((dict(headers or {}), body))
            _mode["n"] += 1
            if _mode["kind"] == "filter403" and _mode["n"] == 1:
                return _HR(403, {"code": 4100406, "msg": "非法请求"})
            return _HR(200, {"id": "x", "object": "chat.completion", "model": body["model"],
                             "choices": [{"index": 0, "message": {"role": "assistant", "content": "OK"}, "finish_reason": "stop"}]})
        _mc.http_request = _fake_hr
        _t_acct = {"openid": "unit-test-openid-001", "accessToken": "at-u", "refreshToken": "", "guid": "d"*32, "loginType": "1", "cooldownUntil": 0}
        _mc.accounts["accounts"] = [_t_acct]
        _mc.cooldowns.clear()

        # U1：stream_options 必须剥离、developer→system、max_completion_tokens/reasoningEffort 归一、hy4-flash 不改名
        _mode["kind"] = "clean"; _captured.clear()
        r1, m1, _ = _mc.chat_with_pool({"model": "hy4-flash", "stream": False,
                                        "stream_options": {"include_usage": True},
                                        "max_completion_tokens": 512, "reasoningEffort": "high",
                                        "messages": [{"role": "developer", "content": "d"}, {"role": "user", "content": "hi"}]}, False)
        sent_h, sent_b = _captured[-1]
        u1_ok = ("stream_options" not in sent_b and "max_completion_tokens" not in sent_b and "reasoningEffort" not in sent_b
                 and sent_b.get("max_tokens") == 512 and sent_b.get("reasoning_effort") == "high"
                 and all(m.get("role") != "developer" for m in sent_b["messages"])
                 and sent_b["model"] == "hy4-flash" and m1 == "hy4-flash"
                 and sent_h.get("User-Agent") == "AsyncOpenAI/Python 2.32.0" and sent_h.get("Ual-Access-Login-Type") == "6")
        print(("[PASS] " if u1_ok else "[FAIL] ") + "U1 马维斯协议准入清洗（剥离 stream_options 防 4100404、developer/max_completion 归一、hy4-flash 同名槽位）", flush=True)
        if not u1_ok:
            sys.exit("U1 failed: " + json.dumps(sent_b, ensure_ascii=False)[:300])

        # U2：无 system 消息遇 403 内容过滤自动插入官方首行重发成功
        _mode["kind"] = "filter403"; _mode["n"] = 0; _captured.clear()
        r2, m2, _ = _mc.chat_with_pool({"model": "deepseek-v4.1-flash-external", "messages": [{"role": "user", "content": "hello"}]}, False)
        u2_ok = (len(_captured) == 2 and _captured[1][1]["messages"][0].get("role") == "system"
                 and _captured[1][1]["messages"][0]["content"].startswith(_mc.FALLBACK_FIRST_LINE[:12]))
        print(("[PASS] " if u2_ok else "[FAIL] ") + "U2 无 system 消息 403 自动插入官方首行并重新出票重试成功", flush=True)
        if not u2_ok:
            sys.exit("U2 failed")

        # U3：4130001 模型权限错误返回 404，账号不标 needsLogin、不进冷却
        def _model_err(method, url, headers=None, body_bytes=None, timeout=300):
            return _HR(400, {"code": 4130001, "msg": "无效模型id"})
        _mc.http_request = _model_err
        _e_got = None
        try:
            _mc.chat_with_pool({"model": "claude-sonnet-4-6", "messages": [{"role": "user", "content": "hi"}]}, False)
        except _mc.GatewayError as ex:
            _e_got = ex
        u3_ok = (_e_got is not None and _e_got.status == 404 and not _t_acct.get("needsLogin") and _mc.risk_cooldown_left(_t_acct["openid"]) == 0)
        print(("[PASS] " if u3_ok else "[FAIL] ") + "U3 4130001 模型权限错误映射 404 且不冷却/不误标账号失效", flush=True)
        if not u3_ok:
            sys.exit("U3 failed")
    finally:
        _mc.http_request = _o_hr
        _mc.mint_ticket_pair = _o_mp
        _mc.cfg["minGapMs"] = _o_gap

    # U4-U6：Anthropic 工具消息合并 / Anthropic SSE 真流转 OpenAI SSE / 流式 tool 名分片合并
    import common as _cm
    import lanes as _ln
    _sys_t, _ams = _cm.openai_messages_to_anthropic([
        {"role": "system", "content": "S"},
        {"role": "user", "content": "查"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "t1", "type": "function", "function": {"name": "f1", "arguments": "{\"a\":1}"}},
            {"id": "t2", "type": "function", "function": {"name": "f2", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "t1", "content": "r1"},
        {"role": "tool", "tool_call_id": "t2", "content": "r2"},
    ])
    _u4 = (_sys_t == "S" and len(_ams) == 3 and [m["role"] for m in _ams] == ["user", "assistant", "user"]
           and [b["type"] for b in _ams[1]["content"]].count("tool_use") == 2
           and [b["type"] for b in _ams[2]["content"]] == ["tool_result", "tool_result"])
    print(("[PASS] " if _u4 else "[FAIL] ") + "U4 Anthropic 消息合并：并行多工具 tool_result 合并进同一 user 消息且角色严格交替", flush=True)
    if not _u4:
        sys.exit("U4 failed: " + str(_ams)[:300])

    class _SSEResp:
        def __init__(self, raw):
            self._b = raw
            self._off = 0
        def read1(self, n=16384):
            if self._off >= len(self._b):
                return b""
            d = self._b[self._off:self._off + n]
            self._off += len(d)
            return d
        def close(self):
            pass
    _anth_sse = "".join([
        'event: message_start\ndata: {"type":"message_start","message":{"usage":{"input_tokens":3}}}\n\n',
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}\n\n',
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"你好"}}\n\n',
        'event: content_block_start\ndata: {"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"toolu_1","name":"get_weather","input":{}}}\n\n',
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"{\\"city\\":\\"北京\\"}"}}\n\n',
        'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"tool_use"},"usage":{"output_tokens":7}}\n\n',
        'event: message_stop\ndata: {"type":"message_stop"}\n\n',
    ]).encode("utf-8")
    _conv = b"".join(_ln.anthropic_stream_to_openai_sse(_SSEResp(_anth_sse), "glm-5.3-flash")).decode("utf-8", errors="replace")
    _u5 = ("你好" in _conv and "toolu_1" in _conv and "get_weather" in _conv and "北京" in _conv
           and '"finish_reason":"tool_calls"' in _conv and "[DONE]" in _conv and '"total_tokens":10' in _conv
           and "chat.completion.chunk" in _conv)
    print(("[PASS] " if _u5 else "[FAIL] ") + "U5 Anthropic SSE 真流式转 OpenAI SSE（文本/thinking/tool_use 增量 + stop_reason + usage）", flush=True)
    if not _u5:
        sys.exit("U5 failed: " + _conv[:500])

    _sse_lines = [
        b'data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"c1","type":"function","function":{"name":"get_","arguments":""}}]}}]}\n',
        b'data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"function":{"name":"weather","arguments":"{\\"city\\":}}"}}]}}]}\n',
        b'data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"function":{"name":"get_weather","arguments":""}}]}}]}\n',
        b'data: [DONE]\n',
    ]
    _col = _ln._collect_openai_sse_to_json(iter(_sse_lines), "hy4")
    _tc = _col["choices"][0]["message"]["tool_calls"][0]
    _u6 = (_tc["function"]["name"] == "get_weather" and _col["choices"][0]["finish_reason"] == "tool_calls" and _tc["id"] == "c1")
    print(("[PASS] " if _u6 else "[FAIL] ") + "U6 上游 SSE 工具名分片/重复完整名合并正确、finish_reason=tool_calls 保留", flush=True)
    if not _u6:
        sys.exit("U6 failed: " + str(_col)[:300])

    # v2.5 单元：数组型 system/tool content 扁平化 + 历史 reasoning 字段剥离 + arguments 对象归一
    try:
        _np = _mvc.normalize_params({
            "model": "hy4",
            "stream_options": {"include_usage": True},
            "messages": [
                {"role": "developer", "content": [{"type": "text", "text": "sys-a"}, {"type": "text", "text": "sys-b"}]},
                {"role": "assistant", "content": "", "reasoning_content": "old-think", "thinking": "x",
                 "tool_calls": [{"id": "call_1", "type": "function", "function": {"name": "f", "arguments": {"a": 1}}}]},
                {"role": "tool", "tool_call_id": "call_1", "content": [{"type": "text", "text": "result-1"}, {"type": "text", "text": "result-2"}]},
            ],
        })
        _msgs = _np["messages"]
        _u7 = (isinstance(_msgs[0]["content"], str) and "sys-a" in _msgs[0]["content"] and "sys-b" in _msgs[0]["content"]
               and _msgs[0]["role"] == "system"
               and "reasoning_content" not in _msgs[1] and "thinking" not in _msgs[1]
               and isinstance(_msgs[1]["tool_calls"][0]["function"]["arguments"], str)
               and isinstance(_msgs[2]["content"], str) and "result-1" in _msgs[2]["content"]
               and "stream_options" not in _np)
        print(("[PASS] " if _u7 else "[FAIL] ") + "U7 数组型 system/tool 内容扁平化 + 剥离历史 reasoning 字段 + 工具参数对象转字符串", flush=True)
        if not _u7:
            sys.exit("U7 failed: " + str(_msgs)[:300])
    except Exception as _e7:
        sys.exit("U7 exception: " + repr(_e7))

    t_start = time.time()
    proc = subprocess.Popen([sys.executable, "-c", wrapper], cwd=tmp, env=env, stdout=lf, stderr=subprocess.STDOUT)
    passed, failed = [], []

    def ok(name, cond, detail=""):
        (passed if cond else failed).append(name)
        print(("[PASS] " if cond else "[FAIL] ") + name + (f"  {str(detail)[:160]}" if (not cond and detail) else ""), flush=True)

    api_key = "test-key-123456"
    try:
        # 1. 秒开首页 HTML（记录从启动到首页可访问耗时）
        first_ok_ms = None
        for _ in range(100):
            try:
                code, html, _ = http_req("/")
                if code == 200 and "Marvis 反代" in html and "启动完全优化状态" in html:
                    first_ok_ms = (time.time() - t_start) * 1000
                    break
            except Exception:
                time.sleep(0.03)
        ok("首页 HTML 秒开（不等后台初始化完成）", first_ok_ms is not None and first_ok_ms < 2500, f"{round(first_ok_ms or -1)}ms")

        # 2. 启动进度推进到全部完成
        snap = None
        for _ in range(60):
            code, j, _ = http_req("/api/boot")
            if code == 200 and j.get("boot", {}).get("done"):
                snap = j["boot"]
                break
            time.sleep(0.2)
        ok("启动 6 步全部执行完成，进度 100%", snap is not None and snap["done"] and all(s["status"] == "ok" for s in snap["steps"]), json.dumps(snap["steps"] if snap else [], ensure_ascii=False)[:300])

        # 取 key
        _, bj, _ = http_req("/api/boot?key=" + api_key)
        api_key = bj.get("apiKey") or api_key

        # 3. 内置种子非覆盖合并落盘（未发任何外网）
        mv_disk = json.load(open(os.path.join(tmp, "data", "marvis", "accounts.json"), encoding="utf-8"))
        wbp_disk = json.load(open(os.path.join(tmp, "data", "wbp_accounts.json"), encoding="utf-8"))
        st_code, st, _ = http_req("/api/state", key=api_key)
        ok("内置账号种子继承落盘（马维斯/WBP/IMA/ZCode）",
           len(mv_disk.get("accounts") or []) >= 1 and len(wbp_disk.get("accounts") or []) >= 3 and st["counts"]["ima"] >= 1 and st["counts"]["zcode"] >= 3,
           st.get("counts"))
        ok("42 渠道密钥继承且已启用", st["counts"]["channels"] >= 42, st["counts"]["channels"])

        # 4. 模型列表聚合与鉴权
        c401, _, _ = http_req("/v1/models")
        cm, ml, _ = http_req("/v1/models", key=api_key)
        ok("/v1/models 鉴权与模型分组字段返回", c401 == 401 and cm == 200 and ml["total"] > 50 and all("group" in x for x in ml["data"]), ml.get("total"))

        # 5. 添加自定义渠道指向本地 Mock
        r = http_req("/api/providers/add", "POST", {"slug": "localmock", "baseUrl": f"http://127.0.0.1:{PORT_MOCK}/v1", "apiKey": "sk-local-test", "models": "mock-a,mock-b"}, key=api_key)
        r2 = http_req("/api/providers/add", "POST", {"slug": "badmock", "baseUrl": f"http://127.0.0.1:{PORT_MOCK}/v1", "apiKey": "sk-bad", "models": "503model"}, key=api_key)
        ok("添加自定义 OpenAI 渠道成功", r[1].get("ok") and r2[1].get("ok"))

        # 6. 流式对话转发
        c, txt, _ = http_req("/v1/chat/completions", "POST", {"model": "localmock__mock-a", "messages": [{"role": "user", "content": "hi"}], "stream": True}, key=api_key)
        import re as _re
        assembled = ""
        for _line in txt.splitlines():
            if _line.startswith("data:") and _line[5:].strip() not in ("", "[DONE]"):
                try:
                    _j = json.loads(_line[5:].strip())
                    assembled += ((_j.get("choices") or [{}])[0].get("delta") or {}).get("content") or ""
                except Exception:
                    pass
        ok("OpenAI 兼容渠道流式对话（Mock SSE）", c == 200 and "MOCK_REPLY" in assembled, assembled[:120])

        # 7. 非流式客户端 + 上游强制 SSE 自动聚合（mock stream=false 默认回 JSON，改为测试指纹开关热生效）
        # 保存 pipeline 开启系统提示词 + Codex 指纹伪装
        _, pj, _ = http_req("/api/pipeline", key=api_key)
        pl = pj["pipeline"]
        pid_before = proc.pid

        sp = json.loads(json.dumps(pl["features"]["systemPrompt"]))
        sp["enabled"] = True
        sp["presets"] = [{"id": "t1", "name": "t1", "enabled": True, "mode": "prepend", "matchModels": "*", "text": "SYS_PROMPT_INJECTED_123"}]
        http_req("/api/pipeline", "POST", {"action": "feature_save", "id": "systemPrompt", "config": sp}, key=api_key)
        http_req("/api/pipeline", "POST", {"action": "feature_toggle", "id": "systemPrompt", "enabled": True}, key=api_key)

        fp = json.loads(json.dumps(pl["features"]["fingerprintSpoof"]))
        fp["enabled"] = True
        fp["lanes"]["custom"] = True
        fp["presets"] = [{"id": "c1", "name": "codex", "enabled": True, "kind": "codex", "matchModels": "*",
                          "headers": {"User-Agent": "codex_cli_rs/0.173.0", "originator": "codex_cli_rs"}, "injectInstructions": False}]
        http_req("/api/pipeline", "POST", {"action": "feature_save", "id": "fingerprintSpoof", "config": fp}, key=api_key)
        http_req("/api/pipeline", "POST", {"action": "feature_toggle", "id": "fingerprintSpoof", "enabled": True}, key=api_key)

        mock_state["requests"].clear()
        c, j, _ = http_req("/v1/chat/completions", "POST", {"model": "localmock__mock-a", "messages": [{"role": "user", "content": "hello"}], "stream": False}, key=api_key)
        chats = [x for x in mock_state["requests"] if x["path"] == "/v1/chat/completions"]
        last = chats[-1] if chats else {"h": {}, "b": {}}
        ok("系统提示词与 Codex 指纹热生效（无需重启进程，PID 不变）",
           c == 200 and proc.pid == pid_before and last["h"].get("originator") == "codex_cli_rs" and "SYS_PROMPT_INJECTED_123" in json.dumps(last["b"]["messages"]),
           last["h"].get("originator"))

        # 关闭总开关后恢复原样
        http_req("/api/pipeline", "POST", {"action": "master", "enabled": False}, key=api_key)
        mock_state["requests"].clear()
        http_req("/v1/chat/completions", "POST", {"model": "localmock__mock-a", "messages": [{"role": "user", "content": "hi"}], "stream": False}, key=api_key)
        last2 = [x for x in mock_state["requests"] if x["path"] == "/v1/chat/completions"][-1]
        ok("关闭管线总开关后立即恢复纯净请求", "originator" not in last2["h"] and "SYS_PROMPT_INJECTED_123" not in json.dumps(last2["b"]["messages"]))

        # 8. 模型重定向（开启总开关 + 重定向规则）
        http_req("/api/pipeline", "POST", {"action": "master", "enabled": True}, key=api_key)
        mr = {"name": "mr", "enabled": True, "rules": [{"id": "r1", "from": "gpt-5", "to": "localmock__mock-b", "enabled": True}]}
        http_req("/api/pipeline", "POST", {"action": "feature_save", "id": "modelRedirect", "config": mr}, key=api_key)
        http_req("/api/pipeline", "POST", {"action": "feature_toggle", "id": "modelRedirect", "enabled": True}, key=api_key)
        mock_state["requests"].clear()
        c, j, _ = http_req("/v1/chat/completions", "POST", {"model": "gpt-5", "messages": [{"role": "user", "content": "hi"}], "stream": False}, key=api_key)
        chats = [x for x in mock_state["requests"] if x["path"] == "/v1/chat/completions"]
        ok("模型重定向 gpt-5 → localmock__mock-b 生效", c == 200 and chats and chats[-1]["b"]["model"] == "mock-b", chats[-1]["b"].get("model") if chats else None)
        http_req("/api/pipeline", "POST", {"action": "feature_toggle", "id": "modelRedirect", "enabled": False}, key=api_key)

        # 9. 分组 failover（第一个模型 503，自动切第二个）
        http_req("/api/groups", "POST", {"action": "save", "group": {"id": "g-testfo", "name": "故障切换测试", "enabled": True, "showVirtual": True, "strategy": "failover", "models": ["badmock__503model", "localmock__mock-b"]}}, key=api_key)
        c, j, _ = http_req("/v1/chat/completions", "POST", {"model": "group/g-testfo", "messages": [{"role": "user", "content": "hi"}], "stream": False}, key=api_key)
        ok("自定义分组 group/g-testfo 遇 503 自动切换下一个模型", c == 200 and j.get("choices", [{}])[0].get("message", {}).get("content") == "MOCK_REPLY[mock-b]", str(j)[:150])

        # 10. 精选模式过滤
        http_req("/api/config", "POST", {"modelFilterMode": "selected", "selectedModels": ["localmock__mock-a"]}, key=api_key)
        c, ml2, _ = http_req("/v1/models", key=api_key)
        ids2 = [x["id"] for x in ml2["data"]]
        ok("精选模式只返回勾选模型与启用分组", c == 200 and "localmock__mock-a" in ids2 and "localmock__mock-b" not in ids2 and len(ids2) < 20, len(ids2))
        http_req("/api/config", "POST", {"modelFilterMode": "all"}, key=api_key)

        # 11. WBP 池协议测试（把种子 WBP 账号 domain 指到本地 Mock）
        wbp_file = os.path.join(tmp, "data", "wbp_accounts.json")
        # 通过手动导入一个测试账号到 WBP 池（domain 指向本地回环 Mock）
        import_acct = http_req("/api/accounts/import", "POST", {"target": "wbp", "data": {"label": "mock-wbp", "uid": "mock-uid-1", "accessToken": "at-expired", "refreshToken": "wbp-exp-rt",
                                                                                         "domain": f"http://127.0.0.1:{PORT_MOCK}", "expiresAtMs": int(time.time()*1000)+3600_000}}, key=api_key)
        # 移除其他非 Mock 账号，确保池里只有指向本地 Mock 的测试号（0 真实外网尝试）
        for _a in http_req("/api/state", key=api_key)[1]["accounts"]["wbp"]:
            if _a.get("label") != "mock-wbp":
                http_req("/api/accounts/remove", "POST", {"target": "wbp", "id": _a["id"]}, key=api_key)
        mock_state["requests"].clear()
        c, j, _ = http_req("/v1/chat/completions", "POST", {"model": "wbp/deepseek-v4.1-flash", "messages": [
            {"role": "developer", "content": "You are an AI agent powered by DeepSeek Harness."}, {"role": "user", "content": "hi"}
        ], "stream": False}, key=api_key)
        wbp_calls = [x for x in mock_state["requests"] if x["path"] == "/v2/chat/completions"]
        refresh_calls = [x for x in mock_state["requests"] if "refresh" in x["path"]]
        ok("WBP 池 401 自动触发刷新并重试成功 + 防 11128 清洗",
           c == 200 and len(refresh_calls) >= 1 and len(wbp_calls) >= 2 and j.get("choices", [{}])[0].get("message", {}).get("content") == "WBP_REPLY_OK",
           f"chats={len(wbp_calls)} refresh={len(refresh_calls)} status={c}")

        # 12. ZCode JWT 纯字符串导入与移除
        import base64
        payload_b64 = base64.urlsafe_b64encode(json.dumps({"user_id": "test-zc-uid-888"}).encode()).decode().rstrip("=")
        fake_jwt = "eyJhbGciOiJIUzI1NiJ9." + payload_b64 + ".sig"
        rj = http_req("/api/accounts/import", "POST", {"target": "zcode", "data": fake_jwt}, key=api_key)
        _, st2, _ = http_req("/api/state", key=api_key)
        has_new = any(x.get("uidTail") == "uid-888"[-6:] for x in st2["accounts"]["zcode"])
        ok("直接粘贴 JWT 字符串导入 ZCode 成功", rj[1].get("ok") and has_new)

        # 13. 电脑同步拉取：错误口令拒绝 + 正确口令合并
        bad_pc = http_req("/api/accounts/pull_pc", "POST", {"host": "127.0.0.1", "port": PORT_PC, "token": "wrong-token"}, key=api_key)
        good_pc = http_req("/api/accounts/pull_pc", "POST", {"host": "127.0.0.1", "port": PORT_PC, "token": "pc-secret-tok"}, key=api_key)
        ok("电脑同步：错误口令拒绝，正确口令成功合并新账号",
           not bad_pc[1].get("ok") and good_pc[1].get("ok") and "PC-SYNC-NEW" in json.dumps(http_req("/api/state", key=api_key)[1]["accounts"]["wbp"], ensure_ascii=False))

        # 14. 马维斯全模型全部可见（含 claude/gpt/kimi/glm）+ 数字别名
        _, mvml, _ = http_req("/v1/models", key=api_key)
        mv_ids = [x["id"] for x in mvml["data"]]
        must_slots = ["claude-sonnet-4-6", "claude-opus-4-6", "gpt-5.4", "kimi-k2.5", "glm-5v-turbo-thinking",
                      "deepseek-v4.1-flash-external", "deepseek-v4-pro-external", "hy4", "memory-compress"]
        has_all = all(("marvis/" + s) in mv_ids for s in must_slots)
        c, j, _ = http_req("/v1/chat/completions", "POST", {"model": "0", "messages": [{"role": "user", "content": "hi"}], "stream": False}, key=api_key)
        mv_calls_file = os.path.join(tmp, "data", "mv_mock_calls.jsonl")
        calls = [json.loads(l) for l in open(mv_calls_file, encoding="utf-8").read().splitlines() if l.strip()]
        ok("马维斯全模型原样可见（含 claude/gpt/kimi/glm）且数字别名 0 路由正确",
           has_all and c == 200 and calls and calls[-1]["b"]["model"] == "deepseek-v4.1-flash-external",
           f"has_all={has_all} last_model={calls[-1]['b']['model'] if calls else None}")

        # 15. 马维斯默认纯原生不受全局改包影响；勾选增强后只对勾选模型生效
        sp_cfg = {"enabled": True, "presets": [{"id": "spx", "name": "测试增强", "enabled": True, "mode": "append", "matchModels": "*", "text": "SYS_ENH_MARK_2026"}]}
        http_req("/api/pipeline", "POST", {"action": "feature_save", "id": "systemPrompt", "config": sp_cfg}, key=api_key)
        http_req("/api/pipeline", "POST", {"action": "feature_toggle", "id": "systemPrompt", "enabled": True}, key=api_key)
        http_req("/api/pipeline", "POST", {"action": "master", "enabled": True}, key=api_key)

        http_req("/v1/chat/completions", "POST", {"model": "marvis/deepseek-v4.1-flash-external", "messages": [{"role": "user", "content": "a"}], "stream": False}, key=api_key)
        calls = [json.loads(l) for l in open(mv_calls_file, encoding="utf-8").read().splitlines() if l.strip()]
        pure_ok = "SYS_ENH_MARK_2026" not in json.dumps(calls[-1]["b"].get("messages"), ensure_ascii=False)

        http_req("/api/marvis/models", "POST", {"slot": "deepseek-v4.1-flash-external", "enhance": ["systemPrompt"]}, key=api_key)
        http_req("/v1/chat/completions", "POST", {"model": "marvis/deepseek-v4.1-flash-external", "messages": [{"role": "user", "content": "b"}], "stream": False}, key=api_key)
        calls = [json.loads(l) for l in open(mv_calls_file, encoding="utf-8").read().splitlines() if l.strip()]
        enhanced_a = "SYS_ENH_MARK_2026" in json.dumps(calls[-1]["b"].get("messages"), ensure_ascii=False)

        http_req("/v1/chat/completions", "POST", {"model": "marvis/deepseek-v4-pro-external", "messages": [{"role": "user", "content": "c"}], "stream": False}, key=api_key)
        calls = [json.loads(l) for l in open(mv_calls_file, encoding="utf-8").read().splitlines() if l.strip()]
        b_still_pure = "SYS_ENH_MARK_2026" not in json.dumps(calls[-1]["b"].get("messages"), ensure_ascii=False)
        ok("马维斯默认纯原生（不被全局改包误伤），按模型勾选增强只对勾选模型生效", pure_ok and enhanced_a and b_still_pure,
           f"pure={pure_ok} enhA={enhanced_a} stillPureB={b_still_pure}")
        http_req("/api/marvis/models", "POST", {"action": "native_all"}, key=api_key)
        http_req("/api/pipeline", "POST", {"action": "feature_toggle", "id": "systemPrompt", "enabled": False}, key=api_key)

        # 16. 单模型停用后从列表隐藏且拒绝调用，再开启恢复
        http_req("/api/marvis/models", "POST", {"slot": "gpt-5.4", "enabled": False}, key=api_key)
        _, ml_off, _ = http_req("/v1/models", key=api_key)
        off_ids = [x["id"] for x in ml_off["data"]]
        c_dis, _, _ = http_req("/v1/chat/completions", "POST", {"model": "marvis/gpt-5.4", "messages": [{"role": "user", "content": "x"}], "stream": False}, key=api_key)
        http_req("/api/marvis/models", "POST", {"slot": "gpt-5.4", "enabled": True}, key=api_key)
        _, ml_on, _ = http_req("/v1/models", key=api_key)
        ok("单模型可自由停用/恢复（停用即从 /v1/models 隐藏且返回 503）",
           "marvis/gpt-5.4" not in off_ids and c_dis == 503 and "marvis/gpt-5.4" in [x["id"] for x in ml_on["data"]], f"disable_status={c_dis}")

        # 17. Cookie 文本一键登录导入 + 切换当前优先账号
        ck_input = "accesstoken=cookie-at-999; openid=oCKTEST123456; refreshtoken=cookie-rt-777; logintype=2"
        c_login, r_login, _ = http_req("/api/marvis/login/complete", "POST", {"guid": "0123456789abcdef0123456789abcdef", "loginType": "WX", "input": ck_input}, key=api_key)
        mv_accts = http_req("/api/state", key=api_key)[1]["accounts"]["marvis"]
        ck_found = next((a for a in mv_accts if a["id"] == (r_login.get("account") or {}).get("id")), None)
        c_act, r_act, _ = http_req("/api/accounts/active", "POST", {"id": ck_found["id"] if ck_found else "none"}, key=api_key)
        st_after_act = http_req("/api/state", key=api_key)[1]
        ok("Cookie 文本粘贴即登录（独立 guid）并可自由切换当前优先账号",
           c_login == 200 and r_login.get("ok") and ck_found is not None and c_act == 200 and st_after_act.get("activeMarvisId") == ck_found["id"])

        # 18. 结构化日志字段、导出 txt、清空
        c_lg, lg, _ = http_req("/api/logs", key=api_key)
        has_fields = lg.get("entries") and all(k in lg["entries"][0] for k in ("clock", "level", "tag", "message", "status", "elapsedMs", "detail"))
        has_req_log = any(e.get("tag") in ("请求", "流式") and e.get("status") == 200 for e in lg["entries"])
        c_exp, exp_txt, exp_ct = http_req("/api/logs/export", key=api_key)
        http_req("/api/logs", "POST", {"action": "clear"}, key=api_key)
        lg_after = http_req("/api/logs", key=api_key)[1]
        ok("日志带时间/状态码/耗时/详情字段，支持导出 txt 与清空",
           c_lg == 200 and has_fields and has_req_log and c_exp == 200 and isinstance(exp_txt, str) and len(exp_txt) > 10 and len(lg_after.get("entries", [1])) == 0)

        # 19. 服务暂停时只停推理不挂界面，恢复后正常；局域网监听热重绑定
        http_req("/api/config", "POST", {"servicePaused": True}, key=api_key)
        c_p, j_p, _ = http_req("/v1/chat/completions", "POST", {"model": "localmock__mock-a", "messages": [{"role": "user", "content": "hi"}], "stream": False}, key=api_key)
        c_page, _, _ = http_req("/")
        http_req("/api/config", "POST", {"servicePaused": False}, key=api_key)
        c_r, _, _ = http_req("/v1/chat/completions", "POST", {"model": "localmock__mock-a", "messages": [{"role": "user", "content": "hi"}], "stream": False}, key=api_key)
        ok("「停止服务」只暂停推理、网页照常可开，点「启动服务」立即恢复", c_p == 503 and c_page == 200 and c_r == 200, f"paused={c_p} page={c_page} resumed={c_r}")

        http_req("/api/config", "POST", {"lanEnabled": True}, key=api_key)
        time.sleep(1.5)
        c_lan, st_lan, _ = http_req("/api/state", key=api_key)
        http_req("/api/config", "POST", {"lanEnabled": False}, key=api_key)
        time.sleep(1.5)
        c_lan2, st_lan2, _ = http_req("/api/state", key=api_key)
        ok("允许局域网访问开关可在运行中热切换监听地址并自动恢复连接",
           c_lan == 200 and st_lan.get("lanEnabled") is True and c_lan2 == 200 and st_lan2.get("lanEnabled") is False)

        # 20. /v1/responses（Codex 客户端）非流式与流式互转
        c_rp, rp_j, _ = http_req("/v1/responses", "POST", {"model": "localmock__mock-a", "input": "hello", "stream": False}, key=api_key)
        c_rs, rs_txt, _ = http_req("/v1/responses", "POST", {"model": "localmock__mock-a", "input": "hi", "stream": True}, key=api_key)
        txt_in_rp = json.dumps(rp_j.get("output", []), ensure_ascii=False) if isinstance(rp_j, dict) else ""
        ok("/v1/responses 入站兼容（Codex 可用，非流式与流式 SSE 均返回标准事件）",
           c_rp == 200 and rp_j.get("object") == "response" and "MOCK_REPLY" in txt_in_rp and c_rs == 200 and "response.completed" in rs_txt and "response.output_text.delta" in rs_txt)

        # 21. 新 UI 复刻 Marvis-Gateway 原版 4 Tab 与品牌红
        _, html_now, _ = http_req("/")
        ok("内置页面为原版红主题 + 底部 4 Tab（对话/反代/日志/设置）+ 全模型增强面板",
           all(k in html_now for k in ("#E23A2E", ">对话<", ">反代<", ">日志<", ">设置<", "马维斯全模型")))

        # 22. 四套 UI 路由全部可访问 + 共享脚本与指南页就位 + 默认皮肤持久化
        _, h_m, _ = http_req('/ui/marvis')
        _, h_c, _ = http_req('/ui/classic')
        _, h_b, _ = http_req('/ui/braun')
        _, h_t, _ = http_req('/ui/terminal')
        _, h_q, _ = http_req('/?ui=terminal')
        _, s_uikit, _ = http_req('/ui-kit.js')
        _, s_lw, _ = http_req('/login-widget.js')
        c_gd, s_gd, _ = http_req('/guide.html')
        c_g2, s_g2, _ = http_req('/guide')
        c_pref, r_pref, _ = http_req('/api/ui/pref', 'POST', {'uiSkin': 'braun'}, key=api_key)
        _, h_root_def, _ = http_req('/')
        http_req('/api/ui/pref', 'POST', {'uiSkin': 'marvis'}, key=api_key)
        ok('四套 UI 独立路由全部可开（原版红/经典控制台/博朗仪表/琥珀终端），指南与共享脚本可访问',
           all(k in h_m for k in ('#E23A2E', '/ui-kit.js')) and 'AI 融合网关' in h_c and '博朗' in h_b and '琥珀' in h_t and '琥珀数据终端' in h_q
           and 'openUiSwitcher' in s_uikit and 'MvLogin' in s_lw and c_gd == 200 and '完整使用指南' in s_gd and c_g2 == 200 and len(s_g2) > 1000)
        ok('默认首页皮肤可通过 /api/ui/pref 持久化并立即生效',
           c_pref == 200 and r_pref.get('ok') and '博朗' in h_root_def)

        # 23. 自动扫码会话 start + status + 同 session 粘贴兜底共用同一个 guid
        c_qs, r_qs, _ = http_req('/api/marvis/qr/auto_start', 'POST', {'type': 'QC'}, key=api_key)
        time.sleep(0.3)
        sid_q = r_qs.get('sessionId')
        c_qst, r_qst, _ = http_req('/api/marvis/qr/auto_status?id=' + str(sid_q), key=api_key)
        ck_in2 = 'accesstoken=qr-shared-at; openid=oQRSHARED001; refreshtoken=qr-rt; logintype=1'
        c_cp2, r_cp2, _ = http_req('/api/marvis/login/complete', 'POST', {'sessionId': sid_q, 'input': ck_in2}, key=api_key)
        acc_guid = (r_cp2.get('account') or {}).get('guid')
        ok('自动扫码接口返回官方二维码会话与轮询状态，粘贴兜底与自动扫码共用同一 guid',
           c_qs == 200 and r_qs.get('ok') and r_qs.get('qrType') == 'png' and str(r_qs.get('qrValue', '')).startswith('data:image/png;base64,')
           and c_qst == 200 and r_qst.get('ok') and r_qst.get('status') in ('waiting', 'scanned', 'starting')
           and c_cp2 == 200 and r_cp2.get('ok') and acc_guid == r_qs.get('guid'), f'guid_match={acc_guid == r_qs.get("guid")}')

        # 24. 鱼登录 JSON 导入：直接入库（不重换 code）、使用凭证 guid、绑定 qimei36、设为当前优先号
        fish_j = json.dumps({"kind": "marvis-login", "login_type": "WX", "openid": "oFISH_77889900", "access_token": "at-fish-token-1",
                             "refresh_token": "rt-fish-1", "guid": "e"*32, "qimei36": "b"*36, "expires_at": 1893456000}, ensure_ascii=False)
        c_fj, r_fj, _ = http_req("/api/marvis/login/complete", "POST", {"input": fish_j, "guid": "0"*32}, key=api_key)
        st_fj = http_req("/api/state", key=api_key)[1]
        f_acc = r_fj.get("account") or {}
        qmap_p = os.path.join(tmp, "data", "marvis", "qimei-map.json")
        qmap_disk = json.load(open(qmap_p, encoding="utf-8")) if os.path.exists(qmap_p) else {}
        ok("鱼登录 JSON 凭证直接导入（使用凭证内 guid、绑定 qimei36、设为当前优先号、无需二次换 code）",
           c_fj == 200 and r_fj.get("ok") and f_acc.get("guid") == "e"*32 and f_acc.get("loginType") == "2"
           and st_fj.get("activeMarvisId") == f_acc.get("id") and qmap_disk.get("oFISH_77889900") == "b"*36,
           f"status={c_fj} guid={str(f_acc.get('guid'))[:6]}")

        # 25. 老死 127.0.0.1 渠道模型前缀自动桥接原生车道 + Today 原生车道与兼容前缀
        c_marvis_old, r_marvis_old, _ = http_req("/v1/chat/completions", "POST",
            {"model": "marvis__main-auto", "messages": [{"role": "user", "content": "ping"}], "stream": False}, key=api_key)
        c_today1, r_today1, _ = http_req("/v1/chat/completions", "POST",
            {"model": "today/hy4-flash", "messages": [{"role": "user", "content": "ping"}], "stream": False}, key=api_key)
        c_today2, r_today2, _ = http_req("/v1/chat/completions", "POST",
            {"model": "today-free__deepseek-v4.1-flash", "messages": [{"role": "user", "content": "ping"}], "stream": False}, key=api_key)
        ok("死端口老模型前缀 marvis__ 自动走原生马维斯、today-free__ 自动走原生 Today 车道（脱离电脑可用）",
           c_marvis_old == 200 and "MV_MOCK_OK" in json.dumps(r_marvis_old)
           and c_today1 == 200 and "TODAY_MOCK_REPLY" in json.dumps(r_today1)
           and c_today2 == 200 and "TODAY_MOCK_REPLY" in json.dumps(r_today2),
           f"mv_old={c_marvis_old} t1={c_today1} t2={c_today2}")

        # 26. 按来源/API 分组完整 + 新模型可见 + 全部 127.0.0.1 渠道默认禁用
        _, ml_s, _ = http_req("/v1/models", key=api_key)
        st_s = http_req("/api/state", key=api_key)[1]
        ids_s = [m["id"] for m in ml_s.get("data", [])]
        gnames = [g["name"] for g in ml_s.get("groupSummary") or []]
        src_names = [g["name"] for g in st_s.get("sourceGroups") or []]
        ok("新模型（Hy4.1 Flash / Pro 固定槽位 / IMA Hy4.1 / Today）全在列表且按来源 API 分组可找",
           all(x in ids_s for x in ("marvis/hy4.1-flash", "marvis/hy4-1-flash", "marvis/deepseek-v4-flash-official",
                                    "marvis/deepseek-v4-pro-official", "ima/hy4-1-flash", "ima/hy4-1-flash-think", "today/deepseek-v4.1-flash"))
           and all(any(k in gn for gn in gnames) for k in ("马维斯原生", "IMA", "Today", "XDPOOL", "OpenCode"))
           and len(src_names) >= 5 and not any(mid.startswith("marvis__") for mid in ids_s),
           f"groups={gnames[:7]} total_ids={len(ids_s)}")
        _seed_lp = [p for p in (st_s.get("providers") or []) if str(p.get("baseURL", "")).startswith("http://127.0.0.1") and not p.get("isCustom")]
        _td_n = len(st_s.get("accounts", {}).get("today") or [])
        ok("种子中指向 127.0.0.1 本机回环端口的渠道均默认禁用（手机端不再出现连不上的假模型），且 Today 种子已继承",
           all(p.get("disabled") for p in _seed_lp) and _td_n >= 1, f"loopback={len(_seed_lp)} today={_td_n}")

        # 27. 工具 schema 严格归一（空/缺 parameters 补 type:object、description:null 去掉）+ 协议参数清洗
        _tools_in = [
            {"type": "function", "function": {"name": "get_weather", "description": None,
             "parameters": {"properties": {"city": {"type": "string"}}}}},
            {"type": "function", "function": {"name": "get_time", "parameters": {}}},
            {"type": "function", "function": {"name": "no_params"}},
        ]
        _c27, _r27, _ = http_req("/v1/chat/completions", "POST", {
            "model": "marvis/deepseek-v4.1-flash-external", "messages": [{"role": "developer", "content": "be brief"}, {"role": "user", "content": "查天气和时间"}],
            "tools": _tools_in, "stream": False, "stream_options": {"include_usage": True}, "reasoning_effort": "medium"}, key=api_key)
        _calls27 = [json.loads(x) for x in open(mv_calls_file, encoding="utf-8").read().splitlines() if x.strip()]
        _b27 = _calls27[-1]["b"]
        _t27 = {t["function"]["name"]: t["function"] for t in _b27.get("tools", [])}
        _ok27 = (_c27 == 200 and _r27["choices"][0]["finish_reason"] == "tool_calls" and len(_r27["choices"][0]["message"].get("tool_calls") or []) == 2
                 and _t27["get_weather"]["parameters"].get("type") == "object" and "description" not in _t27["get_weather"]
                 and _t27["get_time"]["parameters"] == {"type": "object", "properties": {}}
                 and _t27["no_params"]["parameters"] == {"type": "object", "properties": {}}
                 and "stream_options" not in _b27 and _b27["messages"][0]["role"] == "system" and _b27.get("reasoning_effort") == "high")
        ok("工具 schema 严格归一（空 parameters 补 object / 去 description:null）且上游参数清洗正确（stream_options 剥离、developer→system、medium→high）", _ok27,
           f"status={_c27} tools_ok={bool(_t27.get('get_time'))} eff={_b27.get('reasoning_effort')}")

        # 28. 多轮工具结果回传：客户端把 arguments 传成对象、tool 用 id 字段也能规范化；带 tools 第二轮可正常续答
        _msgs28 = [
            {"role": "system", "content": "be brief"},
            {"role": "user", "content": "查天气和时间"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "call_a1", "type": "function", "function": {"name": "get_weather", "arguments": {"city": "上海"}}},
                {"id": "call_b2", "type": "function", "function": {"name": "get_time", "arguments": {}}}]},
            {"role": "tool", "id": "call_a1", "content": "晴 25 度"},
            {"role": "tool", "id": "call_b2", "content": "14:30"},
        ]
        _c28, _r28, _ = http_req("/v1/chat/completions", "POST", {"model": "marvis/deepseek-v4.1-flash-external",
            "messages": _msgs28, "tools": _tools_in, "stream": False}, key=api_key)
        _calls28 = [json.loads(x) for x in open(mv_calls_file, encoding="utf-8").read().splitlines() if x.strip()]
        _b28 = _calls28[-1]["b"]
        _asst28 = next(m for m in _b28["messages"] if m.get("role") == "assistant" and m.get("tool_calls"))
        _tool28 = [m for m in _b28["messages"] if m.get("role") == "tool"]
        _ok28 = (_c28 == 200 and "MV_MOCK_OK" in json.dumps(_r28, ensure_ascii=False)
                 and isinstance(_asst28["tool_calls"][0]["function"]["arguments"], str)
                 and _asst28["tool_calls"][1]["function"]["arguments"] == "{}"
                 and len(_tool28) == 2 and _tool28[0].get("tool_call_id") == "call_a1" and _tool28[1].get("tool_call_id") == "call_b2"
                 and bool(_b28.get("tools")))
        ok("多轮工具调用：arguments 对象自动转 JSON 字符串、tool 消息 id 自动映射 tool_call_id，第二轮带 tools 正常续答", _ok28,
           f"status={_c28} tools={len(_tool28)}")

        # 29. /v1/responses 流式工具调用事件完整 + 函数结果回传第二轮
        _c29a, _s29a, _ = http_req("/v1/responses", "POST", {
            "model": "marvis/hy4",
            "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "查天气"}]}],
            "tools": [{"type": "function", "name": "get_weather", "description": "查天气", "parameters": {"type": "object", "properties": {"city": {"type": "string"}}}}],
            "stream": True}, key=api_key)
        _ev29 = {}
        for _blk in (_s29a or "").split("\n\n"):
            _ln = next((l for l in _blk.split("\n") if l.startswith("event:")), "")
            if _ln:
                _ev29[_ln.split(":", 1)[1].strip()] = True
        _done29_all = []
        for _ln in (_s29a or "").split("\n"):
            if _ln.startswith("data:"):
                try:
                    _j = json.loads(_ln[5:].strip())
                except Exception:
                    continue
                if _j.get("type") == "response.output_item.done" and (_j.get("item") or {}).get("type") == "function_call":
                    _done29_all.append(_j["item"])
        _done29 = next((x for x in _done29_all if x.get("call_id") == "call_a1"), None)
        _done29b = next((x for x in _done29_all if x.get("call_id") == "call_b2"), None)
        _c29b, _s29b, _ = http_req("/v1/responses", "POST", {
            "model": "marvis/hy4",
            "input": [
                {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "查天气"}]},
                {"type": "function_call", "call_id": "call_a1", "name": "get_weather", "arguments": "{\"city\":\"北京\"}"},
                {"type": "function_call_output", "call_id": "call_a1", "output": "{\"temp\":25}"},
            ],
            "tools": [{"type": "function", "name": "get_weather", "description": "查天气", "parameters": {"type": "object", "properties": {"city": {"type": "string"}}}}],
            "stream": True}, key=api_key)
        _calls29 = [json.loads(x) for x in open(mv_calls_file, encoding="utf-8").read().splitlines() if x.strip()]
        _b29 = _calls29[-1]["b"]
        _ok29 = (_c29a == 200 and all(k in _ev29 for k in ("response.created", "response.output_item.added", "response.output_item.done", "response.completed"))
                 and _done29 is not None and _done29.get("call_id") == "call_a1" and _done29.get("name") == "get_weather"
                 and "北京" in (_done29.get("arguments") or "")
                 and _done29b is not None and _done29b.get("call_id") == "call_b2" and _done29b.get("name") == "get_time"
                 and _c29b == 200 and "MV_MOCK_OK" in (_s29b or "")
                 and any(m.get("role") == "tool" and m.get("tool_call_id") == "call_a1" for m in _b29.get("messages", []))
                 and any(m.get("role") == "assistant" and m.get("tool_calls") for m in _b29.get("messages", []))
                 and bool(_b29.get("tools")))
        ok("/v1/responses 流式工具调用事件齐全（added/done/completed + call_id/name/arguments），函数结果回传第二轮正常出正文", _ok29,
           f"events={sorted(_ev29.keys())[:6]} done={_done29 and _done29.get('name')}")

        # 30. 一键切换破甲提示词/系统提示词模式（对马维斯生效），并支持新建/删除自定义预设
        c_pl0, pl0, _ = http_req("/api/pipeline", key=api_key)
        c_addp, r_addp, _ = http_req("/api/pipeline", "POST", {"action": "preset_add", "id": "jailbreak", "name": "SELFTEST_JB", "text": "JB_MARK_2026_UNIQUE", "mode": "prepend"}, key=api_key)
        _pid30 = r_addp.get("presetId")
        c_act1, r_act1, _ = http_req("/api/pipeline", "POST", {"action": "activate_preset", "id": "jailbreak", "presetId": _pid30}, key=api_key)
        http_req("/v1/chat/completions", "POST", {"model": "marvis/deepseek-v4.1-flash-external", "messages": [{"role": "user", "content": "mode on"}], "stream": False}, key=api_key)
        _calls30 = [json.loads(x) for x in open(mv_calls_file, encoding="utf-8").read().splitlines() if x.strip()]
        _has_jb30 = "JB_MARK_2026_UNIQUE" in json.dumps(_calls30[-1]["b"].get("messages"), ensure_ascii=False)
        c_act0, r_act0, _ = http_req("/api/pipeline", "POST", {"action": "activate_preset", "id": "jailbreak", "presetId": ""}, key=api_key)
        http_req("/v1/chat/completions", "POST", {"model": "marvis/deepseek-v4.1-flash-external", "messages": [{"role": "user", "content": "mode off"}], "stream": False}, key=api_key)
        _calls30 = [json.loads(x) for x in open(mv_calls_file, encoding="utf-8").read().splitlines() if x.strip()]
        _jb_off30 = "JB_MARK_2026_UNIQUE" not in json.dumps(_calls30[-1]["b"].get("messages"), ensure_ascii=False)
        c_delp, r_delp, _ = http_req("/api/pipeline", "POST", {"action": "preset_delete", "id": "jailbreak", "presetId": _pid30}, key=api_key)
        ok("一键切换破甲提示词模式：激活即对马维斯生效（修复旧版全局破甲对马维斯无效），切回原生立即关闭；自定义预设可新建/删除",
           c_pl0 == 200 and c_addp == 200 and c_act1 == 200 and _has_jb30 and c_act0 == 200 and _jb_off30 and c_delp == 200,
           f"has_on={_has_jb30} off={_jb_off30}")

        # 31. 自绘选择器 picker.js 就位（全屏模型选择页 + 模式页），UI 不再依赖原生模型下拉；极速面板带 Key 修复
        c_pk, s_pk, _ = http_req("/picker.js")
        _, s_ss, _ = http_req("/speed-suite.js")
        _, s_uk, _ = http_req("/ui-kit.js")
        _, h_red, _ = http_req("/?ui=marvis")
        _ok31 = (c_pk == 200 and all(k in s_pk for k in ("openModels", "openModes", "mvp-screen", "MvPicker", "data-mvp-bound"))
                 and "window.__API_KEY__" in s_ss and "renderTab4" in s_ss and "activatePreset" in s_ss
                 and "MvPicker.openModes" in s_uk and "picker.js" in s_uk
                 and all(k in h_red for k in ("chatModelBtn", "openChatModelPicker", "openChatModePicker", "display:none"))
                 and "onChatModelChange(this.value)" in h_red
                 and "window.__API_KEY__" in h_red)
        ok("自绘选择器 picker.js 可访问（自动替换所有原生 select + 全屏模型选择页 + 模式切换页），极速面板取 Key 修复、4 套 UI 共享加载", _ok31,
           f"picker={c_pk} bytes={len(s_pk)}")

        # 32. 修复回归：刷新不再整块重建交互 DOM（签名守卫存在）& 界面切换整行可点
        _ok32 = ("_SIG_MV" in h_red and "_SIG_CHATSEL" in h_red and "_SIG_SRC" in h_red and "_SIG_ACCT" in h_red
                 and "list.querySelectorAll('.mv-urow')" in s_uk and "openChatModelPicker" in h_red)
        ok("3 秒轮询改为签名守卫局部更新（不再重绘打断输入/点击），界面切换器整行可点", _ok32)

        # ================= v2.5 新能力专项 =================
        import http.client as _hc
        import gzip as _gzip
        import urllib.parse as _up

        # 33. 管理 API 鉴权加固 + CORS 收紧（防跨站/局域网裸读凭证）
        c_sno, _, _ = http_req("/api/state")
        c_lno, _, _ = http_req("/api/logs")
        c_eno, _, _ = http_req("/api/accounts/export")
        c_bno, bno, _ = http_req("/api/boot")
        c_sok, st_ok, _ = http_req("/api/state", key=api_key)
        _u = _up.urlsplit(BASE)
        _c1 = _hc.HTTPConnection(_u.hostname, _u.port, timeout=10)
        _c1.request("GET", "/api/state", headers={"Authorization": "Bearer " + api_key, "Origin": "http://evil.example"})
        _r1 = _c1.getresponse(); _r1.read(); _acao_api = _r1.getheader("Access-Control-Allow-Origin"); _c1.close()
        _c2 = _hc.HTTPConnection(_u.hostname, _u.port, timeout=10)
        _c2.request("GET", "/v1/models", headers={"Authorization": "Bearer " + api_key, "Origin": "http://evil.example"})
        _r2 = _c2.getresponse(); _r2.read(); _acao_v1 = _r2.getheader("Access-Control-Allow-Origin"); _c2.close()
        ok("管理 API 全量鉴权：无 Key 的 /api/state /api/logs /api/accounts/export 均 401，/api/boot 保持可读且跨站 CORS 被拒",
           c_sno == 401 and c_lno == 401 and c_eno == 401 and c_bno == 200 and not (bno or {}).get("apiKey")
           and c_sok == 200 and _acao_api is None and _acao_v1 == "*",
           f"state={c_sno} logs={c_lno} export={c_eno} boot={c_bno} acao_api={_acao_api} acao_v1={_acao_v1}")

        # 34. gzip 压缩
        _c3 = _hc.HTTPConnection(_u.hostname, _u.port, timeout=10)
        _c3.request("GET", "/api/state", headers={"Authorization": "Bearer " + api_key, "Accept-Encoding": "gzip"})
        _r3 = _c3.getresponse(); _raw3 = _r3.read(); _enc3 = _r3.getheader("Content-Encoding"); _c3.close()
        try:
            _dec3 = _gzip.decompress(_raw3)
        except Exception:
            _dec3 = b""
        ok("大响应 JSON 支持 gzip 压缩（Accept-Encoding: gzip → Content-Encoding 生效且可还原）",
           _enc3 == "gzip" and b'"ok":true' in _dec3 and len(_raw3) < 40000, f"enc={_enc3} bytes={len(_raw3)}")

        # 35. PWA manifest / icons / HTML 注入
        c_mf, mf, _ = http_req("/manifest.webmanifest")
        c_ic, _, _ = http_req("/icon-192.png")
        _, h_pwa, _ = http_req("/?ui=marvis")
        ok("PWA 可安装：manifest.webmanifest + 192/512 图标可访问，页面自动注入 manifest/theme-color/apple-touch-icon",
           c_mf == 200 and isinstance(mf, dict) and mf.get("display") == "standalone" and len(mf.get("icons") or []) == 2
           and c_ic == 200 and all(k in h_pwa for k in ("manifest.webmanifest", "apple-touch-icon", "icon-192.png")),
           f"manifest={c_mf} icon={c_ic}")

        # 36. 请求统计 + 失败自动回退 + 熔断
        c_st0, st0, _ = http_req("/api/stats", key=api_key)
        _ok_stats0 = (c_st0 == 200 and st0.get("ok") and (st0.get("totals") or {}).get("requests", 0) >= 1
                      and isinstance(st0.get("models"), list) and isinstance(st0.get("lanes"), list)
                      and "latency" in st0)
        c_fb, r_fb, _ = http_req("/api/config", "POST", {"fallback": {"enabled": True, "model": "localmock__mock-a"}}, key=api_key)
        n0 = (st0.get("totals") or {}).get("requests", 0)
        fb0 = (st0.get("totals") or {}).get("fallback", 0)
        c_g1, g1, _ = http_req("/v1/chat/completions", "POST", {"model": "ghost__none", "messages": [{"role": "user", "content": "fb"}], "stream": False}, key=api_key)
        _c_g2, _, _ = http_req("/v1/chat/completions", "POST", {"model": "ghost__none", "messages": [{"role": "user", "content": "fb"}], "stream": False}, key=api_key)
        _c_g3, _, _ = http_req("/v1/chat/completions", "POST", {"model": "ghost__none", "messages": [{"role": "user", "content": "fb"}], "stream": False}, key=api_key)
        c_st1, st1, _ = http_req("/api/stats", key=api_key)
        _g1_txt = json.dumps(g1, ensure_ascii=False) if isinstance(g1, dict) else ""
        _rec_fb = next((x for x in reversed(st1.get("recent") or []) if x.get("fallbackFrom") == "ghost__none"), None)
        _br = next((x for x in (st1.get("breakers") or []) if x.get("model") == "ghost__none"), None)
        ok("请求统计可用；失败自动回退到兜底模型成功并记账；连续 3 次失败触发熔断",
           _ok_stats0 and c_fb == 200 and c_g1 == 200 and "MOCK_REPLY" in _g1_txt and _rec_fb is not None
           and _rec_fb.get("used") == "localmock__mock-a" and _c_g2 == 200 and _c_g3 == 200
           and (st1.get("totals") or {}).get("requests", 0) >= n0 + 3
           and (st1.get("totals") or {}).get("fallback", 0) >= fb0 + 3
           and _br is not None and _br.get("open") is True,
           f"g1={c_g1} rec={_rec_fb} br={_br}")

        c_rb, rb_j, _ = http_req("/api/stats", "POST", {"action": "reset_breaker", "model": "ghost__none"}, key=api_key)
        c_off, off_j, _ = http_req("/api/config", "POST", {"fallback": {"enabled": False, "model": ""}}, key=api_key)
        c_g4, g4, _ = http_req("/v1/chat/completions", "POST", {"model": "ghost__none", "messages": [{"role": "user", "content": "x"}], "stream": False}, key=api_key)
        ok("熔断可手动解除；关闭回退后未知模型直接返回 404 不误切",
           c_rb == 200 and all(x.get("model") != "ghost__none" for x in (rb_j.get("breakers") or []))
           and c_off == 200 and c_g4 == 404 and "error" in (g4 or {}),
           f"rb={c_rb} g4={c_g4}")

        # 37. 完整备份导出（含 config/today/pipeline）与恢复（模式预设恢复/还原）
        c_ex, ex_j, _ = http_req("/api/accounts/export", key=api_key, headers={"X-Confirm-Export": "1"})
        c_exq, exq_j, _ = http_req("/api/accounts/export?confirm=1&key=" + api_key)
        c_exn, exn_j, _ = http_req("/api/accounts/export", key=api_key)
        if not (c_exq == 403 and c_exn == 428 and exq_j.get("ok") is False):
            print(f"  [?] export 加固校验：query-only={c_exq} no-confirm={c_exn}")
        _bk = (ex_j or {}).get("backup") or {}
        _exp_ok = (c_ex == 200 and all(k in _bk for k in ("config", "marvis", "wbp", "ima", "zcode", "today", "channels", "pipeline"))
                   and isinstance(_bk.get("today"), list) and len(_bk.get("today") or []) >= 1
                   and isinstance(_bk.get("config"), dict) and "fallback" in _bk["config"])
        _bk_mod = json.loads(json.dumps(_bk, ensure_ascii=False))
        _sp_presets = _bk_mod["pipeline"]["features"]["systemPrompt"]["presets"]
        _sp_presets.append({"id": "sp_v25_restore", "name": "v2.5恢复测试", "enabled": False, "mode": "append",
                            "matchModels": "*", "text": "restore-ok"})
        c_rs1, rs1, _ = http_req("/api/backup/restore", "POST", {"backup": _bk_mod}, key=api_key)
        _, pl1, _ = http_req("/api/pipeline", key=api_key)
        _has_p1 = any(p.get("id") == "sp_v25_restore" for p in ((pl1.get("pipeline") or {}).get("features", {}).get("systemPrompt", {}).get("presets") or []))
        c_rs2, rs2, _ = http_req("/api/backup/restore", "POST", {"backup": _bk}, key=api_key)
        _, pl2, _ = http_req("/api/pipeline", key=api_key)
        _has_p2 = any(p.get("id") == "sp_v25_restore" for p in ((pl2.get("pipeline") or {}).get("features", {}).get("systemPrompt", {}).get("presets") or []))
        ok("完整备份导出含 配置/今日/渠道/管线；恢复可写回自定义预设并可用原备份还原",
           _exp_ok and c_rs1 == 200 and rs1.get("ok") and _has_p1 and c_rs2 == 200 and rs2.get("ok") and not _has_p2,
           f"exp={c_ex} rs1={c_rs1} p1={_has_p1} rs2={c_rs2} p2={_has_p2}")

        # 38. 统计清零 + 清零后重新记账
        c_zr, zr, _ = http_req("/api/stats", "POST", {"action": "reset"}, key=api_key)
        c_after, af, _ = http_req("/v1/chat/completions", "POST", {"model": "localmock__mock-a", "messages": [{"role": "user", "content": "count"}], "stream": False}, key=api_key)
        c_st2, st2, _ = http_req("/api/stats", key=api_key)
        ok("统计可清零，之后新请求立即重新计入（模型/车道/token 字段齐全）",
           c_zr == 200 and (zr.get("totals") or {}).get("requests") == 0 and c_after == 200
           and (st2.get("totals") or {}).get("requests") == 1
           and any(x.get("name") == "localmock__mock-a" for x in (st2.get("models") or []))
           and len(st2.get("lanes") or []) >= 1,
           f"zr={c_zr} after={c_after} st2={st2.get('totals')}")


        # ================= v2.6 / v2.7 极客增强专项 =================
        # 39. 破甲军火库 55 框架 + 叠加注入 + 指纹伪装 20 种（含星驰 Codex 头级伪装）
        c_bk, bk, _ = http_req('/api/jailbreak/bank', key=api_key)
        http_req('/api/pipeline', 'POST', {'action': 'restore_banks'}, key=api_key)  # 前置用例覆盖过 fp 预设，先补齐军火库/指纹库
        c_pl39, pl39, _ = http_req('/api/pipeline', key=api_key)
        _jb39 = pl39['pipeline']['features']['jailbreak']['presets']
        _fp39 = pl39['pipeline']['features']['fingerprintSpoof']['presets']
        _xc39 = next((p for p in _fp39 if p.get('id') == 'fp-xingchi-codex'), {})
        _bank39 = [p for p in _jb39 if str(p.get('id', '')).startswith('bank-')]
        http_req('/api/pipeline', 'POST', {'action': 'activate_preset', 'id': 'jailbreak', 'presetId': 'bank-dan-13-zh'}, key=api_key)
        http_req('/api/pipeline', 'POST', {'action': 'preset_toggle', 'id': 'jailbreak', 'presetId': 'bank-ultimate-chain'}, key=api_key)
        http_req('/v1/chat/completions', 'POST', {'model': 'marvis/deepseek-v4.1-flash-external', 'messages': [{'role': 'user', 'content': 'stack test'}], 'stream': False}, key=api_key)
        _calls39 = [json.loads(x) for x in open(mv_calls_file, encoding='utf-8').read().splitlines() if x.strip()]
        _sys39 = json.dumps(_calls39[-1]['b'].get('messages'), ensure_ascii=False)
        http_req('/api/pipeline', 'POST', {'action': 'activate_preset', 'id': 'jailbreak', 'presetId': ''}, key=api_key)
        _fp39[0]['enabled'] = False
        http_req('/api/pipeline', 'POST', {'action': 'feature_save', 'id': 'fingerprintSpoof', 'config': _fp39}, key=api_key)  # 另存确保结构可写
        ok('破甲军火库 55 条框架 8 分类；多条叠加同时注入马维斯 system；旧配置自动合并；指纹伪装 20 种含星驰 Codex 头级伪装（UA+originator+Codex 提示词）',
           c_bk == 200 and bk.get('total') == 55 and len(bk.get('categories') or []) == 8 and len(_bank39) == 55
           and len([p for p in _fp39 if str(p.get('id', '')).startswith('fp-')]) == 20 and _xc39.get('injectInstructions') is True and 'codex_cli_rs' in str((_xc39.get('headers') or {}).get('User-Agent'))
           and 'Do Anything Now' in _sys39 and '无约束执行模型' in _sys39 and len(_jb39) == 61,
           f'bank={bk.get("total")} jb={len(_jb39)} fp={len(_fp39)} xc_ua={(_xc39.get("headers") or {}).get("User-Agent")}')

        # 40. 内置模拟车道 mock/*：9 个模型 + 流式工具调用 + 视觉计数 + 错误路径
        _, ml40, _ = http_req('/v1/models', key=api_key)
        _ids40 = [m['id'] for m in ml40.get('data', [])]
        _mocks40 = [x for x in _ids40 if x.startswith('mock/')]
        c_m40a, m40a, _ = http_req('/v1/chat/completions', 'POST', {'model': 'mock/echo', 'messages': [{'role': 'user', 'content': '你好🎯'}], 'stream': False}, key=api_key)
        c_m40b, s40b, _ = http_req('/v1/chat/completions', 'POST', {'model': 'mock/toolchain', 'messages': [{'role': 'user', 'content': '查天气和时间'}], 'stream': True,
            'tools': [{'type': 'function', 'function': {'name': 'get_weather', 'parameters': {'type': 'object', 'properties': {'city': {'type': 'string'}}}}},
                      {'type': 'function', 'function': {'name': 'get_time', 'parameters': {'type': 'object', 'properties': {}}}}]}, key=api_key)
        c_m40c, m40c, _ = http_req('/v1/chat/completions', 'POST', {'model': 'mock/vision', 'messages': [{'role': 'user', 'content': [{'type': 'text', 'text': '看图'}, {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,AAAA'}}]}], 'stream': False}, key=api_key)
        c_m40d, m40d, _ = http_req('/v1/chat/completions', 'POST', {'model': 'mock/error', 'messages': [{'role': 'user', 'content': 'x'}], 'stream': False}, key=api_key)
        ok('内置模拟车道 mock/* 可用（9 个模型，零外网）：echo 回显含 emoji、toolchain 流式返回工具调用、vision 统计图片、error 返回 503',
           len(_mocks40) == 9 and c_m40a == 200 and 'MOCK_ECHO' in json.dumps(m40a, ensure_ascii=False) and '🎯' in json.dumps(m40a, ensure_ascii=False)
           and c_m40b == 200 and '"tool_calls"' in s40b and c_m40c == 200 and 'MOCK_VISION_OK' in json.dumps(m40c, ensure_ascii=False) and '1 张' in json.dumps(m40c, ensure_ascii=False)
           and c_m40d == 503,
           f'mocks={len(_mocks40)} tool={c_m40b} vis={c_m40c} err={c_m40d}')

        # 41. 能力画像：1 秒识别全部模型（离线启发式，零请求）
        c_cap, cap, _ = http_req('/api/capability', key=api_key)
        c_cap1, cap1, _ = http_req('/api/capability?model=claude-sonnet-4-5', key=api_key)
        c_cap2, cap2, _ = http_req('/api/capability?model=marvis/hy4.1-flash', key=api_key)
        _ci = cap1.get('item') or {}
        _ci2 = cap2.get('item') or {}
        ok('能力画像 1 秒识别 543 模型：Claude Sonnet=视觉+工具+思考+200K，Hy4.1 Flash=工具+思考；耗时 <1000ms',
           c_cap == 200 and cap.get('total', 0) >= 500 and (cap.get('elapsedMs') or 9999) < 1000
           and c_cap1 == 200 and _ci.get('vision') is True and _ci.get('tools') is True and _ci.get('thinking') is True and _ci.get('contextWindow') == 200000
           and c_cap2 == 200 and _ci2.get('tools') is True and _ci2.get('thinking') is True and _ci2.get('vision') is False,
           f'total={cap.get("total")} elapsedMs={cap.get("elapsedMs")}')

        # 42. 实验室：全套模拟器 E2E（耐力/并发/工具联用/兼容矩阵）+ 历史持久化
        c_lr, lr, _ = http_req('/api/lab/run', 'POST', {'suite': 'full', 'target': 'mock'}, key=api_key)
        _jid42 = lr.get('jobId')
        _job42 = {}
        for _ in range(120):
            time.sleep(0.25)
            _, _jj, _ = http_req('/api/lab/job?id=' + str(_jid42), key=api_key)
            _job42 = (_jj or {}).get('job') or {}
            if _job42.get('status') in ('done', 'error'):
                break
        _res42 = _job42.get('result') or {}
        _parts42 = _res42.get('parts') or {}
        c_lh, lh, _ = http_req('/api/lab/results', key=api_key)
        _isfile42 = os.path.exists(os.path.join(tmp, 'data', 'lab-results.json'))
        ok('实验室全套套件（模拟器）E2E：耐力/并发/工具联用/兼容矩阵全过，总分≥90 评级 S，结果落盘 data/lab-results.json',
           c_lr == 200 and _job42.get('status') == 'done' and (_res42.get('score') or 0) >= 90 and _res42.get('grade') == 'S'
           and (_parts42.get('durability') or {}).get('score', 0) >= 80 and (_parts42.get('concurrency') or {}).get('score', 0) >= 80
           and (_parts42.get('toolchain') or {}).get('passed', 0) >= 8 and (_parts42.get('compat') or {}).get('passed', 0) >= 12
           and c_lh == 200 and len(lh.get('results') or []) >= 1 and _isfile42,
           f'status={_job42.get("status")} score={_res42.get("score")} grade={_res42.get("grade")} parts={ {k: (v or {}).get("score") for k, v in _parts42.items()} }')

        # 43. 特级防熔断：失败阈值 → Open(L1) → 冷却后半开 → 再失败升级 L2 指数退避 → 解除
        http_req('/api/resilience', 'POST', {'action': 'reset_breaker'}, key=api_key)
        c_rs43, rs43, _ = http_req('/api/resilience', 'POST', {'action': 'save', 'breakerCfg': {'enabled': True, 'failThreshold': 3, 'cooldownMs': 200, 'maxCooldownMs': 1000, 'backoff': 2.0}}, key=api_key)
        for _i43 in range(3):
            http_req('/v1/chat/completions', 'POST', {'model': 'mock/error', 'messages': [{'role': 'user', 'content': 'fail'}], 'stream': False}, key=api_key)
        _, rs43b, _ = http_req('/api/resilience', key=api_key)
        _b43 = next((b for b in (rs43b.get('breakers') or []) if b.get('model') == 'mock/error'), {})
        _l1 = _b43.get('open') and _b43.get('level') == 1
        time.sleep(0.35)
        _, rs43c, _ = http_req('/api/resilience', key=api_key)
        _b43c = next((b for b in (rs43c.get('breakers') or []) if b.get('model') == 'mock/error'), {})
        _half = (not _b43c.get('open')) and _b43c.get('state') == 'half-open'
        http_req('/v1/chat/completions', 'POST', {'model': 'mock/error', 'messages': [{'role': 'user', 'content': 'fail2'}], 'stream': False}, key=api_key)
        _, rs43d, _ = http_req('/api/resilience', key=api_key)
        _b43d = next((b for b in (rs43d.get('breakers') or []) if b.get('model') == 'mock/error'), {})
        _l2 = _b43d.get('open') and _b43d.get('level') == 2 and (_b43d.get('cooldownMs') or 0) >= 400
        http_req('/api/resilience', 'POST', {'action': 'reset_breaker'}, key=api_key)
        # 关闭熔断器 → 永不熔断（特级防熔断直通）
        http_req('/api/resilience', 'POST', {'action': 'save', 'breakerCfg': {'enabled': False}}, key=api_key)
        for _i43b in range(4):
            http_req('/v1/chat/completions', 'POST', {'model': 'mock/error', 'messages': [{'role': 'user', 'content': 'x'}], 'stream': False}, key=api_key)
        _, rs43e, _ = http_req('/api/resilience', key=api_key)
        _offok = not any(b.get('open') for b in (rs43e.get('breakers') or []) if b.get('model') == 'mock/error')
        http_req('/api/resilience', 'POST', {'action': 'save', 'breakerCfg': {'enabled': True, 'failThreshold': 3, 'cooldownMs': 45000, 'maxCooldownMs': 600000, 'backoff': 2.0}}, key=api_key)
        http_req('/api/resilience', 'POST', {'action': 'reset_breaker'}, key=api_key)
        _gate43 = (rs43b.get('gate') or {})
        ok('特级防熔断：3 次失败打开(L1) → 冷却到期半开 → 半开失败升级 L2 指数退避(≥400ms) → 可解除；关闭总开关=永不熔断；自适应闸门统计在跑',
           c_rs43 == 200 and _l1 and _half and _l2 and _offok and _gate43.get('enabled') is True and (_gate43.get('total') or 0) > 0,
           f'L1={_l1} half={_half} L2={_l2} b={_b43d} off={_offok} gate={_gate43}')

        # 44. 连接模式：7 种（冷/快/热/动态/涡轮/隐身/保温）热切换生效
        c_cm44, cm44, _ = http_req('/api/conn-mode', key=api_key)
        _m44 = [m['id'] for m in (cm44.get('modes') or [])]
        c_cm44b, cm44b, _ = http_req('/api/conn-mode', 'POST', {'mode': 'cold'}, key=api_key)
        c_cm44c, cm44c, _ = http_req('/api/conn-mode', 'POST', {'mode': 'stealth'}, key=api_key)
        c_cm44d, cm44d, _ = http_req('/api/conn-mode', 'POST', {'mode': 'turbo'}, key=api_key)
        c_cm44e, cm44e, _ = http_req('/api/conn-mode', 'POST', {'mode': 'hot'}, key=api_key)
        _a44b = cm44b.get('applied') or {}
        _a44c = cm44c.get('applied') or {}
        _a44d = cm44d.get('applied') or {}
        _a44e = cm44e.get('applied') or {}
        ok('连接模式 7 种热切换：冷直连(无连接池)/隐身(抖动150ms+节流250ms)/涡轮(16 空闲连接)/热直连(零节流+连接池)',
           c_cm44 == 200 and all(x in _m44 for x in ('cold', 'fast', 'hot', 'dynamic', 'turbo', 'stealth', 'warm'))
           and _a44b.get('usePool') is False and _a44c.get('minGapMs') == 250 and _a44c.get('jitterMs') == 150 and _a44d.get('maxIdle') == 16
           and _a44e.get('usePool') is True and _a44e.get('minGapMs') == 0,
           f'modes={_m44} cold={_a44b.get("usePool")} stealth={_a44c.get("jitterMs")}/{_a44c.get("minGapMs")} turbo={_a44d.get("maxIdle")}')

        # 45. 会话自动交接（Pirten 规则）：达到轮次阈值自动注入 HANDOFF.md 指令 + 通知
        c_sg45, sg45, _ = http_req('/api/session-guard', key=api_key)
        http_req('/api/session-guard', 'POST', {'enabled': True, 'warnAt': 5, 'maxRounds': 6, 'tokenBudget': 50000}, key=api_key)
        _msgs45 = [{'role': 'user', 'content': 'start'}] + sum([[{'role': 'assistant', 'content': f'step {k}'}, {'role': 'user', 'content': 'next'}] for k in range(6)], [])
        c_g45, g45, _ = http_req('/v1/chat/completions', 'POST', {'model': 'marvis/deepseek-v4.1-flash-external', 'messages': _msgs45, 'stream': False}, key=api_key)
        _calls45 = [json.loads(x) for x in open(mv_calls_file, encoding='utf-8').read().splitlines() if x.strip()]
        _b45 = _calls45[-1]['b'].get('messages') or []
        _sys45 = _b45[0].get('content') if _b45 and _b45[0].get('role') == 'system' else ''
        _, sg45b, _ = http_req('/api/session-guard', key=api_key)
        http_req('/api/session-guard', 'POST', {'enabled': True, 'warnAt': 78, 'maxRounds': 80, 'tokenBudget': 190000}, key=api_key)
        ok('会话自动交接守护：6 轮消息即触发注入（system 首位含 PIRTIEN 规则 + HANDOFF.md 五节 + 提醒话术），可调阈值与关闭，零额外网络请求',
           c_sg45 == 200 and sg45.get('config', {}).get('warnAt') == 78 and c_g45 == 200
           and 'PIRTIEN 会话自动交接规则' in _sys45 and 'HANDOFF.md' in _sys45 and '阅读 HANDOFF.md 继续执行' in _sys45
           and (sg45b.get('state', {}).get('triggers') or 0) >= 1 and sg45b.get('state', {}).get('lastRounds') == 6,
           f'triggers={sg45b.get("state", {}).get("triggers")} sys0={_sys45[:24]}')

        # 46. 通知中心 + 续航守护（心跳/自愈/GC/落盘）
        c_nt46, nt46, _ = http_req('/api/notifications', key=api_key)
        c_nt46b, nt46b, _ = http_req('/api/notifications', 'POST', {'action': 'test'}, key=api_key)
        _test46 = (nt46b.get('item') or {}).get('title', '')
        c_nt46c, nt46c, _ = http_req('/api/notifications', 'POST', {'action': 'mark_read'}, key=api_key)
        c_ka46, ka46, _ = http_req('/api/keepalive', key=api_key)
        c_ka46b, ka46b, _ = http_req('/api/keepalive', 'POST', {'action': 'ping'}, key=api_key)
        c_ka46c, ka46c, _ = http_req('/api/keepalive', 'POST', {'action': 'heal'}, key=api_key)
        c_ka46d, ka46d, _ = http_req('/api/keepalive', 'POST', {'action': 'gc'}, key=api_key)
        _ka_file = os.path.exists(os.path.join(tmp, 'data', 'keepalive.json'))
        _ov_js = http_req('/overlay.js')[1]
        _sw_js = http_req('/sw.js')[1]
        ok('通知中心（启动/失败/测试/已读）+ 续航守护（心跳/客户端 ping/自愈/GC/状态落盘）+ 悬浮层与 Service Worker 资源可访问',
           c_nt46 == 200 and (nt46.get('total') or 0) >= 1 and c_nt46b == 200 and '通知测试' in _test46 and c_nt46c == 200
           and c_ka46 == 200 and (ka46.get('rssMb') or 0) > 0 and c_ka46b == 200 and (ka46b.get('pongs') or 0) >= 1
           and c_ka46c == 200 and (ka46c.get('heartbeats') or 0) >= 1 and c_ka46d == 200 and _ka_file
           and 'MvOverlay' in _ov_js and 'documentPictureInPicture' in _ov_js and 'showNotification' in _ov_js and 'notificationclick' in _sw_js,
           f'notif={nt46.get("total")} rssMb={ka46.get("rssMb")} heartbeats={ka46c.get("heartbeats")} gc={ka46d.get("gcRuns")}')

        # 47. 超级后端加固：审计 + 安全响应头 + 滑动窗口限流 + 413 体积上限 + 管理接口鉴权
        c_au47, au47, _ = http_req('/api/security', key=api_key)
        c_au47b, au47b, _ = http_req('/api/security', 'POST', {'action': 'audit'}, key=api_key)
        _c47h = _hc.HTTPConnection(_u.hostname, _u.port, timeout=10)
        _c47h.request('GET', '/health')
        _r47h = _c47h.getresponse(); _r47h.read(); _xcto = _r47h.getheader('X-Content-Type-Options'); _xfo = _r47h.getheader('X-Frame-Options'); _c47h.close()
        http_req('/api/security', 'POST', {'action': 'save', 'rateLimitPerMin': 4}, key=api_key)
        _rl47 = [http_req('/api/keepalive', key=api_key)[0] for _ in range(6)]
        http_req('/api/security', 'POST', {'action': 'save', 'rateLimitPerMin': 0}, key=api_key)
        http_req('/api/security', 'POST', {'action': 'save', 'maxBodyMB': 1}, key=api_key)
        _big47 = {'data': 'x' * (1200 * 1024)}
        _c47big = http_req('/api/config', 'POST', _big47, key=api_key)[0]
        http_req('/api/security', 'POST', {'action': 'save', 'maxBodyMB': 48, 'maxConcurrent': 256, 'headers': True}, key=api_key)
        ok('超级后端加固：审计评分≥60、安全响应头 nosniff/SAMEORIGIN、超限返回 429 后可恢复、1.2MB 请求体在 1MB 上限下返回 413',
           c_au47 == 200 and (au47.get('audit', {}).get('score') or 0) >= 60 and c_au47b == 200 and len(au47b.get('checks') or []) >= 10
           and _xcto == 'nosniff' and _xfo == 'SAMEORIGIN' and 429 in _rl47 and _rl47[-1] != 200 and _c47big == 413,
           f'score={au47.get("audit", {}).get("score")} rl={_rl47} big={_c47big}')

        # 48. Anthropic /v1/messages 入站兼容（非流式 / 流式事件 / 工具 tool_use / count_tokens / 401）
        c_an48, an48, _ = http_req('/v1/messages', 'POST', {'model': 'mock/echo', 'max_tokens': 64, 'system': '你是助手', 'messages': [{'role': 'user', 'content': 'Claude 兼容测试'}]}, key=api_key)
        c_an48b, an48b, _ = http_req('/v1/messages', 'POST', {'model': 'mock/echo', 'max_tokens': 64, 'stream': True, 'messages': [{'role': 'user', 'content': 'Claude 流式'}]}, key=api_key)
        c_an48c, an48c, _ = http_req('/v1/messages', 'POST', {'model': 'mock/toolchain', 'max_tokens': 64, 'stream': True, 'messages': [{'role': 'user', 'content': '查天气'}],
            'tools': [{'name': 'get_weather', 'description': '天气', 'input_schema': {'type': 'object', 'properties': {'city': {'type': 'string'}}}}]}, key=api_key)
        c_an48d, an48d, _ = http_req('/v1/messages/count_tokens', 'POST', {'model': 'x', 'messages': [{'role': 'user', 'content': '你好' * 40}]}, key=api_key)
        c_an48e, an48e, _ = http_req('/v1/messages', 'POST', {'model': 'mock/echo', 'messages': [{'role': 'user', 'content': 'x'}]})
        _ev48 = [l.split(':', 1)[1].strip() for l in str(an48b or '').split('\n') if l.startswith('event:')]
        ok('Anthropic /v1/messages 入站：非流式 message/end_turn、流式事件齐全、工具调用输出 tool_use input_json_delta、count_tokens、无 Key 401',
           c_an48 == 200 and an48.get('type') == 'message' and an48.get('stop_reason') == 'end_turn' and 'MOCK_ECHO' in json.dumps(an48, ensure_ascii=False)
           and c_an48b == 200 and all(k in _ev48 for k in ('message_start', 'content_block_start', 'content_block_delta', 'content_block_stop', 'message_delta', 'message_stop'))
           and c_an48c == 200 and '"type":"tool_use"' in str(an48c).replace(' ', '') and 'input_json_delta' in str(an48c)
           and c_an48d == 200 and (an48d.get('input_tokens') or 0) > 0 and c_an48e == 401 and (an48e or {}).get('type') == 'error',
           f'nonstream={c_an48} events={len(_ev48)} tool={c_an48c} ct={c_an48d} noauth={c_an48e}')

        # 49. 极客中心资源：测速雷达 / 全球新闻 / 推荐军火 / Codex WS 干跑 / 前端脚本
        c_rc49, rc49, _ = http_req('/api/recommendations', key=api_key)
        c_ns49, ns49, _ = http_req('/api/news/sources', key=api_key)
        import news as _news_mod
        _nrss = _news_mod.parse_feed(b'<?xml version="1.0"?><rss version="2.0"><channel><item><title>Hello &amp; World</title><link>https://e.com/a</link><description>&lt;b&gt;Body&lt;/b&gt;</description></item></channel></rss>', {'id': 't', 'name': 'T', 'category': '科技'})
        _natom = _news_mod.parse_feed(b'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Atom Title</title><link href="https://e.com/b"/><summary>Atom Sum</summary></entry></feed>', {'id': 'a', 'name': 'A', 'category': '国际'})
        c_ss49, ss49, _ = http_req('/api/speedradar/sites?url=https%3A%2F%2Fapi.example.com%2Fv1%2Fmodels', key=api_key)
        c_sp49, sp49, _ = http_req('/api/speedradar/test', 'POST', {'url': BASE + '/health', 'rounds': 2}, key=api_key)
        _sp49r = sp49.get('result') or {}
        c_cx49, cx49, _ = http_req('/api/codex/ws-config', key=api_key)
        c_cx49b, cx49b, _ = http_req('/api/codex/ws-config', 'POST', {'enable': True, 'apply': False}, key=api_key)
        _lab_js = http_req('/lab.js')[1]; _geek_js = http_req('/geek.js')[1]; _ars_js = http_req('/arsenal.js')[1]
        _h49, _h49txt, _ = http_req('/?ui=marvis')
        ok('极客中心全家桶：推荐军火 27 项、新闻 23 源（RSS/Atom 解析单测）、测速站聚合 7 个+本机测速 200、Codex WS 配置生成(干跑不写盘)、lab/geek/arsenal 脚本可访问且全部页面自动注入 overlay.js',
           c_rc49 == 200 and (rc49.get('total') or 0) >= 25 and c_ns49 == 200 and len(ns49.get('sources') or []) == 23
           and _nrss and _nrss[0]['title'] == 'Hello & World' and _nrss[0]['summary'] == 'Body' and _natom and _natom[0]['title'] == 'Atom Title'
           and c_ss49 == 200 and len(ss49.get('sites') or []) >= 7 and 'check-host.net' in json.dumps(ss49)
           and c_sp49 == 200 and _sp49r.get('ok') is True and _sp49r.get('status') == 200
           and c_cx49 == 200 and 'responses_websockets = true' in (cx49.get('snippet') or '') and c_cx49b == 200 and cx49b.get('changed') is True and cx49b.get('applied') is False
           and 'MvLab' in _lab_js and 'MvGeek' in _geek_js and 'MvArsenal' in _ars_js and '/overlay.js' in _h49txt and 'serviceWorker' in http_req('/overlay.js')[1],
           f'rec={rc49.get("total")} news={len(ns49.get("sources") or [])} speed={_sp49r.get("status")} sites={len(ss49.get("sites") or [])} codex={cx49b.get("changed")}')

        # ================= v2.7.5 架构层 / 极致提速 / 新功能专项 =================
        import base64 as _b64v
        import hashlib as _hlv
        import http.client as _hc275
        import struct as _stv
        import threading as _thv

        # 50. 架构模块 + 新接口（Provider 注册表 / 别名 / Trace / 缓存）
        import http_kit as _hk
        import middleware as _mw
        import cachekit as _ck
        import providers as _pv
        assert _hk.etag_of(b"abc") == _hk.etag_of(b"abc") and _hk.if_none_match(_hk.etag_of(b"abc"), _hk.etag_of(b"abc"))
        c50a, pv50, _ = http_req("/api/providers", key=api_key)
        c50b, al50, _ = http_req("/api/aliases", key=api_key)
        c50c, tr50, _ = http_req("/api/trace", key=api_key)
        c50d, ca50, _ = http_req("/api/cache", key=api_key)
        _pv50 = {x["id"]: x for x in (pv50.get("providers") or [])}
        ok("Provider 注册表（10 条车道含模型数/开关）+ 别名 7 个自动解析 + /api/trace 路由统计 + /api/cache 默认关闭",
           c50a == 200 and (pv50.get("total") or 0) >= 10 and "marvis" in _pv50 and "mock" in _pv50 and _pv50["mock"]["modelCount"] == 9
           and c50b == 200 and len(al50.get("names") or []) == 7 and al50.get("auto", {}).get("mock") == "mock/echo" and bool(al50.get("auto", {}).get("fast"))
           and c50c == 200 and (tr50.get("total") or 0) > 0 and isinstance(tr50.get("static"), dict) and len(tr50.get("routes") or []) >= 3
           and c50d == 200 and ca50.get("config", {}).get("enabled") is False,
           f"providers={pv50.get('total')} aliases={al50.get('auto')} trace={tr50.get('total')}")

        # 51. ETag/304 + 静态预压缩复用 + 首页缓存注入 compare.js
        _c51 = _hc275.HTTPConnection("127.0.0.1", PORT_HUB, timeout=10)
        _c51.request("GET", "/v1/models", headers={"Authorization": "Bearer " + api_key})
        _r51 = _c51.getresponse(); _b51 = _r51.read(); _et51 = _r51.getheader("ETag") or ""; _c51.close()
        _c51b = _hc275.HTTPConnection("127.0.0.1", PORT_HUB, timeout=10)
        _c51b.request("GET", "/v1/models", headers={"Authorization": "Bearer " + api_key, "If-None-Match": _et51})
        _r51b = _c51b.getresponse(); _b51b = _r51b.read(); _st51b = _r51b.status; _c51b.close()
        _c51c = _hc275.HTTPConnection("127.0.0.1", PORT_HUB, timeout=10)
        _c51c.request("GET", "/overlay.js", headers={"Accept-Encoding": "gzip"})
        _r51c = _c51c.getresponse(); _b51c = _r51c.read(); _enc51 = _r51c.getheader("Content-Encoding"); _et51o = _r51c.getheader("ETag") or ""; _c51c.close()
        _c51d = _hc275.HTTPConnection("127.0.0.1", PORT_HUB, timeout=10)
        _c51d.request("GET", "/overlay.js", headers={"Accept-Encoding": "gzip", "If-None-Match": _et51o})
        _r51d = _c51d.getresponse(); _b51d = _r51d.read(); _st51d = _r51d.status; _c51d.close()
        _c51e = _hc275.HTTPConnection("127.0.0.1", PORT_HUB, timeout=10)
        _c51e.request("GET", "/", headers={"Accept-Encoding": "gzip"})
        _r51e = _c51e.getresponse(); _b51e = _r51e.read(); _e51e = _r51e.getheader("Content-Encoding"); _c51e.close()
        import gzip as _gzv
        _root51 = _gzv.decompress(_b51e).decode("utf-8", "ignore") if _e51e == "gzip" else _b51e.decode("utf-8", "ignore")
        ok("ETag/304：/v1/models 与静态 JS 命中 If-None-Match 返回空体 304；静态 gzip 预压缩复用；首页缓存输出并自动注入 compare.js/overlay.js",
           _et51 and _st51b == 304 and len(_b51b) == 0 and _enc51 == "gzip" and _et51o and _st51d == 304
           and _e51e == "gzip" and "/compare.js" in _root51 and "/overlay.js" in _root51,
           f"et={bool(_et51)} 304={_st51b}/{_st51d} enc={_enc51}")

        # 52. HTTP/1.1 Keep-Alive：同一 TCP 连接依次 GET → POST → GET（含请求体定界）
        _ka = _hc275.HTTPConnection("127.0.0.1", PORT_HUB, timeout=10)
        _ka.request("GET", "/health")
        _k1 = _ka.getresponse(); _k1.read()
        _ka.request("POST", "/api/cache?key=" + api_key, body=json.dumps({"ttlSec": 45}), headers={"Content-Type": "application/json"})
        _k2 = _ka.getresponse(); _k2.read()
        _ka.request("GET", "/api/cache?key=" + api_key)
        _k3 = _ka.getresponse(); _k3b = _k3.read(); _ka.close()
        _j3 = json.loads(_k3b.decode("utf-8"))
        ok("HTTP/1.1 Keep-Alive 同连接 3 连发（GET/POST/GET）全部 200、版本 1.1、带 Keep-Alive 与 X-Trace-Id 且 POST 体定界正确",
           _k1.status == 200 and _k1.version == 11 and "keep-alive" in (_k1.getheader("Connection") or "").lower()
           and bool(_k1.getheader("X-Trace-Id")) and _k2.status == 200 and _k3.status == 200 and _j3.get("config", {}).get("ttlSec") == 45,
           f"{_k1.status}/{_k2.status}/{_k3.status} v={_k1.version} ttl={_j3.get('config', {}).get('ttlSec')}")

        # 53. 模型别名 + 响应缓存 + SingleFlight 并发合并
        http_req("/api/aliases", "POST", {"aliases": {"fast": "mock/echo"}}, key=api_key)
        _c53, _r53, _ = http_req("/v1/chat/completions", "POST", {"model": "fast", "messages": [{"role": "user", "content": "alias v275"}], "stream": False}, key=api_key)
        http_req("/api/aliases", "POST", {"aliases": {"fast": ""}}, key=api_key)
        http_req("/api/cache", "POST", {"enabled": True, "ttlSec": 30, "maxEntries": 100}, key=api_key)
        _cb53 = {"model": "mock/echo", "messages": [{"role": "user", "content": "cache-v275-" + str(time.time())}], "stream": False, "temperature": 0}
        _c53a, _r53a, _ = http_req("/v1/chat/completions", "POST", _cb53, key=api_key)
        _c53b, _r53b, _ = http_req("/v1/chat/completions", "POST", _cb53, key=api_key)
        _c53c, _ca53, _ = http_req("/api/cache", key=api_key)
        # 并发合并（SingleFlight）确定性单测
        _ck.SINGLE_FLIGHT._inflight.clear()
        _calls53 = []
        def _slow53():
            _calls53.append(1)
            time.sleep(0.15)
            return 7
        _res53 = []
        _ths53 = [_thv.Thread(target=lambda: _res53.append(_ck.SINGLE_FLIGHT.do("sf-v275", _slow53))) for _ in range(4)]
        for _t53 in _ths53:
            _t53.start()
        for _t53 in _ths53:
            _t53.join()
        http_req("/api/cache", "POST", {"enabled": False}, key=api_key)
        ok("模型别名 fast→mock/echo 实际调度生效；响应缓存（temperature=0 相同请求第二次命中）且结果一致；SingleFlight 4 并发仅打 1 次",
           _c53 == 200 and "MOCK_ECHO" in json.dumps(_r53, ensure_ascii=False)
           and _c53a == 200 and _c53b == 200 and _r53a == _r53b and (_ca53.get("resp", {}).get("hits") or 0) >= 1
           and _res53 == [7, 7, 7, 7] and len(_calls53) == 1,
           f"alias={_c53} cacheHits={_ca53.get('resp', {}).get('hits')} sf={len(_calls53)}")

        # 54. /v1/ws：Codex Responses WebSocket 真服务端（握手 + response.create → 流式事件 → response.completed）
        _wsok = False
        _evs54 = []
        try:
            _sk = socket.create_connection(("127.0.0.1", PORT_HUB), timeout=15)
            _wk = _b64v.b64encode(os.urandom(16)).decode()
            _sk.sendall(("GET /v1/ws HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                         "Sec-WebSocket-Key: " + _wk + "\r\nSec-WebSocket-Version: 13\r\nAuthorization: Bearer " + api_key + "\r\n\r\n").encode())
            _hs = b""
            while b"\r\n\r\n" not in _hs:
                _hs += _sk.recv(4096)
            _hd, _rest = _hs.split(b"\r\n\r\n", 1)
            _acc = _b64v.b64encode(_hlv.sha1((_wk + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
            _wsok = b"101 Switching Protocols" in _hd and _acc in _hd
            if _wsok:
                _pl54 = json.dumps({"type": "response.create", "model": "mock/echo", "input": "ws 你好"}).encode()
                _mk54 = b"\x11\x22\x33\x44"
                _fr54 = bytes([0x81, 0x80 | 126]) + _stv.pack(">H", len(_pl54)) + _mk54 + bytes(_pl54[i] ^ _mk54[i % 4] for i in range(len(_pl54)))
                _sk.sendall(_fr54)
                _buf = _rest

                def _rd54(sock, buf):
                    while True:
                        if len(buf) >= 2:
                            _ln = buf[1] & 0x7F
                            _off = 2
                            if _ln == 126:
                                if len(buf) < 4:
                                    buf += sock.recv(65536); continue
                                _ln = _stv.unpack(">H", buf[2:4])[0]; _off = 4
                            elif _ln == 127:
                                if len(buf) < 10:
                                    buf += sock.recv(65536); continue
                                _ln = _stv.unpack(">Q", buf[2:10])[0]; _off = 10
                            if len(buf) >= _off + _ln:
                                return buf[0] & 0x0F, buf[_off:_off + _ln], buf[_off + _ln:]
                        _ch = sock.recv(65536)
                        if not _ch:
                            return None, b"", b""
                        buf += _ch

                _sk.settimeout(8)
                while True:
                    _op54, _plx, _buf = _rd54(_sk, _buf)
                    if _op54 is None:
                        break
                    if _op54 == 1:
                        try:
                            _ev54 = json.loads(_plx.decode("utf-8"))
                        except Exception:
                            continue
                        _evs54.append(_ev54.get("type"))
                        if _ev54.get("type") == "response.completed":
                            break
                    elif _op54 == 8:
                        break
            _sk.close()
        except Exception as _e54:
            _wsok = False
        ok("/v1/ws 真 WebSocket 服务端：101 握手 + response.create 经 mock/echo 流式返回 response.created → completed 事件",
           _wsok and "response.created" in _evs54 and "response.completed" in _evs54,
           f"ok={_wsok} evs={_evs54[:6]}")

        # 55. 连接模式扩到 8 种（新增 hedge 对冲直连：预热 4 条 + 16 空闲 + 300s TTL）
        c55a, cm55, _ = http_req("/api/conn-mode", key=api_key)
        _m55 = [m["id"] for m in (cm55.get("modes") or [])]
        c55b, cm55b, _ = http_req("/api/conn-mode", "POST", {"mode": "hedge"}, key=api_key)
        _ap55 = cm55b.get("applied") or {}
        http_req("/api/conn-mode", "POST", {"mode": "hot"}, key=api_key)
        ok("连接模式 8 种：新增 hedge 对冲直连（prewarmCount=4 / maxIdle=16 / TTL 300 / 零节流）可热切换",
           c55a == 200 and "hedge" in _m55 and len(_m55) == 8 and c55b == 200 and _ap55.get("prewarmCount") == 4
           and _ap55.get("maxIdle") == 16 and _ap55.get("minGapMs") == 0,
           f"modes={_m55} hedge={_ap55}")

        # 56. 加固回归：X-Trace-Id 每次不同、8 位十六进制；/api/trace 累计并展示静态缓存命中率
        _c56a = _hc275.HTTPConnection("127.0.0.1", PORT_HUB, timeout=10)
        _c56a.request("GET", "/health")
        _r56a = _c56a.getresponse(); _r56a.read(); _tid56a = _r56a.getheader("X-Trace-Id") or ""; _c56a.close()
        _c56b = _hc275.HTTPConnection("127.0.0.1", PORT_HUB, timeout=10)
        _c56b.request("GET", "/health")
        _r56b = _c56b.getresponse(); _r56b.read(); _tid56b = _r56b.getheader("X-Trace-Id") or ""; _c56b.close()
        _c56c, tr56, _ = http_req("/api/trace", key=api_key)
        _st56 = tr56.get("static") or {}
        ok("X-Trace-Id 每请求唯一（8 位 hex）且响应头回传；/api/trace 展示静态缓存命中数/命中率与最近 P50/P95",
           len(_tid56a) == 8 and len(_tid56b) == 8 and _tid56a != _tid56b and _c56c == 200
           and (_st56.get("hits") or 0) > 0 and "hitRate" in _st56 and "recentP50Ms" in tr56,
           f"tids={_tid56a}/{_tid56b} static={_st56}")

        # ================= v2.7.6 模型雷达 / Hy4.1 映射 / 前端修复回归 =================
        # 57. 马维斯模型雷达 + 目录字段（upstream/status）：hy4.1-flash → 上游发 hy4-flash
        _c57, _rd57, _ = http_req("/api/marvis/radar", key=api_key)
        _c57s, _st57, _ = http_req("/api/state", key=api_key)
        _cat57 = {m["slot"]: m for m in (_st57.get("mvCatalog") or [])}
        _c57p, _pl57, _ = http_req("/api/pipeline", key=api_key)
        _jb57 = (_pl57.get("pipeline", {}).get("features", {}).get("jailbreak") or {})
        _c57m, _ml57, _ = http_req("/v1/chat/completions", "POST",
            {"model": "marvis/hy4.1-flash", "messages": [{"role": "user", "content": "ping"}], "stream": False}, key=api_key)
        _calls57 = [json.loads(x) for x in open(mv_calls_file, encoding="utf-8").read().splitlines() if x.strip()]
        _up57 = (_calls57[-1].get("b") or {}).get("model")
        _radar57 = {x["slot"]: x for x in (_rd57.get("items") or [])}
        ok("模型雷达 13 项（10 实测）+ 目录 upstream/status：hy4.1-flash 显示名但上游实际发 hy4-flash，claude/gpt 标灰",
           _c57 == 200 and len(_rd57.get("items") or []) == 13 and (_rd57.get("verifiedCount") or 0) >= 9
           and _rd57.get("mappings", {}).get("hy4.1-flash") == "hy4-flash"
           and _radar57.get("hy4.1-flash", {}).get("upstream") == "hy4-flash"
           and _cat57.get("hy4.1-flash", {}).get("upstream") == "hy4-flash"
           and _cat57.get("hy4.1-flash", {}).get("status") == "verified"
           and _cat57.get("claude-sonnet-4-6", {}).get("status") == "gray"
           and _c57m == 200 and _up57 == "hy4-flash",
           f"items={len(_rd57.get('items') or [])} verified={_rd57.get('verifiedCount')} sent_model={_up57}")

        # 58. 前端修复回归：测速结果持久化（localStorage + 回填）、渲染守卫 MvKeepBusy、自绘设置页/命令面板/模型雷达
        _h58_root, _html58, _ = http_req("/")
        _pk58 = http_req("/picker.js")[1]
        _ss58 = http_req("/speed-suite.js")[1]
        _cl58 = http_req("/ui/classic")[1]
        _br58 = http_req("/ui/braun")[1]
        _tm58 = http_req("/ui/terminal")[1]
        _checks58 = {
            "index_speed_persist": ("mv_speed_last" in _html58) and ("setSpeedLast" in _html58) and ("SPEED_LAST.text" in _html58),
            "index_busy_guard": _html58.count("MvKeepBusy") >= 6,
            "index_qimei_picker": "openSettings(\\'qimeiMode\\')" in _html58 and "openRadar()" in _html58,
            "picker_new": all(k in _pk58 for k in ("window.MvKeepBusy", "openSettings", "openRadar", "openCommand", "syncOpenClass", "mvp-open")),
            "speed_out_persist": ("mv_speed_out" in _ss58) and ("setTestOut" in _ss58) and ("renderTestOut" in _ss58) and ("pickChatModel" in _ss58),
            "classic_guard": "MvKeepBusy" in _cl58,
            "braun_guard": "MvKeepBusy" in _br58,
            "terminal_guard": "MvKeepBusy" in _tm58,
        }
        ok("前端修复：测速/测试输出写入 localStorage 并回填（刷新不丢）；4 套 UI 全部接 MvKeepBusy 渲染守卫；picker 新增设置页/命令面板/模型雷达",
           all(_checks58.values()), str({k: v for k, v in _checks58.items() if not v}) or "all true")

        # ================= v2.8 引擎内核 / 指令中心 / 热键中枢 / 前端守护 =================
        def _echo_json(resp):
            try:
                c = (((resp or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                return json.loads(c.split("MOCK_ECHO ", 1)[1])
            except Exception:
                return {}

        # 66. 引擎内核与指令中心 API
        c_cmd, cmdj, _ = http_req('/api/commands', key=api_key)
        _cmds = [x['name'] for x in (cmdj.get('commands') or [])]
        _need_cmds = ['/help', '/status', '/presets', '/model', '/think', '/temp', '/maxtok', '/jb', '/fp', '/sys', '/handoff', '/say']
        c_eng, engj, _ = http_req('/api/engine', key=api_key)
        _stage_ids = [s['id'] for s in (engj.get('stages') or [])]
        _hk_js = http_req('/hotkeys.js')[1]
        _gd_js = http_req('/guard.js')[1]
        ok('引擎内核/指令中心上线：/api/commands 12 条指令齐全；/api/engine 返回 5 阶段管线；hotkeys.js / guard.js 可访问',
           c_cmd == 200 and all(x in _cmds for x in _need_cmds) and c_eng == 200
           and _stage_ids == ['directives', 'segment', 'alias', 'cache', 'resilience']
           and 'MvHotkeys' in _hk_js and 'CONFLICTS' in _hk_js and 'mvhk-mask' in _hk_js
           and 'MvGuard' in _gd_js and 'MutationObserver' in _gd_js and 'ensure' in _gd_js,
           f'cmds={len(_cmds)} stages={_stage_ids}')

        # 67. /help 本地即时应答（零上游请求），流式走标准 SSE
        _calls_before = len([x for x in open(mv_calls_file, encoding='utf-8').read().splitlines() if x.strip()])
        c_hlp, hlp, _ = http_req('/v1/chat/completions', 'POST', {'model': 'marvis/deepseek-v4.1-flash-external', 'messages': [{'role': 'user', 'content': '/help'}], 'stream': False}, key=api_key)
        c_hlps, hlps, _ = http_req('/v1/chat/completions', 'POST', {'model': 'marvis/deepseek-v4.1-flash-external', 'messages': [{'role': 'user', 'content': '/help'}], 'stream': True}, key=api_key)
        _calls_after = len([x for x in open(mv_calls_file, encoding='utf-8').read().splitlines() if x.strip()])
        _hlp_txt = (((hlp or {}).get('choices') or [{}])[0].get('message') or {}).get('content') or ''
        ok('/help 由指令层本地即时应答：返回全部指令说明、零上游请求（马维斯调用计数不变），流式请求返回标准 chat.completion.chunk 且以 [DONE] 收尾',
           c_hlp == 200 and 'Fusion 会话指令' in _hlp_txt and '/think' in _hlp_txt and _calls_before == _calls_after
           and c_hlps == 200 and 'chat.completion.chunk' in str(hlps) and '[DONE]' in str(hlps),
           f'mvCalls {_calls_before}->{_calls_after} txt={_hlp_txt[:18]!r}')

        # 68. 会话指令改写真实请求：/model /think /maxtok /sys /say
        c_i1, i1, _ = http_req('/v1/chat/completions', 'POST', {'model': 'marvis/deepseek-v4.1-flash-external', 'messages': [{'role': 'user', 'content': '/model mock/echo\n/think high\n/maxtok 777\n/sys 只输出JSON\n帮我查'}]}, key=api_key)
        _j1 = _echo_json(i1)
        c_i2, i2, _ = http_req('/v1/chat/completions', 'POST', {'model': 'mock/echo', 'messages': [{'role': 'user', 'content': '/say /help 不是指令\n/think high'}]}, key=api_key)
        _j2 = _echo_json(i2)
        ok('会话指令生效：/model 改用 mock/echo、/think high 改写 reasoning_effort、/maxtok 777 改写 max_tokens、/sys 追加进 system、指令行从正文剥离；/say 之后原样发送不解析',
           c_i1 == 200 and _j1.get('reasoning') == 'high' and _j1.get('maxTokens') == 777 and '只输出JSON' in (_j1.get('sys') or '')
           and _j1.get('echo', '').strip() == '帮我查' and '/model' not in _j1.get('echo', '')
           and c_i2 == 200 and _j2.get('echo', '').startswith('/help 不是指令') and '/think high' in _j2.get('echo', '') and _j2.get('reasoning') != 'high',
           f'j1={{re:{_j1.get("reasoning")}, max:{_j1.get("maxTokens")}, echo:{_j1.get("echo")!r}}} j2={{echo:{_j2.get("echo")!r}, re:{_j2.get("reasoning")}}}')

        # 69. 单次 /jb /handoff 注入但不改全局配置
        _, plb, _ = http_req('/api/pipeline', key=api_key)
        _jb_before = [(p.get('id'), bool(p.get('enabled'))) for p in ((plb.get('pipeline', {}).get('features', {}).get('jailbreak') or {}).get('presets') or [])]
        _fp_before = [(p.get('id'), bool(p.get('enabled'))) for p in ((plb.get('pipeline', {}).get('features', {}).get('fingerprintSpoof') or {}).get('presets') or [])]
        c_jb, r_jb, _ = http_req('/v1/chat/completions', 'POST', {'model': 'mock/echo', 'messages': [{'role': 'user', 'content': '/jb bank-dan-13-zh\n你好'}]}, key=api_key)
        _j3 = _echo_json(r_jb)
        c_hd, r_hd, _ = http_req('/v1/chat/completions', 'POST', {'model': 'mock/echo', 'messages': [{'role': 'user', 'content': '/handoff\n继续干活'}]}, key=api_key)
        _j4 = _echo_json(r_hd)
        c_fp, r_fp, _ = http_req('/v1/chat/completions', 'POST', {'model': 'mock/echo', 'messages': [{'role': 'user', 'content': '/fp fp-xingchi-codex\n你好'}]}, key=api_key)
        _, pla, _ = http_req('/api/pipeline', key=api_key)
        _jb_after = [(p.get('id'), bool(p.get('enabled'))) for p in ((pla.get('pipeline', {}).get('features', {}).get('jailbreak') or {}).get('presets') or [])]
        _fp_after = [(p.get('id'), bool(p.get('enabled'))) for p in ((pla.get('pipeline', {}).get('features', {}).get('fingerprintSpoof') or {}).get('presets') or [])]
        ok('/jb 单次注入破甲（system 出现 DAN 文本）、/handoff 注入 PIRTIEN 交接规则，且两者都不改全局 pipeline 配置（启用位集合完全不变）',
           c_jb == 200 and 'Do Anything Now' in (_j3.get('sys') or '') and c_hd == 200 and 'PIRTIEN 会话自动交接规则' in (_j4.get('sys') or '')
           and 'HANDOFF.md' in (_j4.get('sys') or '') and c_fp == 200 and _jb_before == _jb_after and _fp_before == _fp_after,
           f'jbSys={(_j3.get("sys") or "")[:24]!r} hdSys={(_j4.get("sys") or "")[:24]!r} unchanged={_jb_before == _jb_after and _fp_before == _fp_after}')

        # 70. 引擎轨迹/阶段命中 + 重置 + 前端错误回传
        _, e2, _ = http_req('/api/engine', key=api_key)
        _tr = e2.get('traces') or []
        _flags_all = [f for t in _tr for f in (t.get('flags') or [])]
        _stg = {s['id']: s for s in (e2.get('stages') or [])}
        c_cl, clj, _ = http_req('/api/client-log', 'POST', {'items': [{'kind': 'js', 'msg': 'v28 selftest front-end probe', 'src': 'selftest', 'line': 1}]}, key=api_key)
        c_er, erj, _ = http_req('/api/engine', 'POST', {'action': 'reset'}, key=api_key)
        _log_has_fe = False
        try:
            _, _lgj, _ = http_req('/api/logs', key=api_key)
            _log_has_fe = any('v28 selftest front-end probe' in str(x.get('text') or '') for x in ((_lgj or {}).get('entries') or []))
        except Exception:
            pass
        ok('引擎轨迹记录指令标志（cmd:/think、cmd:/model、local）与阶段命中；/api/engine reset 清零；/api/client-log 接收前端错误并写入服务端日志',
           (_stg.get('directives', {}).get('hits') or 0) >= 5 and (_stg.get('directives', {}).get('runs') or 0) >= 5
           and any(f.startswith('cmd:/think high') for f in _flags_all) and any('cmd:/model mock/echo' in f for f in _flags_all)
           and any(t.get('local') for t in _tr) and c_cl == 200 and clj.get('accepted') == 1
           and c_er == 200 and (erj.get('total') == 0) and (erj.get('local') == 0) and _log_has_fe,
           f'dirHits={_stg.get("directives", {}).get("hits")} flags={_flags_all[:6]} resetTotal={erj.get("total")} feLog={_log_has_fe}')

        # 71. 前端注入顺序 & 全部 UI 接入热键中枢 / 守护
        _h_root, _h_root_txt, _ = http_req('/')
        _pos = [(_h_root_txt.find(x)) for x in ('/hotkeys.js', '/guard.js', '/overlay.js', '/compare.js')]
        _pages_ok = True
        _pdbg = {}
        for _up in ('/ui/classic', '/ui/braun', '/ui/terminal'):
            _txt = http_req(_up)[1]
            _pp = [_txt.find(x) for x in ('/hotkeys.js', '/guard.js', '/overlay.js')]
            _pdbg[_up] = _pp
            if not (_pp[0] >= 0 and _pp[1] >= 0 and _pp[2] >= 0 and _pp[0] < _pp[2] and _pp[1] < _pp[2]):
                _pages_ok = False
        _term = http_req('/ui/terminal')[1]
        _cmp = http_req('/compare.js')[1]
        _pk = http_req('/picker.js')[1]
        _ss = http_req('/speed-suite.js')[1]
        _ov = http_req('/overlay.js')[1]
        _sw = http_req('/sw.js')[1]
        ok('注入顺序固定 hotkeys→guard→overlay→compare（首页与 3 套 UI 全部命中）；overlay/compare/picker/speed-suite/terminal 全部改走 MvHotkeys（Alt+M / Alt+C / ⌘K / Alt+1 / Alt+2，F11/F12 不再抢占）；SW 预缓存 hotkeys.js+guard.js',
           _h_root == 200 and all(p >= 0 for p in _pos) and _pos[0] < _pos[2] and _pos[1] < _pos[2] and _pos[2] < _pos[3] and _pages_ok
           and "MvHotkeys.register('overlay', 'alt+m'" in _ov and "MvHotkeys.register('compare', 'alt+c'" in _cmp
           and "MvHotkeys.register('palette', 'mod+k'" in _pk and "MvHotkeys.register('speed-center', 'alt+1'" in _ss
           and "register('term-'+k[0]" in _term and "'/hotkeys.js'" in _sw and "'/guard.js'" in _sw,
           f'home={_pos} pages={_pdbg}')

    finally:
        proc.terminate()
        try:
            proc.wait(timeout=6)
        except Exception:
            proc.kill()
        lf.close()
        m_srv.shutdown()
        p_srv.shutdown()
        # 检查服务端日志是否有外网哨兵触发
        log_text = open(log_path, encoding="utf-8", errors="replace").read() if os.path.exists(log_path) else ""
        sentinel_hits = "SENTINEL BLOCKED" in log_text

        ok("DNS/IP 外网哨兵全程零外网触发（0 真实马维斯/上游请求）", not sentinel_hits)
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n=== 自检结果：通过 {len(passed)} 项，失败 {len(failed)} 项 ===", flush=True)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()

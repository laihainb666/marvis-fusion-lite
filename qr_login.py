# -*- coding: utf-8 -*-
"""马维斯扫码登录自动轮询器（QQ ptqrlogin / 微信 open longpoll）。

目标：用户在手机上「扫一扫 + 点确认」后，网关后端自动拿到 code、用本次独立 guid 换取登录态并入库，
不再需要手动复制粘贴地址栏网址。手动粘贴网址 / Cookie / 从电脑同步始终保留为兜底。

离线纪律：本模块 import 与纯函数解析不发起任何网络请求；后台轮询线程只由前端用户点击登录触发。
"""
import base64
import json
import re
import secrets
import threading
import time
import urllib.parse
import urllib.error

import mv_core

SESSIONS = {}
_LOCK = threading.RLock()
QR_TTL = 260  # 二维码会话最长有效期（秒）

# QQ 互联第三方登录在 ptlogin2 的固定接入参数（aid 716027609 为 QQ 互联 Web 登录通用 appid）
PT_AID = "716027609"
PT_DAID = "383"


# ── 纯函数（可离线单测）─────────────────────────────────────────
def ptqrtoken_from_qrsig(qrsig):
    h = 5381
    for ch in str(qrsig or ""):
        h += (h << 5) + ord(ch)
        h &= 0xFFFFFFFF
    return h & 0x7FFFFFFF


def parse_ptui_cb(text):
    """解析 ptqrlogin 返回的 ptuiCB('code','...','url','...','msg')，返回 dict。"""
    s = (text or "").strip()
    m = re.search(r"ptuiCB\((.*?)\)\s*;?", s, re.S)
    if not m:
        return {"code": "-1", "url": "", "msg": "未识别的返回格式: " + s[:80]}
    args = re.findall(r"'([^']*)'", m.group(1))
    if not args:
        return {"code": "-1", "url": "", "msg": s[:80]}
    code = args[0]
    # url 固定在第 3 个参数（args[2]），msg 是最后一个参数
    url = args[2] if len(args) >= 4 else ""
    msg = args[-1] if len(args) >= 2 else ""
    msg = re.sub(r"<[^>]+>", "", msg or "")
    return {"code": code, "url": url.replace("\\x26", "&").replace("\\/", "/"), "msg": msg}


def parse_wx_lp(text):
    """解析微信 lp.open.weixin.qq.com 长轮询 JSON，返回 dict(errcode:int, code:str, raw:dict)。"""
    try:
        j = json.loads(text or "{}")
    except Exception:
        return {"errcode": -1, "code": "", "raw": {}}
    wx_code = str(j.get("wx_code") or "")
    try:
        err = int(j.get("wx_errcode", 405))
    except Exception:
        err = 405
    return {"errcode": err, "code": wx_code, "raw": j}


def extract_cookies(headers_obj, jar=None):
    if jar is None:
        jar = {}
    try:
        sc_list = headers_obj.get_all("Set-Cookie") or []
    except Exception:
        one = headers_obj.get("Set-Cookie") if headers_obj is not None else None
        sc_list = [one] if one else []
    for sc in sc_list:
        pair = str(sc).split(";")[0]
        if "=" in pair:
            k, v = pair.split("=", 1)
            if k.strip():
                jar[k.strip()] = v.strip()
    return jar


def cookie_header(jar):
    return "; ".join(f"{k}={v}" for k, v in jar.items() if v)


def find_code_in_location(loc, html_text=""):
    """从 302 Location 或 HTML/JS 自动跳转文本中提取回调 code 与 state。"""
    for src in [loc or "", html_text or ""]:
        if not src:
            continue
        m = re.search(r"[?&]code=([A-Za-z0-9_\-%.]+)", src)
        if m:
            code = urllib.parse.unquote(m.group(1))
            ms = re.search(r"[?&]state=([^&\s'\"#<>]+)", src)
            state = urllib.parse.unquote(ms.group(1)) if ms else ""
            return code, state
    return None, ""


# ── 会话存取 ────────────────────────────────────────────────────
def _public(sess):
    return {
        "sessionId": sess["id"], "type": sess["type"], "loginType": sess["type"], "guid": sess["guid"],
        "status": sess["status"], "message": sess["message"], "qrType": sess["qrType"],
        "qrValue": sess["qrValue"], "qrVersion": sess["qrVersion"],
        "fallbackAuthUrl": sess["fallbackAuthUrl"], "auto": sess.get("auto", False),
        "account": sess.get("account"), "error": sess.get("error") or "",
    }


def get_status(sid):
    with _LOCK:
        s = SESSIONS.get(str(sid or ""))
        if not s:
            return {"ok": False, "error": "扫码会话不存在或已结束，请重新点击扫码登录"}
        if s["status"] == "success" and s.get("account"):
            return {"ok": True, **_public(s)}
        if time.time() - s["createdAt"] > QR_TTL and s["status"] not in ("success", "expired"):
            s["status"] = "expired"
            s["message"] = "二维码已超时，正在为你刷新新二维码…"
        return {"ok": True, **_public(s)}


def _set(sid, **kw):
    with _LOCK:
        s = SESSIONS.get(sid)
        if s:
            s.update(kw)


def _cleanup():
    now = time.time()
    with _LOCK:
        for k in list(SESSIONS.keys()):
            s = SESSIONS[k]
            if now - s["createdAt"] > 900:
                SESSIONS.pop(k, None)


def start(lt, guid=None):
    """创建扫码会话。返回公开状态（含二维码值）。"""
    _cleanup()
    lt = "WX" if str(lt or "").upper() == "WX" else "QC"
    guid = guid or secrets.token_hex(16)
    sid = secrets.token_hex(8)
    fallback_url = mv_core.authorize_url(lt, guid)
    sess = {
        "id": sid, "type": lt, "guid": guid, "createdAt": time.time(),
        "status": "starting", "message": "正在向腾讯申请官方登录二维码…",
        "qrType": "text", "qrValue": fallback_url, "qrVersion": 1,
        "fallbackAuthUrl": fallback_url, "account": None, "error": "",
        "auto": True, "qrsig": "", "ptqrtoken": 0, "lastErr": 405, "refreshes": 0,
    }
    with _LOCK:
        SESSIONS[sid] = sess
    # 同步登记到 mv_core.pending_logins，使用同一个 sid 与 guid，手动粘贴回调可直接走 /api/marvis/login/complete
    with mv_core._lock:
        mv_core.pending_logins[sid] = {"loginType": lt, "guid": guid, "createdAt": time.time()}

    if lt == "QC":
        ok = _qq_fetch_qr(sid)
        if ok:
            threading.Thread(target=_qq_poll_loop, args=(sid,), daemon=True, name="qq-qr-poll").start()
        else:
            # ptqrshow 拉不到（网络受限）时退回普通 OAuth 链接二维码 + 手动粘贴，前端照样可用
            _set(sid, status="fallback", qrType="text", qrValue=fallback_url,
                 message="官方扫码通道暂时连不上，已切换为链接授权模式（扫码或本机打开后粘贴网址即可自动提交）")
        return {"ok": True, **_public(SESSIONS[sid])}

    # WX
    uuid = _wx_fetch_uuid(sid)
    if uuid:
        threading.Thread(target=_wx_poll_loop, args=(sid,), daemon=True, name="wx-qr-poll").start()
    else:
        _set(sid, status="fallback", qrType="text", qrValue=fallback_url,
             message="微信长轮询通道暂时未取到票据，已切换为链接授权模式（扫码或本机打开后粘贴网址）")
    return {"ok": True, **_public(SESSIONS[sid])}


def restart_qr(sid):
    with _LOCK:
        s = SESSIONS.get(sid)
        if not s:
            return None
        s["refreshes"] = s.get("refreshes", 0) + 1
    if s["type"] == "QC":
        return _qq_fetch_qr(sid)
    return _wx_fetch_uuid(sid)


# ── QQ 内部实现 ─────────────────────────────────────────────────
def _qq_show_url():
    return ("https://ssl.ptlogin2.qq.com/ptqrshow?appid=" + PT_AID + "&e=2&l=M&s=4&d=72&v=4"
            f"&t={random_t()}&daid={PT_DAID}&pt_3rd_aid={mv_core.QQ_APP_ID}")


def random_t():
    return f"{time.time():.6f}".replace(".", "")


def _qq_fetch_qr(sid):
    with _LOCK:
        s = SESSIONS.get(sid)
    if not s:
        return False
    try:
        r = mv_core.http_request("GET", _qq_show_url(), {"User-Agent": mv_core.BROWSER_UA,
                                                        "Referer": "https://graph.qq.com/"}, None, 15)
        png = r.read()
        jar = extract_cookies(r.headers, {})
        r.close()
        qrsig = jar.get("qrsig") or ""
        if not qrsig or len(png) < 100:
            return False
        _set(sid, qrsig=qrsig, ptqrtoken=ptqrtoken_from_qrsig(qrsig),
             qrType="png", qrValue="data:image/png;base64," + base64.b64encode(png).decode("ascii"),
             qrVersion=s.get("qrVersion", 1) + 1, status="waiting",
             message="请用手机 QQ「扫一扫」扫码，并在手机上点「同意登录」")
        return True
    except Exception as e:
        _set(sid, error=f"{type(e).__name__}: {e}")
        return False


def _qq_poll_once(sid):
    """单次轮询（抽成函数方便离线 Mock 测试）。返回当前动作标签。"""
    with _LOCK:
        s = SESSIONS.get(sid)
        if not s:
            return "gone"
        qrsig = s["qrsig"]
        ptok = s["ptqrtoken"]
        u1 = urllib.parse.quote(s["fallbackAuthUrl"], safe="")
    url = (f"https://ssl.ptlogin2.qq.com/ptqrlogin?u1={u1}&ptqrtoken={ptok}&ptredirect=0&h=1&t=1&g=1"
           f"&from_ui=1&ptlang=2052&action=0-0-{int(time.time() * 1000)}&js_ver=24123100&js_type=1"
           f"&login_sig=&pt_uistyle=40&aid={PT_AID}&daid={PT_DAID}&pt_3rd_aid={mv_core.QQ_APP_ID}&")
    r = mv_core.http_request("GET", url, {
        "User-Agent": mv_core.BROWSER_UA, "Referer": "https://xui.ptlogin2.qq.com/",
        "Cookie": f"qrsig={qrsig}",
    }, None, 15)
    raw = r.read().decode("gbk", errors="replace")
    jar = extract_cookies(r.headers, {"qrsig": qrsig})
    r.close()
    cb = parse_ptui_cb(raw)
    code = cb["code"]

    if code == "66":
        _set(sid, status="waiting", message=cb["msg"] or "等待扫码…请用手机 QQ 扫一扫")
        return "waiting"
    if code == "67":
        _set(sid, status="scanned", message="已扫码！请在手机 QQ 弹出的确认页点「同意登录」")
        return "scanned"
    if code == "65":
        # 过期自动换新二维码（最多静默刷新 3 次，前端根据 qrVersion 自动换图，用户无感）
        if s.get("refreshes", 0) < 3:
            _qq_fetch_qr(sid)
            with _LOCK:
                SESSIONS[sid]["refreshes"] = s.get("refreshes", 0)
        else:
            _set(sid, status="expired", message="二维码多次超时，请点击下方「刷新二维码」")
        return "expired"
    if code == "0" and cb["url"]:
        _set(sid, status="exchanging", message="扫码确认成功，正在自动换取马维斯登录态…")
        ok, msg = _qq_finish_login(sid, cb["url"], jar)
        if ok:
            return "success"
        _set(sid, status="need_paste",
             message=msg or "已扫码，但自动换票未拿到授权码。可点「本机打开授权页」重试，或直接粘贴回调网址")
        return "need_paste"
    _set(sid, message=cb["msg"] or "等待扫码…")
    return "waiting"


def _qq_poll_loop(sid):
    t_end = time.time() + QR_TTL
    while time.time() < t_end:
        with _LOCK:
            s = SESSIONS.get(sid)
            if not s or s["status"] in ("success", "need_paste", "fallback"):
                return
        try:
            act = _qq_poll_once(sid)
            if act in ("success", "need_paste", "gone"):
                return
        except Exception as e:
            _set(sid, error=f"{type(e).__name__}: {e}")
            time.sleep(2.5)
            continue
        time.sleep(2.0)


def _qq_finish_login(sid, check_sig_url, jar):
    with _LOCK:
        s = SESSIONS.get(sid)
        guid = s["guid"]
    try:
        r1 = mv_core.http_request("GET", check_sig_url, {
            "User-Agent": mv_core.BROWSER_UA, "Referer": "https://xui.ptlogin2.qq.com/",
            "Cookie": cookie_header(jar),
        }, None, 20)
        r1.read()
        extract_cookies(r1.headers, jar)
        r1.close()

        # 带 QQ 登录态 Cookie 请求马维斯 OAuth 授权地址，拦截 302 拿 code（不让 urllib 自动跟跳消耗 code）
        auth_url = mv_core.authorize_url("QC", guid)
        r2 = mv_core.http_request("GET", auth_url, {
            "User-Agent": mv_core.BROWSER_UA, "Referer": "https://graph.qq.com/",
            "Cookie": cookie_header(jar),
        }, None, 20)
        html = r2.read().decode("utf-8", errors="replace")
        extract_cookies(r2.headers, jar)
        loc = r2.headers.get("Location") or ""
        r2.close()

        # 若已直接下发 accesstoken cookie，直接使用
        if jar.get("accesstoken") and jar.get("openid"):
            raw_acct = {
                "openid": jar["openid"], "accessToken": jar["accesstoken"],
                "refreshToken": jar.get("refreshtoken", ""), "nickname": jar.get("nickname", ""),
                "loginType": "1", "guid": guid,
            }
            a = mv_core.upsert_account(raw_acct, guid)
            with mv_core._lock:
                mv_core.pending_logins.pop(sid, None)
            _set(sid, status="success", account=mv_core.public_account(a),
                 message="登录成功，账号已自动加入账号池！")
            return True, ""

        code, state = find_code_in_location(loc, html)
        if code:
            raw_acct = mv_core.exchange_code(code, "QC", guid, state)
            a = mv_core.upsert_account(raw_acct, guid)
            with mv_core._lock:
                mv_core.pending_logins.pop(sid, None)
            _set(sid, status="success", account=mv_core.public_account(a),
                 message="登录成功，账号已自动加入账号池！")
            return True, ""
        return False, f"授权页未返回 code（HTTP 302 位置：{loc[:80]}），请用兜底方式登录"
    except Exception as e:
        return False, f"自动换票异常：{e}"


# ── 微信内部实现 ────────────────────────────────────────────────
def _wx_fetch_uuid(sid):
    with _LOCK:
        s = SESSIONS.get(sid)
        if not s:
            return None
        auth_url = s["fallbackAuthUrl"]
    try:
        r = mv_core.http_request("GET", auth_url, {"User-Agent": mv_core.BROWSER_UA}, None, 15)
        html = r.read().decode("utf-8", errors="replace")
        r.close()
        m = re.search(r"/connect/qrcode/([A-Za-z0-9_\-]+)", html) or re.search(r'["\']uuid["\']\s*[:=]\s*["\']([A-Za-z0-9_\-]+)["\']', html)
        if not m:
            return None
        uuid = m.group(1)
        qr_text = "https://weixin.qq.com/x/" + uuid
        _set(sid, status="waiting", qrType="text", qrValue=qr_text,
             qrVersion=(s.get("qrVersion", 1) + 1),
             message="请用手机微信「扫一扫」扫码，并在微信上确认登录")
        with _LOCK:
            SESSIONS[sid]["wxUuid"] = uuid
        return uuid
    except Exception as e:
        _set(sid, error=f"{type(e).__name__}: {e}")
        return None


def _wx_poll_once(sid):
    with _LOCK:
        s = SESSIONS.get(sid)
        if not s:
            return "gone"
        uuid = s.get("wxUuid") or ""
        last = s.get("lastErr", 405)
        guid = s["guid"]
    lp_url = f"https://lp.open.weixin.qq.com/qrconnect?f=json&uuid={uuid}&last={last}"
    r = mv_core.http_request("GET", lp_url, {
        "User-Agent": mv_core.BROWSER_UA, "Referer": "https://open.weixin.qq.com/",
    }, None, 38)
    txt = r.read().decode("utf-8", errors="replace")
    r.close()
    p = parse_wx_lp(txt)
    err, wx_code = p["errcode"], p["code"]
    _set(sid, lastErr=err)
    if wx_code:
        _set(sid, status="exchanging", message="微信确认成功，正在自动换取马维斯登录态…")
        try:
            raw_acct = mv_core.exchange_code(wx_code, "WX", guid, guid)
            a = mv_core.upsert_account(raw_acct, guid)
            with mv_core._lock:
                mv_core.pending_logins.pop(sid, None)
            _set(sid, status="success", account=mv_core.public_account(a),
                 message="登录成功，账号已自动加入账号池！")
            return "success"
        except Exception as e:
            _set(sid, status="need_paste", message=f"拿到微信授权码但换票失败：{e}，请重试或粘贴回调网址")
            return "need_paste"
    if err == 408:
        _set(sid, status="scanned", message="已扫码！请在手机微信上点「确认登录」")
        return "scanned"
    if err in (402, 403):
        if s.get("refreshes", 0) < 3:
            _wx_fetch_uuid(sid)
            return "expired"
        _set(sid, status="expired", message="二维码已失效，请点击「刷新二维码」")
        return "expired"
    _set(sid, status="waiting", message="等待微信扫码…（已连接微信长轮询）")
    return "waiting"


def _wx_poll_loop(sid):
    t_end = time.time() + QR_TTL
    while time.time() < t_end:
        with _LOCK:
            s = SESSIONS.get(sid)
            if not s or s["status"] in ("success", "need_paste", "fallback"):
                return
        try:
            act = _wx_poll_once(sid)
            if act in ("success", "need_paste", "gone"):
                return
        except Exception as e:
            # 微信 longpoll 40s 超时断开属正常重连，不算失败
            _set(sid, error="")
            time.sleep(1.5)
            continue

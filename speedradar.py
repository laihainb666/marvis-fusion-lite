# -*- coding: utf-8 -*-
"""v2.7 测速雷达（Speed Radar）：从本机对任意 URL / API 接口做 DNS+TCP+TLS+TTFB+总耗时拆解，
并聚合全国/全球多地区拨测站深链（itdog / boce / 17ce / check-host / ping.pe / fast.com / cloudflare）。
纯标准库；仅在用户主动点击时执行，不做任何后台探测。
"""
import socket
import ssl
import threading
import time
import urllib.parse


def _pct(arr, q):
    if not arr:
        return 0
    s = sorted(arr)
    return s[min(len(s) - 1, max(0, int(round((len(s) - 1) * q))))]


def _one(url, method="GET", headers=None, body=None, timeout=10.0):
    t0 = time.time()
    out = {"ok": False, "status": 0, "dnsMs": 0, "tcpMs": 0, "tlsMs": 0, "ttfbMs": 0, "totalMs": 0, "ip": "", "size": 0, "err": ""}
    u = urllib.parse.urlsplit(url.strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        out["err"] = "只支持 http:// 或 https:// 开头的完整 URL"
        return out
    is_ssl = (u.scheme == "https")
    host = u.hostname
    port = u.port or (443 if is_ssl else 80)
    path = (u.path or "/") + (("?" + u.query) if u.query else "")
    sock = None
    try:
        ta = time.time()
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        out["dnsMs"] = int((time.time() - ta) * 1000)
        af, stype, proto, _cn, sa = infos[0]
        out["ip"] = sa[0]
        tb = time.time()
        sock = socket.socket(af, stype, proto)
        sock.settimeout(timeout)
        sock.connect(sa)
        out["tcpMs"] = int((time.time() - tb) * 1000)
        if is_ssl:
            tc = time.time()
            ctx = ssl.create_default_context()
            sock = ctx.wrap_socket(sock, server_hostname=host)
            out["tlsMs"] = int((time.time() - tc) * 1000)
        data = body
        if isinstance(data, (dict, list)):
            import json as _j
            data = _j.dumps(data, ensure_ascii=False).encode("utf-8")
        elif isinstance(data, str):
            data = data.encode("utf-8")
        hdrs = {"Host": host if (port in (80, 443)) else f"{host}:{port}",
                "User-Agent": "MarvisFusion-SpeedRadar/2.7", "Accept": "*/*", "Connection": "close"}
        if isinstance(headers, dict):
            for k, v in headers.items():
                if str(k).lower() == "host":
                    continue
                if str(k).lower() == "content-length":
                    continue
                hdrs[str(k)] = str(v)
        if data:
            hdrs.setdefault("Content-Type", "application/json")
            hdrs["Content-Length"] = str(len(data))
        m = (method or "GET").upper()
        if m not in ("GET", "POST", "HEAD", "OPTIONS", "PUT", "DELETE"):
            m = "GET"
        req = f"{m} {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in hdrs.items()) + "\r\n"
        td = time.time()
        sock.sendall(req.encode("utf-8") + (data or b""))
        first = sock.recv(1)
        out["ttfbMs"] = int((time.time() - td) * 1000)
        if not first:
            out["err"] = "空响应/连接被关闭"
            out["totalMs"] = int((time.time() - t0) * 1000)
            return out
        buf = first
        sock.settimeout(min(timeout, 3.0))
        try:
            while len(buf) < 8192:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buf += chunk
                if b"\r\n\r\n" in buf and len(buf) >= buf.find(b"\r\n\r\n") + 4:
                    # 头已收全，再等一小口正文（非阻塞风格：有就收）
                    try:
                        sock.settimeout(0.25)
                        more = sock.recv(2048)
                        if more:
                            buf += more
                    except Exception:
                        pass
                    break
        except Exception:
            pass
        out["totalMs"] = int((time.time() - t0) * 1000)
        out["size"] = len(buf)
        first_line = buf.split(b"\r\n", 1)[0].decode("latin1", errors="replace")
        parts = first_line.split(" ")
        if len(parts) >= 2 and parts[1].isdigit():
            out["status"] = int(parts[1])
            out["ok"] = True
        else:
            out["err"] = "响应首行异常: " + first_line[:80]
    except Exception as e:
        out["totalMs"] = int((time.time() - t0) * 1000)
        out["err"] = f"{type(e).__name__}: {e}"[:180]
    finally:
        try:
            if sock is not None:
                sock.close()
        except Exception:
            pass
    return out


def test_url(url, method="GET", headers=None, body=None, rounds=1, timeout=10.0):
    rounds = max(1, min(5, int(rounds or 1)))
    samples = []
    for i in range(rounds):
        r = _one(url, method, headers, body, min(30.0, float(timeout or 10.0)))
        r["round"] = i + 1
        samples.append(r)
    oks = [s for s in samples if s["ok"]]
    def agg(key):
        vals = [s[key] for s in oks]
        if not vals:
            return {"min": 0, "avg": 0, "p50": 0, "p95": 0, "max": 0}
        return {"min": min(vals), "avg": int(sum(vals) / len(vals)), "p50": _pct(vals, 0.5), "p95": _pct(vals, 0.95), "max": max(vals)}
    best = oks[0] if oks else samples[0]
    return {"ok": bool(oks), "url": url, "method": (method or "GET").upper(), "rounds": len(samples),
            "successCount": len(oks), "status": best.get("status", 0), "ip": best.get("ip", ""),
            "dns": agg("dnsMs"), "tcp": agg("tcpMs"), "tls": agg("tlsMs"), "ttfb": agg("ttfbMs"), "total": agg("totalMs"),
            "samples": samples, "error": "" if oks else (samples[0].get("err") or "全部失败"),
            "at": int(time.time() * 1000)}


def external_sites(url=""):
    """全国/全球多地区拨测站深链（用户浏览器打开即可看各地区结果）。"""
    raw = (url or "").strip()
    host = ""
    enc = ""
    try:
        if raw:
            u = urllib.parse.urlsplit(raw if "://" in raw else "http://" + raw)
            host = u.hostname or ""
            enc = urllib.parse.quote(raw, safe="")
    except Exception:
        pass
    def _fmt(tpl):
        return tpl.replace("{ENC_URL}", enc or "{ENC_URL}").replace("{HOST}", host or "{HOST}")
    return [
        {"name": "itdog.cn · 全国 HTTP 拨测", "region": "全国 30+ 节点", "kind": "http", "url": "https://www.itdog.cn/http/", "prefill": False,
         "note": "打开后在输入框粘贴目标 URL，点「测试」即可看全国各地区响应"},
        {"name": "itdog.cn · 全国 TCP 端口", "region": "全国", "kind": "tcp", "url": "https://www.itdog.cn/tcping/", "prefill": False, "note": "测 API 端口连通与握手延迟"},
        {"name": "boce.com · 博测多线路", "region": "全国 + 海外", "kind": "http", "url": "https://www.boce.com/http/" + (f"http://{host}" if host else ""), "prefill": bool(host), "note": "电信/联通/移动/海外多线路监测"},
        {"name": "17ce.com · 全国+海外节点", "region": "全国 + 海外", "kind": "http", "url": "https://www.17ce.com/", "prefill": False, "note": "HTTP 测速 / DNS 查询 / 持续监控"},
        {"name": "check-host.net · 全球 50+ 国家", "region": "全球", "kind": "http", "url": "https://check-host.net/check-http?host=" + (enc or ""), "prefill": bool(enc), "note": "全球节点 HTTP/TCP/Ping/DNS 一次出结果"},
        {"name": "ping.pe · 全球延迟/丢包", "region": "全球", "kind": "ping", "url": "https://ping.pe/" + (host or ""), "prefill": bool(host), "note": "测目标主机全球延迟与端口连通"},
        {"name": "fast.com · 带宽", "region": "全球", "kind": "speed", "url": "https://fast.com/", "prefill": False, "note": "Netflix 测速，看当前出口带宽"},
        {"name": "speed.cloudflare.com · 详细质量", "region": "全球", "kind": "speed", "url": "https://speed.cloudflare.com/", "prefill": False, "note": "延迟/抖动/丢包/上下行全套"},
    ]


if __name__ == "__main__":
    import json, sys
    print(json.dumps(test_url(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:1/", rounds=1, timeout=2), ensure_ascii=False)[:600])

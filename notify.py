# -*- coding: utf-8 -*-
"""v2.6 消息通知中心（服务端事件 → 前端悬浮窗/系统通知/画中画/浏览器通知）。

- 环形保留最近 200 条，落盘 data/notifications.json（防抖写盘，重启保留未读）
- 同类同标题 20 秒内去重，防止日志风暴
- 级别：info / ok / warn / error；kind：request / breaker / account / boot / system / lab / keepalive
"""
import json
import os
import secrets
import threading
import time
import urllib.parse
import urllib.request

# v2.7.5 远程推送通道（默认全关；配置并启用后，新通知会同时推到手机/群）
PUSH_SECRET_FIELDS = ("serverchanKey", "barkUrl", "wecomWebhook", "dingtalkWebhook", "webhookUrl",
                      "telegramBotToken", "telegramChatId")
_LEVEL_ORDER = {"info": 0, "ok": 0, "warn": 1, "error": 2}


def _http_post(url, data_bytes, headers=None, timeout=6, method="POST"):
    req = urllib.request.Request(url, data=data_bytes, headers=headers or {}, method=method)
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with op.open(req, timeout=timeout) as r:
        r.read(4096)
        return r.status


class Notifier:
    def __init__(self, path, max_items=200):
        self.path = path
        self.max_items = max_items
        self.lock = threading.RLock()
        self.items = []
        self._since = 0
        self._save_timer = None
        self._dirty = False
        self._last_dedupe = {}
        self.push_cfg_getter = None
        self.push_stats = {"sent": 0, "failed": 0, "lastAt": 0, "lastErr": ""}
        self._load()

    def _load(self):
        try:
            if not os.path.exists(self.path):
                return
            with open(self.path, encoding="utf-8") as f:
                j = json.load(f)
            arr = j.get("items") if isinstance(j, dict) else j
            if isinstance(arr, list):
                self.items = [x for x in arr if isinstance(x, dict)][-self.max_items:]
                self._since = max([int(x.get("ts") or 0) for x in self.items] or [0])
        except Exception:
            self.items = []

    def _schedule_save(self):
        with self.lock:
            if self._save_timer is not None:
                return
            t = threading.Timer(1.5, self._save_now)
            t.daemon = True
            self._save_timer = t
            t.start()

    def _save_now(self):
        with self.lock:
            self._save_timer = None
            arr = list(self.items)
            self._dirty = False
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"items": arr}, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self.path)
        except Exception:
            pass

    def push(self, kind, title, body="", level="info", tag=""):
        now_ms = int(time.time() * 1000)
        title = str(title or "")[:120]
        body = str(body or "")[:600]
        lvl = str(level or "info").lower()
        if lvl not in ("info", "ok", "warn", "error"):
            lvl = "info"
        key = (kind, title)
        with self.lock:
            last = self._last_dedupe.get(key, 0)
            if now_ms - last < 20000:
                return None
            self._last_dedupe[key] = now_ms
            if len(self._last_dedupe) > 400:
                cutoff = now_ms - 60000
                self._last_dedupe = {k: v for k, v in self._last_dedupe.items() if v > cutoff}
            item = {
                "id": f"n{now_ms}-{secrets.token_hex(2)}", "ts": now_ms,
                "clock": time.strftime("%H:%M:%S", time.localtime(now_ms / 1000.0)),
                "day": time.strftime("%m-%d", time.localtime(now_ms / 1000.0)),
                "kind": str(kind or "system"), "title": title, "body": body,
                "level": lvl, "tag": str(tag or ""), "read": False,
            }
            self.items.append(item)
            if len(self.items) > self.max_items:
                self.items = self.items[-self.max_items:]
            self._since = max(self._since, now_ms)
            self._dirty = True
        self._schedule_save()
        try:
            self._dispatch_remote(item)
        except Exception:
            pass
        return item

    # ---------- v2.7.5 远程推送 ----------
    def _dispatch_remote(self, item, force=False):
        getter = self.push_cfg_getter
        cfg = getter() if callable(getter) else None
        p = (cfg or {}).get("push") if isinstance(cfg, dict) else None
        if not isinstance(p, dict) or not (p.get("enabled") or force):
            return {"ok": True, "skipped": True}
        lvl = str(item.get("level") or "info")
        minl = str(p.get("minLevel") or "warn")
        if not force and not p.get("pushAll") and _LEVEL_ORDER.get(lvl, 0) < _LEVEL_ORDER.get(minl, 1):
            return {"ok": True, "skipped": True}
        snapshot = {k: p.get(k) for k in PUSH_SECRET_FIELDS if p.get(k)}
        t = threading.Thread(target=self._send_remote, args=(dict(item), snapshot, bool(force)), daemon=True)
        t.start()
        return {"ok": True, "scheduled": True}

    def _send_remote(self, item, p, force=False):
        title = f"[Fusion] {item.get('title') or '通知'}"
        body = (item.get("body") or "")
        level = item.get("level") or "info"
        kind = item.get("kind") or "system"
        sent, errs = 0, []
        for name in ("serverchanKey", "barkUrl", "wecomWebhook", "dingtalkWebhook", "webhookUrl", "telegramBotToken"):
            val = (p.get(name) or "").strip() if isinstance(p.get(name), str) else p.get(name)
            if not val:
                continue
            try:
                st = 0
                if name == "serverchanKey":
                    form = urllib.parse.urlencode({"title": title[:100], "desp": (body or title)[:1800]}).encode("utf-8")
                    st = _http_post("https://sctapi.ftqq.com/" + str(val) + ".send", form,
                                    {"Content-Type": "application/x-www-form-urlencoded"})
                elif name == "barkUrl":
                    st = _http_post(str(val).rstrip("/"), json.dumps(
                        {"title": title, "body": body or title, "group": "MarvisFusion", "level": "timeSensitive" if level == "error" else "active"},
                        ensure_ascii=False).encode("utf-8"), {"Content-Type": "application/json; charset=utf-8"})
                elif name == "wecomWebhook":
                    st = _http_post(str(val), json.dumps({"msgtype": "markdown", "markdown": {
                        "content": f"**{title}**\n> 级别：{level} · 类型：{kind}\n\n{body}"}}, ensure_ascii=False).encode("utf-8"),
                                    {"Content-Type": "application/json; charset=utf-8"})
                elif name == "dingtalkWebhook":
                    st = _http_post(str(val), json.dumps({"msgtype": "text", "text": {"content": f"{title}\n{body}"}},
                                                         ensure_ascii=False).encode("utf-8"),
                                    {"Content-Type": "application/json; charset=utf-8"})
                elif name == "webhookUrl":
                    st = _http_post(str(val), json.dumps({"title": title, "body": body, "level": level, "kind": kind,
                                                          "ts": item.get("ts")}, ensure_ascii=False).encode("utf-8"),
                                    {"Content-Type": "application/json; charset=utf-8"})
                elif name == "telegramBotToken" and p.get("telegramChatId"):
                    tg_url = "https://api.telegram.org/bot" + str(val) + "/sendMessage"
                    st = _http_post(tg_url, json.dumps({"chat_id": p.get("telegramChatId"), "text": f"{title}\n{body}"},
                                                       ensure_ascii=False).encode("utf-8"),
                                    {"Content-Type": "application/json; charset=utf-8"})
                if st and 200 <= int(st) < 300:
                    sent += 1
                else:
                    errs.append(f"{name}:HTTP {st}")
            except Exception as e:
                errs.append(f"{name}:{type(e).__name__}")
        with self.lock:
            self.push_stats["sent"] += sent
            if errs:
                self.push_stats["failed"] += len(errs)
                self.push_stats["lastErr"] = "; ".join(errs)[:160]
            self.push_stats["lastAt"] = int(time.time() * 1000)
        return {"sent": sent, "errors": errs}

    def push_sync_test(self):
        """测试远程推送（无视级别与总开关，使用已保存的通道）。"""
        item = {"title": "远程推送测试：通道正常", "body": "这条消息来自 Marvis Fusion 通知中心（v2.7.5 远程推送）。",
                "level": "info", "kind": "system", "ts": int(time.time() * 1000)}
        getter = self.push_cfg_getter
        cfg = getter() if callable(getter) else None
        p = (cfg or {}).get("push") if isinstance(cfg, dict) else None
        if not isinstance(p, dict):
            return {"sent": 0, "errors": ["未配置 push"]}
        snapshot = {k: p.get(k) for k in PUSH_SECRET_FIELDS if p.get(k)}
        if not snapshot:
            return {"sent": 0, "errors": ["未填写任何推送通道"]}
        return self._send_remote(item, snapshot, force=True)

    def mark_read(self, ids=None):
        with self.lock:
            n = 0
            for it in self.items:
                if (not ids or it.get("id") in ids) and not it.get("read"):
                    it["read"] = True
                    n += 1
            self._dirty = True
        self._schedule_save()
        return n

    def clear(self):
        with self.lock:
            self.items = []
            self._dirty = True
        self._schedule_save()

    def snapshot(self, limit=60):
        with self.lock:
            items = list(self.items)[-max(1, int(limit)):][::-1]
            unread = sum(1 for x in items if not x.get("read"))
            return {"ok": True, "items": items, "unread": unread, "total": len(self.items),
                    "since": self._since}

    def save_now(self):
        with self.lock:
            if self._save_timer is not None:
                try:
                    self._save_timer.cancel()
                except Exception:
                    pass
                self._save_timer = None
        self._save_now()

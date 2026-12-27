#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""请求统计与观测引擎（v2.5，纯标准库）。

记录每一次 /v1 请求的 模型 / 车道 / 成功失败 / 首字延迟 / 总耗时 / token 用量 / 回退轨迹，
提供聚合快照（成功率、P50/P95 首字、按模型与按车道排行、最近错误），并防抖落盘到
data/usage-stats.json，重启后仍保留累计统计。
"""
import json
import os
import threading
import time
from collections import deque


def _blank_totals():
    return {"requests": 0, "ok": 0, "err": 0, "stream": 0, "fallback": 0,
            "tokensIn": 0, "tokensOut": 0, "msSum": 0, "firstCount": 0, "firstSum": 0}


def _blank_bucket():
    return {"count": 0, "ok": 0, "err": 0, "msSum": 0, "firstCount": 0, "firstSum": 0,
            "tokensIn": 0, "tokensOut": 0, "lastTs": 0, "lastStatus": 0, "lastErr": ""}


def _int(v):
    try:
        return max(0, int(v or 0))
    except Exception:
        return 0


class StatsTracker:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.recent = deque(maxlen=300)
        self.firsts = deque(maxlen=600)
        self.errors = deque(maxlen=40)
        self.since = time.strftime("%Y-%m-%d")
        self.totals = _blank_totals()
        self.models = {}
        self.lanes = {}
        self._save_timer = None
        self._dirty = False
        self._load()

    # ---------------- 持久化 ----------------
    def _load(self):
        try:
            if not os.path.exists(self.path):
                return
            with open(self.path, encoding="utf-8") as f:
                j = json.load(f)
            if not isinstance(j, dict):
                return
            with self.lock:
                t = j.get("totals") or {}
                for k in self.totals:
                    self.totals[k] = _int(t.get(k))
                self.models = j.get("models") if isinstance(j.get("models"), dict) else {}
                self.lanes = j.get("lanes") if isinstance(j.get("lanes"), dict) else {}
                self.since = str(j.get("since") or self.since)
                for e in (j.get("recent") or [])[-300:]:
                    if isinstance(e, dict):
                        self.recent.append(e)
                for e in (j.get("errors") or [])[-40:]:
                    if isinstance(e, dict):
                        self.errors.append(e)
                for e in self.recent:
                    fm = _int(e.get("firstMs"))
                    if fm > 0:
                        self.firsts.append(fm)
        except Exception:
            pass

    def _schedule_save(self):
        if self._save_timer is not None:
            return
        t = threading.Timer(2.0, self._save_timer_fn)
        t.daemon = True
        self._save_timer = t
        t.start()

    def _save_timer_fn(self):
        with self.lock:
            self._save_timer = None
            if not self._dirty:
                return
        self.save_now()

    def save_now(self):
        with self.lock:
            data = {
                "since": self.since,
                "savedAt": int(time.time() * 1000),
                "totals": dict(self.totals),
                "models": self.models,
                "lanes": self.lanes,
                "errors": list(self.errors),
                "recent": list(self.recent)[-80:],
            }
            self._dirty = False
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self.path)
        except Exception:
            pass

    # ---------------- 写入 ----------------
    def record(self, model="", used="", lane="", ok=True, status=0, ms=0, first_ms=0,
               stream=False, tokens_in=0, tokens_out=0, err="", fallback_from="", source="API"):
        now = int(time.time() * 1000)
        rec = {
            "ts": now, "clock": time.strftime("%H:%M:%S", time.localtime(now / 1000.0)),
            "model": str(model or ""), "used": str(used or model or ""), "lane": str(lane or ""),
            "ok": bool(ok), "status": _int(status), "ms": _int(ms), "firstMs": _int(first_ms),
            "stream": bool(stream), "tokensIn": _int(tokens_in), "tokensOut": _int(tokens_out),
            "err": str(err or "")[:200], "fallbackFrom": str(fallback_from or ""), "source": str(source or "API"),
        }
        with self.lock:
            self.recent.append(rec)
            t = self.totals
            t["requests"] += 1
            t["ok" if ok else "err"] += 1
            if stream:
                t["stream"] += 1
            if fallback_from:
                t["fallback"] += 1
            t["tokensIn"] += rec["tokensIn"]
            t["tokensOut"] += rec["tokensOut"]
            t["msSum"] += rec["ms"]
            if rec["firstMs"] > 0:
                t["firstCount"] += 1
                t["firstSum"] += rec["firstMs"]
                self.firsts.append(rec["firstMs"])
            for bucket_name, key in (("models", rec["used"] or rec["model"]), ("lanes", rec["lane"] or "unknown")):
                table = self.models if bucket_name == "models" else self.lanes
                b = table.get(key)
                if not isinstance(b, dict):
                    b = _blank_bucket()
                    table[key] = b
                b["count"] = _int(b.get("count")) + 1
                b["ok" if ok else "err"] = _int(b.get("ok" if ok else "err")) + 1
                b["msSum"] = _int(b.get("msSum")) + rec["ms"]
                if rec["firstMs"] > 0:
                    b["firstCount"] = _int(b.get("firstCount")) + 1
                    b["firstSum"] = _int(b.get("firstSum")) + rec["firstMs"]
                b["tokensIn"] = _int(b.get("tokensIn")) + rec["tokensIn"]
                b["tokensOut"] = _int(b.get("tokensOut")) + rec["tokensOut"]
                b["lastTs"] = now
                b["lastStatus"] = rec["status"]
                if rec["err"]:
                    b["lastErr"] = rec["err"][:160]
            if not ok:
                self.errors.append({"ts": now, "clock": rec["clock"], "model": rec["used"] or rec["model"],
                                    "lane": rec["lane"], "status": rec["status"], "err": rec["err"][:160]})
            self._dirty = True
        self._schedule_save()

    def reset(self):
        with self.lock:
            self.totals = _blank_totals()
            self.models = {}
            self.lanes = {}
            self.recent.clear()
            self.errors.clear()
            self.firsts.clear()
            self.since = time.strftime("%Y-%m-%d")
            self._dirty = True
        self.save_now()

    # ---------------- 查询 ----------------
    def _pct(self, arr, q):
        if not arr:
            return 0
        s = sorted(arr)
        idx = min(len(s) - 1, max(0, int(round((len(s) - 1) * q))))
        return s[idx]

    def _public_bucket(self, name, b):
        cnt = _int(b.get("count"))
        ok = _int(b.get("ok"))
        fc = _int(b.get("firstCount"))
        return {
            "name": name, "count": cnt, "ok": ok, "err": _int(b.get("err")),
            "successRate": round(ok * 100.0 / cnt, 1) if cnt else 0,
            "avgMs": round(_int(b.get("msSum")) / cnt) if cnt else 0,
            "avgFirstMs": round(_int(b.get("firstSum")) / fc) if fc else 0,
            "tokensIn": _int(b.get("tokensIn")), "tokensOut": _int(b.get("tokensOut")),
            "lastTs": _int(b.get("lastTs")), "lastStatus": _int(b.get("lastStatus")),
            "lastErr": str(b.get("lastErr") or ""),
        }

    def snapshot(self, breakers=None, limit=15):
        with self.lock:
            t = dict(self.totals)
            reqs = t["requests"]
            fm = list(self.firsts)
            recent = [dict(x) for x in list(self.recent)[-50:]]
            errs = [dict(x) for x in list(self.errors)[-20:]]
            models = sorted((self._public_bucket(k, v) for k, v in self.models.items()),
                            key=lambda x: (-x["count"], x["name"]))[:limit]
            lanes = sorted((self._public_bucket(k, v) for k, v in self.lanes.items()),
                           key=lambda x: (-x["count"], x["name"]))
            return {
                "ok": True, "since": self.since, "day": time.strftime("%Y-%m-%d"),
                "totals": {
                    "requests": reqs, "ok": t["ok"], "err": t["err"], "stream": t["stream"],
                    "fallback": t["fallback"], "tokensIn": t["tokensIn"], "tokensOut": t["tokensOut"],
                    "successRate": round(t["ok"] * 100.0 / reqs, 1) if reqs else 100.0,
                    "avgMs": round(t["msSum"] / reqs) if reqs else 0,
                    "avgFirstMs": round(t["firstSum"] / t["firstCount"]) if t["firstCount"] else 0,
                },
                "latency": {
                    "count": len(fm), "p50": self._pct(fm, 0.5), "p95": self._pct(fm, 0.95),
                    "min": min(fm) if fm else 0, "max": max(fm) if fm else 0,
                    "avg": round(sum(fm) / len(fm)) if fm else 0,
                },
                "models": models, "lanes": lanes, "errors": errs, "recent": recent,
                "breakers": breakers or [],
            }

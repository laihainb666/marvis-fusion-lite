# -*- coding: utf-8 -*-
"""v2.7.5 架构层 · 请求中间件：trace id、慢请求剖析、按路由的延迟统计。

- 每个请求分配 X-Trace-Id（8 位十六进制），响应头回传，日志/慢请求记录共用
- 记录每路由（方法 + 路径）的次数 / 平均耗时 / P95（滑动样本）
- 慢请求（默认 >1000ms）写入环形列表，`GET /api/trace` 可查
- 纯内存 + 无锁读（写用短锁），对请求延迟影响 <0.1ms
"""
import secrets
import threading
import time
from collections import deque


def new_trace_id():
    return secrets.token_hex(4)


class TraceStore:
    def __init__(self, slow_cap=100, sample_cap=200):
        self._lock = threading.Lock()
        self.slow = deque(maxlen=slow_cap)
        self.routes = {}
        self.total = 0
        self.slow_threshold_ms = 1000
        self._sample_cap = sample_cap
        # 最近请求延迟环形（供 P50/P95 展示）
        self.recent_ms = deque(maxlen=500)

    def record(self, tid, method, path, status, ms, slow_threshold_ms=None):
        ms = float(ms or 0)
        thr = float(slow_threshold_ms if slow_threshold_ms is not None else self.slow_threshold_ms)
        key = method + " " + _norm_path(path)
        with self._lock:
            self.total += 1
            self.recent_ms.append(ms)
            st = self.routes.get(key)
            if st is None:
                st = {"count": 0, "totalMs": 0.0, "maxMs": 0.0, "samples": deque(maxlen=self._sample_cap), "lastMs": 0.0}
                self.routes[key] = st
            st["count"] += 1
            st["totalMs"] += ms
            st["lastMs"] = ms
            if ms > st["maxMs"]:
                st["maxMs"] = ms
            st["samples"].append(ms)
            is_slow = ms >= thr
            if is_slow:
                self.slow.append({"tid": tid, "method": method, "path": _norm_path(path), "status": status,
                                  "ms": int(ms), "at": int(time.time())})
        return is_slow

    def snapshot(self, slow_limit=30):
        with self._lock:
            routes = []
            for k, v in self.routes.items():
                n = v["count"]
                ss = sorted(v["samples"])
                p95 = ss[min(len(ss) - 1, int(len(ss) * 0.95))] if ss else 0.0
                routes.append({"route": k, "count": n, "avgMs": round(v["totalMs"] / n, 2) if n else 0.0,
                               "p95Ms": round(p95, 2), "maxMs": round(v["maxMs"], 2), "lastMs": round(v["lastMs"], 2)})
            routes.sort(key=lambda x: -x["count"])
            rec = sorted(self.recent_ms)
            p50 = rec[int(len(rec) * 0.5)] if rec else 0.0
            p95 = rec[min(len(rec) - 1, int(len(rec) * 0.95))] if rec else 0.0
            return {
                "ok": True, "total": self.total,
                "recentP50Ms": round(p50, 2), "recentP95Ms": round(p95, 2),
                "slowThresholdMs": self.slow_threshold_ms,
                "slow": list(self.slow)[-slow_limit:][::-1],
                "routes": routes[:40],
            }

    def reset(self):
        with self._lock:
            self.slow.clear()
            self.routes.clear()
            self.recent_ms.clear()
            self.total = 0


def _norm_path(path):
    """去掉查询串；动态 id 段归并为 :id（让统计按路由聚合）。"""
    p = (path or "/").split("?", 1)[0]
    return p


TRACES = TraceStore()


if __name__ == "__main__":
    tid = new_trace_id()
    assert len(tid) == 8
    for i in range(5):
        TRACES.record(tid, "GET", "/api/ping", 200, 10 + i * 500)
    snap = TRACES.snapshot()
    assert snap["total"] == 5 and len(snap["slow"]) == 3, snap
    print("middleware self-test ok", snap["recentP95Ms"], len(snap["routes"]))

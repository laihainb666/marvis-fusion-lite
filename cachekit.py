# -*- coding: utf-8 -*-
"""v2.7.5 架构层 · 响应缓存（LRU+TTL）与并发同请求合并（SingleFlight）。

仅在 CFG["cacheKit"]["enabled"] = true 时启用（默认关闭，不改变默认语义）。
启用后，非流式 chat 请求：
  - 相同 (模型 + 请求体) 在 TTL 内直接命中缓存（仅对 temperature<=0.01 或未指定温度的「确定性」请求缓存）
  - 并发的相同请求只打上游一次，其余等待复用同一结果（SingleFlight）
"""
import hashlib
import json
import threading
import time
from collections import OrderedDict


def cache_key(model, chat_body):
    """稳定 key：去掉 stream 字段；只取影响输出的字段。"""
    key_fields = {k: chat_body.get(k) for k in ("messages", "tools", "tool_choice", "temperature", "top_p",
                                                "max_tokens", "max_completion_tokens", "system",
                                                "reasoning_effort", "response_format") if chat_body.get(k) is not None}
    raw = json.dumps([model, key_fields], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


class ResponseCache:
    def __init__(self, max_entries=200):
        self._lock = threading.Lock()
        self._data = OrderedDict()
        self._max = max_entries
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def get(self, key):
        now = time.time()
        with self._lock:
            ent = self._data.get(key)
            if not ent:
                self.misses += 1
                return None
            exp, val = ent
            if exp < now:
                self._data.pop(key, None)
                self.misses += 1
                return None
            self._data.move_to_end(key)
            self.hits += 1
            return val

    def put(self, key, value, ttl_sec=60):
        with self._lock:
            self._data[key] = (time.time() + max(1, int(ttl_sec)), value)
            self._data.move_to_end(key)
            while len(self._data) > self._max:
                self._data.popitem(last=False)
                self.evictions += 1

    def clear(self):
        with self._lock:
            self._data.clear()

    def stats(self):
        with self._lock:
            total = self.hits + self.misses
            return {"entries": len(self._data), "hits": self.hits, "misses": self.misses,
                    "evictions": self.evictions, "hitRate": round(self.hits / total, 3) if total else 0.0}


class _Waiter:
    __slots__ = ("event", "result", "error")

    def __init__(self):
        self.event = threading.Event()
        self.result = None
        self.error = None


class SingleFlight:
    """并发相同 key 只执行一次 fn，其余线程等待同一结果。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._inflight = {}
        self.coalesced = 0

    def do(self, key, fn):
        with self._lock:
            w = self._inflight.get(key)
            if w is not None:
                self.coalesced += 1
                leader = False
            else:
                w = _Waiter()
                self._inflight[key] = w
                leader = True
        if not leader:
            w.event.wait(timeout=120)
            if w.error is not None:
                raise w.error
            return w.result
        try:
            res = fn()
            w.result = res
            return res
        except BaseException as e:  # noqa: BLE001 - 透传给等待者
            w.error = e
            raise
        finally:
            with self._lock:
                self._inflight.pop(key, None)
            w.event.set()

    def stats(self):
        with self._lock:
            return {"inflight": len(self._inflight), "coalesced": self.coalesced}


RESP_CACHE = ResponseCache()
SINGLE_FLIGHT = SingleFlight()


def reset_all():
    RESP_CACHE.clear()
    RESP_CACHE.hits = 0
    RESP_CACHE.misses = 0
    SINGLE_FLIGHT.coalesced = 0


if __name__ == "__main__":
    k = cache_key("m", {"messages": [{"role": "user", "content": "hi"}], "stream": True})
    assert k == cache_key("m", {"messages": [{"role": "user", "content": "hi"}], "stream": False})
    RESP_CACHE.put(k, {"ok": 1}, 5)
    assert RESP_CACHE.get(k) == {"ok": 1}
    calls = []

    def _slow():
        calls.append(1)
        time.sleep(0.15)
        return 42

    res = []
    ts = [threading.Thread(target=lambda: res.append(SINGLE_FLIGHT.do("x", _slow))) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert res == [42, 42, 42, 42] and len(calls) == 1, (res, calls)
    print("cachekit self-test ok", RESP_CACHE.stats(), SINGLE_FLIGHT.stats())

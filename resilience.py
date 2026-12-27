# -*- coding: utf-8 -*-
"""v2.6 稳定性内核：特级防熔断 + 自适应并发闸门 + 滑动窗口限流。

1) CircuitBreaker（熔断器 v2）：
   - 连续失败达阈值 → 打开；指数退避冷却（base * backoff^(level-1)，封顶 maxCooldownMs）；
   - 冷却到期进入半开（half-open）：放行探测请求，成功立即闭合归零，失败则升级 level 并加倍冷却；
   - 支持总开关（breakerCfg.enabled=false 时永不熔断，即「特级防熔断」直通模式）；
   - 兼容旧函数式调用：is_open / fail / ok / reset / snapshot。
2) AdaptiveGate（自适应闸门）：
   - 进程内并发上限（默认 64，可按配置热调），超额排队等待，超时快速拒绝；
   - 自适应节流：上游回 429 时按 1.8 倍抬升请求间隔并逐步衰减回 0，防止把上游打出限流熔断；
3) SlidingRateLimiter：按 IP 的 60 秒滑动窗口限流（0 = 关闭）。
"""
import threading
import time
from collections import deque


class CircuitBreaker:
    def __init__(self, get_cfg):
        self._get_cfg = get_cfg
        self.lock = threading.Lock()
        self.items = {}

    # ---- 配置 ----
    def cfg(self):
        try:
            c = self._get_cfg() or {}
        except Exception:
            c = {}
        return {
            "enabled": bool(c.get("enabled", True)),
            "failThreshold": max(1, int(c.get("failThreshold", 3) or 3)),
            "cooldownMs": max(50, int(c.get("cooldownMs", 45000) or 45000)),
            "maxCooldownMs": max(100, int(c.get("maxCooldownMs", 600000) or 600000)),
            "backoff": float(c.get("backoff", 2.0) or 2.0),
        }

    # ---- 查询 ----
    def is_open(self, model):
        c = self.cfg()
        if not c["enabled"]:
            return False
        now = time.time() * 1000
        with self.lock:
            v = self.items.get(model)
            if not v:
                return False
            u = int(v.get("until") or 0)
            if u > now:
                return True
            # 冷却到期：半开放行（允许探测）；探测失败时 fail() 会升级 level 重新打开
            return False

    def state_of(self, model):
        now = time.time() * 1000
        with self.lock:
            v = self.items.get(model)
            if not v:
                return "closed"
            u = int(v.get("until") or 0)
            if u > now:
                return "open"
            if int(v.get("fails") or 0) > 0:
                return "half-open"
            return "closed"

    # ---- 状态迁移 ----
    def fail(self, model, err_text="", status=0):
        c = self.cfg()
        if not c["enabled"]:
            return None
        now = time.time() * 1000
        with self.lock:
            v = self.items.setdefault(model, {"fails": 0, "until": 0, "lastErr": "", "level": 0, "openedAt": 0, "totalOpens": 0})
            u = int(v.get("until") or 0)
            if u > now:
                # 已打开期间继续失败：只记录
                v["fails"] = int(v.get("fails") or 0) + 1
                v["lastErr"] = str(err_text or "")[:160]
                return None
            was_half = u > 0 and u <= now
            v["fails"] = int(v.get("fails") or 0) + 1
            v["lastErr"] = str(err_text or "")[:160]
            opened = False
            if was_half or v["fails"] >= c["failThreshold"]:
                lvl = int(v.get("level") or 0) + 1
                v["level"] = lvl
                cool = int(min(c["maxCooldownMs"], c["cooldownMs"] * (c["backoff"] ** max(0, lvl - 1))))
                v["until"] = int(now + cool)
                v["openedAt"] = int(now)
                v["fails"] = 1 if was_half else v["fails"]
                v["totalOpens"] = int(v.get("totalOpens") or 0) + 1
                opened = True
                v["lastCooldownMs"] = cool
            return opened

    def ok(self, model):
        with self.lock:
            v = self.items.get(model)
            if v and (v.get("fails") or v.get("until") or v.get("level")):
                v["fails"] = 0
                v["until"] = 0
                v["level"] = 0
                v["openedAt"] = 0

    def reset(self, model=None):
        with self.lock:
            if model:
                self.items.pop(model, None)
            else:
                self.items.clear()

    def snapshot(self):
        now = time.time() * 1000
        c = self.cfg()
        out = []
        with self.lock:
            for k, v in self.items.items():
                fails = int(v.get("fails") or 0)
                until = int(v.get("until") or 0)
                if fails <= 0 and until <= now:
                    continue
                opened = until > now
                state = "open" if opened else "half-open"
                cooldown = int(v.get("lastCooldownMs") or 0)
                out.append({
                    "model": k, "fails": fails, "until": until, "open": opened, "state": state,
                    "level": int(v.get("level") or 0), "cooldownMs": cooldown,
                    "retryInSec": max(0, int((until - now) / 1000)) if opened else 0,
                    "totalOpens": int(v.get("totalOpens") or 0),
                    "lastErr": str(v.get("lastErr") or "")[:140],
                    "enabled": c["enabled"],
                })
        return sorted(out, key=lambda x: (-int(x["open"]), -x["fails"], x["model"]))[:30]


class AdaptiveGate:
    def __init__(self, get_cfg):
        self._get_cfg = get_cfg
        self.cv = threading.Condition()
        self.active = 0
        self.peak = 0
        self.rejected = 0
        self.total = 0
        self.minGapMs = 0
        self.penalties = 0
        self.lastPenalty = 0
        self._next_ok = 0.0
        self._gap_lock = threading.Lock()

    def _cfg(self):
        try:
            c = self._get_cfg() or {}
        except Exception:
            c = {}
        return {
            "enabled": bool(c.get("enabled", True)),
            "maxConcurrent": int(c.get("maxConcurrent", 64) or 0),
            "adaptive": bool(c.get("adaptive", True)),
            "maxGapMs": int(c.get("maxGapMs", 2000) or 2000),
        }

    def acquire(self, timeout=15.0):
        c = self._cfg()
        if not c["enabled"]:
            return True
        deadline = time.time() + timeout
        with self.cv:
            while c["maxConcurrent"] > 0 and self.active >= c["maxConcurrent"]:
                rem = deadline - time.time()
                if rem <= 0:
                    self.rejected += 1
                    return False
                self.cv.wait(min(rem, 0.25))
            self.active += 1
            self.total += 1
            if self.active > self.peak:
                self.peak = self.active
        # 自适应节流（仅在 429 惩罚后 > 0 才生效）
        if c["adaptive"]:
            with self._gap_lock:
                gap = self.minGapMs
                wait = 0.0
                if gap > 0:
                    now = time.time()
                    wait = max(0.0, self._next_ok - now)
                    self._next_ok = max(now, self._next_ok) + gap / 1000.0
            if wait > 0:
                time.sleep(min(wait, 5.0))
        return True

    def release(self):
        with self.cv:
            self.active = max(0, self.active - 1)
            self.cv.notify()

    def on_rate_limited(self):
        c = self._cfg()
        if not c["adaptive"]:
            return
        with self._gap_lock:
            self.penalties += 1
            self.lastPenalty = int(time.time() * 1000)
            base = self.minGapMs if self.minGapMs > 0 else 100
            self.minGapMs = int(min(c["maxGapMs"], max(80, base * 1.8)))

    def on_success(self):
        with self._gap_lock:
            if self.minGapMs > 0:
                self.minGapMs = int(self.minGapMs * 0.9)
                if self.minGapMs < 40:
                    self.minGapMs = 0

    def reset(self):
        with self._gap_lock:
            self.minGapMs = 0
            self._next_ok = 0.0
        with self.cv:
            self.peak = self.active
            self.rejected = 0

    def snapshot(self):
        c = self._cfg()
        return {"enabled": c["enabled"], "maxConcurrent": c["maxConcurrent"], "adaptive": c["adaptive"],
                "active": self.active, "peak": self.peak, "total": self.total, "rejected": self.rejected,
                "minGapMs": self.minGapMs, "penalties": self.penalties, "lastPenalty": self.lastPenalty}


class SlidingRateLimiter:
    def __init__(self):
        self.lock = threading.Lock()
        self.hits = {}
        self.blocked = 0

    def allow(self, key, limit_per_min):
        try:
            limit = int(limit_per_min or 0)
        except Exception:
            limit = 0
        if limit <= 0:
            return True
        now = time.time()
        with self.lock:
            q = self.hits.get(key)
            if q is None:
                q = deque()
                self.hits[key] = q
            while q and now - q[0] > 60.0:
                q.popleft()
            if len(q) >= limit:
                self.blocked += 1
                return False
            q.append(now)
            if len(self.hits) > 4096:
                for k in list(self.hits.keys())[:512]:
                    if not self.hits[k]:
                        self.hits.pop(k, None)
            return True

    def reset(self):
        with self.lock:
            self.hits.clear()
            self.blocked = 0

    def snapshot(self):
        with self.lock:
            return {"blocked": self.blocked, "tracked": len(self.hits)}


if __name__ == "__main__":
    # 自测：失败 3 次打开 → 冷却到期半开 → 失败升级 level → 成功复位
    cfg = {"enabled": True, "failThreshold": 3, "cooldownMs": 100, "maxCooldownMs": 1000, "backoff": 2.0}
    cb = CircuitBreaker(lambda: cfg)
    for _ in range(3):
        cb.fail("m", "e")
    assert cb.is_open("m") and cb.snapshot()[0]["level"] == 1
    time.sleep(0.15)
    assert not cb.is_open("m") and cb.snapshot()[0]["state"] == "half-open"
    cb.fail("m", "e2")
    assert cb.is_open("m") and cb.snapshot()[0]["level"] == 2
    cfg["enabled"] = False
    assert not cb.is_open("m")
    cb.ok("m")
    assert cb.snapshot() == []
    print("resilience self-test OK")

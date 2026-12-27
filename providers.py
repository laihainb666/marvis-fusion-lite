# -*- coding: utf-8 -*-
"""v2.7.5 架构层 · Provider 注册表 + 模型别名（智能路由别名）。

Provider 注册表：把每条车道（marvis / wbp / ima / today / zcode / opencode / 渠道 / 自定义 / mock）
声明为统一的 Provider 描述（id / 名称 / 协议 / 说明），并实时汇总模型数、启用状态、熔断健康，
对外暴露 `GET /api/providers`，新建渠道只需加一条声明，不再散落各处硬编码。

模型别名：`fast` / `vision` / `long` / `thinking` / `best` / `mock` / `cheap`
→ 自动按模型清单 + 能力画像挑选最合适的具体模型（结果按模型指纹缓存 120s，零网络请求）
→ 客户端直接 `"model": "fast"` 即可；用户可在 CFG["aliases"] 里手动覆盖任意别名。
"""
import threading
import time

import capability

LANES = [
    ("marvis", "马维斯官方槽位", "chat", "本地签名直连马维斯上游（27 槽位，含 Hy4.1 Flash）"),
    ("wbp", "WorkBuddy / XDPOOL", "chat", "WorkBuddy(xdpool) 协议车道，账号池轮转"),
    ("ima", "IMA 反代", "chat", "腾讯 IMA 模型池（Cookie/Token 继承）"),
    ("today", "Today 原生", "chat", "Today 原生协议直连"),
    ("zcode", "ZCode / GLM", "chat", "ZCode Start Plan 额度池"),
    ("opencode", "OpenCode Free", "chat", "OpenCode 免费池"),
    ("unified", "统一渠道网关", "channel", "channels.json 里的各第三方 API（0.0.0.0:18489 同源渠道）"),
    ("custom", "自定义 API", "channel", "用户自建 custom-* 渠道"),
    ("mock", "内置模拟器", "local", "mock/* 本地模拟车道，零外网零额度（实验室/自检/演示用）"),
    ("group", "聚合分组", "virtual", "group/<id> 虚拟模型，按分组优先级自动回退"),
]

ALIAS_NAMES = ("fast", "cheap", "vision", "long", "thinking", "best", "mock")

_cache_lock = threading.Lock()
_auto_cache = {"key": None, "ts": 0.0, "map": {}}
_CACHE_TTL = 120.0


def _is_mock(mid):
    return str(mid).startswith("mock/")


def _alias_key(models):
    if not models:
        return (0, "", "", 0)
    ids = [m.get("id", "") for m in models]
    return (len(ids), ids[0], ids[-1], sum(len(x) for x in ids))


def _compute_auto(models):
    """按模型清单挑选各别名目标；离线启发式（capability.profile_model），零请求。"""
    real = [m for m in models if not _is_mock(m.get("id", ""))]
    pool = real or list(models)
    cand = []
    for m in pool:
        mid = m.get("id", "")
        if not mid:
            continue
        try:
            p = capability.profile_model(mid, m.get("displayName") or "")
        except Exception:
            continue
        cand.append((mid, p))
    out = {}

    def _pick(pred, sort_key):
        hits = [(mid, p) for mid, p in cand if pred(mid, p)]
        if not hits:
            return ""
        hits.sort(key=lambda x: sort_key(x[0], x[1]))
        return hits[0][0]

    speed_rank = {"极速": 0, "快": 1, "中": 2, "慢": 3}
    fast_hint = ("flash", "mini", "haiku", "lite", "turbo", "small", "instant", "nano")
    out["fast"] = _pick(
        lambda mid, p: p.get("tools") is True,
        lambda mid, p: (0 if any(h in mid.lower() for h in fast_hint) else 1,
                        speed_rank.get(p.get("speed"), 2), -int(p.get("agentScore") or 0)))
    out["cheap"] = out["fast"]
    out["vision"] = _pick(
        lambda mid, p: p.get("vision") is True and p.get("tools") is True,
        lambda mid, p: (-int(p.get("agentScore") or 0), speed_rank.get(p.get("speed"), 2)))
    out["long"] = _pick(
        lambda mid, p: p.get("longContext") is True,
        lambda mid, p: (-int(p.get("contextWindow") or 0), -int(p.get("agentScore") or 0)))
    out["thinking"] = _pick(
        lambda mid, p: p.get("thinking") is True and p.get("tools") is True,
        lambda mid, p: (-int(p.get("agentScore") or 0), speed_rank.get(p.get("speed"), 2)))
    out["best"] = _pick(
        lambda mid, p: p.get("tools") is True,
        lambda mid, p: (-int(p.get("agentScore") or 0), -int(p.get("contextWindow") or 0), speed_rank.get(p.get("speed"), 2)))
    out["mock"] = next((m.get("id") for m in models if m.get("id") == "mock/echo"), "mock/echo")
    return out


def auto_aliases(models):
    """返回自动别名映射（带 120s 缓存；models 变化即重算）。"""
    key = _alias_key(models)
    now = time.time()
    with _cache_lock:
        hit = _auto_cache
        if hit["key"] == key and (now - hit["ts"]) < _CACHE_TTL:
            return dict(hit["map"])
    m = _compute_auto(models)
    with _cache_lock:
        _auto_cache["key"] = key
        _auto_cache["ts"] = now
        _auto_cache["map"] = m
    return dict(m)


def resolve_alias(name, overrides, models):
    """把别名解析为具体模型 ID。返回 (target, source)。
    非别名/无可用目标时返回 (None, '')，调用方保持原模型不变。"""
    if not isinstance(name, str):
        return None, ""
    key = name.strip()
    if not key or "/" in key or not models:
        return None, ""
    if key not in ALIAS_NAMES:
        return None, ""
    ov = overrides if isinstance(overrides, dict) else {}
    if ov.get(key):
        return str(ov[key]), "user"
    auto = auto_aliases(models)
    t = auto.get(key)
    if t and t != key:
        return t, "auto"
    return None, ""


def build_registry(cfg, models):
    """汇总 Provider 注册表：每条车道 + 实时模型数、启用状态、模型 id 前缀示例。"""
    lanes_cfg = (cfg or {}).get("lanes") or {}
    by_lane = {}
    for m in models:
        ln = m.get("lane") or "?"
        by_lane.setdefault(ln, []).append(m.get("id"))
    out = []
    for pid, name, kind, desc in LANES:
        if pid == "group":
            ids = by_lane.get("group", [])
            enabled = len(ids) > 0
        elif pid in ("unified", "custom"):
            # 渠道车道是按 channelSlug 分散在 lane 字段里的，按 owned_by 是否以 custom- 划分
            if pid == "unified":
                ids = [m.get("id") for m in models if m.get("owned_by") not in ("marvis", "wbp", "ima", "today", "zcode", "opencode", "mock", "group")
                       and not str(m.get("owned_by", "")).startswith("custom-")]
            else:
                ids = [m.get("id") for m in models if str(m.get("owned_by", "")).startswith("custom-")]
            enabled = bool(lanes_cfg.get(pid, True))
        elif pid == "mock":
            ids = by_lane.get("mock", [])
            enabled = bool(cfg.get("mockLane", True))
        else:
            ids = by_lane.get(pid, [])
            enabled = bool(lanes_cfg.get(pid, pid == "marvis"))
        out.append({"id": pid, "name": name, "kind": kind, "desc": desc, "enabled": enabled,
                    "modelCount": len(ids), "sampleModels": ids[:6]})
    return out


if __name__ == "__main__":
    fake = [{"id": "marvis/hy4.1-flash", "displayName": ""}, {"id": "claude-sonnet-4-5", "displayName": ""},
            {"id": "marvis/deepseek-v4.1-flash-external", "displayName": ""}, {"id": "mock/echo", "displayName": ""},
            {"id": "gemini-3-pro", "displayName": ""}, {"id": "kimi-k2", "displayName": ""}]
    am = auto_aliases(fake)
    print("auto aliases:", am)
    assert am["fast"] and am["vision"] and am["long"] and am["best"] and am["mock"] == "mock/echo"
    assert resolve_alias("fast", {}, fake)[0] == am["fast"]
    assert resolve_alias("vision", {"vision": "kimi-k2"}, fake) == ("kimi-k2", "user")
    assert resolve_alias("marvis/hy4", {}, fake) == (None, "")
    print("providers self-test ok")

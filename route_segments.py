# -*- coding: utf-8 -*-
"""v2.7.5 分段路由引擎（Segment Router）。

把请求按「段」识别并改写目标模型，再交给别名解析 / 渠道分发：
  · 模型段：prefix（前缀）/ glob（通配，如 *flash*、claude-*、gpt-*）
  · 内容段：keyword（最近一条用户消息包含关键词，支持字符串或数组）
  · 规模段：minChars（提示词字符数 ≥ N → 长上下文档）、minMessages（历史条数 ≥ N，多轮 Agent 档）
  · 模态段：hasImage（带图片 → 视觉档）

规则按列表顺序命中第一条（match 内多条件为 AND；空条件忽略）。
target 是有序候选链（可写模型 ID 或别名 fast/vision/long/thinking/best/mock）：
  - failover  ：取第一个候选（配合网关回退链自动兜底）
  - roundrobin：候选轮流（无状态 RR 偏移，进程内计数）
  - weighted  ：按 weights 权重随机（确定性权重轮询，避免抖动）
默认总开关关闭（enabled=False），内置 4 条示例规则，零侵入；配置在 data/hub-config.json → CFG["routeSegments"]。
"""
import fnmatch
import threading
import time

_RR_LOCK = threading.Lock()
_RR_STATE = {}

DEFAULT_RULES = [
    {
        "id": "seg-long-context", "name": "长文段 → 长上下文/旗舰", "enabled": True,
        "match": {"minChars": 12000},
        "target": ["long", "best"], "strategy": "failover", "weights": [],
        "desc": "单条提示 ≥12000 字符：自动切长上下文模型（long 别名 → best）",
    },
    {
        "id": "seg-vision", "name": "图片段 → 视觉模型", "enabled": True,
        "match": {"hasImage": True},
        "target": ["vision"], "strategy": "failover", "weights": [],
        "desc": "消息里带 image_url / 图片块：自动切视觉模型（vision 别名）",
    },
    {
        "id": "seg-agent-multiturn", "name": "多轮 Agent 段 → 思考模型", "enabled": False,
        "match": {"minMessages": 12},
        "target": ["thinking", "best"], "strategy": "failover", "weights": [],
        "desc": "会话 ≥12 条消息（多轮工具调用）：切思考型模型",
    },
    {
        "id": "seg-flash-segment", "name": "Flash 段 → 极速通道", "enabled": False,
        "match": {"modelGlob": "*flash*"},
        "target": ["fast"], "strategy": "failover", "weights": [],
        "desc": "模型名含 flash：统一路由到 fast 别名（便于集中换极速模型）",
    },
]


def default_cfg():
    return {"enabled": False, "rules": [dict(r) for r in DEFAULT_RULES]}


def normalize(raw):
    """补齐缺失字段，过滤非法规则；不修改入参。"""
    if not isinstance(raw, dict):
        return default_cfg()
    out = {"enabled": bool(raw.get("enabled")), "rules": []}
    for r in (raw.get("rules") or []):
        if not isinstance(r, dict):
            continue
        rid = str(r.get("id") or ("seg-" + str(len(out["rules"]) + 1)))
        m = r.get("match") if isinstance(r.get("match"), dict) else {}
        tgt = [str(x).strip() for x in (r.get("target") or []) if str(x).strip()]
        strat = str(r.get("strategy") or "failover").lower()
        if strat not in ("failover", "roundrobin", "weighted"):
            strat = "failover"
        weights = []
        for w in (r.get("weights") or []):
            try:
                weights.append(max(0.0, float(w)))
            except Exception:
                weights.append(1.0)
        out["rules"].append({
            "id": rid, "name": str(r.get("name") or rid), "enabled": bool(r.get("enabled", True)),
            "match": {
                "modelPrefix": str(m.get("modelPrefix") or "").strip(),
                "modelGlob": str(m.get("modelGlob") or "").strip(),
                "keyword": m.get("keyword") if isinstance(m.get("keyword"), list) else str(m.get("keyword") or "").strip(),
                "minChars": int(m.get("minChars") or 0) if str(m.get("minChars") or 0).isdigit() else 0,
                "minMessages": int(m.get("minMessages") or 0) if str(m.get("minMessages") or 0).isdigit() else 0,
                "hasImage": bool(m.get("hasImage")),
            },
            "target": tgt, "strategy": strat, "weights": weights,
            "desc": str(r.get("desc") or ""),
        })
    return out


def _content_text(content):
    """把 OpenAI 风格的 content（字符串或分段数组）压平成纯文本；返回 (text, has_image)。"""
    if isinstance(content, str):
        return content, False
    if not isinstance(content, list):
        return "", False
    parts, img = [], False
    for p in content:
        if isinstance(p, str):
            parts.append(p)
        elif isinstance(p, dict):
            if p.get("type") in ("image_url", "image", "input_image"):
                img = True
            elif isinstance(p.get("text"), str):
                parts.append(p["text"])
    return "\n".join(parts), img


def message_stats(chat_body):
    """统计：消息数 / 最近用户消息文本 / 总字符数 / 是否含图片。"""
    msgs = chat_body.get("messages") if isinstance(chat_body, dict) else None
    if not isinstance(msgs, list):
        return {"n": 0, "chars": 0, "hasImage": False, "lastUser": ""}
    n, total, img, last_user = 0, 0, False, ""
    for m in msgs:
        if not isinstance(m, dict):
            continue
        n += 1
        txt, im = _content_text(m.get("content"))
        total += len(txt)
        if im or (isinstance(m.get("content"), list) and any(isinstance(p, dict) and p.get("type") in ("image_url", "image", "input_image") for p in m["content"])):
            img = True
        if m.get("role") == "user":
            last_user = txt or last_user
    return {"n": n, "chars": total, "hasImage": img, "lastUser": last_user}


def _match_rule(rule, model, stats):
    m = rule.get("match") or {}
    if m.get("modelPrefix") and not str(model).startswith(m["modelPrefix"]):
        return False
    if m.get("modelGlob") and not fnmatch.fnmatch(str(model).lower(), m["modelGlob"].lower()):
        return False
    kws = m.get("keyword")
    if kws:
        if isinstance(kws, str):
            kws = [kws]
        hay = (stats.get("lastUser") or "").lower()
        if not any(str(k).lower() in hay for k in kws if str(k).strip()):
            return False
    if m.get("minChars") and int(stats.get("chars") or 0) < int(m["minChars"]):
        return False
    if m.get("minMessages") and int(stats.get("n") or 0) < int(m["minMessages"]):
        return False
    if m.get("hasImage") and not stats.get("hasImage"):
        return False
    # 至少命中一个有效条件，避免空 match 吞掉所有请求
    return any([m.get("modelPrefix"), m.get("modelGlob"), kws, m.get("minChars"), m.get("minMessages"), m.get("hasImage")])


def _pick(rule, key):
    tgt = rule.get("target") or []
    if not tgt:
        return None
    strat = rule.get("strategy") or "failover"
    if strat == "failover" or len(tgt) == 1:
        return tgt[0]
    with _RR_LOCK:
        st = _RR_STATE.setdefault(rule.get("id") or "anon", {"n": 0})
        n = st["n"]
        st["n"] = (n + 1) % 1000003
    if strat == "roundrobin":
        return tgt[n % len(tgt)]
    # weighted：按权重展开成环，权重 0 跳过
    ws = list(rule.get("weights") or [])
    ws = (ws + [1.0] * len(tgt))[:len(tgt)]
    ring = []
    for t, w in zip(tgt, ws):
        ring.extend([t] * max(0, int(round(float(w) * 10))))
    if not ring:
        return tgt[0]
    return ring[n % len(ring)]


def resolve(model, chat_body, cfg=None):
    """返回 None 或 {"original","target","ruleId","ruleName","strategy","candidates"}。"""
    c = normalize(cfg) if cfg is not None else default_cfg()
    if not c.get("enabled"):
        return None
    stats = message_stats(chat_body)
    for rule in c["rules"]:
        if not rule.get("enabled"):
            continue
        if _match_rule(rule, model, stats):
            target = _pick(rule, model + ":" + str(stats.get("n")))
            if not target:
                continue
            return {"original": model, "target": target, "ruleId": rule["id"], "ruleName": rule["name"],
                    "strategy": rule["strategy"], "candidates": list(rule.get("target") or [])}
    return None


def public_cfg(cfg):
    c = normalize(cfg)
    c["note"] = "分段路由：按模型段/内容段/规模段/模态段匹配第一条启用规则，target 支持模型 ID 或别名（fast/vision/long/thinking/best/mock）"
    return c


if __name__ == "__main__":
    cfg = {"enabled": True, "rules": [
        {"id": "r1", "name": "long", "match": {"minChars": 50}, "target": ["long", "best"]},
        {"id": "r2", "name": "img", "match": {"hasImage": True}, "target": ["vision"]},
        {"id": "r3", "name": "kw", "match": {"keyword": ["深度"], "modelPrefix": "x/"}, "target": ["m1", "m2"], "strategy": "roundrobin"},
    ]}
    body_long = {"messages": [{"role": "user", "content": "字" * 60}]}
    r = resolve("any", body_long, cfg)
    assert r and r["target"] == "long", r
    body_img = {"messages": [{"role": "user", "content": [{"type": "text", "text": "看图"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,xx"}}]}]}
    r = resolve("any", body_img, cfg)
    assert r and r["target"] == "vision", r
    body_kw = {"messages": [{"role": "user", "content": "请深度分析"}]}
    a = resolve("x/m", body_kw, cfg)["target"]
    body_kw["messages"][0]["content"] = "请深度分析2"
    b = resolve("x/m", body_kw, cfg)["target"]
    assert {a, b} == {"m1", "m2"}, (a, b)
    assert resolve("any", {"messages": [{"role": "user", "content": "hi"}]}, cfg) is None
    assert resolve("any", body_long, {"enabled": False, "rules": cfg["rules"]}) is None
    print("route_segments self-test ok")

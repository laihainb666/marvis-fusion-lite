# -*- coding: utf-8 -*-
"""v2.6 模型能力画像引擎（离线启发式，零网络请求）。

用户要求「一秒测出模型到底有没有视觉/工具/思考能力，但不用真的发请求」，
因此这里不做任何上游探测，而是基于模型 ID / 家族命名 / 上游目录约定 + 已知公开规格
做规则推断，输出：视觉、工具调用、深度思考、流式、JSON、长上下文、上下文窗口、
最大输出、速度档、Agent 就绪度评分、置信度与推断依据（basis）。

置信度含义：
  0.90~0.99  命名精确命中已知家族且规格明确
  0.70~0.89  家族命中但版本能力需确认（如思考开关、视觉版本）
  0.40~0.69  仅按命名关键词/通用基线推断，仅供参考
"""
import re

# 字段：family, vision, tools, thinking, context, maxOut, speed(1极速/2快/3中/4慢), jsonMode, pattern
# speed: 1 极速(<1s) 2 快 3 中 4 慢（推理型）
_KNOWN = [
    # ---- 马维斯/混元 ----
    ("混元 Hy4", r"hy4\.1|hy4-1|hy4|hunyuan", dict(vision=False, tools=True, thinking=True, context=128000, maxOut=8192, speed=2, jsonMode=True), 0.93, "马维斯官方槽位（Hy4 系列：支持工具调用与思考强度 low/high/max）"),
    ("混元 Vision", r"hunyuan-vision|hunyuan-t1|hunyuan-turbos-vision|hunyuan-large-vision", dict(vision=True, tools=True, thinking=False, context=128000, maxOut=4096, speed=2, jsonMode=True), 0.85, "混元视觉命名"),
    # ---- DeepSeek ----
    ("DeepSeek V4 推理", r"deepseek-v4(?!.*flash)|deepseek-v4\.1(?!.*flash)|deepseek-r1|deepseek-reasoner|deepseek-v3\.2|deepseek-v3\.1", dict(vision=False, tools=True, thinking=True, context=128000, maxOut=16384, speed=3, jsonMode=True), 0.9, "DeepSeek 推理系列（R1/V3.2/V4）：思考链 + 工具调用"),
    ("DeepSeek Flash", r"deepseek-v4(\.1)?-flash|deepseek-v4-flash|deepseek-chat|deepseek-v3(?!\.)", dict(vision=False, tools=True, thinking=False, context=128000, maxOut=8192, speed=1, jsonMode=True), 0.9, "DeepSeek 非推理/Flash 系列：极速出字，工具友好"),
    # ---- Claude ----
    ("Claude Opus", r"claude.*(opus|4-6|4\.6)|claude-opus|opus-4", dict(vision=True, tools=True, thinking=True, context=200000, maxOut=32000, speed=3, jsonMode=True), 0.94, "Claude Opus 4.x：原生视觉 + 扩展思考 + 工具"),
    ("Claude Sonnet", r"claude.*(sonnet|4-5|4\.5)|claude-sonnet|sonnet-4", dict(vision=True, tools=True, thinking=True, context=200000, maxOut=32000, speed=2, jsonMode=True), 0.92, "Claude Sonnet 4.x：原生视觉 + 扩展思考 + 工具"),
    ("Claude Haiku", r"claude.*haiku|haiku-", dict(vision=True, tools=True, thinking=False, context=200000, maxOut=16000, speed=1, jsonMode=True), 0.88, "Claude Haiku：轻量高并发"),
    ("Claude 通用", r"claude", dict(vision=True, tools=True, thinking=True, context=200000, maxOut=16000, speed=2, jsonMode=True), 0.85, "Claude 家族默认：视觉+工具+思考"),
    # ---- OpenAI ----
    ("GPT-5", r"gpt-5|gpt5|gpt-6|gpt6|o5", dict(vision=True, tools=True, thinking=True, context=272000, maxOut=32768, speed=3, jsonMode=True), 0.9, "GPT-5 系：推理 + 视觉 + 并行工具调用"),
    ("o 系列推理", r"(^|[/\-_])o[134](-pro|-mini|-high|-low)?($|[/\-_])|o3-mini|o4-mini|o1-(mini|pro)|o3-pro", dict(vision=True, tools=True, thinking=True, context=200000, maxOut=65536, speed=4, jsonMode=True), 0.88, "OpenAI o 系列：深度推理，首字偏慢"),
    ("GPT-4o / 4.1", r"gpt-4o|gpt-4\.1|gpt-4\.5|chatgpt-4o", dict(vision=True, tools=True, thinking=False, context=128000, maxOut=16384, speed=2, jsonMode=True), 0.92, "GPT-4o/4.1：原生多模态 + 工具"),
    ("GPT-4 经典", r"gpt-4(?!o|\.1|\.5)|gpt-3\.5|gpt-35", dict(vision=False, tools=True, thinking=False, context=128000 if "gpt-4" in "" else 8192, maxOut=4096, speed=2, jsonMode=True), 0.8, "GPT-4 经典系列"),
    ("GPT OSS / 开源", r"gpt-oss|gpt-oss-120b|gpt-oss-20b", dict(vision=False, tools=True, thinking=True, context=131072, maxOut=32768, speed=2, jsonMode=True), 0.85, "OpenAI 开源权重模型"),
    # ---- Gemini / Google ----
    ("Gemini Pro/Flash", r"gemini.*(pro|ultra|flash)|gemini-2|gemini-3|gemini-1\.5", dict(vision=True, tools=True, thinking=True, context=1000000, maxOut=65536, speed=2, jsonMode=True), 0.9, "Gemini 2.x/3.x：百万上下文 + 原生多模态 + 思考"),
    ("Gemma", r"gemma", dict(vision=False, tools=True, thinking=False, context=128000, maxOut=8192, speed=2, jsonMode=True), 0.75, "Gemma 开源系列"),
    # ---- 阿里 ----
    ("Qwen VL 视觉", r"qwen.*(vl|omni|qvq)|qvq", dict(vision=True, tools=True, thinking=False, context=128000, maxOut=8192, speed=2, jsonMode=True), 0.9, "Qwen-VL/Omni/QVQ：视觉理解"),
    ("Qwen 推理", r"qwq|qwen.*(max|thinking|3\.5|3-235b)|qwen3(?!.*flash)|qwen-max", dict(vision=False, tools=True, thinking=True, context=128000, maxOut=16384, speed=3, jsonMode=True), 0.85, "Qwen 推理/Max 系：思考 + 工具"),
    ("Qwen Flash/Turbo", r"qwen.*(flash|turbo|plus)|qwen-3-.*flash|mimo", dict(vision=False, tools=True, thinking=False, context=128000, maxOut=8192, speed=1, jsonMode=True), 0.85, "Qwen 轻量系/MiMo：极速"),
    ("Qwen 通用", r"qwen", dict(vision=False, tools=True, thinking=False, context=128000, maxOut=8192, speed=2, jsonMode=True), 0.78, "Qwen 家族默认"),
    # ---- 智谱/月之暗面/MiniMax/字节/百度/讯飞/阶跃/零一 ----
    ("GLM 视觉", r"glm-4v|glm-4\.5v|glm-5v|glm-4v-plus|glm-4v-flash", dict(vision=True, tools=True, thinking=False, context=128000, maxOut=8192, speed=2, jsonMode=True), 0.9, "GLM-V 视觉系"),
    ("GLM Flash", r"glm-.*flash|glm-4-flash", dict(vision=False, tools=True, thinking=False, context=128000, maxOut=8192, speed=1, jsonMode=True), 0.85, "GLM Flash：极速通道"),
    ("GLM 5.x", r"glm-5|glm-4\.6|glm-4\.7|glm-4-plus|glm-4-air|glm-4-long|codegeex", dict(vision=False, tools=True, thinking=True, context=200000, maxOut=16384, speed=2, jsonMode=True), 0.88, "GLM 5.x/4.6+：思考 + 工具 + 长上下文"),
    ("Kimi K2", r"kimi|moonshot", dict(vision=False, tools=True, thinking=True, context=256000, maxOut=16384, speed=2, jsonMode=True), 0.86, "Kimi K2/K2.5：长上下文 + 工具编排"),
    ("MiniMax", r"minimax|abab|m2\.|m1-", dict(vision=False, tools=True, thinking=True, context=204800, maxOut=16384, speed=2, jsonMode=True), 0.8, "MiniMax 系列：长文本/工具"),
    ("豆包 Doubao", r"doubao|seed-1|seed-2|seed-oss|seedance|seedream", dict(vision=True, tools=True, thinking=True, context=256000, maxOut=16384, speed=2, jsonMode=True), 0.83, "字节豆包/Seed 系列：多模态 + 工具"),
    ("文心 ERNIE", r"ernie", dict(vision=False, tools=True, thinking=True, context=128000, maxOut=8192, speed=2, jsonMode=True), 0.8, "百度文心系列"),
    ("星火 Spark", r"spark|xinghuo", dict(vision=False, tools=True, thinking=False, context=128000, maxOut=8192, speed=2, jsonMode=True), 0.75, "讯飞星火系列"),
    ("阶跃 Step", r"(^|[/\-_])step-|stepfun|step-1|step-2|step-3", dict(vision=False, tools=True, thinking=True, context=128000, maxOut=8192, speed=2, jsonMode=True), 0.78, "阶跃星辰 Step 系列"),
    ("零一 Yi", r"(^|[/\-_])yi-|01-ai", dict(vision=False, tools=True, thinking=False, context=200000, maxOut=8192, speed=2, jsonMode=True), 0.75, "零一万物 Yi 系列"),
    # ---- xAI / Mistral / Meta / 其他 ----
    ("Grok", r"grok", dict(vision=True, tools=True, thinking=True, context=256000, maxOut=16384, speed=2, jsonMode=True), 0.86, "Grok 3/4 系：视觉 + 实时 + 工具"),
    ("Mistral / Pixtral", r"mistral|mixtral|codestral|pixtral|magistral|devstral", dict(vision=True, tools=True, thinking=False, context=128000, maxOut=16384, speed=2, jsonMode=True), 0.82, "Mistral 家族（Pixtral 具备视觉）"),
    ("Llama", r"llama|meta-llama", dict(vision=True, tools=True, thinking=True, context=131072, maxOut=8192, speed=2, jsonMode=True), 0.8, "Llama 3.3/4 系（4 系原生多模态）"),
    ("LLaVA / 视觉开源", r"llava|internvl|minicpm-v|moondream|glm-4v|vision", dict(vision=True, tools=False, thinking=False, context=32768, maxOut=4096, speed=2, jsonMode=False), 0.8, "视觉开源模型命名"),
    ("Command", r"command-r|command-a|cohere", dict(vision=False, tools=True, thinking=False, context=128000, maxOut=4096, speed=2, jsonMode=True), 0.8, "Cohere Command 系列"),
    ("Nova", r"amazon.*nova|nova-(pro|lite|micro|premier)", dict(vision=True, tools=True, thinking=True, context=300000, maxOut=10000, speed=2, jsonMode=True), 0.82, "Amazon Nova 系列"),
    ("Nemotron", r"nemotron", dict(vision=False, tools=True, thinking=True, context=131072, maxOut=16384, speed=2, jsonMode=True), 0.78, "NVIDIA Nemotron 系列"),
    ("Phi", r"(^|[/\-_])phi-?[34]", dict(vision=False, tools=True, thinking=False, context=128000, maxOut=4096, speed=2, jsonMode=True), 0.75, "微软 Phi 系列"),
    ("Big Pickle / GLM 免费池", r"big-pickle|bigpickle", dict(vision=False, tools=True, thinking=True, context=128000, maxOut=16384, speed=2, jsonMode=True), 0.7, "OpenCode 免费池模型命名（按 GLM 级能力推断）"),
    ("OpenCode 免费系", r"opencode|mimo-v2|deepseek-v4\.1-flash-free|flash-free", dict(vision=False, tools=True, thinking=False, context=128000, maxOut=8192, speed=1, jsonMode=True), 0.7, "OpenCode 免费通道模型"),
    ("GPT-OSS 兼容改名", r"gpt-6-astra|gpt-6", dict(vision=True, tools=True, thinking=True, context=256000, maxOut=32768, speed=3, jsonMode=True), 0.6, "第三方网关命名，按 GPT 高端推断，需实测确认"),
]

_VISION_HINT = re.compile(r"(vl|vision|4o|4\.1|omni|qvq|pixtral|llava|grok|gemini|claude|gpt-5|gpt-4o|doubao|nova|kimi.*vision|glm-4v|hunyuan.*vision|minicpm)", re.I)
_THINK_HINT = re.compile(r"(reason|think|r1|qwq|o[134]|deepseek-v4(?!.*flash)|glm-5|hy4|kimi|grok|step-3|seed-2|nemotron|magistral|qwen3)", re.I)
_LONG_HINT = re.compile(r"(claude|gemini|gpt|kimi|glm-5|minimax|doubao|grok|qwen|hy4|deepseek)", re.I)


def _norm(model_id):
    m = str(model_id or "").strip()
    m = re.sub(r"^(marvis|wbp|ima|zcode|today|opencode|group)/", "", m)
    if "__" in m:
        m = m.split("__", 1)[1]
    return m.strip()


def _provider_of(model_id):
    m = str(model_id or "")
    if m.startswith("marvis/"):
        return "马维斯（本地反代）"
    if m.startswith("wbp/"):
        return "XDPOOL·WorkBuddy"
    if m.startswith("ima/"):
        return "IMA"
    if m.startswith("today/"):
        return "Today"
    if m.startswith("zcode/"):
        return "ZCode"
    if m.startswith("opencode/"):
        return "OpenCode"
    if m.startswith("mock/"):
        return "本地模拟器"
    if "__" in m:
        return "渠道 " + m.split("__", 1)[0]
    return "未知来源"


def profile_model(model_id, label=""):
    """离线推断单个模型能力。永不发网络请求。"""
    raw = str(model_id or "")
    low = _norm(raw).lower()
    hint_src = (low + " " + str(label or "").lower()).strip()
    hit = None
    for fam, pat, attrs, conf, basis in _KNOWN:
        try:
            if re.search(pat, hint_src, re.I):
                hit = (fam, attrs, conf, basis)
                break
        except re.error:
            continue

    if raw.startswith("mock/"):
        _mk = low.split("/", 1)[1] if "/" in low else low
        vision = ("vision" in _mk) or ("image" in _mk)
        tools = ("tool" in _mk) or ("echo" in _mk) or ("agent" in _mk)
        thinking = "think" in _mk or "reason" in _mk
        return {
            "model": raw, "provider": "本地模拟器", "family": "模拟模型 " + _mk, "vision": vision,
            "tools": tools, "thinking": thinking, "stream": True, "jsonMode": True,
            "longContext": True, "contextWindow": 128000, "maxOutput": 8192,
            "speed": "极速", "modalities": ["text"] + (["image"] if vision else []),
            "agentScore": (30 if tools else 0) + (15 if vision else 0) + (20 if thinking else 0) + 20 + 10 + 5,
            "confidence": 0.99, "basis": "内置模拟器能力声明（mock 名称即规格）",
            "tags": ["#测试专用"], "source": "heuristic", "note": "不消耗任何额度",
        }

    if hit:
        fam, a, conf, basis = hit
    else:
        fam = "未知家族"
        vis = bool(_VISION_HINT.search(hint_src))
        thk = bool(_THINK_HINT.search(hint_src))
        lng = bool(_LONG_HINT.search(hint_src))
        a = dict(vision=vis, tools=True, thinking=thk, context=128000 if lng else 32768,
                 maxOut=8192 if lng else 4096, speed=2, jsonMode=True)
        conf = 0.52 if (vis or thk or lng) else 0.42
        basis = "未收录家族：按命名关键词（视觉/思考/长上下文）与通用 OpenAI 兼容基线推断，建议实测确认"

    vision = bool(a.get("vision"))
    tools = bool(a.get("tools", True))
    thinking = bool(a.get("thinking"))
    ctx = int(a.get("context") or 32768)
    max_out = int(a.get("maxOut") or 4096)
    spd_n = int(a.get("speed") or 2)
    speed_lbl = {1: "极速", 2: "快", 3: "中", 4: "慢"}.get(spd_n, "快")
    long_ctx = ctx >= 128000

    agent_score = 0
    agent_score += 30 if tools else 0
    agent_score += 20 if thinking else 0
    agent_score += 15 if vision else 0
    agent_score += 15 if long_ctx else 5
    agent_score += 10 if a.get("jsonMode", True) else 0
    agent_score += {1: 10, 2: 8, 3: 5, 4: 3}.get(spd_n, 8)

    tags = []
    if vision:
        tags.append("#视觉")
    if tools:
        tags.append("#工具")
    if thinking:
        tags.append("#思考")
    if long_ctx:
        tags.append("#长上下文")
    tags.append("#流式")
    if a.get("jsonMode", True):
        tags.append("#JSON")

    return {
        "model": raw, "provider": _provider_of(raw), "family": fam,
        "vision": vision, "tools": tools, "thinking": thinking, "stream": True,
        "jsonMode": bool(a.get("jsonMode", True)), "longContext": long_ctx,
        "contextWindow": ctx, "maxOutput": max_out, "speed": speed_lbl,
        "modalities": ["text"] + (["image"] if vision else []),
        "agentScore": int(agent_score),
        "confidence": round(float(conf), 2), "basis": basis,
        "tags": tags, "source": "heuristic",
    }


def profile_all(model_ids, t0=None):
    """批量画像；返回 (items, elapsed_ms)。"""
    import time
    _t = time.time()
    items = [profile_model(m) for m in model_ids]
    return items, int((time.time() - _t) * 1000)


if __name__ == "__main__":
    import sys
    ids = sys.argv[1:] or ["marvis/deepseek-v4.1-flash-external", "marvis/hy4.1-flash", "claude-sonnet-4-5", "gpt-5", "gemini-3-pro", "mock/toolchain"]
    items, ms = profile_all(ids)
    for it in items:
        print(f"{it['model']:38s} 视觉={int(it['vision'])} 工具={int(it['tools'])} 思考={int(it['thinking'])} 上下文={it['contextWindow']:>7d} Agent分={it['agentScore']:>3d} 置信={it['confidence']} [{it['family']}]")
    print("耗时", ms, "ms")

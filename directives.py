"""v2.8 会话指令层（Directive Center）：在请求进入引擎时解析并执行 /xxx 指令。

支持两种来源：
  1. 最后一条 user 消息开头的连续指令行（以 / 开头，每行一条）；遇到第一条非指令行即停止解析；
  2. 请求体顶层 "directives": ["/think high", "/jb bank-dan-13-zh"]（用后即从请求体移除）。

全部指令只影响「本次请求」（由 threading.local 传给管线/马维斯引擎），不改全局配置，可安全与
全局破甲开关、模型级设置、指纹伪装等并存——冲突时按以下优先级裁决：
  请求参数 < 单次指令（/think /temp /maxtok /jb /fp /sys） < 模型级配置 < 全局预设
  （其中 /think 与 /jb /fp 的语义就是「本次请求覆盖模型级与全局」，不写盘、不残留）。
"""

import json

# (命令, 别名, 参数示例, 说明, 是否本地应答, 分组)
COMMANDS = [
    ("help", ("?", "h"), "", "列出全部会话指令与热键", True, "帮助"),
    ("status", (), "", "显示引擎 / 统计 / 模型数量快照", True, "帮助"),
    ("presets", ("jb-list", "fp-list"), "[jailbreak|fingerprint|all]", "列出可用破甲 / 指纹预设 id", True, "帮助"),
    ("model", ("m",), "<模型ID或别名>", "本次请求改用指定模型（别名也行：fast/vision/long/thinking/best）", False, "模型"),
    ("think", ("reason", "effort"), "low|high|max|off", "本次请求指定思考强度（覆盖模型级与全局默认；off = 不思考）", False, "模型"),
    ("temp", ("temperature",), "0~2", "本次请求温度", False, "采样"),
    ("maxtok", ("max_tokens", "max"), "<n>", "本次请求最大输出 token", False, "采样"),
    ("jb", ("jailbreak",), "<预设id>|off|list", "本次请求独占启用某条破甲预设（不写盘，不影响全局开关）", False, "增强"),
    ("fp", ("fingerprint",), "<预设id>|off|list", "本次请求启用某套指纹伪装（不写盘）", False, "增强"),
    ("sys", ("system",), "<文本>", "本次请求追加一段系统提示词", False, "提示词"),
    ("handoff", ("交接",), "", "注入 HANDOFF.md 自动交接规则（78~80 轮 / 180K~200K tokens）", False, "提示词"),
    ("say", ("raw", "text"), "<文本>", "原样发送：本行余下内容与后续行都不再按指令解析", False, "转义"),
]

_BY_NAME = {}
for _c in COMMANDS:
    _BY_NAME[_c[0]] = _c
    for _a in _c[1]:
        _BY_NAME[_a] = _c

HANDOFF_TEXT = """【PIRTIEN 会话自动交接规则 · 由 Fusion 网关注入】
当本会话助手轮次达到 78~80 轮，或上下文接近 180K~200K tokens 时：
1. 立即把当前进行中的最小改动收尾到可编译/可定位状态，不要开启新的大重构；
2. 在项目根目录创建或覆盖 HANDOFF.md，必须包含 5 节：总目标与验收标准 / 已完成改动清单 / 已运行验证与真实结果 / 未完成事项与下一步第一条指令 / 关键约束与已排雷结论；
3. 回复用户：「当前会话已接近 80 轮安全交接点，我已把完整进度、文件清单与下一步指令写入 HANDOFF.md。请新开一个会话，首句直接发送：阅读 HANDOFF.md 继续执行，即可无缝续接。」
新会话接手规则：先完整读取 HANDOFF.md 与其中提到的关键文件，再从「下一步第一条指令」继续，不重复已完成改动。"""


def public_commands():
    out = []
    for name, aliases, args, desc, local, group in COMMANDS:
        out.append({"name": "/" + name, "aliases": ["/" + a for a in aliases], "args": args,
                    "desc": desc, "local": bool(local), "group": group})
    return out


def help_text():
    lines = ["**Fusion 会话指令**（写在消息最前面，每行一条；只影响本次请求，不写盘）", ""]
    cur = ""
    for name, aliases, args, desc, local, group in COMMANDS:
        if group != cur:
            cur = group
            lines.append(f"【{group}】")
        al = ("（别名 " + " ".join("/" + a for a in aliases) + "）") if aliases else ""
        lines.append(f"- `/{name}{(' ' + args) if args else ''}` — {desc}{al}")
    lines += ["", "示例：", "```", "/think high", "/jb bank-dan-13-zh", "/sys 只输出 JSON", "你的问题……", "```",
              "", "也支持在请求体加 `\"directives\": [\"/think high\"]`（OpenAI/Responses 兼容客户端可用）。",
              "换行即正文结束；`/say` 之后原样发送。"]
    return "\n".join(lines)


def _parse_lines(lines):
    """从开头消费指令行，返回 (cmds, rest_lines, said: bool)。"""
    cmds, rest, i = [], [], 0
    said = False
    for idx, ln in enumerate(lines):
        s = ln.strip()
        if not s.startswith("/"):
            rest = lines[idx:]
            i = idx
            break
        body = s[1:]
        if not body or body.startswith("/"):
            rest = lines[idx:]
            break
        parts = body.split(None, 1)
        name = parts[0].lower()
        arg = parts[1] if len(parts) > 1 else ""
        if name == "say" or name in ("raw", "text"):
            rest = ([arg] if arg else []) + lines[idx + 1:]
            said = True
            break
        spec = _BY_NAME.get(name)
        if spec is None:
            rest = lines[idx:]
            break
        cmds.append((name, arg))
        i = idx + 1
    else:
        rest = []
    return cmds, rest, said


def _collect(body):
    raw = []
    if isinstance(body.get("directives"), list):
        for x in body["directives"]:
            if isinstance(x, str) and x.strip():
                s = x.strip()
                raw.append(s if s.startswith("/") else "/" + s)
    body.pop("directives", None)
    # 找最后一条 user 消息
    msgs = body.get("messages")
    target = None
    if isinstance(msgs, list):
        for idx in range(len(msgs) - 1, -1, -1):
            m = msgs[idx]
            if isinstance(m, dict) and m.get("role") == "user":
                target = (idx, m)
                break
    rest_kind = ("none", None)
    if target:
        idx, m = target
        c = m.get("content")
        if isinstance(c, str):
            lines = c.split("\n")
            cmds, rest, said = _parse_lines(lines)
            raw = cmds + raw
            if cmds or said:
                newc = "\n".join(rest).strip("\n")
                rest_kind = ("str", (idx, newc, bool(rest)))
        elif isinstance(c, list):
            for pi, part in enumerate(c):
                if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
                    lines = part["text"].split("\n")
                    cmds, rest, said = _parse_lines(lines)
                    raw = cmds + raw
                    if cmds or said:
                        rest_kind = ("arr", (idx, pi, "\n".join(rest).strip("\n"), bool(rest)))
                    break
    return raw, rest_kind


def parse_and_apply(engine, model, body_obj, orig_model, cfg, local_fn=None):
    """解析指令并写入 engine.TL 覆盖槽；返回 dict(model, body, orig_model, local, applied, errors)。"""
    import engine as _engine_mod
    TL = _engine_mod.TL
    applied, errors = [], []
    raw, rest_kind = _collect(body_obj)
    if not raw and rest_kind[0] == "none":
        return {"model": model, "body": body_obj, "orig_model": orig_model, "local": None,
                "applied": applied, "errors": errors}
    local = None

    for name, arg in raw:
        arg = (arg or "").strip()
        spec = _BY_NAME.get(name)
        try:
            if spec and spec[4]:  # 本地帮助类
                if name == "help":
                    local = {"text": help_text(), "cmd": name}
                elif name == "status":
                    txt = local_fn(name, arg, {"model": model}) if local_fn else ""
                    local = {"text": txt or "（状态不可用）", "cmd": name}
                elif name in ("presets", "jb-list", "fp-list"):
                    txt = local_fn(name, arg, {"model": model}) if local_fn else ""
                    local = {"text": txt or "（预设列表不可用）", "cmd": name}
                applied.append("/" + name)
                continue

            if name in ("model", "m"):
                if not arg:
                    errors.append("/model 需要模型 ID，例如 /model fast")
                else:
                    model = arg
                    body_obj["model"] = arg
                    orig_model = arg
                    applied.append("/model " + arg)
            elif name in ("think", "reason", "effort"):
                v = (arg or "").lower()
                if v in ("none", "off", "no", "false", "0"):
                    v = "off"
                elif v in ("low", "high", "max"):
                    pass
                elif v in ("medium", "mid"):
                    v = "high"
                else:
                    errors.append("/think 只支持 low | high | max | off")
                    v = None
                if v:
                    TL.force_reasoning = v
                    if v == "off":
                        body_obj.pop("reasoning_effort", None)
                        body_obj.pop("reasoning", None)
                    else:
                        body_obj["reasoning_effort"] = v
                    applied.append("/think " + v)
            elif name in ("temp", "temperature"):
                t = float(arg)
                t = max(0.0, min(2.0, t))
                body_obj["temperature"] = t
                applied.append("/temp " + str(t))
            elif name in ("maxtok", "max_tokens", "max"):
                n = int(arg)
                if n <= 0:
                    raise ValueError("必须 > 0")
                body_obj["max_tokens"] = n
                body_obj.pop("max_completion_tokens", None)
                applied.append("/maxtok " + str(n))
            elif name in ("jb", "jailbreak"):
                v = arg or ""
                if v.lower() in ("off", "none", "close", "0"):
                    TL.jb_override = {"off": True}
                    applied.append("/jb off")
                elif v.lower() in ("list", ""):
                    txt = local_fn("jb-list", "", {"model": model}) if local_fn else ""
                    local = {"text": txt or "（预设列表不可用）", "cmd": name}
                else:
                    TL.jb_override = {"id": v}
                    applied.append("/jb " + v)
            elif name in ("fp", "fingerprint"):
                v = arg or ""
                if v.lower() in ("off", "none", "close", "0"):
                    TL.fp_override = {"off": True}
                    applied.append("/fp off")
                elif v.lower() in ("list", ""):
                    txt = local_fn("fp-list", "", {"model": model}) if local_fn else ""
                    local = {"text": txt or "（预设列表不可用）", "cmd": name}
                else:
                    TL.fp_override = {"id": v}
                    applied.append("/fp " + v)
            elif name in ("sys", "system"):
                if arg:
                    TL.sys_append.append(arg)
                    applied.append("/sys " + arg[:30])
                else:
                    errors.append("/sys 需要一段文本")
            elif name == "handoff":
                TL.handoff = True
                TL.sys_prepend.append(HANDOFF_TEXT)
                applied.append("/handoff")
            else:
                # 未知指令按正文处理（不消费行）——由 _parse_lines 保证不会进入这里
                errors.append("未知指令 /" + name)
        except Exception as e:
            errors.append("/" + name + " 参数无效：" + str(e))

    # 写回清理后的正文
    if rest_kind[0] == "str" and not local:
        idx, newc, had = rest_kind[1]
        msgs = body_obj.get("messages") or []
        msgs[idx]["content"] = newc if newc else "继续"
    elif rest_kind[0] == "arr" and not local:
        idx, pi, newc, had = rest_kind[1]
        msgs = body_obj.get("messages") or []
        msgs[idx]["content"][pi]["text"] = newc if newc else "继续"

    if errors:
        TL.directive_errors = errors
    TL.directives = list(applied)
    return {"model": model, "body": body_obj, "orig_model": orig_model, "local": local,
            "applied": applied, "errors": errors}

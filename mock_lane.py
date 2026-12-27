# -*- coding: utf-8 -*-
"""v2.6 内置模拟模型车道（免外网、免额度、零真实上游请求）。

模型前缀 mock/ ，由网关进程内直接生成 OpenAI 兼容响应（非流式 JSON / 流式 SSE），
用于：自检、实验室（耐力/并发/工具联用/兼容矩阵）、无账号预览 UI。
支持名称参数：mock/slow:800 （毫秒延迟）、mock/think:300、mock/echo、mock/vision、
mock/thinking、mock/tools、mock/toolchain（多轮多工具编排）、mock/flaky（每 3 次失败 1 次 503）、
mock/long、mock/empty、mock/error。
"""
import json
import re
import threading
import time

_LOCK = threading.Lock()
_CALLS = {}


def _err(status, msg):
    try:
        from lanes import LaneError
        return LaneError(msg, status, True)
    except Exception:
        return RuntimeError(msg)


def _mk(role, content=None, **kw):
    m = {"role": role}
    if content is not None:
        m["content"] = content
    m.update(kw)
    return m


def _chunk(cid, created, model, delta, finish=None, usage=None):
    obj = {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model,
           "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
    if usage is not None:
        obj["usage"] = usage
    return ("data: " + json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n\n").encode("utf-8")


def _sse_done():
    return b"data: [DONE]\n\n"


def _last_user_text(messages):
    for m in reversed(messages or []):
        if isinstance(m, dict) and m.get("role") == "user":
            c = m.get("content")
            if isinstance(c, str):
                return c
            if isinstance(c, list):
                parts = []
                for p in c:
                    if isinstance(p, dict):
                        if p.get("type") in ("text", "input_text") and p.get("text"):
                            parts.append(str(p["text"]))
                        elif p.get("type") in ("image_url", "input_image", "image"):
                            parts.append("[IMAGE]")
                return " ".join(parts)
    return ""


def _count_images(messages):
    n = 0
    for m in messages or []:
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, list):
            for p in c:
                if isinstance(p, dict) and p.get("type") in ("image_url", "input_image", "image"):
                    n += 1
        elif isinstance(c, str) and "data:image/" in c:
            n += 1
    return n


def _tool_defs(body):
    out = []
    for t in body.get("tools") or []:
        if not isinstance(t, dict):
            continue
        f = t.get("function") if isinstance(t.get("function"), dict) else t
        name = f.get("name")
        if name:
            params = f.get("parameters") if isinstance(f.get("parameters"), dict) else {}
            props = list((params.get("properties") or {}).keys()) if isinstance(params.get("properties"), dict) else []
            out.append({"name": name, "props": props})
    return out


def _sample_args(tool, idx=0):
    props = tool.get("props") or []
    if "city" in props:
        return {"city": "北京" if idx == 0 else "上海"}
    if "expression" in props:
        return {"expression": "6*7"}
    if "query" in props:
        return {"query": "星际穿越"}
    if props:
        k = props[0]
        return {k: "mock-" + k}
    return {}


def _plan(messages, tools, name):
    """返回 (tool_calls, content, reasoning)。tool_calls 为列表 [{'id','name','args'}]。"""
    tdefs = _tool_defs({"tools": tools}) if tools else []
    tool_msgs = [m for m in (messages or []) if isinstance(m, dict) and m.get("role") == "tool"]
    answered_names = []
    # 从 tool 消息内容里拿不到函数名时，结合前面 assistant.tool_calls 还原
    id2name = {}
    for m in (messages or []):
        if isinstance(m, dict) and m.get("role") == "assistant":
            for tc in (m.get("tool_calls") or []):
                try:
                    id2name[tc.get("id")] = (tc.get("function") or {}).get("name")
                except Exception:
                    pass
    for tm in tool_msgs:
        nm = id2name.get(tm.get("tool_call_id"))
        if nm:
            answered_names.append(nm)

    if name.startswith("toolchain"):
        pending = [t for t in tdefs if t["name"] not in answered_names]
        if pending:
            if not answered_names:
                picks = pending[:2]
            else:
                picks = pending[:1]
            out = []
            for i, t in enumerate(picks):
                cid = f"call_mock_{len(answered_names) + i + 1}"
                out.append({"id": cid, "name": t["name"], "args": json.dumps(_sample_args(t, i), ensure_ascii=False)})
            return out, "", ""
        summary = "; ".join(f"{tm.get('tool_call_id')}={(tm.get('content') or '')[:40]}" for tm in tool_msgs[-4:])
        return [], f"MOCK_TOOLCHAIN_DONE 共 {len(tool_msgs)} 个工具结果：{summary}", ""

    if name.startswith("tools") or name.startswith("agent"):
        if tdefs and not tool_msgs:
            t = tdefs[0]
            return [{"id": "call_mock_t1", "name": t["name"], "args": json.dumps(_sample_args(t), ensure_ascii=False)}], "", ""
        if tool_msgs:
            return [], "MOCK_TOOL_RESULT_OK " + str(tool_msgs[-1].get("content") or "")[:120], ""
        return [], "MOCK_NO_TOOLS_DEFINED", ""

    return None, None, None


def run_mock(model_id, body, orig_model=None):
    """返回 (kind, status, payload)。kind ∈ {'json','sse'}；payload 为 dict 或 bytes 可迭代对象。"""
    name = model_id[5:] if model_id.startswith("mock/") else model_id
    base = re.split(r":", name, 1)[0]
    arg = 0
    if ":" in name:
        try:
            arg = int(re.split(r":", name, 1)[1])
        except Exception:
            arg = 0
    with _LOCK:
        _CALLS[model_id] = _CALLS.get(model_id, 0) + 1
        call_no = _CALLS[model_id]

    if base.startswith("error"):
        st = arg if 400 <= arg < 600 else 503
        raise _err(st, f"模拟上游错误 HTTP {st}（mock/error）")

    if base.startswith("flaky"):
        # 默认每 3 次中失败第 1 次（按名称后参数可调：mock/flaky:2 表示每 2 次失败 1 次）
        every = arg if arg >= 2 else 3
        if call_no % every == 1:
            raise _err(503, "模拟上游抖动 503（mock/flaky）")

    if base.startswith("slow") and arg > 0:
        time.sleep(min(arg, 5000) / 1000.0)
    if base.startswith("think") and arg > 0:
        time.sleep(min(arg, 3000) / 1000.0)

    model_out = str(orig_model or model_id)
    stream = bool(body.get("stream"))
    messages = body.get("messages") or []
    tools = body.get("tools") or []
    created = int(time.time())
    cid = "chatcmpl-mock-" + str(int(time.time() * 1000) % 100000)
    imgs = _count_images(messages)
    utext = _last_user_text(messages)

    reasoning = ""
    content = ""
    tcs = None

    planned, pcontent, preason = _plan(messages, tools, base)
    if planned is not None:
        tcs, content, reasoning = planned, pcontent, preason

    if tcs is None and content == "":
        if base.startswith("vision"):
            content = f"MOCK_VISION_OK 收到图片 {imgs} 张" + ("" if imgs else "（未检测到图片输入）")
        elif base.startswith("thinking") or base.startswith("think"):
            reasoning = "先在内部完成推理：用户想验证思考通道是否正常，随后输出正文。"
            content = f"MOCK_THINKING_OK 用户消息：{utext[:80]}"
        elif base.startswith("long"):
            content = "MOCK_LONG_OK " + ("这是一段用于长文本与耐力测试的模拟输出，包含稳定的中文内容与标点，用来检验流式分片与总长度统计。" * 30)
        elif base.startswith("empty"):
            content = ""
        elif base.startswith("echo"):
            roles = [m.get("role") for m in messages if isinstance(m, dict)]
            sys_txt = " ".join(str(m.get("content") or "") for m in messages if isinstance(m, dict) and m.get("role") in ("system", "developer"))
            content = "MOCK_ECHO " + json.dumps({
                "roles": roles, "tools": len(tools), "hasSystem": any(r in ("system", "developer") for r in roles),
                "firstIsSystem": bool(roles and roles[0] == "system"), "sys": sys_txt[:400],
                "stream": stream, "maxTokens": body.get("max_tokens") or body.get("max_completion_tokens") or 0,
                "reasoning": body.get("reasoning_effort") or "", "images": imgs, "echo": utext[:120],
            }, ensure_ascii=False)
        elif base.startswith("flaky"):
            content = f"MOCK_FLAKY_OK 第 {call_no} 次调用成功"
        elif base.startswith("slow"):
            content = f"MOCK_SLOW_OK 延迟 {arg}ms 后返回"
        else:
            content = f"MOCK_REPLY_OK 收到：{utext[:120]}" if utext else "MOCK_REPLY_OK"
            if imgs:
                content += f"（含 {imgs} 张图片）"

    usage = {"prompt_tokens": max(1, sum(len(str(m.get('content') or '')) for m in messages if isinstance(m, dict)) // 4),
             "completion_tokens": max(1, (len(content) + len(reasoning) + 20) // 3),
             "total_tokens": 0}
    usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]

    if not stream:
        msg = {"role": "assistant", "content": content}
        if reasoning:
            msg["reasoning_content"] = reasoning
        if tcs:
            msg["tool_calls"] = [{"id": t["id"], "type": "function", "function": {"name": t["name"], "arguments": t["args"]}} for t in tcs]
            msg["content"] = content or ""
            finish = "tool_calls"
        else:
            finish = "stop"
        obj = {"id": cid, "object": "chat.completion", "created": created, "model": model_out,
               "choices": [{"index": 0, "message": msg, "finish_reason": finish}], "usage": usage}
        return "json", 200, obj

    def _gen():
        try:
            yield _chunk(cid, created, model_out, {"role": "assistant", "content": ""})
            if reasoning:
                step = max(8, len(reasoning) // 3)
                for i in range(0, len(reasoning), step):
                    yield _chunk(cid, created, model_out, {"reasoning_content": reasoning[i:i + step]})
            if tcs:
                for idx, t in enumerate(tcs):
                    yield _chunk(cid, created, model_out, {"tool_calls": [{"index": idx, "id": t["id"], "type": "function",
                                                                             "function": {"name": t["name"], "arguments": ""}}]})
                    args = t["args"]
                    half = max(1, len(args) // 2)
                    yield _chunk(cid, created, model_out, {"tool_calls": [{"index": idx, "function": {"arguments": args[:half]}}]})
                    if len(args) > half:
                        yield _chunk(cid, created, model_out, {"tool_calls": [{"index": idx, "function": {"arguments": args[half:]}}]})
                yield _chunk(cid, created, model_out, {}, finish="tool_calls")
            else:
                step = 12
                for i in range(0, len(content), step):
                    yield _chunk(cid, created, model_out, {"content": content[i:i + step]})
                yield _chunk(cid, created, model_out, {}, finish="stop")
            # 末尾 usage chunk（choices 为空，OpenAI 兼容风格）
            uobj = {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model_out,
                    "choices": [], "usage": usage}
            yield ("data: " + json.dumps(uobj, ensure_ascii=False, separators=(",", ":")) + "\n\n").encode("utf-8")
            yield _sse_done()
        except Exception:
            raise

    return "sse", 200, _gen()


def mock_stats():
    with _LOCK:
        return dict(_CALLS)


MOCK_MODEL_SPECS = [
    ("mock/echo", "回显探针（角色/工具/参数规范化校验）", "基础"),
    ("mock/vision", "视觉模拟（识别图片输入数量）", "多模态"),
    ("mock/thinking", "思考模拟（先输出 reasoning_content 再正文）", "推理"),
    ("mock/tools", "单轮工具调用 + 工具结果回传", "工具"),
    ("mock/toolchain", "多轮多工具编排（并行 2 工具 → 顺序补 1 工具 → 汇总）", "工具链路"),
    ("mock/slow:800", "慢速 800ms（延迟/超时/并发桩）", "性能"),
    ("mock/flaky", "抖动：每 3 次失败 1 次 503（熔断/回退演练）", "容错"),
    ("mock/long", "长文本输出（流式分片/长度统计）", "压力"),
    ("mock/error", "固定 503 错误（失败路径）", "容错"),
]

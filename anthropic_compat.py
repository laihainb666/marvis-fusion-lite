# -*- coding: utf-8 -*-
"""v2.7 Anthropic Messages API 入站兼容（/v1/messages）：
Claude Code / Anthropic SDK 可直接把本网关当 Claude 接口用：
- 入站转换：system(str|blocks)、messages(text/image/tool_use/tool_result 合并)、tools(input_schema)、
  tool_choice(auto/any/tool/none)、stop_sequences、max_tokens、temperature、top_p
- 出站转换：非流式 → Anthropic message JSON（text / tool_use + stop_reason + usage）
- 流式转换：OpenAI SSE → Anthropic SSE（message_start → content_block_start/delta/stop → message_delta → message_stop）
"""
import json
import secrets
import time


def _nid(prefix="msg"):
    return prefix + "_" + secrets.token_hex(12)


def _gen_id(prefix):
    return prefix + "_" + secrets.token_hex(10)


def _flatten_content(c, join="\n"):
    if c is None:
        return ""
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        parts = []
        for b in c:
            if isinstance(b, str):
                parts.append(b)
            elif isinstance(b, dict):
                t = b.get("type")
                if t in ("text", "input_text"):
                    parts.append(str(b.get("text") or ""))
                elif t == "tool_result":
                    parts.append(_flatten_content(b.get("content"), join))
        return join.join([p for p in parts if p is not None])
    if isinstance(c, dict):
        return str(c.get("text") or "")
    return str(c)


def _img_part(block):
    src = block.get("source") or {}
    st = src.get("type")
    if st == "base64" and src.get("data"):
        mt = src.get("media_type") or "image/png"
        return {"type": "image_url", "image_url": {"url": f"data:{mt};base64,{src['data']}"}}
    if st == "url" and src.get("url"):
        return {"type": "image_url", "image_url": {"url": src["url"]}}
    return None


def anthropic_to_chat(body):
    """Anthropic /v1/messages 请求 → OpenAI Chat Completions 请求体。"""
    b = body if isinstance(body, dict) else {}
    out = {}
    msgs = []
    sys_in = b.get("system")
    if sys_in:
        stxt = _flatten_content(sys_in)
        if stxt.strip():
            msgs.append({"role": "system", "content": stxt})
    for m in (b.get("messages") or []):
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        content = m.get("content")
        if isinstance(content, str):
            msgs.append({"role": "assistant" if role == "assistant" else "user", "content": content})
            continue
        blocks = content if isinstance(content, list) else []
        if role == "assistant":
            texts, tcs = [], []
            for blk in blocks:
                if not isinstance(blk, dict):
                    continue
                t = blk.get("type")
                if t == "text" and blk.get("text"):
                    texts.append(str(blk["text"]))
                elif t == "tool_use":
                    args = blk.get("input")
                    try:
                        args_s = json.dumps(args if args is not None else {}, ensure_ascii=False, separators=(",", ":"))
                    except Exception:
                        args_s = "{}"
                    tcs.append({"id": blk.get("id") or _gen_id("toolu"), "type": "function",
                                "function": {"name": str(blk.get("name") or ""), "arguments": args_s}})
            msg = {"role": "assistant", "content": "\n".join(texts) if texts else ""}
            if tcs:
                msg["tool_calls"] = tcs
            msgs.append(msg)
        else:
            tool_msgs, texts, imgs = [], [], []
            for blk in blocks:
                if not isinstance(blk, dict):
                    continue
                t = blk.get("type")
                if t == "text" and blk.get("text"):
                    texts.append(str(blk["text"]))
                elif t == "image":
                    ip = _img_part(blk)
                    if ip:
                        imgs.append(ip)
                elif t == "tool_result":
                    cc = _flatten_content(blk.get("content"))
                    tool_msgs.append({"role": "tool", "tool_call_id": blk.get("tool_use_id") or "", "content": cc})
            msgs.extend(tool_msgs)
            if texts or imgs:
                if imgs:
                    parts = ([{"type": "text", "text": "\n".join(texts)}] if texts else []) + imgs
                    msgs.append({"role": "user", "content": parts})
                else:
                    msgs.append({"role": "user", "content": "\n".join(texts)})
    out["messages"] = msgs
    tools = []
    for t in (b.get("tools") or []):
        if not isinstance(t, dict):
            continue
        if t.get("type") == "function" and isinstance(t.get("function"), dict):
            tools.append(t)
            continue
        name = t.get("name")
        if not name:
            continue
        params = t.get("input_schema") if isinstance(t.get("input_schema"), dict) else {"type": "object", "properties": {}}
        fn = {"name": name, "parameters": params}
        if t.get("description"):
            fn["description"] = t["description"]
        tools.append({"type": "function", "function": fn})
    if tools:
        out["tools"] = tools
    tc = b.get("tool_choice")
    if isinstance(tc, dict):
        tt = tc.get("type")
        if tt == "auto":
            out["tool_choice"] = "auto"
        elif tt == "any":
            out["tool_choice"] = "required"
        elif tt == "none":
            out["tool_choice"] = "none"
        elif tt == "tool" and tc.get("name"):
            out["tool_choice"] = {"type": "function", "function": {"name": tc["name"]}}
        elif tt == "auto" and tc.get("disable_parallel_tool_use"):
            out["parallel_tool_calls"] = False
    if "max_tokens" in b and b["max_tokens"]:
        out["max_tokens"] = b["max_tokens"]
    if "temperature" in b:
        out["temperature"] = b["temperature"]
    if "top_p" in b:
        out["top_p"] = b["top_p"]
    if isinstance(b.get("stop_sequences"), list) and b["stop_sequences"]:
        out["stop"] = b["stop_sequences"]
    out["stream"] = bool(b.get("stream"))
    if b.get("model"):
        out["model"] = b["model"]
    if isinstance(b.get("metadata"), dict) and b["metadata"].get("user_id"):
        out["user"] = str(b["metadata"]["user_id"])[:64]
    return out


def _stop_reason(finish):
    f = str(finish or "")
    if f in ("tool_calls", "function_call"):
        return "tool_use"
    if f == "length":
        return "max_tokens"
    if f == "content_filter":
        return "end_turn"
    return "end_turn"


def chat_to_anthropic(resp, model=None):
    """OpenAI Chat Completions 响应 dict → Anthropic message dict。"""
    r = resp if isinstance(resp, dict) else {}
    ch = (r.get("choices") or [{}])[0]
    msg = ch.get("message") or {}
    content = []
    txt = msg.get("content")
    if isinstance(txt, str) and txt:
        content.append({"type": "text", "text": txt})
    for tc in (msg.get("tool_calls") or []):
        fn = tc.get("function") or {}
        raw_args = fn.get("arguments")
        try:
            inp = json.loads(raw_args) if isinstance(raw_args, str) and raw_args.strip() else (raw_args if isinstance(raw_args, dict) else {})
            if not isinstance(inp, dict):
                inp = {"value": inp}
        except Exception:
            inp = {"_raw": str(raw_args or "")}
        content.append({"type": "tool_use", "id": tc.get("id") or _gen_id("toolu"), "name": fn.get("name") or "", "input": inp})
    if not content:
        content.append({"type": "text", "text": ""})
    u = r.get("usage") or {}
    return {
        "id": _nid("msg"), "type": "message", "role": "assistant",
        "model": model or r.get("model") or "",
        "content": content,
        "stop_reason": _stop_reason(ch.get("finish_reason")),
        "stop_sequence": None,
        "usage": {"input_tokens": int(u.get("prompt_tokens", u.get("input_tokens", 0)) or 0),
                  "output_tokens": int(u.get("completion_tokens", u.get("output_tokens", 0)) or 0)},
    }


def anthropic_error(status, message, err_type=None):
    et = err_type or ("invalid_request_error" if 400 <= int(status) < 500 else "api_error")
    return {"type": "error", "error": {"type": et, "message": str(message)[:600]}}


def _sse(name, obj):
    return ("event: " + name + "\ndata: " + json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n\n").encode("utf-8")


def chat_sse_to_anthropic_events(byte_iter, model=None, msg_id=None):
    """把网关产出的 OpenAI Chat SSE 字节流实时转成 Anthropic SSE 字节流。"""
    mid = msg_id or _nid("msg")
    started = False
    next_index = 0
    open_blocks = {}  # key -> {"index": int, "kind": "text"|"tool", "closed": False}
    text_key = ("text",)
    stop_reason = None
    out_tokens = 0
    in_tokens = 0
    pending = b""

    def start_if_needed():
        nonlocal started
        if started:
            return None
        started = True
        return _sse("message_start", {"type": "message_start", "message": {
            "id": mid, "type": "message", "role": "assistant", "model": model or "",
            "content": [], "stop_reason": None, "stop_sequence": None,
            "usage": {"input_tokens": in_tokens, "output_tokens": 0}}})

    try:
        for chunk in byte_iter:
            if not chunk:
                continue
            pending += chunk
            while b"\n" in pending:
                line, pending = pending.split(b"\n", 1)
                line = line.strip()
                if not line.startswith(b"data:"):
                    continue
                payload = line[5:].strip()
                if payload == b"[DONE]":
                    continue
                try:
                    j = json.loads(payload.decode("utf-8", errors="replace"))
                except Exception:
                    continue
                if j.get("error"):
                    err = j["error"]
                    yield _sse("error", {"type": "error", "error": {"type": "api_error", "message": str(err.get("message") if isinstance(err, dict) else err)[:500]}})
                    continue
                u = j.get("usage")
                if isinstance(u, dict):
                    in_tokens = int(u.get("prompt_tokens", in_tokens) or in_tokens or 0)
                    out_tokens = int(u.get("completion_tokens", out_tokens) or out_tokens or 0)
                choices = j.get("choices") or []
                if not choices:
                    continue
                ch0 = choices[0]
                delta = ch0.get("delta") or {}
                # 首个有效 chunk 前发 message_start
                first = start_if_needed()
                if first:
                    yield first
                txt = delta.get("content")
                if isinstance(txt, str) and txt:
                    b = open_blocks.get(text_key)
                    if not b:
                        b = {"index": next_index, "kind": "text"}
                        next_index += 1
                        open_blocks[text_key] = b
                        yield _sse("content_block_start", {"type": "content_block_start", "index": b["index"], "content_block": {"type": "text", "text": ""}})
                    yield _sse("content_block_delta", {"type": "content_block_delta", "index": b["index"], "delta": {"type": "text_delta", "text": txt}})
                for tc in (delta.get("tool_calls") or []):
                    ti = tc.get("index", 0)
                    key = ("tool", ti)
                    fn = tc.get("function") or {}
                    b = open_blocks.get(key)
                    if not b:
                        b = {"index": next_index, "kind": "tool"}
                        next_index += 1
                        open_blocks[key] = b
                        yield _sse("content_block_start", {"type": "content_block_start", "index": b["index"],
                                                           "content_block": {"type": "tool_use", "id": tc.get("id") or _gen_id("toolu"),
                                                                             "name": fn.get("name") or "", "input": {}}})
                    if fn.get("arguments"):
                        yield _sse("content_block_delta", {"type": "content_block_delta", "index": b["index"],
                                                           "delta": {"type": "input_json_delta", "partial_json": fn["arguments"]}})
                fr = ch0.get("finish_reason")
                if fr:
                    stop_reason = fr
        # 结束：补 message_start（空响应）、关闭块、message_delta、message_stop
        if not started:
            first = start_if_needed()
            if first:
                yield first
            yield _sse("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}})
            yield _sse("content_block_stop", {"type": "content_block_stop", "index": 0})
        else:
            for _k, b in sorted(open_blocks.items(), key=lambda kv: kv[1]["index"]):
                yield _sse("content_block_stop", {"type": "content_block_stop", "index": b["index"]})
        sr = _stop_reason(stop_reason)
        if out_tokens <= 0:
            out_tokens = 1
        yield _sse("message_delta", {"type": "message_delta", "delta": {"stop_reason": sr, "stop_sequence": None},
                                     "usage": {"output_tokens": out_tokens}})
        yield _sse("message_stop", {"type": "message_stop"})
    except GeneratorExit:
        raise
    except Exception as e:
        yield _sse("error", {"type": "error", "error": {"type": "api_error", "message": str(e)[:400]}})


def estimate_tokens(body):
    """count_tokens 粗估：~3.2 字符 / token（中英混合），不伪造精确值，仅用于客户端预算。"""
    try:
        n = len(json.dumps(body.get("messages") or body.get("input") or "", ensure_ascii=False))
        if body.get("system"):
            n += len(json.dumps(body["system"], ensure_ascii=False))
        if body.get("tools"):
            n += len(json.dumps(body["tools"], ensure_ascii=False))
        return max(1, int(n / 3.2))
    except Exception:
        return 1

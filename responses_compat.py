#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OpenAI Responses API (/v1/responses) 与 Chat Completions 双向互转（纯标准库）。

v2.4 重写重点（修复工具调用只调一次就停 / 流式协议事件不全）：
- input 里 function_call / function_call_output 正确合并为 assistant.tool_calls + tool 消息，
  连续 assistant 文本与 function_call 合并到同一条 assistant 消息里（严格上游不再报错）
- 流式严格输出 Responses 事件：response.created / in_progress / output_item.added /
  output_text.delta|done / function_call_arguments.delta|done / output_item.done / response.completed
- function_call 的 item.id (fc_xxx) 与 call_id (上游 tool_call id) 分离，回传 matching 100% 对上
- 工具名/参数分片正确累加；支持并行多工具；usage 原样带回；reasoning 不输出脏事件
"""
import json
import time
import uuid


def _new_id(prefix):
    return prefix + uuid.uuid4().hex[:20]


def _parts_to_content(parts):
    if isinstance(parts, str):
        return parts
    out = []
    for p in parts or []:
        if not isinstance(p, dict):
            out.append({"type": "text", "text": str(p)})
            continue
        pt = p.get("type")
        if pt in ("input_text", "output_text", "text"):
            out.append({"type": "text", "text": p.get("text", "")})
        elif pt in ("input_image", "image_url"):
            iu = p.get("image_url")
            url = iu.get("url", "") if isinstance(iu, dict) else (iu or "")
            if url:
                out.append({"type": "image_url", "image_url": {"url": url}})
        elif pt == "refusal":
            out.append({"type": "text", "text": p.get("refusal", "")})
    if not out:
        return ""
    if len(out) == 1 and out[0]["type"] == "text":
        return out[0]["text"]
    return out


def _norm_tool_calls(tool_calls):
    out = []
    for tc in tool_calls or []:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or {}
        args = fn.get("arguments")
        if not isinstance(args, str):
            try:
                args = json.dumps(args if args is not None else {}, ensure_ascii=False, separators=(",", ":"))
            except Exception:
                args = "{}"
        out.append({
            "id": tc.get("id") or tc.get("call_id") or ("call_" + uuid.uuid4().hex[:16]),
            "type": "function",
            "function": {"name": str(fn.get("name") or tc.get("name") or ""), "arguments": args},
        })
    return out


def responses_to_chat(body):
    b = dict(body or {})
    msgs = []
    ins = b.get("instructions")
    if isinstance(ins, str) and ins.strip():
        msgs.append({"role": "system", "content": ins})

    def append_tool_call(call):
        # 追加到最近一条 assistant 消息（同回合的文本 + 工具调用合并，避免连续 assistant 被上游拒）
        if msgs and msgs[-1].get("role") == "assistant":
            cur = msgs[-1].get("tool_calls")
            if not isinstance(cur, list):
                cur = []
            cur.append(call)
            msgs[-1]["tool_calls"] = cur
        else:
            msgs.append({"role": "assistant", "content": "", "tool_calls": [call]})

    inp = b.get("input")
    if isinstance(inp, str):
        msgs.append({"role": "user", "content": inp})
    elif isinstance(inp, list):
        for item in inp:
            if not isinstance(item, dict):
                msgs.append({"role": "user", "content": str(item)})
                continue
            t = item.get("type")
            if t in ("function_call", "custom_tool_call"):
                call = {
                    "id": item.get("call_id") or item.get("id") or ("call_" + uuid.uuid4().hex[:16]),
                    "type": "function",
                    "function": {"name": str(item.get("name") or ""),
                                 "arguments": item.get("arguments") if isinstance(item.get("arguments"), str)
                                 else json.dumps(item.get("input") if "input" in item else (item.get("arguments") or {}),
                                                 ensure_ascii=False, separators=(",", ":"))},
                }
                append_tool_call(call)
            elif t in ("function_call_output", "custom_tool_call_output"):
                out = item.get("output")
                if isinstance(out, list):
                    out = "".join((p.get("text", "") if isinstance(p, dict) else str(p)) for p in out)
                if out is None:
                    out = item.get("content")
                if isinstance(out, (dict, list)):
                    try:
                        out = json.dumps(out, ensure_ascii=False)
                    except Exception:
                        out = str(out)
                msgs.append({"role": "tool", "tool_call_id": str(item.get("call_id") or item.get("id") or ""),
                             "content": "" if out is None else str(out)})
            elif t == "reasoning":
                continue
            else:
                role = item.get("role") or ("assistant" if t == "output_text" else "user")
                if role == "developer":
                    role = "system"
                content = _parts_to_content(item.get("content", ""))
                m = {"role": role, "content": content}
                tcs = _norm_tool_calls(item.get("tool_calls"))
                if tcs:
                    m["tool_calls"] = tcs
                if role == "assistant" and not tcs and not content:
                    continue
                msgs.append(m)

    out = {"model": b.get("model") or "", "messages": msgs, "stream": bool(b.get("stream"))}
    tools = []
    for t in (b.get("tools") if isinstance(b.get("tools"), list) else []):
        if not isinstance(t, dict):
            continue
        if t.get("type") == "function" and isinstance(t.get("function"), dict):
            tools.append(t)
        elif t.get("type") == "function" or (t.get("name") and not t.get("type")):
            fn = {k: t[k] for k in ("name", "description", "parameters", "strict") if k in t}
            tools.append({"type": "function", "function": fn})
    if tools:
        out["tools"] = tools
    tc = b.get("tool_choice")
    if isinstance(tc, str):
        out["tool_choice"] = tc
    elif isinstance(tc, dict) and tc.get("type") == "function":
        if isinstance(tc.get("function"), dict):
            out["tool_choice"] = tc
        elif tc.get("name"):
            out["tool_choice"] = {"type": "function", "function": {"name": tc["name"]}}
    if b.get("max_output_tokens") is not None:
        out["max_tokens"] = b["max_output_tokens"]
    if b.get("temperature") is not None:
        out["temperature"] = b["temperature"]
    if b.get("top_p") is not None:
        out["top_p"] = b["top_p"]
    r = b.get("reasoning")
    if isinstance(r, dict) and r.get("effort"):
        eff = str(r.get("effort")).lower()
        out["reasoning_effort"] = "high" if eff == "medium" else eff
    if isinstance(b.get("parallel_tool_calls"), bool):
        out["parallel_tool_calls"] = b["parallel_tool_calls"]
    return out


def _usage_out(u):
    u = u or {}
    return {
        "input_tokens": int(u.get("prompt_tokens", 0) or 0),
        "output_tokens": int(u.get("completion_tokens", 0) or 0),
        "total_tokens": int(u.get("total_tokens", (u.get("prompt_tokens", 0) or 0) + (u.get("completion_tokens", 0) or 0)) or 0),
    }


def chat_to_response(j, model=None):
    j = j or {}
    model = model or j.get("model") or ""
    now = int(time.time())
    output = []
    for ch in (j.get("choices") or []):
        msg = ch.get("message") or {}
        content = msg.get("content")
        text = content if isinstance(content, str) else _parts_to_content(content if isinstance(content, list) else "")
        if msg.get("reasoning_content"):
            output.append({"id": _new_id("rs_"), "type": "reasoning",
                           "summary": [{"type": "summary_text", "text": str(msg["reasoning_content"])}]})
        if text or not (msg.get("tool_calls") or []):
            output.append({"id": _new_id("msg_"), "type": "message", "status": "completed",
                           "role": "assistant", "content": [{"type": "output_text", "text": text or "", "annotations": []}]})
        for tc in (msg.get("tool_calls") or []):
            fn = tc.get("function") or {}
            args = fn.get("arguments")
            if not isinstance(args, str):
                try:
                    args = json.dumps(args if args is not None else {}, ensure_ascii=False, separators=(",", ":"))
                except Exception:
                    args = "{}"
            output.append({"id": _new_id("fc_"), "type": "function_call", "status": "completed",
                           "call_id": tc.get("id") or ("call_" + uuid.uuid4().hex[:16]),
                           "name": fn.get("name") or "", "arguments": args})
    return {
        "id": _new_id("resp_"), "object": "response", "created_at": now, "completed_at": now,
        "status": "completed", "model": model, "output": output, "parallel_tool_calls": True,
        "usage": _usage_out(j.get("usage")),
    }


def _sse_obj(etype, obj, seq=None):
    obj = dict(obj or {})
    obj["type"] = etype
    if seq is not None:
        obj["sequence_number"] = seq
    return ("event: " + etype + "\ndata: " + json.dumps(obj, ensure_ascii=False) + "\n\n").encode("utf-8")


def chat_sse_to_response_events(byte_iter, model):
    """把上游 OpenAI Chat SSE 实时换算成 Responses API SSE 事件流。"""
    resp_id = _new_id("resp_")
    created_ts = int(time.time())
    base_resp = {"id": resp_id, "object": "response", "created_at": created_ts, "model": model,
                 "status": "in_progress", "output": []}
    seq = [0]

    def emit(etype, obj):
        seq[0] += 1
        return _sse_obj(etype, obj, seq[0])

    yield emit("response.created", {"response": dict(base_resp)})
    yield emit("response.in_progress", {"response": dict(base_resp)})

    items = {}       # key -> dict
    order = []       # ordered keys
    usage = {}
    buf = b""
    done_emitted = False

    def new_item(key, item, kind):
        item = dict(item)
        item["_kind"] = kind
        item["_index"] = len(order)
        items[key] = item
        order.append(key)
        return item

    def public_item(it):
        return {k: v for k, v in it.items() if not k.startswith("_")}

    def handle_chunk(j):
        nonlocal usage
        evs = []
        if j.get("usage"):
            usage = j["usage"]
        for ch in (j.get("choices") or []):
            d = ch.get("delta") or {}
            txt = d.get("content")
            if isinstance(txt, list):
                txt = "".join((p.get("text", "") if isinstance(p, dict) else str(p)) for p in txt)
            if txt:
                it = items.get("text")
                if it is None:
                    it = new_item("text", {
                        "id": _new_id("msg_"), "type": "message", "status": "in_progress", "role": "assistant",
                        "content": [], "_text": ""}, "text")
                    added = {"id": it["id"], "type": "message", "status": "in_progress", "role": "assistant",
                             "content": []}
                    evs.append(emit("response.output_item.added", {"output_index": it["_index"], "item": added}))
                    evs.append(emit("response.content_part.added", {
                        "item_id": it["id"], "output_index": it["_index"], "content_index": 0,
                        "part": {"type": "output_text", "text": "", "annotations": []}}))
                it["_text"] += txt
                evs.append(emit("response.output_text.delta", {
                    "item_id": it["id"], "output_index": it["_index"], "content_index": 0, "delta": txt}))

            for tc in (d.get("tool_calls") or []):
                tc_idx = tc.get("index", 0)
                key = "tool:%s" % tc_idx
                fn = tc.get("function") or {}
                it = items.get(key)
                if it is None:
                    call_id = tc.get("id") or ("call_" + uuid.uuid4().hex[:16])
                    it = new_item(key, {
                        "id": _new_id("fc_"), "type": "function_call", "status": "in_progress",
                        "call_id": call_id, "name": "", "arguments": ""}, "tool")
                if tc.get("id") and it.get("call_id") != tc["id"] and not it["arguments"]:
                    it["call_id"] = tc["id"]
                nm = fn.get("name")
                if nm:
                    if not it["name"]:
                        it["name"] = nm
                    elif nm != it["name"] and not it["name"].endswith(nm):
                        it["name"] += nm
                args = fn.get("arguments")
                if args is not None and not isinstance(args, str):
                    try:
                        args = json.dumps(args, ensure_ascii=False, separators=(",", ":"))
                    except Exception:
                        args = str(args)
                if args:
                    if "added_sent" not in it:
                        # 等拿到名字再宣告 added（保证客户端拿到的 item 带正确 name）
                        it["added_sent"] = True
                        evs.append(emit("response.output_item.added", {
                            "output_index": it["_index"], "item": public_item(it)}))
                    it["arguments"] += args
                    evs.append(emit("response.function_call_arguments.delta", {
                        "item_id": it["id"], "output_index": it["_index"], "delta": args}))
                elif "added_sent" not in it and it.get("name"):
                    it["added_sent"] = True
                    evs.append(emit("response.output_item.added", {
                        "output_index": it["_index"], "item": public_item(it)}))
        return evs

    def flush_done():
        evs = []
        full_output = []
        if not order:
            # 上游只返回空内容：也产出合法的空 message，避免客户端报「无输出」
            it = new_item("text", {"id": _new_id("msg_"), "type": "message", "status": "completed", "role": "assistant",
                                   "content": [], "_text": ""}, "text")
            evs.append(emit("response.output_item.added", {"output_index": 0, "item": {
                "id": it["id"], "type": "message", "status": "in_progress", "role": "assistant", "content": []}}))
        for key in order:
            it = items[key]
            idx = it["_index"]
            if it["_kind"] == "text":
                part = {"type": "output_text", "text": it["_text"], "annotations": []}
                evs.append(emit("response.output_text.done", {
                    "item_id": it["id"], "output_index": idx, "content_index": 0, "text": it["_text"]}))
                evs.append(emit("response.content_part.done", {
                    "item_id": it["id"], "output_index": idx, "content_index": 0, "part": part}))
                done_item = {"id": it["id"], "type": "message", "status": "completed", "role": "assistant", "content": [part]}
            else:
                if "added_sent" not in it:
                    evs.append(emit("response.output_item.added", {
                        "output_index": idx, "item": {k: v for k, v in public_item(it).items() if k != "status"} |
                                                     {"status": "in_progress", "arguments": ""}}))
                evs.append(emit("response.function_call_arguments.done", {
                    "item_id": it["id"], "output_index": idx, "arguments": it["arguments"]}))
                done_item = {"id": it["id"], "type": "function_call", "status": "completed",
                             "call_id": it["call_id"], "name": it["name"] or "tool", "arguments": it["arguments"]}
            full_output.append(done_item)
            evs.append(emit("response.output_item.done", {"output_index": idx, "item": done_item}))
        completed = dict(base_resp, status="completed", completed_at=int(time.time()), output=full_output,
                         usage=_usage_out(usage))
        evs.append(emit("response.completed", {"response": completed}))
        return evs

    try:
        for raw in byte_iter:
            if not raw:
                continue
            buf += raw
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                line = line.strip()
                if not line.startswith(b"data:"):
                    continue
                payload = line[5:].strip()
                if payload == b"[DONE]":
                    if not done_emitted:
                        done_emitted = True
                        for ev in flush_done():
                            yield ev
                    break
                try:
                    j = json.loads(payload.decode("utf-8", errors="replace"))
                except Exception:
                    continue
                for ev in handle_chunk(j):
                    yield ev
        if not done_emitted:
            done_emitted = True
            for ev in flush_done():
                yield ev
    finally:
        try:
            if hasattr(byte_iter, "close"):
                byte_iter.close()
        except Exception:
            pass

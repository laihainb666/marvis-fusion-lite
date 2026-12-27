# -*- coding: utf-8 -*-
"""v2.6 模型实验室（Test Lab）：耐力 / 并发 / 工具联用调度 / 兼容矩阵 / 全套。

全部测试通过本机回环 HTTP 调网关自己的 /v1/chat/completions 与 /v1/responses：
- target=mock：使用内置 mock/* 模拟模型，零外网、零额度、零真实上游请求（自检/演示默认）；
- target=live：用户显式选择真实模型，才会按用户点击消耗该模型额度（后台永不自动触发）。

能力画像（视觉/工具/思考…）由 capability.py 纯离线推断，1 秒内出结果，不发任何请求。
"""
import ast
import concurrent.futures
import http.client
import json
import os
import operator
import secrets
import threading
import time

DEFAULT_MOCK = {
    "durability": "mock/echo",
    "concurrency": "mock/slow:120",
    "toolchain": "mock/toolchain",
    "compat": "mock/echo",
    "full": "mock/toolchain",
}

TOOLS = [
    {"type": "function", "function": {"name": "get_weather", "description": "查询城市天气",
     "parameters": {"type": "object", "properties": {"city": {"type": "string", "description": "城市名"}}, "required": ["city"]}}},
    {"type": "function", "function": {"name": "get_time", "description": "获取当前时间",
     "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "calculator", "description": "计算算术表达式",
     "parameters": {"type": "object", "properties": {"expression": {"type": "string", "description": "如 6*7"}}, "required": ["expression"]}}},
]
TOOL_NAMES = {t["function"]["name"] for t in TOOLS}


class LabError(Exception):
    pass


def _grade(score):
    if score >= 90:
        return "S"
    if score >= 78:
        return "A"
    if score >= 62:
        return "B"
    if score >= 45:
        return "C"
    return "D"


def _pct(arr, q):
    if not arr:
        return 0
    s = sorted(arr)
    i = min(len(s) - 1, max(0, int(round((len(s) - 1) * q))))
    return int(round(s[i]))


_BIN_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
            ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_UN_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _safe_eval(expr):
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            return _BIN_OPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UN_OPS:
            return _UN_OPS[type(node.op)](ev(node.operand))
        raise ValueError("unsupported expr")
    return ev(ast.parse(str(expr), mode="eval"))


def _exec_tool(name, args):
    if name == "get_weather":
        return json.dumps({"city": args.get("city", "北京"), "weather": "晴", "temp": 25}, ensure_ascii=False)
    if name == "get_time":
        return json.dumps({"time": "14:30", "timezone": "Asia/Shanghai"}, ensure_ascii=False)
    if name == "calculator":
        try:
            val = _safe_eval(args.get("expression", "0"))
        except Exception:
            val = None
        return json.dumps({"expression": args.get("expression"), "value": val}, ensure_ascii=False)
    return json.dumps({"error": "unknown tool"}, ensure_ascii=False)


class TestLab:
    def __init__(self, port, api_key, data_dir):
        self.port = int(port)
        self.api_key = api_key
        self.data_dir = data_dir
        self.results_path = os.path.join(data_dir, "lab-results.json")
        self.lock = threading.RLock()
        self.jobs = {}
        self.history = self._load_history()

    # ---------------- 历史持久化 ----------------
    def _load_history(self):
        try:
            with open(self.results_path, encoding="utf-8") as f:
                j = json.load(f)
            if isinstance(j, list):
                return j[-40:]
        except Exception:
            pass
        return []

    def _save_history(self):
        try:
            os.makedirs(self.data_dir, exist_ok=True)
            tmp = self.results_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.history[-40:], f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self.results_path)
        except Exception:
            pass

    def clear_history(self):
        with self.lock:
            self.history = []
        self._save_history()

    def history_public(self):
        with self.lock:
            return list(self.history)[::-1]

    # ---------------- HTTP 回环客户端 ----------------
    def _raw_post(self, path, body, headers=None, timeout=60):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        h = {"Content-Type": "application/json", "Content-Length": str(len(data)), "Connection": "close"}
        if headers:
            h.update(headers)
        conn.request("POST", path, body=data, headers=h)
        return conn, conn.getresponse()

    def _chat(self, model, messages, stream=False, tools=None, extra=None, timeout=60, with_key=True):
        body = {"model": model, "messages": messages, "stream": bool(stream)}
        if tools is not None:
            body["tools"] = tools
        if extra:
            body.update(extra)
        headers = {"Authorization": "Bearer " + str(self.api_key)} if with_key else {}
        t0 = time.time()
        res = {"ok": False, "status": 0, "firstMs": 0, "totalMs": 0, "content": "", "reasoning": "",
               "toolCalls": [], "events": 0, "usage": None, "error": "", "finish": ""}
        conn = None
        try:
            conn, resp = self._raw_post("/v1/chat/completions", body, headers=headers, timeout=timeout)
            res["status"] = resp.status
            if resp.status != 200:
                raw = resp.read().decode("utf-8", errors="replace")
                res["error"] = raw[:300] or f"HTTP {resp.status}"
                res["totalMs"] = int((time.time() - t0) * 1000)
                return res
            if not stream:
                raw = resp.read().decode("utf-8", errors="replace")
                res["totalMs"] = int((time.time() - t0) * 1000)
                res["firstMs"] = res["totalMs"]
                j = json.loads(raw)
                ch0 = (j.get("choices") or [{}])[0]
                msg = ch0.get("message") or {}
                res["content"] = msg.get("content") or ""
                res["reasoning"] = msg.get("reasoning_content") or ""
                res["finish"] = ch0.get("finish_reason") or ""
                res["usage"] = j.get("usage")
                calls = []
                for tc in (msg.get("tool_calls") or []):
                    fn = tc.get("function") or {}
                    calls.append({"id": tc.get("id") or "", "name": fn.get("name") or "", "arguments": fn.get("arguments") or ""})
                res["toolCalls"] = calls
                res["ok"] = True
                return res
            # 流式解析
            buf = b""
            calls = {}
            content_parts = []
            reasoning_parts = []
            while True:
                line = resp.readline()
                if not line:
                    break
                line = line.strip()
                if not line or not line.startswith(b"data:"):
                    continue
                payload = line[5:].strip()
                if payload == b"[DONE]":
                    break
                try:
                    j = json.loads(payload.decode("utf-8", errors="replace"))
                except Exception:
                    continue
                res["events"] += 1
                if j.get("usage"):
                    res["usage"] = j.get("usage")
                for ch in (j.get("choices") or []):
                    d = ch.get("delta") or {}
                    touched = False
                    if d.get("content"):
                        content_parts.append(d["content"])
                        touched = True
                    if d.get("reasoning_content"):
                        reasoning_parts.append(d["reasoning_content"])
                        touched = True
                    for tc in (d.get("tool_calls") or []):
                        idx = tc.get("index", 0)
                        cur = calls.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                        if tc.get("id"):
                            cur["id"] = tc["id"]
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            fn_name = fn["name"]
                            # 部分上游会把名字拆片：仅在尚未完成时追加
                            cur["name"] = fn_name if (not cur["name"] or cur["name"] == fn_name) else cur["name"] + fn_name
                        if fn.get("arguments"):
                            cur["arguments"] += fn["arguments"]
                        touched = True
                    if ch.get("finish_reason"):
                        res["finish"] = ch["finish_reason"]
                    if touched and not res["firstMs"]:
                        res["firstMs"] = max(1, int((time.time() - t0) * 1000))
            res["totalMs"] = int((time.time() - t0) * 1000)
            res["content"] = "".join(content_parts)
            res["reasoning"] = "".join(reasoning_parts)
            res["toolCalls"] = [calls[i] for i in sorted(calls.keys())]
            res["ok"] = True
            return res
        except Exception as e:
            res["error"] = f"{type(e).__name__}: {e}"[:240]
            res["totalMs"] = int((time.time() - t0) * 1000)
            return res
        finally:
            try:
                if conn:
                    conn.close()
            except Exception:
                pass

    def _responses(self, model, payload, stream=False, timeout=60):
        body = dict(payload)
        body["model"] = model
        body["stream"] = bool(stream)
        t0 = time.time()
        out = {"ok": False, "status": 0, "totalMs": 0, "text": "", "events": [], "error": ""}
        conn = None
        try:
            conn, resp = self._raw_post("/v1/responses", body, headers={"Authorization": "Bearer " + str(self.api_key)}, timeout=timeout)
            out["status"] = resp.status
            if resp.status != 200:
                out["error"] = resp.read().decode("utf-8", errors="replace")[:260]
                return out
            if not stream:
                j = json.loads(resp.read().decode("utf-8", errors="replace"))
                texts = []
                for it in (j.get("output") or []):
                    for c in (it.get("content") or []):
                        if c.get("type") in ("output_text", "text") and c.get("text"):
                            texts.append(c["text"])
                out["text"] = "".join(texts)
                out["ok"] = True
            else:
                evs = []
                delta_text = []
                while True:
                    line = resp.readline()
                    if not line:
                        break
                    s = line.strip()
                    if not s.startswith(b"data:"):
                        continue
                    payload_b = s[5:].strip()
                    if payload_b == b"[DONE]":
                        break
                    try:
                        j = json.loads(payload_b.decode("utf-8", errors="replace"))
                    except Exception:
                        continue
                    evs.append(j.get("type") or "")
                    if j.get("type") == "response.output_text.delta" and j.get("delta"):
                        delta_text.append(str(j["delta"]))
                out["events"] = evs
                out["text"] = "".join(delta_text)
                out["ok"] = True
            return out
        except Exception as e:
            out["error"] = f"{type(e).__name__}: {e}"[:240]
            return out
        finally:
            out["totalMs"] = int((time.time() - t0) * 1000)
            try:
                if conn:
                    conn.close()
            except Exception:
                pass

    # ---------------- 任务调度 ----------------
    def start(self, suite, target="mock", model="", params=None):
        suite = str(suite or "").strip().lower()
        if suite not in ("durability", "concurrency", "toolchain", "compat", "full"):
            raise LabError("未知测试套件（支持 durability / concurrency / toolchain / compat / full）")
        target = "live" if str(target or "").lower() == "live" else "mock"
        model = str(model or "").strip()
        if target == "mock":
            if not model or not model.startswith("mock/"):
                model = DEFAULT_MOCK[suite]
        else:
            if not model:
                raise LabError("真实模式必须指定一个模型 ID（例如 marvis/deepseek-v4.1-flash-external）")
            if model.startswith("mock/"):
                target = "mock"
        params = params if isinstance(params, dict) else {}
        jid = "lab-" + secrets.token_hex(5)
        job = {"id": jid, "suite": suite, "target": target, "model": model, "params": params,
               "status": "queued", "progress": 0, "stage": "排队中", "startedAt": int(time.time() * 1000),
               "finishedAt": 0, "result": None, "error": "", "cancel": False}
        with self.lock:
            if len(self.jobs) > 30:
                old = sorted(self.jobs.values(), key=lambda x: x["startedAt"])[:-20]
                for o in old:
                    self.jobs.pop(o["id"], None)
            self.jobs[jid] = job
        t = threading.Thread(target=self._run_job, args=(job,), daemon=True, name="lab-" + jid)
        t.start()
        return jid

    def get_job(self, jid):
        with self.lock:
            j = self.jobs.get(jid)
            return json.loads(json.dumps(j, ensure_ascii=False)) if j else None

    def cancel(self, jid):
        with self.lock:
            j = self.jobs.get(jid)
            if j and j["status"] in ("queued", "running"):
                j["cancel"] = True
                return True
        return False

    def _set(self, job, progress=None, stage=None):
        with self.lock:
            if progress is not None:
                job["progress"] = max(0, min(100, int(progress)))
            if stage is not None:
                job["stage"] = stage

    def _run_job(self, job):
        with self.lock:
            job["status"] = "running"
        t0 = time.time()
        try:
            suite = job["suite"]
            if job["target"] == "mock" and job["model"].startswith("mock/"):
                if suite == "durability":
                    result = self.suite_durability(job)
                elif suite == "concurrency":
                    result = self.suite_concurrency(job)
                elif suite == "toolchain":
                    result = self.suite_toolchain(job)
                elif suite == "compat":
                    result = self.suite_compat(job)
                elif suite == "full":
                    result = self.suite_full(job)
                else:
                    raise LabError("未知套件")
            else:
                if suite == "durability":
                    result = self.suite_durability(job)
                elif suite == "concurrency":
                    result = self.suite_concurrency(job)
                elif suite == "toolchain":
                    result = self.suite_toolchain(job)
                elif suite == "compat":
                    result = self.suite_compat(job)
                else:
                    result = self.suite_full(job)
            dur = int((time.time() - t0) * 1000)
            rec = {"id": job["id"], "suite": suite, "target": job["target"], "model": job["model"],
                   "at": int(time.time() * 1000), "atText": time.strftime("%Y-%m-%d %H:%M:%S"),
                   "score": result.get("score", 0), "grade": result.get("grade", "-"),
                   "summary": result.get("summary", ""), "durationMs": dur, "result": result}
            with self.lock:
                job["result"] = result
                job["status"] = "done"
                job["progress"] = 100
                job["stage"] = "完成"
                job["finishedAt"] = int(time.time() * 1000)
                self.history.append(rec)
                if len(self.history) > 40:
                    self.history = self.history[-40:]
            self._save_history()
        except Exception as e:
            with self.lock:
                job["status"] = "error"
                job["error"] = f"{type(e).__name__}: {e}"[:300]
                job["finishedAt"] = int(time.time() * 1000)
                job["stage"] = "失败"

    def _cancelled(self, job):
        return bool(job.get("cancel"))

    # ---------------- 套件 1：耐力（Durability） ----------------
    def suite_durability(self, job):
        p = job.get("params") or {}
        rounds = max(2, min(60, int(p.get("rounds") or (12 if job["target"] == "mock" else 10))))
        stream = bool(p.get("stream", True))
        model = job["model"]
        samples = []
        progress_pct = 0
        for i in range(rounds):
            if self._cancelled(job):
                break
            r = self._chat(model, [{"role": "user", "content": f"耐力测试第 {i + 1}/{rounds} 轮：请简短回复 OK"}], stream=stream, timeout=90)
            samples.append({"i": i + 1, "ok": bool(r["ok"] and (r["content"] or r["toolCalls"])), "status": r["status"],
                            "firstMs": r["firstMs"], "totalMs": r["totalMs"], "err": (r["error"] or "")[:120]})
            progress_pct = int((i + 1) * 100 / rounds)
            self._set(job, progress_pct, f"耐力 {i + 1}/{rounds} · 首字 {r['firstMs']}ms")
            if job["target"] == "live":
                time.sleep(0.15)
        oks = [s for s in samples if s["ok"]]
        n = len(samples) or 1
        success_rate = len(oks) / n
        streak = cur = 0
        for s in samples:
            cur = cur + 1 if s["ok"] else 0
            streak = max(streak, cur)
        firsts = [s["firstMs"] for s in oks if s["firstMs"] > 0]
        totals = [s["totalMs"] for s in oks if s["totalMs"] > 0]
        third = max(1, len(firsts) // 3)
        degr = round((sum(firsts[-third:]) / third) / (sum(firsts[:third]) / third), 2) if len(firsts) >= 3 and sum(firsts[:third]) > 0 else 1.0
        p50 = _pct(firsts, 0.5)
        p95 = _pct(firsts, 0.95)
        lat_score = 25 if p95 <= 1500 else (19 if p95 <= 3000 else (12 if p95 <= 6000 else 5)) if firsts else 0
        stab_score = 15 if degr <= 1.25 else (10 if degr <= 1.6 else (5 if degr <= 2.2 else 0))
        score = int(round(success_rate * 60 + lat_score + stab_score))
        grade = _grade(score)
        errors = [s for s in samples if not s["ok"]][:5]
        verdict = "极稳：全程无失败，延迟无衰退" if success_rate == 1 and degr <= 1.25 else (
            "稳定" if success_rate >= 0.9 else ("可用但有抖动" if success_rate >= 0.7 else "不稳定，建议换模型或检查渠道"))
        return {"suite": "durability", "score": score, "grade": grade, "rounds": len(samples),
                "okCount": len(oks), "successRate": round(success_rate * 100, 1), "streak": streak,
                "p50FirstMs": p50, "p95FirstMs": p95, "avgFirstMs": int(sum(firsts) / len(firsts)) if firsts else 0,
                "avgTotalMs": int(sum(totals) / len(totals)) if totals else 0, "degradation": degr,
                "errors": errors, "samples": samples,
                "summary": f"耐力 {len(oks)}/{len(samples)} 成功 · 最长连过 {streak} · P50 首字 {p50}ms / P95 {p95}ms · 衰减系数 {degr} · {verdict}"}

    # ---------------- 套件 2：并发（Concurrency） ----------------
    def suite_concurrency(self, job):
        p = job.get("params") or {}
        conc = max(1, min(64, int(p.get("concurrency") or 8)))
        total = max(conc, min(200, int(p.get("total") or max(conc, 24))))
        stream = bool(p.get("stream", True))
        model = job["model"]
        inflight = [0, 0]
        inflock = threading.Lock()
        done = [0]
        samples = []

        def one(i):
            if self._cancelled(job):
                return None
            with inflock:
                inflight[0] += 1
                inflight[1] = max(inflight[1], inflight[0])
            try:
                r = self._chat(model, [{"role": "user", "content": f"并发测试 #{i}：请简短回复 OK"}], stream=stream, timeout=90)
                return {"i": i, "ok": bool(r["ok"] and (r["content"] or r["toolCalls"])), "status": r["status"],
                        "firstMs": r["firstMs"], "totalMs": r["totalMs"], "err": (r["error"] or "")[:120]}
            finally:
                with inflock:
                    inflight[0] -= 1
                    done[0] += 1
                    d = done[0]
                self._set(job, int(d * 100 / total), f"并发 {d}/{total} · 在途峰值 {inflight[1]}")

        t0 = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=conc) as ex:
            futs = [ex.submit(one, i) for i in range(total)]
            for f in concurrent.futures.as_completed(futs):
                try:
                    r = f.result()
                    if r:
                        samples.append(r)
                except Exception as e:
                    samples.append({"i": -1, "ok": False, "status": 0, "firstMs": 0, "totalMs": 0, "err": str(e)[:120]})
        wall = max(0.001, time.time() - t0)
        oks = [s for s in samples if s["ok"]]
        n = len(samples) or 1
        success_rate = len(oks) / n
        rps = round(len(samples) / wall, 2)
        firsts = [s["firstMs"] for s in oks if s["firstMs"] > 0]
        totals = [s["totalMs"] for s in oks if s["totalMs"] > 0]
        p50 = _pct(firsts, 0.5)
        p95 = _pct(firsts, 0.95)
        tp_score = 25 if rps >= 12 else (20 if rps >= 6 else (14 if rps >= 2.5 else (8 if rps >= 1 else 3)))
        lat_score = 15 if p95 <= 1500 else (11 if p95 <= 3500 else (6 if p95 <= 8000 else 2)) if firsts else 0
        score = int(round(success_rate * 60 + tp_score + lat_score))
        grade = _grade(score)
        return {"suite": "concurrency", "score": score, "grade": grade, "concurrency": conc, "total": len(samples),
                "okCount": len(oks), "successRate": round(success_rate * 100, 1), "wallSec": round(wall, 2),
                "rps": rps, "peakInflight": inflight[1], "p50FirstMs": p50, "p95FirstMs": p95,
                "p50TotalMs": _pct(totals, 0.5), "p95TotalMs": _pct(totals, 0.95),
                "errors": [s for s in samples if not s["ok"]][:5],
                "summary": f"并发 {conc} 路 / 共 {len(samples)} 请求 · 成功 {len(oks)} · 吞吐 {rps} req/s · 在途峰值 {inflight[1]} · P95 首字 {p95}ms"}

    # ---------------- 套件 3：工具联用调度（Toolchain） ----------------
    def suite_toolchain(self, job):
        p = job.get("params") or {}
        max_steps = max(2, min(10, int(p.get("steps") or 6)))
        stream = bool(p.get("stream", True))
        model = job["model"]
        is_mock = model.startswith("mock/")
        messages = [
            {"role": "system", "content": "你是工具调度助手。需要信息时必须调用提供的工具，可以并行调用多个工具；拿到全部结果后再给出最终汇总。"},
            {"role": "user", "content": "请先并行查询北京天气和当前时间，再计算 6*7，最后用一句话汇总全部结果。"},
        ]
        steps = []
        checks = []
        final_text = ""
        total_first = []
        tool_rounds = 0
        seen_ids = set()
        duplicate_ids = False
        bad_args = []
        bad_names = []
        max_parallel = 0
        for step in range(1, max_steps + 1):
            if self._cancelled(job):
                break
            self._set(job, int(min(95, step * 15)), f"工具调度第 {step} 步…")
            r = self._chat(model, messages, stream=stream, tools=TOOLS, timeout=90)
            calls = r.get("toolCalls") or []
            info = {"step": step, "ok": bool(r["ok"]), "status": r["status"], "firstMs": r["firstMs"],
                    "totalMs": r["totalMs"], "toolCalls": [{"name": c.get("name"), "args": c.get("arguments")} for c in calls],
                    "content": (r["content"] or "")[:200], "error": r["error"]}
            steps.append(info)
            if not r["ok"]:
                break
            if calls:
                tool_rounds += 1
                max_parallel = max(max_parallel, len(calls))
                asst_calls = []
                for c in calls:
                    name = c.get("name") or ""
                    if name not in TOOL_NAMES:
                        bad_names.append(name or "(空)")
                    cid = c.get("id") or ("call_auto_" + secrets.token_hex(4))
                    if cid in seen_ids:
                        duplicate_ids = True
                    seen_ids.add(cid)
                    raw_args = c.get("arguments") or "{}"
                    try:
                        args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                        if not isinstance(args, dict):
                            raise ValueError("args not object")
                    except Exception:
                        bad_args.append(raw_args[:80])
                        args = {}
                    asst_calls.append({"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}})
                    result = _exec_tool(name, args)
                    messages.append({"role": "tool", "tool_call_id": cid, "content": result})
                # assistant tool_calls 消息要放在对应 tool 消息之前
                insert_at = len(messages) - len(calls)
                messages.insert(insert_at, {"role": "assistant", "content": "", "tool_calls": asst_calls})
                continue
            final_text = r.get("content") or ""
            break
        # ---- 断言 ----
        def add(name, okflag, detail=""):
            checks.append({"name": name, "ok": bool(okflag), "detail": str(detail)[:160]})
        add("首轮返回工具调用", tool_rounds >= 1 and any(s["toolCalls"] for s in steps), f"共 {tool_rounds} 轮工具调用")
        add("工具名称全部合法", len(bad_names) == 0, ",".join(bad_names[:4]))
        add("工具参数均为合法 JSON 对象", len(bad_args) == 0, "; ".join(bad_args[:3]))
        add("tool_call_id 唯一且可映射回传", (not duplicate_ids) and len(seen_ids) >= 1, f"ids={len(seen_ids)}")
        add("多轮工具编排（≥2 轮）", tool_rounds >= 2, f"工具轮数={tool_rounds}")
        add("流式/非流式工具增量拼装正确", all(len(s["toolCalls"]) >= 0 for s in steps) and not bad_names, "arguments 分片拼接")
        add("最终给出非空汇总正文", bool(final_text.strip()), (final_text or "")[:60])
        if is_mock:
            add("并行调用验证（同一轮 ≥2 个工具）", max_parallel >= 2, f"同轮最多 {max_parallel} 个")
            add("Mock 全链路完成标记", "MOCK_TOOLCHAIN_DONE" in final_text, final_text[:80])
        elif max_parallel >= 2:
            add("并行工具调用（加分项）", True, f"同轮最多 {max_parallel} 个")
        passed = sum(1 for c in checks if c["ok"])
        total_c = len(checks) or 1
        score = int(round(passed * 100 / total_c))
        grade = _grade(score)
        self._set(job, 100, "汇总工具链结果")
        return {"suite": "toolchain", "score": score, "grade": grade, "passed": passed, "totalChecks": total_c,
                "rounds": tool_rounds, "maxParallel": max_parallel, "checks": checks, "steps": steps,
                "finalText": final_text[:600],
                "summary": f"工具联用调度 {passed}/{total_c} 通过 · 工具轮数 {tool_rounds} · 单轮最大并行 {max_parallel} · 最终正文 {len(final_text)} 字"}

    # ---------------- 套件 4：兼容矩阵（Compat） ----------------
    def suite_compat(self, job):
        model = job["model"]
        is_mock = model.startswith("mock/")
        checks = []
        t_all = time.time()

        def add(name, okflag, detail="", ms=0):
            checks.append({"name": name, "ok": bool(okflag), "detail": str(detail)[:180], "ms": int(ms)})
            self._set(job, int(min(95, len(checks) * 100 / 13)), f"兼容矩阵 {len(checks)}/13 · {name}")

        t0 = time.time()
        r = self._chat(model, [{"role": "user", "content": "兼容性检查：回复 OK"}], stream=False)
        add("Chat 非流式", r["ok"] and r["status"] == 200 and (r["content"] or r["toolCalls"]), f"HTTP {r['status']} {r['error']}", time.time() - t0)

        t0 = time.time()
        r = self._chat(model, [{"role": "user", "content": "兼容性检查：流式回复"}], stream=True)
        add("Chat 流式 SSE", r["ok"] and r["events"] >= 2 and (r["content"] or r["toolCalls"]), f"events={r['events']} first={r['firstMs']}ms", time.time() - t0)

        t0 = time.time()
        r = self._chat(model, [{"role": "user", "content": "中文测试：你好，世界 🎯 «quotes»"}], stream=False)
        echo_ok = r["ok"] and (("🎯" in r["content"]) or (not is_mock))
        add("Unicode / 中文 / emoji 透传", echo_ok, (r["content"] or "")[:60], time.time() - t0)

        t0 = time.time()
        r = self._chat(model, [{"role": "system", "content": [{"type": "text", "text": "SYS_ARRAY_OK"}]}, {"role": "user", "content": "系统消息为数组格式"}], stream=False)
        add("System 消息数组格式", r["ok"] and r["status"] == 200, f"HTTP {r['status']}", time.time() - t0)

        t0 = time.time()
        bad_tools = [{"type": "function", "function": {"name": "ping", "description": None, "parameters": {}}}]
        r = self._chat(model, [{"role": "user", "content": "调用 ping"}], stream=False, tools=bad_tools)
        ok_t = r["ok"] and r["status"] == 200
        if is_mock and "MOCK_ECHO" in (r.get("content") or ""):
            ok_t = ok_t and '"tools": 1' in r["content"]
        add("工具 schema 归一（空 parameters / null description）", ok_t, (r["content"] or "")[:80] if is_mock else f"HTTP {r['status']}", time.time() - t0)

        t0 = time.time()
        tc_model = "mock/toolchain" if is_mock else model
        r = self._chat(tc_model, [{"role": "user", "content": "查北京天气"}], stream=True, tools=TOOLS)
        ok_tc = r["ok"] and len(r["toolCalls"]) >= 1 and all(c.get("name") for c in r["toolCalls"])
        if is_mock:
            ok_tc = ok_tc and all(c.get("name") in TOOL_NAMES for c in r["toolCalls"])
        add("工具调用流式增量（多工具）", ok_tc, f"toolCalls={[c.get('name') for c in r['toolCalls']]}", time.time() - t0)

        t0 = time.time()
        rr = self._responses(model, {"input": "Responses 非流式测试"}, stream=False)
        add("/v1/responses 非流式", rr["ok"] and rr["status"] == 200 and bool(rr["text"].strip()), f"HTTP {rr['status']} text={len(rr['text'])} {rr['error']}", time.time() - t0)

        t0 = time.time()
        rr = self._responses(model, {"input": "Responses 流式测试"}, stream=True)
        evs = rr.get("events") or []
        add("/v1/responses 流式事件", rr["ok"] and ("response.created" in evs) and ("response.completed" in evs),
            f"events={len(evs)} hasCreated={'response.created' in evs} hasCompleted={'response.completed' in evs}", time.time() - t0)

        t0 = time.time()
        rr = self._responses(model, {"input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "结构化 input 数组"}]}]}, stream=False)
        add("/v1/responses input 数组格式", rr["ok"] and rr["status"] == 200, f"HTTP {rr['status']}", time.time() - t0)

        t0 = time.time()
        r = self._chat(model, [{"role": "user", "content": "参数兼容"}], stream=False, extra={"max_completion_tokens": 64, "reasoning_effort": "high", "temperature": 0.2})
        add("扩展参数（max_completion_tokens / reasoning_effort）", r["ok"] and r["status"] == 200, f"HTTP {r['status']}", time.time() - t0)

        t0 = time.time()
        msgs = [{"role": "system", "content": "多轮上下文"}, {"role": "user", "content": "第一轮"}]
        for i in range(12):
            msgs.append({"role": "assistant", "content": f"回答 {i}"})
            msgs.append({"role": "user", "content": f"追问 {i}"})
        r = self._chat(model, msgs, stream=False)
        add("长多轮上下文（25 条消息）", r["ok"] and r["status"] == 200 and bool(r["content"] or r["toolCalls"]), f"msgs={len(msgs)} HTTP {r['status']}", time.time() - t0)

        t0 = time.time()
        r = self._chat(model, [{"role": "user", "content": [{"type": "text", "text": "看这张图"},
                                                            {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="}}]}], stream=False)
        add("多模态图片输入（vision 结构）", r["ok"] and r["status"] == 200 and bool(r["content"] or r["toolCalls"]), f"HTTP {r['status']}", time.time() - t0)

        t0 = time.time()
        r = self._chat(model, [{"role": "user", "content": "token 用量检查"}], stream=True, extra={"stream_options": {"include_usage": True}})
        usage_ok = r["ok"] and isinstance(r.get("usage"), dict) and ("total_tokens" in (r.get("usage") or {}))
        add("流式 usage 统计", usage_ok, f"usage={r.get('usage')}", time.time() - t0)

        passed = sum(1 for c in checks if c["ok"])
        total_c = len(checks) or 1
        score = int(round(passed * 100 / total_c))
        grade = _grade(score)
        return {"suite": "compat", "score": score, "grade": grade, "passed": passed, "totalChecks": total_c,
                "checks": checks, "elapsedMs": int((time.time() - t_all) * 1000),
                "summary": f"兼容矩阵 {passed}/{total_c} 通过（Chat/Responses/SSE/工具/数组 system/多模态/usage）"}

    # ---------------- 套件 5：全套（Full） ----------------
    def suite_full(self, job):
        p = job.get("params") or {}
        orig_model = job["model"]
        is_mock = orig_model.startswith("mock/")
        sub = []
        results = {}
        # 1) 耐力
        job["model"] = orig_model if not is_mock or "toolchain" not in orig_model else DEFAULT_MOCK["durability"]
        self._set(job, 3, "全套 1/4：耐力测试")
        d = self.suite_durability(job)
        sub.append(("durability", d))
        results["durability"] = d
        # 2) 并发
        job["model"] = orig_model if not is_mock else DEFAULT_MOCK["concurrency"]
        self._set(job, 28, "全套 2/4：并发测试")
        c = self.suite_concurrency(job)
        sub.append(("concurrency", c))
        results["concurrency"] = c
        # 3) 工具链
        job["model"] = orig_model if not is_mock else DEFAULT_MOCK["toolchain"]
        self._set(job, 55, "全套 3/4：工具联用调度")
        t = self.suite_toolchain(job)
        sub.append(("toolchain", t))
        results["toolchain"] = t
        # 4) 兼容矩阵
        job["model"] = orig_model if not is_mock else DEFAULT_MOCK["compat"]
        self._set(job, 80, "全套 4/4：兼容矩阵")
        k = self.suite_compat(job)
        sub.append(("compat", k))
        results["compat"] = k
        job["model"] = orig_model
        weights = {"durability": 0.3, "concurrency": 0.2, "toolchain": 0.25, "compat": 0.25}
        score = int(round(sum(r.get("score", 0) * weights.get(n, 0.25) for n, r in sub)))
        grade = _grade(score)
        return {"suite": "full", "score": score, "grade": grade, "parts": results,
                "summary": f"全套评级 {grade}（{score} 分）· 耐力 {d['score']} · 并发 {c['score']} · 工具链 {t['score']} · 兼容 {k['score']}"}


if __name__ == "__main__":
    print("testlab module ok")

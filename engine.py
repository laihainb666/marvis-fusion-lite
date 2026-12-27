"""v2.8 引擎内核（Engine Core）：把原先散落在 server._dispatch_with_fallback 的链式逻辑
收敛为「阶段化执行引擎」——指令层 → 分段路由 → 别名解析 → 响应缓存/并发合并 → 弹性调度。

特点：
  · 每个阶段独立计时、独立计数、异常熔断（fail-open 不拖垮主链）；
  · 记录最近 40 条管线 trace（每阶段耗时、命中标记、总耗时），供 /api/engine 实时查看；
  · 阶段顺序固定、只读配置热生效；新增能力只要加一个阶段，不必改 server 调度代码。

本模块不 import server（避免循环依赖）：server 在启动时 configure(cfg_getter, log, models_fn, local_fn)。
"""

import json
import threading
import time
import uuid
from collections import deque

TL = threading.local()


def reset_tl():
    TL.force_reasoning = None
    TL.jb_override = None
    TL.fp_override = None
    TL.sys_prepend = []
    TL.sys_append = []
    TL.handoff = False
    TL.directives = []
    TL.directive_errors = []


def req_overrides():
    """给管线（pipeline.apply_body_and_headers）与 _mv_chat 的本次请求覆盖槽。"""
    return {
        "jailbreak": getattr(TL, "jb_override", None),
        "fingerprint": getattr(TL, "fp_override", None),
        "sysPrepend": list(getattr(TL, "sys_prepend", []) or []),
        "sysAppend": list(getattr(TL, "sys_append", []) or []),
        "handoff": bool(getattr(TL, "handoff", False)),
    }


def _local_payload(model, text, stream, cmd=""):
    cid = "chatcmpl-fusion-" + uuid.uuid4().hex[:16]
    now = int(time.time())
    if not stream:
        return ("json", 200, {
            "id": cid, "object": "chat.completion", "created": now, "model": model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            "fusion": {"local": True, "command": cmd or ""},
        }, model, 0)
    lines = text.split("\n")

    def gen():
        head = {"id": cid, "object": "chat.completion.chunk", "created": now, "model": model,
                "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": None}]}
        yield ("data: " + json.dumps(head, ensure_ascii=False) + "\n\n").encode("utf-8")
        for i, ln in enumerate(lines):
            piece = ln + ("\n" if i < len(lines) - 1 else "")
            if not piece:
                continue
            d = {"id": cid, "object": "chat.completion.chunk", "created": now, "model": model,
                 "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}]}
            yield ("data: " + json.dumps(d, ensure_ascii=False) + "\n\n").encode("utf-8")
        fin = {"id": cid, "object": "chat.completion.chunk", "created": now, "model": model,
               "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
               "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}
        yield ("data: " + json.dumps(fin, ensure_ascii=False) + "\n\n").encode("utf-8")
        yield b"data: [DONE]\n\n"

    return ("sse", 200, gen(), model, 0)


class Engine:
    def __init__(self, version="2.8.0-py"):
        self.version = version
        self.lock = threading.Lock()
        self.cfg_getter = lambda: {}
        self.log = lambda *a, **k: None
        self.models_fn = None
        self.local_fn = None
        self.traces = deque(maxlen=40)
        self.stages = [
            {"id": "directives", "name": "指令层", "enabled": True,
             "desc": "解析消息开头的 /model /think /temp /maxtok /jb /fp /sys /handoff /say；/help 等本地即时应答"},
            {"id": "segment", "name": "分段路由", "enabled": True,
             "desc": "按模型前缀/通配、关键词、长文、多轮、图片改写目标模型（routeSegments 开启时生效）"},
            {"id": "alias", "name": "别名解析", "enabled": True,
             "desc": "fast / cheap / vision / long / thinking / best / mock 等别名 → 具体模型（离线能力画像挑）"},
            {"id": "cache", "name": "响应缓存 / 并发合并", "enabled": True,
             "desc": "cacheKit 开启且 temperature≤0.01 的非流式请求命中缓存；相同并发请求 SingleFlight 只打上游一次"},
            {"id": "resilience", "name": "弹性调度", "enabled": True,
             "desc": "同模型轻量重试 → 自动回退 → 熔断分级退避 → 自适应闸门"},
        ]
        self.stage_order = [s["id"] for s in self.stages]
        self.reset_stats()

    def configure(self, cfg_getter=None, log=None, models_fn=None, local_fn=None):
        if cfg_getter:
            self.cfg_getter = cfg_getter
        if log:
            self.log = log
        if models_fn:
            self.models_fn = models_fn
        if local_fn:
            self.local_fn = local_fn

    def reset_stats(self):
        with self.lock:
            self.total = 0
            self.local_count = 0
            self.err_count = 0
            self.hits = {sid: 0 for sid in self.stage_order}
            self.runs = {sid: 0 for sid in self.stage_order}
            self.ms_sum = {sid: 0.0 for sid in self.stage_order}
            self.ms_max = {sid: 0.0 for sid in self.stage_order}
            self.errs = {sid: 0 for sid in self.stage_order}
            self.traces.clear()
            self.since = int(time.time() * 1000)

    def _rec(self, sid, ms, hit=False, err=False):
        with self.lock:
            self.runs[sid] = self.runs.get(sid, 0) + 1
            self.ms_sum[sid] = self.ms_sum.get(sid, 0.0) + ms * 1000.0
            self.ms_max[sid] = max(self.ms_max.get(sid, 0.0), ms * 1000.0)
            if hit:
                self.hits[sid] = self.hits.get(sid, 0) + 1
            if err:
                self.errs[sid] = self.errs.get(sid, 0) + 1

    def snapshot(self):
        with self.lock:
            total = self.total
            stages = []
            for s in self.stages:
                sid = s["id"]
                runs = self.runs.get(sid, 0)
                stages.append({
                    "id": sid, "name": s["name"], "desc": s["desc"], "enabled": s["enabled"],
                    "runs": runs, "hits": self.hits.get(sid, 0),
                    "hitRate": (round(self.hits.get(sid, 0) * 100.0 / runs, 1) if runs else 0.0),
                    "avgMs": (round(self.ms_sum.get(sid, 0.0) / runs, 2) if runs else 0.0),
                    "maxMs": round(self.ms_max.get(sid, 0.0), 2),
                    "errors": self.errs.get(sid, 0),
                })
            traces = list(self.traces)[:20]
            return {"ok": True, "version": self.version, "total": total, "local": self.local_count,
                    "errors": self.err_count, "since": self.since, "stages": stages,
                    "order": list(self.stage_order), "traces": traces}

    # ------------------------------------------------------------------ 执行链
    def run(self, model, body_obj, orig_model, final):
        """执行一次完整请求链。final(model, body_obj, orig_model) -> (kind, status, payload, used_model, fb_from)"""
        import directives as directives_mod
        import route_segments
        import providers as provider_reg
        import cachekit

        reset_tl()
        t0 = time.perf_counter()
        cfg = self.cfg_getter() or {}
        trace = {"ts": int(time.time() * 1000), "model": model, "in": model, "out": model,
                 "flags": [], "stageMs": {}, "totalMs": 0.0, "ok": True, "local": False}
        local_reply = None

        # ---------------- 1) 指令层 ----------------
        s = time.perf_counter()
        try:
            dres = directives_mod.parse_and_apply(self, model, body_obj, orig_model, cfg, self.local_fn)
            if dres.get("model"):
                model = dres["model"]
                orig_model = dres.get("orig_model") or model
            if dres.get("body") is not None:
                body_obj = dres["body"]
            if dres.get("applied"):
                trace["flags"] += ["cmd:" + x for x in dres["applied"]]
            if dres.get("errors"):
                trace["flags"] += ["cmderr:" + e for e in dres["errors"]]
                try:
                    self.log("[指令] " + "；".join(dres["errors"]), "warn", tag="请求")
                except Exception:
                    pass
            if dres.get("local"):
                trace["local"] = True
                trace["localCmd"] = dres["local"].get("cmd") or ""
                local_reply = dres["local"]
        except Exception as e:
            self._rec("directives", time.perf_counter() - s, err=True)
            try:
                self.log(f"[引擎] 指令层异常（已跳过）：{type(e).__name__}: {e}", "warn")
            except Exception:
                pass
        else:
            self._rec("directives", time.perf_counter() - s, hit=bool(local_reply or trace["flags"]))
        trace["stageMs"]["directives"] = round((time.perf_counter() - s) * 1000.0, 2)
        trace["out"] = model

        if local_reply:
            text = local_reply.get("text") or ""
            kind, status, payload, um, fbf = _local_payload(model, text, bool(body_obj.get("stream")), local_reply.get("cmd") or "")
            trace["totalMs"] = round((time.perf_counter() - t0) * 1000.0, 2)
            with self.lock:
                self.total += 1
                self.local_count += 1
                self.traces.appendleft(trace)
            return kind, status, payload, um, fbf

        # ---------------- 2) 分段路由 ----------------
        s = time.perf_counter()
        seg_hit = False
        try:
            if isinstance(model, str) and (cfg.get("routeSegments") or {}).get("enabled"):
                seg = route_segments.resolve(model, body_obj, cfg.get("routeSegments"))
                if seg and seg.get("target") and seg["target"] != model:
                    seg_from = model
                    model = seg["target"]
                    body_obj = {**body_obj, "model": model}
                    orig_model = model
                    seg_hit = True
                    trace["flags"].append("seg:" + str(seg.get("ruleName") or "") + "->" + model)
                    try:
                        self.log(f"[分段路由] {seg_from} 命中「{seg.get('ruleName')}」→ {model}（{seg.get('strategy')}）", "info", tag="请求")
                    except Exception:
                        pass
        except Exception as e:
            self._rec("segment", time.perf_counter() - s, err=True)
            try:
                self.log(f"[引擎] 分段路由异常（已跳过）：{type(e).__name__}: {e}", "warn")
            except Exception:
                pass
        else:
            self._rec("segment", time.perf_counter() - s, hit=seg_hit)
        trace["stageMs"]["segment"] = round((time.perf_counter() - s) * 1000.0, 2)
        trace["out"] = model

        # ---------------- 3) 别名解析 ----------------
        s = time.perf_counter()
        alias_hit = False
        try:
            if isinstance(model, str) and model and "/" not in model and (
                    model in provider_reg.ALIAS_NAMES or model in (cfg.get("aliases") or {})):
                ms = self.models_fn() if self.models_fn else []
                tgt, src = provider_reg.resolve_alias(model, cfg.get("aliases") or {}, ms or [])
                if tgt and tgt != model:
                    alias_from = model
                    model = tgt
                    body_obj = {**body_obj, "model": tgt}
                    orig_model = tgt
                    alias_hit = True
                    trace["flags"].append("alias:" + alias_from + "(" + str(src) + ")->" + tgt)
                    try:
                        self.log(f"[模型别名] {alias_from}（{src}）→ {tgt}", "info", tag="请求")
                    except Exception:
                        pass
        except Exception as e:
            self._rec("alias", time.perf_counter() - s, err=True)
            try:
                self.log(f"[引擎] 别名解析异常（已跳过）：{type(e).__name__}: {e}", "warn")
            except Exception:
                pass
        else:
            self._rec("alias", time.perf_counter() - s, hit=alias_hit)
        trace["stageMs"]["alias"] = round((time.perf_counter() - s) * 1000.0, 2)
        trace["out"] = model

        # ---------------- 4) 响应缓存 / 并发合并 ----------------
        s = time.perf_counter()
        ck = cfg.get("cacheKit") or {}
        ckey = None
        cache_hit = False
        try:
            if ck.get("enabled") and not body_obj.get("stream"):
                temp = body_obj.get("temperature")
                if temp is None or float(temp) <= 0.01:
                    ckey = cachekit.cache_key(model, body_obj)
                    hit = cachekit.RESP_CACHE.get(ckey)
                    if hit is not None:
                        cache_hit = True
                        trace["flags"].append("cache:hit")
                        trace["stageMs"]["cache"] = round((time.perf_counter() - s) * 1000.0, 2)
                        trace["stageMs"]["resilience"] = 0.0
                        self._rec("cache", time.perf_counter() - s, hit=True)
                        self._rec("resilience", 0.0, hit=False)
                        trace["totalMs"] = round((time.perf_counter() - t0) * 1000.0, 2)
                        with self.lock:
                            self.total += 1
                            self.traces.appendleft(trace)
                        return "json", 200, hit, model, ""
        except Exception as e:
            ckey = None
            self._rec("cache", time.perf_counter() - s, err=True)
            try:
                self.log(f"[引擎] 缓存层异常（已跳过）：{type(e).__name__}: {e}", "warn")
            except Exception:
                pass
        trace["stageMs"]["cache"] = round((time.perf_counter() - s) * 1000.0, 2)
        if not cache_hit:
            self._rec("cache", time.perf_counter() - s, hit=False)

        def _run_final():
            res = final(model, body_obj, orig_model)
            if ckey and res[0] == "json":
                try:
                    cachekit.RESP_CACHE.put(ckey, res[2], ck.get("ttlSec", 60))
                except Exception:
                    pass
            return res

        # ---------------- 5) 弹性调度 ----------------
        s = time.perf_counter()
        try:
            if ckey:
                res = cachekit.SINGLE_FLIGHT.do(ckey, _run_final)
            else:
                res = _run_final()
            self._rec("resilience", time.perf_counter() - s, hit=bool(ckey))
            if len(res) >= 5 and res[4]:
                trace["flags"].append("fallback:" + str(res[4]) + "->" + str(res[3]))
            return res
        except Exception:
            self._rec("resilience", time.perf_counter() - s, err=True)
            trace["ok"] = False
            raise
        finally:
            trace["stageMs"]["resilience"] = round((time.perf_counter() - s) * 1000.0, 2)
            trace["totalMs"] = round((time.perf_counter() - t0) * 1000.0, 2)
            with self.lock:
                self.total += 1
                if not trace["ok"]:
                    self.err_count += 1
                self.traces.appendleft(trace)

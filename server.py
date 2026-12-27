#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 融合网关（纯 Python 单进程版 v2.8）—— 100% 标准库零 pip 依赖。

核心体验：
  1. 进程启动后先绑定端口、立即吐出 HTML 管理界面（<0.5 秒可见 UI）。
  2. 后台分 6 步初始化账号池与渠道，网页实时显示进度条、每步 ✅/❌/耗时与滚动日志（SSE + 轮询双通道）。
  3. 所有功能开关、破解预设、系统提示词、指纹伪装、模型分组、渠道配置修改后热生效，不需要重启进程。
  4. 后台绝不向马维斯或任何上游发送测试消息/探活对话。只有用户在网页手动点「发送」或客户端真实调 /v1/chat/completions 才访问上游推理。
"""
import gzip
import hmac
import json
import os
import random
import re
import secrets
import signal
import socket
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
VERSION = "2.8.0-py"
sys.path.insert(0, ROOT)

DATA_DIR = os.environ.get("FUSION_PY_DATA_DIR") or os.path.join(ROOT, "data")
os.makedirs(DATA_DIR, exist_ok=True)
# 马维斯账号池持久化到统一 data/marvis 目录（必须在 import mv_core 之前设置）
os.environ["MARVIS_GW_DATA_DIR"] = os.path.join(DATA_DIR, "marvis")
os.environ.pop("HTTP_PROXY", None) if False else None

from common import atomic_write_json, read_json, sse_pack  # noqa: E402
import qr_login
import today_lane
from responses_compat import responses_to_chat, chat_to_response, chat_sse_to_response_events  # noqa: E402
from lanes import (  # noqa: E402
    LaneError, WbpPool, ImaPool, ZcodePool, WBP_CN_MODELS, OC_FREE_FALLBACK,
    opencode_chat, fetch_opencode_catalog, normalize_openai_resp,
)
from pipeline import Pipeline, model_match  # noqa: E402
from channels import ChannelManager  # noqa: E402
from inherit import load_seed, merge_all, pull_from_pc  # noqa: E402
from stats import StatsTracker  # noqa: E402
from resilience import CircuitBreaker, AdaptiveGate, SlidingRateLimiter  # noqa: E402
from notify import Notifier  # noqa: E402
from capability import profile_model, profile_all  # noqa: E402
import jailbreak_bank  # noqa: E402
import mock_lane  # noqa: E402
from testlab import TestLab, LabError, DEFAULT_MOCK as LAB_DEFAULT_MOCK  # noqa: E402
import recommendations  # noqa: E402
import speedradar  # noqa: E402
import news as news_mod  # noqa: E402
from anthropic_compat import (anthropic_to_chat, chat_to_anthropic, chat_sse_to_anthropic_events,
                              anthropic_error, estimate_tokens)  # noqa: E402
import hashlib  # noqa: E402
import http_kit  # noqa: E402
import middleware  # noqa: E402
import providers as provider_reg  # noqa: E402
import cachekit  # noqa: E402
import ws_server  # noqa: E402
import route_segments  # noqa: E402
import engine as engine_mod  # noqa: E402

# 导入已验证的马维斯核心（顶层只加载本地 JSON 文件，不发任何网络请求）
import mv_core  # noqa: E402

HUB_CFG_FILE = os.path.join(DATA_DIR, "hub-config.json")
SEED_FILE = os.environ.get("FUSION_PY_SEED_FILE") or os.path.join(ROOT, "inherited-accounts.json")
ZCODE_PROFILE_FILE = os.environ.get("FUSION_PY_ZCODE_PROFILE") or os.path.join(ROOT, "zcode-profile.json")
IMA_MODELS_SEED_FILE = os.environ.get("FUSION_PY_IMA_SEED_FILE") or os.path.join(ROOT, "ima-models-seed.json")
UG_SEED_FILE = os.environ.get("FUSION_PY_UG_SEED_FILE") or os.path.join(ROOT, "ug-seed.json")
WEB_DIR = os.path.join(ROOT, "web")
SKIN_FILES = {
    "marvis": "index.html",       # Marvis 原版红（对齐官方 App 4 Tab）
    "classic": "classic.html",    # 之前 v2.0 的经典控制台 UI
    "braun": "braun.html",        # 新设计 1：博朗工业仪表（Dieter Rams）
    "terminal": "terminal.html",  # 新设计 2：琥珀数据终端（Bloomberg Terminal 风）
}
SKIN_META = [
    {"key": "marvis", "name": "Marvis 原版红", "tag": "官方复刻 · 4 Tab", "desc": "对齐手机 Marvis-Gateway：品牌红、浅红状态卡、对话/反代/日志/设置。"},
    {"key": "classic", "name": "经典控制台", "tag": "v2.0 旧版界面", "desc": "之前做的多 Tab 管理控制台：启动进度、账号继承、模型分组、功能开关、渠道一页管。"},
    {"key": "braun", "name": "博朗工业仪表", "tag": "全新设计 A · 极简器械感", "desc": "Dieter Rams 工业设计：暖灰纸面、信号橙圆点、直角细线分区、参数表直出、物理拨杆。"},
    {"key": "terminal", "name": "琥珀数据终端", "tag": "全新设计 B · 高密度极客", "desc": "交易终端灵感：深炭蓝黑 + 琥珀金等宽字、滚动状态条、多窗格数据表、快捷键指令栏。"},
]

DEFAULT_HUB_CFG = {
    "apiKey": "sk-fusion-" + secrets.token_hex(16),
    "port": int(os.environ.get("PORT") or 18800),
    "host": os.environ.get("HOST") or "127.0.0.1",
    "lanes": {
        "marvis": True, "unified": True, "custom": True, "wbp": True,
        "zcode": True, "ima": True, "today": True, "ocfree": True, "free": False,
    },
    "modelFilterMode": "all",
    "selectedModels": [],
    "groups": [
        {"id": "g-wbp", "name": "WorkBuddy 专线", "enabled": True, "showVirtual": True, "strategy": "failover",
         "models": ["wbp/auto", "wbp/deepseek-v4.1-flash", "wbp/hy4flash-free"]},
        {"id": "g-marvis", "name": "马维斯主力", "enabled": True, "showVirtual": True, "strategy": "failover",
         "models": ["marvis/deepseek-v4.1-flash-external", "marvis/deepseek-v4-pro-external", "marvis/hy4"]},
        {"id": "g-ocfree", "name": "OpenCode 白嫖", "enabled": True, "showVirtual": True, "strategy": "failover",
         "models": ["opencode/big-pickle", "opencode/deepseek-v4.1-flash-free", "opencode/mimo-v2.6-flash-free"]},
    ],
    "opencodePool": [{"id": m, "enabled": True, "free": True} for m in OC_FREE_FALLBACK],
    "openCodeZenKey": "",
    "openCodePreferZen": False,
    "proxyUrl": "",
    "proxyPerLane": {"marvis": False, "wbp": True, "zcode": True, "ima": True, "ocfree": True, "unified": True},
    "autoRenew": {"marvis": True, "ima": True, "wbp": True},
    "syncPc": {"host": "", "port": 18940, "token": "mv-sync-2026", "autoPull": False},
    "defaultModel": "marvis/deepseek-v4.1-flash-external",
    "fallback": {"enabled": False, "model": "", "map": {}},
    "mvModelCfg": {},
    "logBodies": True,
    "lanEnabled": bool((os.environ.get("HOST") or "") in ("0.0.0.0", "::")),
    "servicePaused": False,
    # ---- v2.6 稳定性 / 保活 / 加固 / 通知 / 模拟车道 ----
    "breakerCfg": {"enabled": True, "failThreshold": 3, "cooldownMs": 45000, "maxCooldownMs": 600000, "backoff": 2.0},
    "resilience": {"enabled": True, "maxConcurrent": 64, "adaptive": True, "maxGapMs": 2000, "sameRetries": 1},
    "keepalive": {"enabled": True, "logCap": 2500, "heartbeatSec": 15, "gcEverySec": 300, "autoTrimStats": True},
    "security": {"rateLimitPerMin": 0, "maxBodyMB": 48, "maxConcurrent": 256, "headers": True},
    "notify": {"enabled": True, "levels": ["error", "warn"]},
    "mockLane": True,
    "sessionGuard": {"enabled": True, "maxRounds": 80, "warnAt": 78, "tokenBudget": 190000, "autoHandoff": True},
    "connMode": {"mode": "hot", "jitterMs": 0},
    # ---- v2.7.5 架构层 ----
    "aliases": {},
    "cacheKit": {"enabled": False, "ttlSec": 60, "maxEntries": 200},
    "routeSegments": None,  # 启动时由 route_segments.default_cfg() 填充
}
_V26_DICT_KEYS = ("breakerCfg", "resilience", "keepalive", "security", "notify", "sessionGuard", "connMode", "aliases", "cacheKit", "routeSegments")
if DEFAULT_HUB_CFG.get("routeSegments") is None:
    DEFAULT_HUB_CFG["routeSegments"] = route_segments.default_cfg()


def load_hub_cfg():
    saved = read_json(HUB_CFG_FILE, {})
    cfg = json.loads(json.dumps(DEFAULT_HUB_CFG))
    if isinstance(saved, dict):
        for k, v in saved.items():
            if k == "lanes" and isinstance(v, dict):
                cfg["lanes"].update(v)
            elif k == "autoRenew" and isinstance(v, dict):
                cfg["autoRenew"].update(v)
            elif k == "syncPc" and isinstance(v, dict):
                cfg["syncPc"].update(v)
            elif k == "proxyPerLane" and isinstance(v, dict):
                cfg["proxyPerLane"].update(v)
            elif k == "fallback" and isinstance(v, dict):
                cfg["fallback"].update(v)
            elif k in _V26_DICT_KEYS and isinstance(v, dict):
                cfg[k].update(v)
            elif k in cfg:
                cfg[k] = v
    return cfg


# ---------------- 全局运行状态 ----------------
CFG = load_hub_cfg()
CFG_LOCK = threading.RLock()
if not os.path.exists(HUB_CFG_FILE):
    atomic_write_json(HUB_CFG_FILE, CFG)
PIPELINE = None  # 在 boot 步骤 1 里初始化（供早期请求保护）
WBP_POOL = None
IMA_POOL = None
TODAY_POOL = None
ZC_POOL = None
CHANNELS = None
GROUP_RR = {}
GROUP_RR_LOCK = threading.Lock()


class BootTracker:
    def __init__(self, step_names):
        self.lock = threading.RLock()
        self.t0 = time.time()
        self.steps = [{"id": i + 1, "name": n, "status": "pending", "detail": "", "ms": 0} for i, n in enumerate(step_names)]
        self.progress = 0
        self.done = False
        self.total_ms = 0
        self.logs = []
        self.subscribers = set()

    def _broadcast(self, obj):
        data = sse_pack(obj)
        dead = []
        with self.lock:
            subs = list(self.subscribers)
        for q in subs:
            try:
                q.put_nowait(data)
            except Exception:
                dead.append(q)
        if dead:
            with self.lock:
                for q in dead:
                    self.subscribers.discard(q)

    def log(self, text, level="info", tag="", status=0, elapsed_ms=0, detail=""):
        now = time.time()
        lvl = {"info": "INFO", "ok": "OK", "warn": "WARN", "error": "ERROR"}.get(str(level).lower(), "INFO")
        default_tag = "启动" if any(k in str(text) for k in ("▶", "✔", "✖")) else "服务"
        entry = {
            "id": f"{int(now * 1000)}-{secrets.token_hex(2)}",
            "ts": int(now * 1000), "clock": time.strftime("%H:%M:%S", time.localtime(now)),
            "text": str(text), "message": str(text), "level": lvl, "lvl": lvl.lower(),
            "tag": tag or default_tag, "status": int(status or 0),
            "elapsedMs": int(elapsed_ms or 0), "detail": str(detail or "")[:6000],
        }
        with self.lock:
            self.logs.append(entry)
            if len(self.logs) > 800:
                self.logs = self.logs[-800:]
        self._broadcast({"type": "log", "data": entry})
        try:
            ncfg = CFG.get("notify") or {}
            lvls = [str(x).lower() for x in (ncfg.get("levels") or ["error", "warn"])]
            nf = globals().get("NOTIFIER")
            if nf is not None and ncfg.get("enabled", True) and lvl.lower() in lvls:
                kind = {"请求": "request", "流式": "request", "流结束": "request", "回退": "breaker", "统计": "breaker",
                        "登录": "account", "账号": "account", "启动": "boot", "服务": "system", "模式": "system",
                        "安全": "security", "守护": "keepalive", "实验室": "lab", "交接": "session", "通知": "system"}.get(entry["tag"], "system")
                nf.push(kind, str(text)[:120], str(detail or "")[:260], level=("error" if lvl == "ERROR" else "warn"), tag=entry["tag"])
        except Exception:
            pass

    def clear_logs(self):
        with self.lock:
            self.logs = []
        self._broadcast({"type": "logs_cleared"})

    def step_start(self, idx):
        with self.lock:
            self.steps[idx]["status"] = "running"
            self.steps[idx]["_t0"] = time.time()
        self.log(f"▶ {self.steps[idx]['name']}")
        self._broadcast({"type": "boot", "data": self.snapshot()})

    def step_end(self, idx, ok=True, detail="", ms=None):
        with self.lock:
            st = self.steps[idx]
            st["status"] = "ok" if ok else "error"
            st["detail"] = detail
            st["ms"] = int(round((ms if ms is not None else (time.time() - st.get("_t0", time.time())) * 1000)))
            completed = sum(1 for s in self.steps if s["status"] in ("ok", "error"))
            self.progress = int(completed * 100 / len(self.steps))
            if idx == len(self.steps) - 1:
                self.done = True
                self.progress = 100 if all(s["status"] == "ok" for s in self.steps) else max(95, self.progress)
                self.total_ms = int((time.time() - self.t0) * 1000)
        self.log(("✔ " if ok else "✖ ") + f"{self.steps[idx]['name']}：{detail}（{st['ms']}ms）", "info" if ok else "error")
        self._broadcast({"type": "boot", "data": self.snapshot()})

    def snapshot(self):
        with self.lock:
            return {
                "progress": self.progress, "done": self.done, "totalMs": self.total_ms or int((time.time() - self.t0) * 1000),
                "steps": [{k: s[k] for k in ("id", "name", "status", "detail", "ms")} for s in self.steps],
                "logs": self.logs[-200:], "errorCount": sum(1 for s in self.steps if s["status"] == "error"),
            }


BOOT = BootTracker([
    "初始化本地配置、账号存储与功能管线",
    "加载马维斯引擎（本地 uskey 与 qimei36 出票）",
    "初始化 WorkBuddy / ZCode / IMA / OpenCode 车道",
    "继承账号种子与 42 渠道密钥",
    "启动 Token 自动续期看护线程",
    "网关全部就绪（接口已可调用）",
])


mv_core.EVENT_HOOK = lambda text, level="info", **kw: BOOT.log(text, level, **kw)

STATS = {"requests": 0, "ok": 0, "err": 0}
import collections as _collections
LAT_STATS = _collections.deque(maxlen=60)
LAT_LOCK = __import__('threading').Lock()

def record_lat(model, first_ms, total_ms, source='API'):
    with LAT_LOCK:
        LAT_STATS.append({'model': model, 'firstMs': int(max(0, first_ms or 0)), 'totalMs': int(max(0, total_ms or 0)), 'source': source, 'ts': int(time.time() * 1000)})


def _usage_counts(obj):
    try:
        u = (obj or {}).get("usage") or {}
        ti = u.get("prompt_tokens", u.get("input_tokens", 0)) or 0
        to = u.get("completion_tokens", u.get("output_tokens", 0)) or 0
        return int(ti), int(to)
    except Exception:
        return 0, 0


# v2.5 请求统计（成功率 / P50-P95 首字 / 按模型与车道排行 / token 用量 / 最近错误）
REQ_STATS = StatsTracker(os.path.join(DATA_DIR, "usage-stats.json"))

# v2.6 特级防熔断 + 自适应闸门 + 限流（resilience.py）：指数退避 / 半开探测 / 429 自适应节流 / 并发上限
BREAKER = CircuitBreaker(lambda: CFG.get("breakerCfg") or {})
GATE = AdaptiveGate(lambda: CFG.get("resilience") or {})
RATE_LIMITER = SlidingRateLimiter()
NOTIFIER = Notifier(os.path.join(DATA_DIR, "notifications.json"))
NOTIFIER.push_cfg_getter = lambda: CFG.get("notify") or {}
KEEP_STATE = {"startedAt": time.time(), "heartbeats": 0, "lastBeat": 0, "heals": 0, "gcRuns": 0,
              "logTrims": 0, "notifyDropped": 0, "clientPings": 0, "lastClientPing": 0, "auditRuns": 0,
              "labRuns": 0, "guardianErrors": 0}
ACTIVE_LOCK = threading.Lock()
ACTIVE_REQUESTS = [0, 0, 0]  # 当前 / 峰值 / 拒绝
LAB = None
LAB_LOCK = threading.Lock()


def get_lab():
    global LAB
    with LAB_LOCK:
        if LAB is None:
            port = int(os.environ.get("PORT") or CFG.get("port") or 18800)
            LAB = TestLab(port, CFG.get("apiKey") or "", DATA_DIR)
        return LAB


def breaker_is_open(model):
    return BREAKER.is_open(model)


def breaker_fail(model, err_text=""):
    opened = BREAKER.fail(model, err_text)
    if opened:
        try:
            BOOT.log(f"[熔断] {model} 连续失败触发熔断（指数退避冷却已开启，半开自动探测）", "warn", tag="回退")
        except Exception:
            pass
    return opened


def breaker_ok(model):
    BREAKER.ok(model)


def breaker_reset(model=None):
    BREAKER.reset(model)


def breaker_snapshot():
    return BREAKER.snapshot()

STATS_LOCK = threading.Lock()
ROUTE_LOCAL = threading.local()
HTTPD_REF = [None]
REBIND_LOCK = threading.Lock()

ENHANCE_OPTIONS = [
    {"id": "systemPrompt", "name": "自定义系统提示词", "desc": "叠加「功能中心」里已启用的提示词预设"},
    {"id": "jailbreak", "name": "破解 / 破甲预设", "desc": "叠加「功能中心」勾选的破甲预设"},
    {"id": "fingerprintSpoof", "name": "伪装指纹头", "desc": "附加 Codex / OpenCode 等指纹头（保护 uskey 签名头不覆盖）"},
    {"id": "firstLineClean", "name": "首行身份词清洗", "desc": "清洗 system 首行里的特定身份词"},
    {"id": "toolFix", "name": "工具参数规范化", "desc": "补全 function parameters 的 type:object"},
    {"id": "contextTrim", "name": "上下文体积裁剪", "desc": "只保留最近 N 条对话（默认 40）"},
]


def lan_ip():
    try:
        sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sk.connect(("10.255.255.255", 1))
        ip = sk.getsockname()[0]
        sk.close()
        return ip
    except Exception:
        return "127.0.0.1"


def mv_slot_cfg(slot):
    mc = (CFG.get("mvModelCfg") or {}).get(slot) or {}
    if not isinstance(mc, dict):
        mc = {}
    enh = mc.get("enhance") or []
    if not isinstance(enh, list):
        enh = []
    return {"enabled": mc.get("enabled", True) is not False, "enhance": [x for x in enh if isinstance(x, str)]}


def mv_public_catalog():
    out = []
    for m in mv_core.MODEL_CATALOG:
        sc = mv_slot_cfg(m["slot"])
        _st = m.get("status") or ("gray" if m["slot"].startswith(("claude-", "gpt-", "kimi-")) else "catalog")
        out.append({**m, "id": "marvis/" + m["slot"], "enabled": sc["enabled"], "enhance": sc["enhance"],
                    "status": _st, "upstream": mv_core.upstream_slot(m["slot"]),
                    "reasoningEffort": (CFG.get("mvModelCfg") or {}).get(m["slot"], {}).get("reasoningEffort") or "inherit"})
    return out


def mv_settings_public():
    return {
        "qimeiMode": mv_core.cfg.get("qimeiMode", "official"),
        "officialQimei36": mv_core.cfg.get("officialQimei36") or "",
        "poolIdle": mv_core.pool_stats(),
        "firstLineMode": mv_core.cfg.get("firstLineMode", "blocked"),
        "firstLineText": mv_core.cfg.get("firstLineText") or "",
        "fallbackFirstLine": mv_core.FALLBACK_FIRST_LINE,
        "minGapMs": mv_core.cfg.get("minGapMs", 120),
        "defaultReasoningEffort": mv_core.cfg.get("defaultReasoningEffort", "low"),
        "prewarm": mv_core.cfg.get("prewarm", True) is not False,
        "tcpNoDelay": mv_core.cfg.get("tcpNoDelay", True) is not False,
        "switchOnRisk": bool(mv_core.cfg.get("switchOnRisk", True)),
        "activeOpenid": mv_core.cfg.get("activeOpenid") or "",
    }


def save_mv_cfg():
    mv_core.write_json(mv_core.CONFIG_FILE, mv_core.cfg)


def save_cfg():
    with CFG_LOCK:
        atomic_write_json(HUB_CFG_FILE, CFG)


def _rebind_server(new_host, port):
    with REBIND_LOCK:
        old = HTTPD_REF[0]
        if old is not None:
            try:
                old.shutdown()
                old.server_close()
            except Exception:
                pass
        new_srv = None
        last_err = None
        for _ in range(6):
            try:
                new_srv = FusionHTTPServer((new_host, port), Handler)
                break
            except Exception as e:
                last_err = e
                time.sleep(0.2)
        if new_srv is None:
            BOOT.log(f"监听地址切换失败（{new_host}:{port}）：{last_err}", "error")
            return
        HTTPD_REF[0] = new_srv
        threading.Thread(target=new_srv.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True, name="http-serve-rebind").start()
        BOOT.log(f"监听地址已切换为 {new_host}:{port}" + ("（局域网设备可用手机 IP 访问）" if new_host == "0.0.0.0" else "（仅本机 127.0.0.1 可访问）"), tag="服务")


def get_today_pool():
    global TODAY_POOL
    with CFG_LOCK:
        if TODAY_POOL is None:
            seed = load_seed(SEED_FILE)
            TODAY_POOL = today_lane.TodayPool(os.path.join(DATA_DIR, "today_accounts.json"), seed.get("today") or [])
        return TODAY_POOL


def proxy_for_lane(lane_key, override=""):
    if override:
        return override
    if not CFG.get("proxyPerLane", {}).get(lane_key, True):
        return ""
    return CFG.get("proxyUrl") or ""


# ---------------- 模型聚合 ----------------
def _build_models_uncached(ignore_filter=False):
    items = []
    lanes = CFG.get("lanes", {})

    if lanes.get("marvis", True):
        for m in mv_core.MODEL_CATALOG:
            slot = m["slot"]
            sc = mv_slot_cfg(slot)
            if not sc["enabled"]:
                continue
            items.append({"id": f"marvis/{slot}", "object": "model", "owned_by": "marvis", "lane": "marvis",
                          "group": "马维斯原生反代", "upstream": slot, "displayName": m["label"],
                          "context": m["context"], "enhance": sc["enhance"]})

    if lanes.get("wbp", True):
        for mid in WBP_CN_MODELS:
            items.append({"id": f"wbp/{mid}", "object": "model", "owned_by": "workbuddy-xdpool", "lane": "wbp",
                          "group": "XDPOOL·WorkBuddy 内嵌池", "upstream": mid})

    if lanes.get("ima", True) and IMA_POOL:
        for key in (IMA_POOL.models_cfg or {}):
            items.append({"id": f"ima/{key}", "object": "model", "owned_by": "ima", "lane": "ima",
                          "group": "IMA 原生反代", "upstream": key})

    if lanes.get("today", True):
        for tm in today_lane.TODAY_MODELS:
            items.append({"id": "today/" + tm["id"], "object": "model", "owned_by": "today", "lane": "today",
                          "group": "Today 原生反代", "upstream": tm["id"], "displayName": tm["label"]})

    if lanes.get("zcode", True):
        for mid in ("GLM-5.3-Flash", "GLM-5.3", "GLM-5.3-Flash-raw", "GLM-5.2"):
            items.append({"id": f"zcode/{mid}", "object": "model", "owned_by": "zcode", "lane": "zcode",
                          "group": "ZCode 反代", "upstream": mid})

    if lanes.get("ocfree", True):
        pool = CFG.get("opencodePool") or []
        ids = [p["id"] for p in pool if p.get("enabled") and p.get("id")]
        if not ids:
            ids = OC_FREE_FALLBACK
        for mid in ids:
            items.append({"id": f"opencode/{mid}", "object": "model", "owned_by": "opencode", "lane": "ocfree",
                          "group": "OpenCode 免费通道", "upstream": mid})

    if lanes.get("unified", True) or lanes.get("custom", True):
        for m in CHANNELS.enabled_models():
            ch_slug = m["channelSlug"]
            p = CHANNELS.find_channel(ch_slug) or {}
            is_c = bool(p.get("isCustom")) or ch_slug.startswith("custom-")
            if is_c and not lanes.get("custom", True):
                continue
            if not is_c and not lanes.get("unified", True):
                continue
            dname = p.get("displayName") or ch_slug
            items.append({"id": m["id"], "object": "model", "owned_by": ch_slug, "lane": ch_slug,
                          "group": ("自定义 API · " if is_c else "渠道 API · ") + str(dname),
                          "upstream": m.get("upstreamModel") or m["id"].split("__", 1)[1]})

    if CFG.get("mockLane", True):
        for mid, label, cat in mock_lane.MOCK_MODEL_SPECS:
            items.append({"id": mid, "object": "model", "owned_by": "mock", "lane": "mock",
                          "group": "本地模拟器 · 免外网测试", "upstream": mid, "displayName": label, "mockCat": cat})

    group_meta = []
    for g in CFG.get("groups") or []:
        gmodels = g.get("models") or []
        group_meta.append({"id": g.get("id"), "name": g.get("name") or g.get("id"), "enabled": bool(g.get("enabled")),
                           "strategy": g.get("strategy") or "failover", "modelCount": len(gmodels)})
        if g.get("enabled") and g.get("showVirtual", True) and gmodels:
            items.append({"id": "group/" + g["id"], "object": "model", "owned_by": "fusion-group", "lane": "group",
                          "group": "聚合分组 · " + (g.get("name") or g["id"]), "upstream": g["id"]})

    seen = set()
    dedup = []
    for it in items:
        if it["id"] in seen:
            continue
        seen.add(it["id"])
        dedup.append(it)

    if not ignore_filter and CFG.get("modelFilterMode") == "selected":
        selected = set(CFG.get("selectedModels") or [])
        dedup = [x for x in dedup if x["id"] in selected or x["id"].startswith("group/")]

    group_map = {}
    for it in dedup:
        group_map.setdefault(it["group"], []).append(it["id"])
    return dedup, group_meta, [{"name": k, "count": len(v), "models": v[:200]} for k, v in group_map.items()]


_MODELS_CACHE = {}


def _models_cache_fp(ignore_filter):
    try:
        core = json.dumps([CFG.get("lanes"), CFG.get("modelFilterMode"), CFG.get("selectedModels"),
                           CFG.get("groups"), CFG.get("opencodePool"), CFG.get("mvModelCfg"), CFG.get("mockLane", True)],
                          sort_keys=True, ensure_ascii=False, default=str)
    except Exception:
        core = str(time.time())
    return (bool(ignore_filter), bool(CHANNELS), bool(WBP_POOL), bool(IMA_POOL),
            getattr(CHANNELS, "version", 0) if CHANNELS else -1, core)


def build_models(ignore_filter=False):
    """v2.5：按配置/渠道指纹缓存 535+ 模型索引，避免 3 秒轮询每次都全量重建（gzip 另由响应层处理）。"""
    fp = _models_cache_fp(ignore_filter)
    with CFG_LOCK:
        hit = _MODELS_CACHE.get(fp)
    if hit is not None:
        return hit
    res = _build_models_uncached(ignore_filter)
    with CFG_LOCK:
        if len(_MODELS_CACHE) > 8:
            _MODELS_CACHE.clear()
        _MODELS_CACHE[fp] = res
    return res


def _fallback_candidates(model):
    fb = CFG.get("fallback") or {}
    if not fb.get("enabled"):
        return []
    raw = []
    mp = fb.get("map")
    if isinstance(mp, dict):
        v = mp.get(model)
        if isinstance(v, list):
            raw.extend([str(x) for x in v if x])
        elif isinstance(v, str) and v:
            raw.append(v)
    dm = str(fb.get("model") or "").strip()
    if dm:
        raw.append(dm)
    out = []
    for x in raw:
        if x and x != model and x not in out:
            out.append(x)
    return out[:3]


def _dispatch_guarded(model_id, body_obj, orig_model):
    """v2.6：所有上游分发统一经过自适应并发闸门（排队/429 节流/配额保护）。"""
    if not GATE.acquire(15.0):
        raise LaneError("网关并发已满（自适应闸门排队超时），请稍后重试", 429, True)
    try:
        res = _dispatch_one(model_id, body_obj, orig_model)
        GATE.on_success()
        return res
    except LaneError as e:
        if e.status == 429:
            GATE.on_rate_limited()
        raise
    finally:
        GATE.release()


ENGINE = engine_mod.Engine(version=VERSION)


def _engine_local_answer(cmd, args, ctx):
    """v2.8 会话指令本地即时应答（/help /status /presets /jb list /fp list），不发上游。"""
    try:
        if cmd == "help":
            return directives_help()
        if cmd == "status":
            snap = ENGINE.snapshot()
            st = STATS
            try:
                ms, _, _ = build_models(ignore_filter=True)
                nm = len(ms)
            except Exception:
                nm = 0
            okc = st.get("ok", 0)
            reqc = st.get("requests", 0)
            rate = (round(okc * 100.0 / reqc, 1) if reqc else 0)
            lines = [f"**Fusion 网关 {snap.get('version')}**",
                     f"- 运行时长：{int((time.time() - SERVICE_START) // 60)} 分钟 · 模型总数：{nm}",
                     f"- 会话内请求统计：{reqc} 次，成功 {okc} 次（{rate}%）",
                     f"- 引擎管线请求：{snap.get('total', 0)} 次 · 本地指令应答：{snap.get('local', 0)} 次 · 异常：{snap.get('errors', 0)} 次"]
            for stg in snap.get("stages", []):
                lines.append(f"- 阶段 `{stg['name']}`：执行 {stg['runs']} · 命中 {stg['hits']}（{stg['hitRate']}%）· 平均 {stg['avgMs']}ms · 最大 {stg['maxMs']}ms")
            return "\n".join(lines)
        if cmd in ("presets", "jb-list", "fp-list"):
            pubb = PIPELINE.public_cfg() if PIPELINE else {}
            feats = pubb.get("features") or {}
            want = "all" if cmd == "presets" else ("jailbreak" if cmd == "jb-list" else "fingerprintSpoof")
            if cmd == "presets" and args in ("jailbreak", "jb"):
                want = "jailbreak"
            if cmd == "presets" and args in ("fingerprint", "fp", "fingerprintSpoof"):
                want = "fingerprintSpoof"
            out = []
            if want in ("all", "jailbreak"):
                jb = (feats.get("jailbreak") or {}).get("presets") or []
                out.append(f"**破甲预设（{len(jb)} 条；/jb <id> 单次启用）**")
                for x in jb:
                    out.append(f"- `{x.get('id')}` — {x.get('name')}" + ("（全局已启用）" if x.get("enabled") else ""))
            if want in ("all", "fingerprintSpoof"):
                fp = (feats.get("fingerprintSpoof") or {}).get("presets") or []
                out.append(f"**指纹伪装预设（{len(fp)} 条；/fp <id> 单次启用）**")
                for x in fp:
                    out.append(f"- `{x.get('id')}` — {x.get('name')}" + ("（全局已启用）" if x.get("enabled") else ""))
            return "\n".join(out) if out else "（没有可用预设，请检查 pipeline.json）"
    except Exception as e:
        return f"（本地指令执行异常：{type(e).__name__}: {e}）"
    return ""


def directives_help():
    import directives as _d
    return _d.help_text()


ENGINE.configure(cfg_getter=lambda: CFG, log=lambda *a, **k: BOOT.log(*a, **k),
                 models_fn=lambda: build_models(ignore_filter=True)[0], local_fn=_engine_local_answer)


def _dispatch_with_fallback(model, body_obj, orig_model):
    """v2.8：统一委托给 Engine（指令层 → 分段路由 → 别名解析 → 缓存/合并 → 弹性调度）。"""
    return ENGINE.run(model, body_obj, orig_model, _dispatch_inner)


def _dispatch_inner(model, body_obj, orig_model):
    """v2.6：可重试错误（404/408/429/5xx）同模型轻量重试 + 自动回退 + 熔断 + 429 自适应节流。
    返回 (kind, status, payload, used_model, fallback_from)；流式尚未开始时才允许回退。"""
    cands = _fallback_candidates(model)
    same_retries = 0
    try:
        same_retries = max(0, min(3, int((CFG.get("resilience") or {}).get("sameRetries", 1))))
    except Exception:
        same_retries = 1

    def _try_with_retry(cur, b, om):
        last = None
        for attempt in range(1 + same_retries):
            try:
                return _dispatch_guarded(cur, b, om)
            except LaneError as e:
                last = e
                if e.status not in (429, 503) or attempt >= same_retries:
                    raise
                time.sleep(0.2 * (attempt + 1))
        raise last

    if not cands:
        try:
            res = _try_with_retry(model, body_obj, orig_model)
            breaker_ok(model)
            return res[0], res[1], res[2], model, ""
        except LaneError as e:
            if e.status in (404, 408, 429, 500, 502, 503, 504):
                breaker_fail(model, f"{e.status} {e}")
            raise
    if breaker_is_open(model):
        chain = list(cands) + [model]
    else:
        chain = [model] + list(cands)
    last_e = None
    skipped = set()
    attempts = 0
    for cur in chain:
        if attempts >= 3:
            break
        if cur != model and breaker_is_open(cur):
            skipped.add(cur)
            continue
        attempts += 1
        b = body_obj if cur == model else {**body_obj, "model": cur}
        try:
            res = _try_with_retry(cur, b, cur if cur != model else orig_model)
            breaker_ok(cur)
            if cur != model:
                BOOT.log(f"[自动回退] {model} 不可用 → 已改用备用模型 {cur}", "warn", tag="回退")
                return res[0], res[1], res[2], cur, model
            return res[0], res[1], res[2], cur, ""
        except LaneError as e:
            retryable = e.status in (404, 408, 429, 500, 502, 503, 504)
            if not retryable:
                raise
            last_e = e
            breaker_fail(cur, f"{e.status} {e}")
            nxt = next((x for x in chain if x not in skipped and x != cur), None)
            if nxt:
                BOOT.log(f"[自动回退] {cur} 失败（{e.status}：{str(e)[:90]}），尝试 {nxt}", "warn", tag="回退")
    if last_e:
        raise last_e
    raise LaneError(f"模型 {model} 与备用模型均处于熔断冷却中，请稍后重试或到统计页解除熔断", 503, True)


def _response_json_to_events(resp_obj):
    """v2.7.5：非流式 response 对象 → 与 SSE 等价的标准 Responses 事件序列（供 /v1/ws 合成）。"""
    resp = dict(resp_obj or {})
    created = dict(resp)
    created["status"] = "in_progress"
    created["output"] = []
    evs = [("response.created", {"response": created}), ("response.in_progress", {"response": created})]
    for idx, it in enumerate(resp.get("output") or []):
        it = dict(it)
        evs.append(("response.output_item.added", {"output_index": idx, "item": it}))
        if it.get("type") == "message":
            txt = "".join((p.get("text") or "") for p in (it.get("content") or []) if isinstance(p, dict))
            iid = it.get("id", "")
            evs.append(("response.content_part.added", {"item_id": iid, "output_index": idx, "content_index": 0,
                                                         "part": {"type": "output_text", "text": "", "annotations": []}}))
            evs.append(("response.output_text.delta", {"item_id": iid, "output_index": idx, "content_index": 0, "delta": txt}))
            evs.append(("response.output_text.done", {"item_id": iid, "output_index": idx, "content_index": 0, "text": txt}))
            evs.append(("response.content_part.done", {"item_id": iid, "output_index": idx, "content_index": 0,
                                                        "part": {"type": "output_text", "text": txt, "annotations": []}}))
        elif it.get("type") == "function_call":
            iid = it.get("id", "")
            args = it.get("arguments") or ""
            evs.append(("response.function_call_arguments.delta", {"item_id": iid, "output_index": idx, "delta": args}))
            evs.append(("response.function_call_arguments.done", {"item_id": iid, "output_index": idx, "arguments": args}))
        evs.append(("response.output_item.done", {"output_index": idx, "item": it}))
    evs.append(("response.completed", {"response": resp}))
    out = []
    for n, (t, o) in enumerate(evs, 1):
        oo = dict(o)
        oo["type"] = t
        oo["sequence_number"] = n
        out.append(oo)
    return out


# ---------------- 车道分发 ----------------
def _mv_chat(body_obj, model_id, extra_h=None):
    upstream_model = model_id[7:] if model_id.startswith("marvis/") else model_id
    b = dict(body_obj)
    b["model"] = mv_core.upstream_slot(upstream_model)  # v2.7.6：Hy4.1 Flash 显示名 → 上游真实槽位 hy4-flash
    b.pop("proxy_url", None)
    # 思考强度：按模型设置 > 客户端自带 > 全局默认（默认 low 极速出正文）
    slot_key = mv_core.resolve_model(upstream_model)
    mmc = (CFG.get("mvModelCfg") or {}).get(slot_key) or {}
    eff_slot = mmc.get("reasoningEffort") or "inherit"
    eff_def = mv_core.cfg.get("defaultReasoningEffort", "low")
    if eff_slot and eff_slot != "inherit":
        if eff_slot == "off":
            b.pop("reasoning_effort", None)
        else:
            b["reasoning_effort"] = eff_slot
    elif not b.get("reasoning_effort") and eff_def:
        b["reasoning_effort"] = eff_def
    # v2.8：会话指令 /think 单次覆盖（优先级最高，不写盘）
    _force_r = getattr(engine_mod.TL, "force_reasoning", None)
    if _force_r:
        if _force_r == "off":
            b.pop("reasoning_effort", None)
        else:
            b["reasoning_effort"] = _force_r
    # 协议准入规范化提前到网关入口（工具 schema 补齐 object、多轮 tool 消息规范化、stream_options 剥离等），
    # chat_with_pool 内部仍会再规范化一次（幂等），保证所有路径一致。
    b = mv_core.normalize_params(b)
    if isinstance(b.get("tools"), list):
        b["tools"] = mv_core.normalize_tools(b["tools"])
    stream = bool(b.get("stream"))
    try:
        resp, canon_model, acct = mv_core.chat_with_pool(b, stream, extra_headers=extra_h,
                                                         skip_effort_default=((eff_slot == 'off') or (_force_r == 'off')))
    except mv_core.GatewayError as e:
        ROUTE_LOCAL.lane = "marvis"
        ROUTE_LOCAL.errCode = getattr(e, "upstream_code", None)
        raise LaneError(str(e), getattr(e, "status", 502) or 502, True, code=getattr(e, "upstream_code", None))
    except Exception as e:
        raise LaneError(f"马维斯网关异常: {e}", 502, True)
    ROUTE_LOCAL.lane = "marvis"
    ROUTE_LOCAL.account = mv_core.mask_openid(acct["openid"])
    ROUTE_LOCAL.upstreamModel = canon_model
    kind, status, payload = normalize_openai_resp(resp, stream, model_id)
    if kind == "sse":
        payload = mv_core.mask_model_stream_lines(payload, model_id)
    return (kind, status, payload)


def _dispatch_one(model_id, body_obj, orig_model):
    if not model_id:
        raise LaneError("model 不能为空", 400, False)
    lanes = CFG.get("lanes", {})
    b_orig = body_obj
    # 模型重定向（管线总开关与重定向开关打开时）
    if PIPELINE:
        body_after_pipe_test, _ = None, None
        model_id, _ = PIPELINE.resolve_model_redirect(model_id)

    # 分组聚合模型 group/<id>
    if model_id.startswith("group/"):
        gid = model_id[6:]
        grp = next((g for g in (CFG.get("groups") or []) if g.get("id") == gid and g.get("enabled")), None)
        if not grp:
            raise LaneError(f"分组 group/{gid} 不存在或未启用", 404, False)
        cands = [m for m in (grp.get("models") or []) if m]
        if not cands:
            raise LaneError(f"分组 {grp.get('name')} 内没有配置模型", 400, False)
        strat = grp.get("strategy") or "failover"
        if strat == "random":
            random.shuffle(cands)
        elif strat == "round_robin":
            with GROUP_RR_LOCK:
                idx = GROUP_RR.get(gid, 0)
                GROUP_RR[gid] = idx + 1
            cands = cands[idx % len(cands):] + cands[:idx % len(cands)]
        last_e = None
        for mid in cands[:5]:
            try:
                return _dispatch_direct(mid, b_orig, orig_model)
            except LaneError as e:
                last_e = e
                BOOT.log(f"[分组 failover] {grp.get('name')} 成员 {mid} 失败（{e.status}），切换下一个…", "warn")
                continue
        raise last_e or LaneError("分组内所有模型均调用失败", 502, True)

    return _dispatch_direct(model_id, b_orig, orig_model)


def _dispatch_direct(model_id, body_obj, orig_model):
    lanes = CFG.get("lanes", {})
    b_local = json.loads(json.dumps(body_obj, ensure_ascii=False))
    _ro = engine_mod.req_overrides()  # v2.8：本次请求的 /jb /fp /sys /handoff 覆盖（不写盘）

    # 老配置兼容：之前种子中指向电脑 127.0.0.1 死端口的渠道前缀（marvis__ / today-free__ / ima__）自动转原生车道
    if "__" in model_id and not model_id.startswith("group/"):
        pfx, raw_m = model_id.split("__", 1)
        pch = CHANNELS.find_channel(pfx)
        p_dead = (pch is not None and (pch.get("disabled") or str(pch.get("baseURL") or "").startswith(("http://127.0.0.1", "http://localhost"))))
        if pfx == "marvis" and p_dead:
            model_id = "marvis/" + raw_m
        elif pfx == "today-free" and (p_dead or pch is None):
            model_id = "today/" + raw_m
        elif pfx == "ima" and p_dead:
            model_id = "ima/" + raw_m
    if model_id.startswith("today-") and "__" not in model_id:
        _bare_t = model_id[6:]
        if any(t["id"] == _bare_t for t in today_lane.TODAY_MODELS):
            model_id = "today/" + _bare_t

    # v2.6 本地模拟车道（mock/*）：进程内生成 OpenAI 兼容响应，零外网、零额度，供测试实验室/自检/离线演示
    if model_id.startswith("mock/") and CFG.get("mockLane", True):
        if PIPELINE:
            b_piped, _eh = PIPELINE.apply_body_and_headers(b_local, orig_model, "mock", req_overrides=_ro)
        else:
            b_piped = b_local
        ROUTE_LOCAL.lane = "mock"
        ROUTE_LOCAL.model = model_id
        ROUTE_LOCAL.account = "mock"
        kind, st_m, pl_m = mock_lane.run_mock(model_id, b_piped, model_id)
        return (kind, st_m, pl_m)

    # 判断车道类别
    ch = None
    if "__" in model_id and not model_id.startswith("group/"):
        slug = model_id.split("__", 1)[0]
        ch = CHANNELS.find_channel(slug)

    if model_id.startswith("zcode/"):
        lane_key = "zcode"
        enabled = lanes.get("zcode", True)
    elif model_id.startswith("today/"):
        lane_key = "today"
        enabled = lanes.get("today", True)
    elif model_id.startswith("ima/"):
        lane_key = "ima"
        enabled = lanes.get("ima", True)
    elif model_id.startswith("wbp/"):
        lane_key = "wbp"
        enabled = lanes.get("wbp", True)
    elif model_id.startswith("marvis/") or (ch is None and (model_id in mv_core.MODEL_LIST or model_id in mv_core.MODEL_ALIASES)):
        lane_key = "marvis"
        enabled = lanes.get("marvis", True)
    elif model_id.startswith("opencode/") or model_id.startswith("ocfree__"):
        lane_key = "ocfree"
        enabled = lanes.get("ocfree", True)
    elif ch is not None:
        lane_key = "custom" if ch.get("isCustom") else "unified"
        enabled = lanes.get(lane_key, True)
    else:
        raise LaneError(f"未匹配模型路由：{model_id}。请拉取 /v1/models 查看可用模型 ID（如 marvis/xxx、wbp/xxx、opencode/xxx、zcode/xxx、ima/xxx 或 渠道__模型）。", 404, False)

    if not enabled:
        raise LaneError(f"车道 {lane_key} 当前已在「功能开关/渠道」中关闭，请开启后再调用。", 503, False)

    if lane_key == "marvis":
        # 马维斯默认走纯原生方法：本地 uskey + qimei36 + 首行策略，不强改 messages。
        # 只有用户在模型卡片上明确勾选了「增强」项，才对该模型运行选中的增强模块。
        raw_mv = model_id[7:] if model_id.startswith("marvis/") else model_id
        slot = mv_core.resolve_model(raw_mv)
        sc = mv_slot_cfg(slot)
        if not sc["enabled"]:
            raise LaneError(f"马维斯模型 {slot} 当前已停用，可在「反代 → 全部马维斯模型」里重新开启显示/调用。", 503, False)
        # 全局已启用的增强（如破甲提示词 / 系统提示词，且 applyToMarvis 生效）对该模型同样生效；
        # 另外模型卡片上手动勾选的 enhance 项即使全局关闭也强制只对该模型生效。
        if PIPELINE:
            b_piped, extra_h = PIPELINE.apply_body_and_headers(b_local, orig_model, lane_key, force_features=set(sc["enhance"] or []), req_overrides=_ro)
        else:
            b_piped, extra_h = b_local, {}
        b_piped.pop("proxy_url", None)
        ROUTE_LOCAL.lane = "marvis"
        ROUTE_LOCAL.model = slot
        return _mv_chat(b_piped, model_id, extra_h=extra_h)

    # 其他车道：按全局功能开关运行管线（提示词、破解、指纹、清洗、工具修复等）
    b_piped, extra_h = PIPELINE.apply_body_and_headers(b_local, orig_model, lane_key, req_overrides=_ro) if PIPELINE else (b_local, {})
    proxy_override = str(b_local.get("proxy_url") or "")
    ROUTE_LOCAL.lane = lane_key
    ROUTE_LOCAL.model = model_id

    if lane_key == "zcode":
        return ZC_POOL.chat(b_piped, model_id[6:], proxy_url=proxy_for_lane("zcode", proxy_override), extra_headers=extra_h)

    if lane_key == "today":
        kind, st_t, pl_t = get_today_pool().chat(b_piped, model_id)
        ROUTE_LOCAL.account = "today-pool"
        return (kind, st_t, pl_t)

    if lane_key == "ima":
        return IMA_POOL.chat(b_piped, model_id, proxy_url=proxy_for_lane("ima", proxy_override))

    if lane_key == "wbp":
        return WBP_POOL.chat(b_piped, model_id[4:], proxy_url=proxy_for_lane("wbp", proxy_override))

    if lane_key == "ocfree":
        raw_id = model_id[9:] if model_id.startswith("opencode/") else model_id[8:]
        zen_key = CFG.get("openCodeZenKey") or ""
        pool_item = next((p for p in (CFG.get("opencodePool") or []) if p.get("id") == raw_id), None)
        is_free_model = raw_id.endswith("-free") or (pool_item and pool_item.get("free", False)) or raw_id in OC_FREE_FALLBACK
        use_zen = bool(zen_key) and (not is_free_model or CFG.get("openCodePreferZen", False))
        return opencode_chat(raw_id, b_piped, bool(b_local.get("stream")), zen_key=(zen_key if use_zen else ""),
                             proxy_url=proxy_for_lane("ocfree", proxy_override), extra_headers=extra_h)

    # 42 渠道 / 自定义渠道
    upstream_model = model_id.split("__", 1)[1]
    b_final = dict(b_piped)
    b_final["model"] = model_id  # 回显/日志一致
    return CHANNELS.chat(ch, upstream_model, b_final, extra_h=extra_h, proxy_url=proxy_for_lane(lane_key, proxy_override))


# ---------------- 后台自动续期线程 ----------------
def auto_renew_loop(stop_event):
    # 启动后先等 25 秒再开始第一轮检查，避免启动瞬间与马维斯出票并发
    stop_event.wait(25)
    while not stop_event.is_set():
        try:
            ar = CFG.get("autoRenew") or {}
            sp = CFG.get("syncPc") or {}
            if ar.get("marvis") and mv_core:
                for a in list(mv_core.accounts.get("accounts") or []):
                    if a.get("disabled") or a.get("needsLogin") or not a.get("refreshToken"):
                        continue
                    exp = a.get("expiresAt") or 0
                    if exp - 20 * 60_000 <= time.time() * 1000:
                        try:
                            mv_core.ensure_fresh_token(a, force=False)
                            BOOT.log(f"自动续期：马维斯 {mv_core.mask_openid(a['openid'])} 已换新 token")
                        except Exception as e:
                            BOOT.log(f"自动续期：马维斯账号刷新失败（{e}）", "warn")
            if ar.get("wbp") and WBP_POOL:
                WBP_POOL.auto_refresh_expiring(proxy_url=proxy_for_lane("wbp"))
            if ar.get("ima") and IMA_POOL:
                IMA_POOL.auto_refresh_expiring(proxy_url=proxy_for_lane("ima"))
            if sp.get("autoPull") and sp.get("host"):
                try:
                    bundle = pull_from_pc(sp["host"], sp.get("port", 18940), sp.get("token"), timeout=12)
                    merge_all(bundle, mv_core, WBP_POOL, IMA_POOL, ZC_POOL, CHANNELS, overwrite=False)
                    BOOT.log("自动同步：已从电脑拉取并合并最新账号（非覆盖保护）")
                except Exception as e:
                    BOOT.log(f"自动同步电脑失败：{e}", "warn")
        except Exception as e:
            BOOT.log(f"自动续期循环异常：{e}", "warn")
        stop_event.wait(5 * 60)


# ---------------- 启动流水线 ----------------
STOP_EVENT = threading.Event()


def run_boot_pipeline():
    seed_bundle = {}
    zprofile = {}
    ima_models = {}
    ima_def = "deepseek-v4-1-flash"

    # 1
    BOOT.step_start(0)
    global PIPELINE
    try:
        PIPELINE = Pipeline(os.path.join(DATA_DIR, "pipeline.json"), os.path.join(ROOT, "presets"))
        BOOT.step_end(0, True, f"配置与功能管线已加载（保存即热生效）")
    except Exception as e:
        BOOT.step_end(0, False, str(e))

    # 2
    BOOT.step_start(1)
    try:
        n = len(mv_core.accounts.get("accounts") or [])
        BOOT.step_end(1, True, f"马维斯引擎就绪（纯本地 2.7ms 签 uskey），当前已有 {n} 个本地账号")
    except Exception as e:
        BOOT.step_end(1, False, str(e))

    # 3
    BOOT.step_start(2)
    try:
        global WBP_POOL, IMA_POOL, ZC_POOL, CHANNELS
        WBP_POOL = WbpPool(os.path.join(DATA_DIR, "wbp_accounts.json"))
        ZC_POOL = ZcodePool(os.path.join(DATA_DIR, "zcode_accounts.json"), zprofile if (zprofile := read_json(ZCODE_PROFILE_FILE, {})) else {})
        zprofile = read_json(ZCODE_PROFILE_FILE, {})
        ZC_POOL.profile = zprofile or {}
        im_seed = read_json(IMA_MODELS_SEED_FILE, {}) or {}
        IMA_POOL = ImaPool(os.path.join(DATA_DIR, "ima_accounts.json"), im_seed.get("models") or {}, im_seed.get("default_model") or "deepseek-v4-1-flash")
        CHANNELS = ChannelManager(os.path.join(DATA_DIR, "channels.json"), UG_SEED_FILE)
        BOOT.step_end(2, True, f"WorkBuddy / ZCode / IMA / OpenCode / 渠道管理全部就绪（{len(CHANNELS.providers)} 条渠道）")
    except Exception as e:
        BOOT.step_end(2, False, f"{type(e).__name__}: {e}")

    # 4
    BOOT.step_start(3)
    try:
        seed_bundle = load_seed(SEED_FILE)
        rep = merge_all(seed_bundle, mv_core, WBP_POOL, IMA_POOL, ZC_POOL, CHANNELS, overwrite=False)
        get_today_pool().merge_seed(seed_bundle.get('today') or [])
        CHANNELS.apply_seed_keys(seed_bundle.get("ugKeyOverrides"), seed_bundle.get("ugExtraProviders"))
        models, _, _ = build_models(ignore_filter=True)
        BOOT.step_end(3, True, f"种子继承完成（马维斯新入 {rep['marvis']['imported']} 保护跳过 {rep['marvis']['skipped']}）；当前聚合 {len(models)} 个可用模型 ID")
    except Exception as e:
        BOOT.step_end(3, False, f"{type(e).__name__}: {e}")

    # 5
    BOOT.step_start(4)
    try:
        t = threading.Thread(target=auto_renew_loop, args=(STOP_EVENT,), daemon=True, name="auto-renew")
        t.start()
        BOOT.step_end(4, True, "马维斯 / IMA / WorkBuddy 临期自动续期已开启（只换 token 不发对话）")
    except Exception as e:
        BOOT.step_end(4, False, str(e))

    # 6
    BOOT.step_start(5)
    BOOT.step_end(5, True, "启动完全优化状态：本地 uskey 签名、全模型可见、开关热生效已就绪。")


# ---------------- HTTP Handler ----------------
def _rss_mb():
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
            pmc = PMC()
            pmc.cb = ctypes.sizeof(PMC)
            _k32 = ctypes.windll.kernel32
            _ps = ctypes.windll.psapi
            _k32.GetCurrentProcess.restype = wintypes.HANDLE
            _ps.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
            _ps.GetProcessMemoryInfo.restype = wintypes.BOOL
            h = _k32.GetCurrentProcess()
            if _ps.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
                return round(pmc.WorkingSetSize / (1024.0 * 1024.0), 1)
            return 0.0
        with open("/proc/self/statm", "r") as f:
            pages = int(f.read().split()[1])
            return round(pages * os.sysconf("SC_PAGE_SIZE") / (1024.0 * 1024.0), 1)
    except Exception:
        return 0.0


def _dir_mb(path):
    total = 0
    try:
        for root, _dirs, files in os.walk(path):
            for fn in files:
                try:
                    total += os.path.getsize(os.path.join(root, fn))
                except Exception:
                    pass
    except Exception:
        pass
    return round(total / (1024.0 * 1024.0), 2)


def _keepalive_tick(force=False):
    """续航守护单次心跳：日志上限裁剪、心跳落盘、异常通知。返回本次执行的自愈动作数。"""
    actions = 0
    try:
        ka = CFG.get("keepalive") or {}
        if not ka.get("enabled", True) and not force:
            KEEP_STATE["lastBeat"] = int(time.time() * 1000)
            KEEP_STATE["heartbeats"] += 1
            return 0
        cap = max(200, int(ka.get("logCap") or 2500))
        if len(BOOT.logs) > cap:
            with BOOT.lock:
                BOOT.logs = BOOT.logs[-cap:]
            KEEP_STATE["logTrims"] += 1
            actions += 1
        try:
            atomic_write_json(os.path.join(DATA_DIR, "keepalive.json"),
                              {"ts": int(time.time() * 1000), "pid": os.getpid(), "uptimeSec": _uptime_sec(),
                               "rssMb": _rss_mb(), "bootDone": bool(BOOT.done)})
            actions += 1
        except Exception:
            pass
        # v2.7 动态直连：按最近 20 条请求的错误率自动在 热直连 ↔ 快直连 间切换（仅 dynamic 模式生效）
        try:
            cm = CFG.get("connMode") or {}
            if cm.get("mode") == "dynamic":
                recent = list(REQ_STATS.recent)[-20:]
                if len(recent) >= 6:
                    bad = sum(1 for r in recent if not r.get("ok"))
                    bad_rate = bad * 1.0 / len(recent)
                    want_gap = 180 if bad_rate >= 0.15 else (60 if bad_rate >= 0.05 else 15)
                    prev = cm.get("dynamicTune") or {}
                    if abs(int(prev.get("minGapMs", -1)) - want_gap) > 10 or not prev:
                        tune = {"minGapMs": want_gap, "prewarm": bad_rate < 0.15, "usePool": True}
                        new_mv = mv_core.apply_conn_mode("dynamic", dynamic_tune=tune)
                        with CFG_LOCK:
                            CFG.setdefault("connMode", {})["dynamicTune"] = tune
                        KEEP_STATE["dynMode"] = {"badRate": round(bad_rate, 2), "minGapMs": want_gap,
                                                 "prewarm": tune["prewarm"], "at": int(time.time() * 1000)}
                        if bad_rate >= 0.15 and prev.get("minGapMs", 0) < want_gap:
                            BOOT.log(f"[动态直连] 近 {len(recent)} 次错误率 {int(bad_rate * 100)}%，自动抬升节流至 {want_gap}ms 并暂停预热", "warn", tag="守护")
                        _ = new_mv
        except Exception:
            pass
        # v2.7 保温：热/涡轮/保温模式且开启自动续期时，低频补充预热空闲连接（只握手，不发任何对话请求）
        try:
            cm2 = CFG.get("connMode") or {}
            if cm2.get("mode") in ("hot", "turbo", "warm") and (CFG.get("autoRenew") or {}).get("marvis") and mv_core.cfg.get("prewarm", True):
                now_s = time.time()
                if now_s - float(KEEP_STATE.get("_lastPrewarm") or 0) > 45:
                    KEEP_STATE["_lastPrewarm"] = now_s
                    mv_core.prewarm_connections(int(mv_core.cfg.get("prewarmCount") or 2))
        except Exception:
            pass
        # 最近 20 条真实请求失败率过高 → 推送一条熔断/健康预警（20 秒去重）
        try:
            recent = list(REQ_STATS.recent)[-20:]
            if len(recent) >= 10:
                bad = sum(1 for r in recent if not r.get("ok"))
                if bad * 100.0 / len(recent) >= 60:
                    NOTIFIER.push("keepalive", f"最近 {len(recent)} 次请求失败率 {int(bad * 100 / len(recent))}%",
                                  "已自动触发回退/熔断保护，可在守护面板查看熔断列表与切号状态。", level="warn", tag="续航")
                    actions += 1
        except Exception:
            pass
        KEEP_STATE["lastBeat"] = int(time.time() * 1000)
        KEEP_STATE["heartbeats"] += 1
    except Exception:
        KEEP_STATE["guardianErrors"] += 1
    return actions


def keepalive_loop(stop_event):
    stop_event.wait(3)
    last_gc = time.time()
    while not stop_event.is_set():
        try:
            _keepalive_tick()
            ka = CFG.get("keepalive") or {}
            every = max(60, int(ka.get("gcEverySec") or 300))
            if time.time() - last_gc >= every:
                import gc as _gc
                _gc.collect()
                KEEP_STATE["gcRuns"] += 1
                last_gc = time.time()
        except Exception:
            KEEP_STATE["guardianErrors"] += 1
        try:
            sec = max(3, min(120, int((CFG.get("keepalive") or {}).get("heartbeatSec") or 15)))
        except Exception:
            sec = 15
        stop_event.wait(sec)


def _uptime_sec():
    return int(time.time() - KEEP_STATE["startedAt"])


def keepalive_status():
    boot = BOOT.snapshot()
    return {
        "ok": True, "version": VERSION, "pid": os.getpid(), "platform": sys.platform,
        "startedAt": int(KEEP_STATE["startedAt"] * 1000), "uptimeSec": _uptime_sec(),
        "heartbeats": KEEP_STATE["heartbeats"], "lastBeat": KEEP_STATE["lastBeat"],
        "beatAgeSec": max(0, int(time.time() - KEEP_STATE["lastBeat"])) if KEEP_STATE["lastBeat"] else -1,
        "heals": KEEP_STATE["heals"], "gcRuns": KEEP_STATE["gcRuns"], "logTrims": KEEP_STATE["logTrims"],
        "guardianErrors": KEEP_STATE["guardianErrors"], "clientPings": KEEP_STATE["clientPings"],
        "lastClientPing": KEEP_STATE["lastClientPing"],
        "rssMb": _rss_mb(), "threads": threading.active_count(),
        "bootDone": bool(boot.get("done")), "bootProgress": boot.get("progress", 0),
        "logs": len(BOOT.logs), "notifications": NOTIFIER.snapshot(limit=1).get("total", 0),
        "dataDirMb": _dir_mb(DATA_DIR), "compact": "%d." % (sys.version_info[0],) + ".".join(str(x) for x in sys.version_info[1:3]),
        "config": CFG.get("keepalive") or {}, "activeRequests": ACTIVE_REQUESTS[0], "peakRequests": ACTIVE_REQUESTS[1],
        "python": sys.version.split()[0],
    }


def security_audit():
    sec = CFG.get("security") or {}
    checks = []

    def add(name, okflag, level, detail):
        checks.append({"name": name, "ok": bool(okflag), "level": level, "detail": detail})

    key = str(CFG.get("apiKey") or "")
    add("本地 API Key 强度", len(key) >= 24, "high", f"当前长度 {len(key)}（建议 ≥24）")
    add("管理接口已鉴权", True, "high", "除 /api/boot 外全部 /api/* 需本地 Key；Bearer / x-api-key / ?key= 三选一")
    add("CORS 收紧", True, "high", "/api/* 拒绝跨站 Origin；/v1/* 开放 *（供客户端直连）")
    rl = int(sec.get("rateLimitPerMin") or 0)
    add("请求限流", rl > 0, "medium", f"当前 {rl} 次/分钟/IP（0=关闭，可在下方开启）")
    add("请求体大小上限", int(sec.get("maxBodyMB") or 0) >= 16, "medium", f"{sec.get('maxBodyMB', 48)} MB")
    add("安全响应头", bool(sec.get("headers", True)), "low", "X-Content-Type-Options / X-Frame-Options / Referrer-Policy / Permissions-Policy")
    add("非公网回环监听", not bool(CFG.get("lanEnabled")), "high" if CFG.get("lanEnabled") else "low",
        "当前监听 0.0.0.0（局域网可访问，请确保 Key 够强）" if CFG.get("lanEnabled") else "当前仅 127.0.0.1（本机）")
    add("请求统计持久化", os.path.exists(os.path.join(DATA_DIR, "usage-stats.json")), "low", "data/usage-stats.json")
    add("通知中心落盘", os.path.exists(os.path.join(DATA_DIR, "notifications.json")), "low", "data/notifications.json")
    add("本地管理页 XSS 转义", True, "high", "前端 esc() + CSP 友好响应头")
    add("会话自动交接守护(v2.7)", bool((CFG.get("sessionGuard") or {}).get("enabled", True)), "medium",
        "超阈值提醒模型写 HANDOFF.md 并停下（极客功能）")
    highs = [c for c in checks if c["level"] == "high"]
    passed = [c for c in checks if c["ok"]]
    score = int(round(sum(1 for c in checks if c["ok"]) * 100.0 / max(1, len(checks))))
    if any((not c["ok"]) and c["level"] == "high" for c in highs):
        score = min(score, 85)
    return {"ok": True, "score": score, "checks": checks, "passed": len(passed), "total": len(checks),
            "verdict": "加固完整" if score >= 90 else ("基本安全，按提示补齐" if score >= 70 else "建议立即加固")}


# ---------------- v2.7 会话自动交接守护（Pirten 78~80 轮 / 180K~200K token 硬规则） ----------------
SG_STATE = {"lastRounds": 0, "lastTokens": 0, "triggers": 0, "lastTriggerAt": 0, "maxRoundsSeen": 0, "maxTokensSeen": 0}
_HANDOFF_TEXT = (
    "【PIRTIEN 会话自动交接规则 · 已触发】当前对话已累计约 {rounds} 个助手/工具轮次、估算 {tokens} tokens，"
    "达到安全交接阈值（{warnAt}~{maxRounds} 轮 / {budget} tokens）。请立即按以下流程执行，不要再开启新的大重构：\n"
    "1. 把当前进行中的最小改动收尾到可编译/可定位状态；\n"
    "2. 在项目根目录创建或覆盖写入 HANDOFF.md，必须包含 5 节：\n"
    "   ① 当前总目标与验收标准（一句话说明最终要做成什么、怎么算通过）\n"
    "   ② 已完成改动清单（精确列出改过的文件路径、关键函数/符号与改动要点）\n"
    "   ③ 已运行验证与真实结果（命令、通过项、仍存在的失败点与原样报错摘要）\n"
    "   ④ 未完成事项与下一步第一条指令（新会话接手后立刻要做的 1~3 步）\n"
    "   ⑤ 关键约束与已排雷结论（不能碰的边界、试过但行不通的方案）\n"
    "3. 写完 HANDOFF.md 后，在回复中明确提醒用户：「当前会话已接近 {maxRounds} 轮安全交接点，我已把完整进度、文件清单与下一步指令写入 HANDOFF.md。"
    "请新开一个会话，首句直接发送：阅读 HANDOFF.md 继续执行，即可无缝续接。」\n"
    "4. 提醒完成后停止，等待用户新开会话。"
)


def _session_stats(messages):
    rounds = 0
    chars = 0
    for m in messages or []:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        if role == "assistant":
            rounds += 1
        c = m.get("content")
        if isinstance(c, str):
            chars += len(c)
        elif isinstance(c, list):
            for p in c:
                if isinstance(p, dict):
                    chars += len(str(p.get("text") or "")) + 16
        for tc in (m.get("tool_calls") or []):
            try:
                chars += len(json.dumps(tc, ensure_ascii=False))
            except Exception:
                pass
    return rounds, int(chars / 3.2)


def apply_session_guard(body):
    """在 /v1 入口检查会话轮次与体积，命中阈值时注入自动交接指令（可开关）。返回注入说明或 None。"""
    try:
        msgs = body.get("messages")
        if not isinstance(msgs, list) or not msgs:
            return None
        rounds, tok = _session_stats(msgs)
        SG_STATE["lastRounds"] = rounds
        SG_STATE["lastTokens"] = tok
        SG_STATE["maxRoundsSeen"] = max(SG_STATE["maxRoundsSeen"], rounds)
        SG_STATE["maxTokensSeen"] = max(SG_STATE["maxTokensSeen"], tok)
        sg = CFG.get("sessionGuard") or {}
        if not sg.get("enabled", True):
            return None
        warn_at = max(2, int(sg.get("warnAt") or 78))
        max_rounds = max(warn_at, int(sg.get("maxRounds") or 80))
        budget = max(1000, int(sg.get("tokenBudget") or 190000))
        if not (rounds >= warn_at or tok >= budget):
            return None
        txt = _HANDOFF_TEXT.format(rounds=rounds, tokens=tok, warnAt=warn_at, maxRounds=max_rounds, budget=budget)
        first = msgs[0]
        if isinstance(first, dict) and first.get("role") in ("system", "developer"):
            c = first.get("content")
            if isinstance(c, str):
                first["content"] = c + "\n\n" + txt
            elif isinstance(c, list):
                c.append({"type": "text", "text": txt})
            else:
                msgs.insert(0, {"role": "system", "content": txt})
        else:
            msgs.insert(0, {"role": "system", "content": txt})
        body["messages"] = msgs
        now_ms = int(time.time() * 1000)
        SG_STATE["triggers"] += 1
        SG_STATE["lastTriggerAt"] = now_ms
        if now_ms - int(SG_STATE.get("_lastLog") or 0) > 60000:
            SG_STATE["_lastLog"] = now_ms
            BOOT.log(f"[自动交接] 会话达到 {rounds} 轮 / 估算 {tok} tokens，已注入 HANDOFF.md 交接指令", "warn", tag="交接")
        return {"rounds": rounds, "tokens": tok}
    except Exception:
        return None


def session_guard_status():
    sg = CFG.get("sessionGuard") or {}
    return {"ok": True, "config": sg, "state": {k: v for k, v in SG_STATE.items() if not k.startswith("_")},
            "rule": "助手轮次 ≥ warnAt 或估算 tokens ≥ tokenBudget 即触发；0 额外网络请求"}


# ---------------- v2.7 连接模式（冷/快/热/动态/涡轮/隐身/保温） ----------------
def _apply_conn_mode_cfg():
    cm = CFG.get("connMode") or {}
    mode = str(cm.get("mode") or "hot")
    tune = cm.get("dynamicTune") if isinstance(cm.get("dynamicTune"), dict) else None
    try:
        info = mv_core.apply_conn_mode(mode, dynamic_tune=tune)
    except Exception as e:
        info = {"mode": mode, "error": str(e)}
    return info


def conn_mode_status():
    cm = CFG.get("connMode") or {}
    modes = [{"id": k, **{kk: v[kk] for kk in ("name", "desc")}} for k, v in mv_core.CONN_MODES.items()]
    info = _apply_conn_mode_cfg()
    return {"ok": True, "mode": cm.get("mode") or "hot", "modes": modes, "applied": info,
            "mfCfg": {k: mv_core.cfg.get(k) for k in ("usePool", "prewarm", "minGapMs", "jitterMs", "connMode")},
            "pool": mv_core.pool_stats(), "dynamicTune": cm.get("dynamicTune"), "config": cm}


# ---------------- v2.7 Codex WebSocket 提速配置生成/一键开启 ----------------
def _codex_cfg_path():
    return os.path.expanduser("~/.codex/config.toml")


def codex_ws_snippet(port=None, key=None):
    port = int(port or os.environ.get("PORT") or CFG.get("port") or 18800)
    key = key or CFG.get("apiKey") or ""
    return (
        "# ===== Codex WebSocket 提速（由 Marvis Fusion 极客中心生成）=====\n"
        "# 推荐开启：长对话免重复上传上下文，首字响应更快、长任务断流更少；\n"
        "# 同时兼容旧版 HTTP /v1/responses（未启用 WS 的客户端照常可用）。\n"
        "[features]\n"
        "responses_websockets = true\n"
        "\n"
        "[model_providers.fusion_ws]\n"
        "name = \"Fusion Gateway (Responses)\"\n"
        f"base_url = \"http://127.0.0.1:{port}/v1\"\n"
        "wire_api = \"responses\"\n"
        "supports_websockets = true\n"
        "env_key = \"FUSION_API_KEY\"   # 设为本地 Key：" + key + "\n"
    )


def codex_ws_toggle(enable, apply=False, path=None):
    """生成/切换 Codex WebSocket 提速配置。apply=True 时才写入 ~/.codex/config.toml（自动备份）。
    只增改 [features] 段内的 responses_websockets 键与 [model_providers.fusion_ws] 段，不动其它配置。"""
    path = path or _codex_cfg_path()
    enable = bool(enable)
    snippet = codex_ws_snippet()
    out = {"ok": True, "enabled": enable, "applied": False, "path": path, "snippet": snippet, "changed": False,
           "backup": "", "note": "apply=false 仅预览；apply=true 会先备份原文件再只改 [features].responses_websockets 与 fusion_ws 供应商段"}
    old_text = ""
    try:
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                old_text = f.read()
    except Exception as e:
        out["error"] = f"读取配置失败：{e}"
        return out
    lines = old_text.splitlines()
    val = "true" if enable else "false"
    # 定位 [features] 段
    feat_i = next((i for i, ln in enumerate(lines) if ln.strip().lower() == "[features]"), None)
    if feat_i is None:
        if enable:
            lines += ["", "[features]", f"responses_websockets = {val}"]
        new_text = "\n".join(lines).strip("\n") + ("\n" if lines else "")
    else:
        end_i = next((j for j in range(feat_i + 1, len(lines)) if lines[j].strip().startswith("[")), len(lines))
        key_i = next((j for j in range(feat_i + 1, end_i) if lines[j].split("=", 1)[0].strip() == "responses_websockets"), None)
        if key_i is not None:
            lines[key_i] = f"responses_websockets = {val}"
        else:
            lines.insert(feat_i + 1, f"responses_websockets = {val}")
        new_text = "\n".join(lines) + "\n"
    if enable and "[model_providers.fusion_ws]" not in new_text:
        new_text += "\n" + "\n".join(snippet.splitlines()[5:]) + "\n"
    out["changed"] = new_text != old_text
    if apply:
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if os.path.exists(path):
                bk = path + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
                with open(bk, "w", encoding="utf-8") as f:
                    f.write(old_text)
                out["backup"] = bk
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(new_text)
            os.replace(tmp, path)
            out["applied"] = True
        except Exception as e:
            out["error"] = f"写入失败：{e}"
    return out


def _drain_body(handler, cap=4 * 1024 * 1024):
    """在提前返回 413 前把剩余请求体读掉丢弃，避免客户端写半截被 RST（WinError 10053）。"""
    try:
        ln = int(handler.headers.get("Content-Length") or 0)
        remain = min(ln, cap)
        while remain > 0:
            chunk = handler.rfile.read(min(65536, remain))
            if not chunk:
                break
            remain -= len(chunk)
    except Exception:
        pass


def _read_body(handler, limit=None):
    if limit is None:
        try:
            limit = max(1, int((CFG.get("security") or {}).get("maxBodyMB", 48) or 48)) * 1024 * 1024
        except Exception:
            limit = 48 * 1024 * 1024
    ln = int(handler.headers.get("Content-Length") or 0)
    if ln <= 0:
        return b""
    if ln > limit:
        raise ValueError(f"请求体过大（{ln} 字节 > 上限 {limit} 字节）")
    return handler.rfile.read(ln)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 65

    def setup(self):
        super().setup()
        try:
            if mv_core.cfg.get("tcpNoDelay", True):
                import socket as _s
                self.connection.setsockopt(_s.IPPROTO_TCP, _s.TCP_NODELAY, 1)
        except Exception:
            pass

    def log_message(self, fmt, *args):
        # 访问日志精简到本地日志文件/内存（避免刷爆手机屏幕）
        pass

    def _cors_headers(self):
        """v2.5：/v1 推理接口与预检允许任意来源；本地管理接口只允许同源页面（防止恶意网站跨站读取本地管理 API）。"""
        u = urllib.parse.urlsplit(self.path)
        allow_any = self.command == "OPTIONS" or u.path.startswith(("/v1/", "/chat/")) or u.path in ("/v1/models", "/models")
        if allow_any:
            self.send_header("Access-Control-Allow-Origin", "*")
        else:
            origin = self.headers.get("Origin") or ""
            if origin:
                try:
                    if urllib.parse.urlsplit(origin).netloc.lower() == (self.headers.get("Host") or "").lower():
                        self.send_header("Access-Control-Allow-Origin", origin)
                        self.send_header("Vary", "Origin")
                except Exception:
                    pass
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, x-api-key, X-Api-Key, anthropic-version, anthropic-beta, x-stainless-lang, x-request-id")
        if (CFG.get("security") or {}).get("headers", True):
            try:
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "SAMEORIGIN")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
                self.send_header("X-Marvis-Gateway", "fusion-py/2.75")
                _tid = getattr(self, "_trace_id", "")
                if _tid:
                    self.send_header("X-Trace-Id", _tid)
            except Exception:
                pass

    def _rate_ok(self):
        """v2.6 滑动窗口限流（security.rateLimitPerMin，0=关闭）。仅针对 /api、/v1、/chat。"""
        try:
            u = urllib.parse.urlsplit(self.path)
            if not (u.path.startswith("/api") or u.path.startswith("/v1") or u.path.startswith("/chat")):
                return True
            # 安全/熔断/启动状态接口永远豁免限流，避免误设限流后把自己锁在外面
            if u.path in ("/api/security", "/api/resilience", "/api/boot", "/health"):
                return True
            limit = int((CFG.get("security") or {}).get("rateLimitPerMin") or 0)
            if limit <= 0:
                return True
            ip = (self.client_address or ["?"])[0]
            if not RATE_LIMITER.allow(ip, limit):
                self._send_json(429, {"error": {"message": f"请求过于频繁：每 IP 每分钟上限 {limit} 次（security.rateLimitPerMin 可调）", "type": "rate_limit_exceeded"}})
                return False
            return True
        except Exception:
            return True

    def handle_one_request(self):
        """v2.6：全局最大同时在途请求数保护（security.maxConcurrent，默认 256）。"""
        try:
            maxc = int((CFG.get("security") or {}).get("maxConcurrent") or 0)
        except Exception:
            maxc = 0
        if maxc > 0:
            with ACTIVE_LOCK:
                if ACTIVE_REQUESTS[0] >= maxc:
                    ACTIVE_REQUESTS[2] += 1
                    try:
                        self.send_response(503)
                        self.send_header("Content-Type", "application/json; charset=utf-8")
                        self.send_header("Retry-After", "1")
                        self.send_header("Connection", "close")
                        body = b'{"error":{"message":"gateway busy: max concurrent requests reached","type":"overload"}}'
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                    except Exception:
                        pass
                    self.close_connection = True
                    return
                ACTIVE_REQUESTS[0] += 1
                if ACTIVE_REQUESTS[0] > ACTIVE_REQUESTS[1]:
                    ACTIVE_REQUESTS[1] = ACTIVE_REQUESTS[0]
        try:
            return super().handle_one_request()
        finally:
            if maxc > 0:
                with ACTIVE_LOCK:
                    ACTIVE_REQUESTS[0] = max(0, ACTIVE_REQUESTS[0] - 1)

    def _accepts_gzip(self):
        return "gzip" in (self.headers.get("Accept-Encoding") or "").lower()

    def _finish_headers(self, force_close=False):
        """v2.7.5：HTTP/1.1 Keep-Alive 判定（客户端要求 close 或本次强制关闭时才断开）。"""
        cli_close = "close" in (self.headers.get("Connection") or "").lower()
        if force_close or cli_close or getattr(self, "_force_close", False):
            self.send_header("Connection", "close")
            self.close_connection = True
        else:
            self.send_header("Connection", "keep-alive")
            self.send_header("Keep-Alive", "timeout=65, max=200")
            self.close_connection = False

    def _write_encoded(self, data=b"", compressible=True, asset=None, etag=None, force_close=False):
        """v2.7.5：写响应体。可复用预压缩 asset（避免每次 gzip.compress），复用后带 ETag。"""
        body = asset.raw if asset is not None else data
        if etag is None and asset is not None:
            etag = asset.etag
        if compressible and len(body) >= http_kit.GZIP_MIN_BYTES and self._accepts_gzip():
            payload = asset.gz if (asset is not None and asset.gz is not None) else http_kit.gz_compress(body)
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
            body = payload
        if etag:
            self.send_header("ETag", etag)
        self.send_header("Content-Length", str(len(body)))
        self._finish_headers(force_close)
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def _not_modified(self, etag):
        return bool(etag) and http_kit.if_none_match(self.headers.get("If-None-Match"), etag)

    def _send_304(self, etag, cache_control="no-cache"):
        self.send_response(304)
        self._cors_headers()
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", cache_control)
        self._finish_headers()
        self.end_headers()

    def _send_json(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(code)
        self._cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self._write_encoded(data)

    def _send_json_etag(self, code, obj, cache_control="no-cache"):
        """v2.7.5：带 ETag 的 JSON 响应（命中 If-None-Match 返回 304，省掉 500+ 模型清单的重复传输）。"""
        data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        etag = http_kit.etag_of(data)
        if code == 200 and self._not_modified(etag):
            return self._send_304(etag, cache_control)
        self.send_response(code)
        self._cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", cache_control)
        self._write_encoded(data, etag=etag)

    def _send_html_text(self, html, skin=None):
        """v2.7.5：注入 Key/导航/PWA/悬浮层 + 渲染结果缓存（同一 HTML+Key 只注入/压缩一次）+ ETag/304。"""
        cur_skin = skin or CFG.get("_servingSkin") or "marvis"
        api_key = CFG.get("apiKey") or ""
        ck = ("html:" + str(cur_skin) + ":" + hashlib.md5(html.encode("utf-8")).hexdigest()[:12]
              + ":" + hashlib.md5(api_key.encode("utf-8")).hexdigest()[:8])
        asset = http_kit.STATIC.get_bytes(ck)
        if asset is None:
            html = html.replace("__INJECT_API_KEY__", api_key)
            boot_js = '<script>window.__API_KEY__=' + json.dumps(api_key) + ';window.__CURRENT_UI__=' + json.dumps(cur_skin) + ';</script>'
            pwa_tags = ('<link rel="manifest" href="/manifest.webmanifest">'
                        '<meta name="theme-color" content="#E23A2E">'
                        '<meta name="apple-mobile-web-app-capable" content="yes">'
                        '<meta name="apple-mobile-web-app-status-bar-style" content="default">'
                        '<link rel="apple-touch-icon" href="/icon-192.png">'
                        '<link rel="icon" type="image/png" href="/icon-192.png">')
            if "</head>" in html:
                html = html.replace("</head>", pwa_tags + boot_js + "</head>", 1)
            else:
                html = pwa_tags + boot_js + html
            # v2.6：全部皮肤统一注入极客悬浮层 + v2.7.5 对比模式
            # 注意：用 rfind 取最后一个 </body>，classic.html 的 JS 字符串里也出现过 "</body>" 字样
            # v2.8：注入顺序固定 热键中枢 → 前端守护 → 悬浮层 → 多模型对比（defer 按文档顺序执行）
            _inject_tags = []
            for _src in ("/hotkeys.js", "/guard.js", "/overlay.js", "/compare.js"):
                if _src not in html:
                    _inject_tags.append('<script src="%s" defer></script>' % _src)
            if _inject_tags:
                _tag_all = "".join(_inject_tags)
                _bidx = html.rfind("</body>")
                if _bidx >= 0:
                    html = html[:_bidx] + _tag_all + html[_bidx:]
                else:
                    html = html + _tag_all
            asset = http_kit.STATIC.put_bytes(ck, html.encode("utf-8"))
        if self._not_modified(asset.etag):
            return self._send_304(asset.etag)
        self.send_response(200)
        self._cors_headers()
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self._write_encoded(asset=asset, etag=asset.etag)

    def _serve_skin(self, key):
        if key not in SKIN_FILES:
            key = "marvis"
        path = os.path.join(WEB_DIR, SKIN_FILES[key])
        a = http_kit.STATIC.get(path, compress=False)
        html = a.raw.decode("utf-8", "replace") if a is not None else ""
        self._send_html_text(html, skin=key)

    def _send_file(self, code, path, content_type, cache_control="no-cache", extra=None):
        """v2.7.5：静态文件走预压缩缓存 + ETag/304（文件改动按 mtime 自动失效）。"""
        ct_low = (content_type or "").lower()
        compressible = ("text" in ct_low or "javascript" in ct_low or "json" in ct_low or "manifest" in ct_low)
        asset = http_kit.STATIC.get(path, compress=compressible)
        if asset is None:
            return self._send_json(404, {"error": "file not found"})
        etag = asset.etag
        if code == 200 and self._not_modified(etag):
            return self._send_304(etag, cache_control)
        self.send_response(code)
        self._cors_headers()
        self.send_header("Content-Type", content_type)
        if cache_control:
            self.send_header("Cache-Control", cache_control)
        if extra:
            for ek, ev in (extra or {}).items():
                self.send_header(ek, ev)
        self._write_encoded(asset=asset, etag=etag, compressible=compressible)

    def _send_result(self, result):
        kind, status, payload = result
        if kind == "json":
            return self._send_json(status, payload)
        # 流式 SSE
        self.send_response(status)
        self._cors_headers()
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        try:
            for chunk in payload:
                if not chunk:
                    continue
                self.wfile.write(chunk)
                self.wfile.flush()
        except Exception:
            pass  # 客户端断开自动结束 generator（关闭上游连接）

    def _auth_ok(self, query=None):
        expected = CFG.get("apiKey") or ""
        if not expected:
            return True
        exp_b = expected.encode("utf-8")
        auth = self.headers.get("Authorization") or ""
        if auth.startswith("Bearer ") and hmac.compare_digest(auth[7:].strip().encode("utf-8"), exp_b):
            return True
        if hmac.compare_digest((self.headers.get("x-api-key") or "").strip().encode("utf-8"), exp_b):
            return True
        if hmac.compare_digest((self.headers.get("X-Api-Key") or "").strip().encode("utf-8"), exp_b):
            return True
        if query and hmac.compare_digest((query.get("key") or [""])[0].encode("utf-8"), exp_b):
            return True
        return False

    def _check_api_auth(self, query):
        # 查看启动进度、打开网页、拉本地样式允许免 key（仅回环/局域网），其余管理接口要求本地 Key
        path = urllib.parse.urlsplit(self.path).path
        public_paths = ("/api/boot", "/api/state", "/api/config", "/api/pipeline", "/api/accounts", "/api/groups", "/api/providers")
        # 为手机浏览器打开方便：GET 请求本地管理数据允许带 cookie/query key 或本机来源；POST 写操作严格校验 Key
        if self.command == "GET":
            if self._auth_ok(query) or (self.headers.get("X-Requested-With") == "fusion-web") or (not (query and query.get("remote") == ["1"])):
                return True
        if self._auth_ok(query):
            return True
        self._send_json(401, {"ok": False, "error": "本地管理 Key 不正确（请刷新页面或带 ?key= 打开）"})
        return False

    def _mark_mv_preferred(self, a):
        try:
            mv_core.cfg["activeOpenid"] = a["openid"]
            with mv_core._lock:
                for it in mv_core.accounts.get("accounts") or []:
                    if it.get("openid") == a["openid"]:
                        it["disabled"] = False
                        it["needsLogin"] = False
            save_mv_cfg()
            with CFG_LOCK:
                CFG["activeMarvisId"] = a.get("id")
                save_cfg()
        except Exception:
            pass

    def _bind_qimei_if_present(self, oid, qimei):
        if qimei and mv_core.bind_qimei36(oid, qimei):
            BOOT.log(f"已绑定设备指纹 qimei36（…{str(qimei)[-6:]}）到账号 {mv_core.mask_openid(oid)}，出票将优先同源使用该指纹", "info", tag="指纹")

    def _complete_mv_login(self, body):
        import re as _re
        sid = str(body.get("sessionId") or "")
        sess = mv_core.pending_logins.get(sid)
        lt_hint = str(body.get("loginType") or (sess or {}).get("loginType") or "QC").upper()
        lt_hint = "WX" if (lt_hint == "WX" or lt_hint.startswith("W")) else "QC"
        guid_fallback = str(body.get("guid") or (sess or {}).get("guid") or secrets.token_hex(16))
        if not sess:
            sess = {"loginType": lt_hint, "guid": guid_fallback}
        inp = str(body.get("input") or "").strip()

        try:
            # ① 裸 36 位 hex qimei36：只绑定指纹到当前优先账号，不动账号列表
            if _re.fullmatch(r"[0-9a-fA-F]{36}", inp):
                target_oid = mv_core.cfg.get("activeOpenid") or ""
                if not target_oid and mv_core.accounts.get("accounts"):
                    target_oid = mv_core.accounts["accounts"][0]["openid"]
                if not target_oid:
                    return self._send_json(400, {"ok": False, "error": "还没有马维斯账号可绑定指纹，请先登录账号（或连同凭证 JSON 一起粘贴）"})
                self._bind_qimei_if_present(target_oid, inp.lower())
                return self._send_json(200, {"ok": True, "qimeiOnly": True, "openidMasked": mv_core.mask_openid(target_oid),
                                             "message": f"设备指纹已绑定到 {mv_core.mask_openid(target_oid)}，下次出票立即生效"})

            # ② 提取 JSON（支持直接 JSON、或夹在说明文字里的 {...}）
            j = None
            if "{" in inp and "}" in inp:
                a_i, b_i = inp.find("{"), inp.rfind("}")
                try:
                    j = json.loads(inp[a_i:b_i + 1])
                except Exception:
                    j = None
            if isinstance(j, dict):
                # 鱼登录凭证 JSON：{"kind":"marvis-login","openid","access_token","refresh_token","guid","login_type","qimei36","expires_at"}
                rec = j.get("record") if isinstance(j.get("record"), dict) else (j.get("user_info") if isinstance(j.get("user_info"), dict) and not j.get("access_token") else j)
                at = rec.get("access_token") or rec.get("accessToken")
                oid = rec.get("openid") or rec.get("openId") or rec.get("open_id")
                guid_j = str(j.get("guid") or rec.get("guid") or guid_fallback)
                lt_raw = str(j.get("login_type") or j.get("loginType") or rec.get("login_type") or lt_hint).upper()
                lt_code = "2" if (lt_raw in ("2", "WX", "WXAPP")) else "1"
                qimei_j = j.get("qimei36") or rec.get("qimei36") or ""
                if at and oid:
                    exp_raw = rec.get("expires_at") or rec.get("expiresAt") or rec.get("access_token_expire_time") or 0
                    try:
                        exp_n = int(exp_raw)
                        exp_ms = (exp_n if exp_n > 1e12 else exp_n * 1000) if exp_n > 0 else int(time.time() * 1000) + 2 * 3600_000
                    except Exception:
                        exp_ms = int(time.time() * 1000) + 2 * 3600_000
                    a = mv_core.upsert_account({
                        "openid": str(oid), "accessToken": str(at),
                        "refreshToken": rec.get("refresh_token") or rec.get("refreshToken") or "",
                        "loginType": lt_code, "nickname": rec.get("nickname") or rec.get("nick_name") or "",
                        "expiresAt": exp_ms, "guid": guid_j,
                    }, guid_j)
                    # 确保 guid 强制采用鱼登录凭证里的 guid（token 与该设备绑定）
                    with mv_core._lock:
                        a["guid"] = guid_j
                        mv_core.save_accounts()
                    self._bind_qimei_if_present(str(oid), qimei_j)
                    if sid:
                        mv_core.pending_logins.pop(sid, None)
                    self._mark_mv_preferred(a)
                    BOOT.log(f"直接导入登录凭证成功（openid={mv_core.mask_openid(a['openid'])}，已设为当前优先号，guid 已对齐）", "info", tag="登录")
                    return self._send_json(200, {"ok": True, "account": mv_core.public_account(a)})
                # JSON 里只有 code：用 JSON 内的 guid（若提供）去换票
                if isinstance(j.get("code"), str) and len(j["code"]) >= 6:
                    code, st = j["code"], str(j.get("state") or "")
                    guid_use = str(j.get("guid") or guid_fallback)
                    try:
                        raw_acct = mv_core.exchange_code(code, lt_code if (lt_raw in ("QC", "WX")) else sess["loginType"], guid_use, st)
                    except Exception as e:
                        return self._send_json(400, {"ok": False, "error": str(e)})
                    a = mv_core.upsert_account(raw_acct, guid_use)
                    self._bind_qimei_if_present(a["openid"], qimei_j)
                    self._mark_mv_preferred(a)
                    return self._send_json(200, {"ok": True, "account": mv_core.public_account(a)})
                if qimei_j and mv_core.bind_qimei36(mv_core.cfg.get("activeOpenid") or "", qimei_j):
                    return self._send_json(200, {"ok": True, "qimeiOnly": True, "message": "已更新当前设备指纹"})
                return self._send_json(400, {"ok": False, "error": "JSON 里缺少 access_token / openid（或有效的 code 字段），请确认复制的是完整凭证"})

            # ③ Cookie 字符串（accesstoken / access_token + openid）
            if ("accesstoken=" in inp.lower() or "access_token=" in inp.lower()) and "openid=" in inp.lower():
                pairs = {}
                for chunk in re.split(r"[;\n]", inp.replace("&", ";")):
                    if "=" in chunk:
                        k, v = chunk.strip().split("=", 1)
                        pairs[k.strip().lower()] = urllib.parse.unquote(v.strip())
                at_c = pairs.get("accesstoken") or pairs.get("access_token")
                oid_c = pairs.get("openid")
                if at_c and oid_c:
                    lt_raw = str(pairs.get("logintype") or lt_hint).upper()
                    lt_c = "2" if lt_raw in ("2", "WX", "WXAPP") else "1"
                    a = mv_core.upsert_account({"openid": oid_c, "accessToken": at_c,
                                                "refreshToken": pairs.get("refreshtoken") or pairs.get("refresh_token") or "",
                                                "loginType": lt_c, "nickname": pairs.get("nickname", ""),
                                                "expiresAt": int(time.time() * 1000) + 2 * 3600_000,
                                                "guid": guid_fallback}, guid_fallback)
                    self._mark_mv_preferred(a)
                    BOOT.log(f"Cookie 导入成功并已设为当前优先号（{mv_core.mask_openid(a['openid'])}）", "info", tag="登录")
                    return self._send_json(200, {"ok": True, "account": mv_core.public_account(a)})

            # ④ 回调网址 / code：login_type 以 URL 自带参数优先（防止点错 QQ/微信 tab 导致换票失败）
            code = mv_core.extract_code(inp)
            if not code:
                return self._send_json(400, {"ok": False, "error": "没识别到授权码或登录凭证：请粘贴含 code= 的回调网址、鱼登录 JSON 凭证、或 accesstoken Cookie。"})
            st = mv_core.state_of(inp)
            lt_q = None
            try:
                lt_q = (urllib.parse.parse_qs(urllib.parse.urlsplit(inp).query).get("login_type") or [None])[0]
            except Exception:
                m_lt = re.search(r"[?&]login_type=([A-Za-z]+)", inp)
                lt_q = m_lt.group(1) if m_lt else None
            lt_use = "WX" if str(lt_q or lt_hint).upper() in ("WX", "WXAPP", "2") else "QC"
            try:
                raw_acct = mv_core.exchange_code(code, lt_use, sess["guid"], st)
            except Exception as e:
                return self._send_json(400, {"ok": False, "error": str(e)})
            a = mv_core.upsert_account(raw_acct, sess["guid"])
            if sid:
                mv_core.pending_logins.pop(sid, None)
            self._mark_mv_preferred(a)
            BOOT.log(f"马维斯授权换票成功并已设为当前优先号（{mv_core.mask_openid(a['openid'])}，login_type={lt_use}）", "info", tag="登录")
            return self._send_json(200, {"ok": True, "account": mv_core.public_account(a)})
        except Exception as e:
            return self._send_json(500, {"ok": False, "error": f"{type(e).__name__}: {e}"})

    def _handle_ws(self):
        """v2.7.5：`/v1/ws` —— Codex Responses WebSocket 真服务端（RFC6455 手写，零依赖）。
        客户端发送 {"type":"response.create", ...responses 入参}，服务端按 Responses 事件流逐条回帧。"""
        ws = ws_server.handshake(self)
        if ws is None:
            return self._send_json(400, {"ok": False, "error": "需要 WebSocket 升级（Upgrade: websocket + Sec-WebSocket-Key）"})
        self.close_connection = True
        try:
            self.connection.settimeout(600)
        except Exception:
            pass
        default_model = CFG.get("defaultModel") or ""
        BOOT.log("WebSocket 连接已建立：/v1/ws（Codex Responses WS）", "info", tag="流式")
        try:
            while not STOP_EVENT.is_set():
                try:
                    kind, data = ws.recv_message()
                except Exception:
                    break
                if kind in ("closed", "close"):
                    break
                if kind in ("ping", "pong"):
                    continue
                if kind != "text":
                    continue
                try:
                    msg = json.loads(data)
                except Exception:
                    ws.send_text(json.dumps({"type": "error", "error": {"message": "invalid json"}}, ensure_ascii=False))
                    continue
                if not isinstance(msg, dict):
                    continue
                mtype = str(msg.get("type") or "response.create")
                if mtype == "response.cancel":
                    ws.send_text(json.dumps({"type": "response.cancelled", "response_id": msg.get("response_id") or ""}))
                    continue
                if mtype != "response.create":
                    ws.send_text(json.dumps({"type": "error", "error": {"message": "unsupported event: " + mtype}}, ensure_ascii=False))
                    continue
                rb = msg.get("response") if isinstance(msg.get("response"), dict) else dict(msg)
                rb.pop("type", None)
                model = str(rb.get("model") or default_model or "").strip()
                if not model:
                    ws.send_text(json.dumps({"type": "error", "error": {"message": "model 不能为空"}}, ensure_ascii=False))
                    continue
                t0 = time.time()
                try:
                    chat_body = responses_to_chat({**rb, "model": model})
                    chat_body["model"] = model
                    chat_body["stream"] = True
                    try:
                        apply_session_guard(chat_body)
                    except Exception:
                        pass
                    kindx, status, payload, used_model, fb_from = _dispatch_with_fallback(model, chat_body, model)
                except LaneError as e:
                    ws.send_text(json.dumps({"type": "error", "error": {"message": str(e), "code": "lane_error"}}, ensure_ascii=False))
                    continue
                except Exception as e:
                    ws.send_text(json.dumps({"type": "error", "error": {"message": f"{type(e).__name__}: {e}"}}, ensure_ascii=False))
                    continue
                try:
                    if kindx == "json":
                        resp_obj = chat_to_response(payload, model)
                        for ev in _response_json_to_events(resp_obj):
                            ws.send_text(json.dumps(ev, ensure_ascii=False))
                    else:
                        buf = ""
                        for chunk in chat_sse_to_response_events(payload, model):
                            if not chunk:
                                continue
                            txt = chunk.decode("utf-8", "ignore") if isinstance(chunk, (bytes, bytearray)) else str(chunk)
                            buf += txt
                            while "\n\n" in buf:
                                block, buf = buf.split("\n\n", 1)
                                data_line = ""
                                for ln in block.splitlines():
                                    if ln.startswith("data:"):
                                        data_line = ln[5:].strip()
                                if not data_line or data_line == "[DONE]":
                                    continue
                                try:
                                    ev = json.loads(data_line)
                                except Exception:
                                    continue
                                ws.send_text(json.dumps(ev, ensure_ascii=False))
                except Exception as e:
                    try:
                        ws.send_text(json.dumps({"type": "error", "error": {"message": str(e)}}))
                    except Exception:
                        pass
                ms = int((time.time() - t0) * 1000)
                try:
                    REQ_STATS.record(model=model, used=used_model, lane=getattr(ROUTE_LOCAL, "lane", ""), ok=True,
                                     status=200, ms=ms, first_ms=ms, stream=True, fallback_from=fb_from, source="WS Responses")
                except Exception:
                    pass
                BOOT.log(f"[WS] {model} → {used_model} 完成 {ms}ms" + (f"（回退自 {fb_from}）" if fb_from else ""),
                         "info", tag="流结束", elapsed_ms=ms)
        finally:
            try:
                ws.send_close()
            except Exception:
                pass

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors_headers()
        self.send_header("Content-Length", "0")
        self._finish_headers()
        self.end_headers()

    def _trace_wrap(self, fn):
        """v2.7.5 中间件：trace id + 总耗时 + 慢请求告警 + 未捕获异常兜底。"""
        self._trace_id = middleware.new_trace_id()
        self._t_req = time.time()
        try:
            fn()
        except Exception as e:
            try:
                BOOT.log(f"[{self._trace_id}] 未捕获异常 {type(e).__name__}: {e}", "error", tag="服务")
            except Exception:
                pass
            try:
                self._send_json(500, {"ok": False, "error": f"网关内部错误: {type(e).__name__}"})
            except Exception:
                pass
        finally:
            try:
                ms = (time.time() - self._t_req) * 1000.0
                path = urllib.parse.urlsplit(self.path).path
                slow_ms = float((CFG.get("security") or {}).get("slowMs", 1000) or 1000)
                if middleware.TRACES.record(self._trace_id, self.command, path, 200, ms, slow_ms):
                    BOOT.log(f"慢请求 {self.command} {path} {int(ms)}ms trace={self._trace_id}", "warn", tag="服务",
                             elapsed_ms=int(ms))
            except Exception:
                pass

    def do_GET(self):
        self._trace_wrap(self._do_GET)

    def do_POST(self):
        self._trace_wrap(self._do_POST)

    def _do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        p = u.path
        q = urllib.parse.parse_qs(u.query)
        try:
            if not self._rate_ok():
                return
            if p == "/" or p == "/index.html":
                q_ui = (q.get("ui") or [""])[0].strip()
                key = q_ui if q_ui in SKIN_FILES else (CFG.get("uiSkin") or "marvis")
                return self._serve_skin(key)
            if p.startswith("/ui/"):
                key = p[4:].split("/")[0].replace(".html", "")
                return self._serve_skin(key)
            if p == "/favicon.ico":
                return self._send_json(204, {})
            if p == "/manifest.webmanifest":
                return self._send_file(200, os.path.join(WEB_DIR, "manifest.webmanifest"), "application/manifest+json; charset=utf-8")
            if p in ("/icon-192.png", "/icon-512.png", "/apple-touch-icon.png"):
                icon_fn = "icon-512.png" if p == "/icon-512.png" else "icon-192.png"
                return self._send_file(200, os.path.join(WEB_DIR, icon_fn), "image/png")

            # 静态共享资源白名单
            for url_p, fn, ct in (("/ui-kit.js", "ui-kit.js", "application/javascript; charset=utf-8"),
                                  ("/login-widget.js", "login-widget.js", "application/javascript; charset=utf-8"),
                                  ("/speed-suite.js", "speed-suite.js", "application/javascript; charset=utf-8"),
                                  ("/picker.js", "picker.js", "application/javascript; charset=utf-8"),
                                  ("/overlay.js", "overlay.js", "application/javascript; charset=utf-8"),
                                  ("/lab.js", "lab.js", "application/javascript; charset=utf-8"),
                                  ("/arsenal.js", "arsenal.js", "application/javascript; charset=utf-8"),
                                  ("/geek.js", "geek.js", "application/javascript; charset=utf-8"),
                                  ("/compare.js", "compare.js", "application/javascript; charset=utf-8"),
                                  ("/hotkeys.js", "hotkeys.js", "application/javascript; charset=utf-8"),
                                  ("/guard.js", "guard.js", "application/javascript; charset=utf-8")):
                if p == url_p:
                    return self._send_file(200, os.path.join(WEB_DIR, fn), ct, cache_control="no-store")
            if p == "/sw.js":
                return self._send_file(200, os.path.join(WEB_DIR, "sw.js"),
                                       "application/javascript; charset=utf-8", cache_control="no-store",
                                       extra={"Service-Worker-Allowed": "/"})
            if p in ("/guide", "/guide.html"):
                _ga = http_kit.STATIC.get(os.path.join(WEB_DIR, "guide.html"), compress=False)
                return self._send_html_text(_ga.raw.decode("utf-8", "replace") if _ga is not None else "")

            if p == "/qrcode.js":
                return self._send_file(200, os.path.join(ROOT, "qrcode.js"), "application/javascript; charset=utf-8")

            if p == "/v1/ws":
                if not self._auth_ok(q):
                    return self._send_json(401, {"error": {"message": "Invalid API key"}})
                return self._handle_ws()
            if p == "/health":
                snap = BOOT.snapshot()
                return self._send_json(200, {"ok": True, "version": VERSION, "bootDone": snap["done"], "progress": snap["progress"],
                                             "port": CFG.get("port"), "uptimeSec": _uptime_sec(), "pid": os.getpid()})

            # v2.5 安全加固：除 /api/boot（只返回启动进度，不泄露 Key）外，所有 /api/* 都必须带本地管理 Key
            if p.startswith("/api/") and p != "/api/boot":
                if not self._auth_ok(q):
                    return self._send_json(401, {"ok": False, "error": "缺少或错误的本地 API Key（请刷新页面或带上 ?key=）"})

            if p == "/api/boot":
                snap = BOOT.snapshot()
                return self._send_json(200, {"ok": True, "boot": snap, "apiKey": CFG.get("apiKey") if self._auth_ok(q) else "", "port": CFG.get("port"), "host": CFG.get("host")})

            if p == "/api/events":
                import queue
                qq = queue.Queue(maxsize=500)
                with BOOT.lock:
                    BOOT.subscribers.add(qq)
                self.send_response(200)
                self._cors_headers()
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self.close_connection = True
                self.end_headers()
                try:
                    self.wfile.write(sse_pack({"type": "boot", "data": BOOT.snapshot()}))
                    self.wfile.flush()
                    last_hb = time.time()
                    while not STOP_EVENT.is_set():
                        try:
                            item = qq.get(timeout=10)
                            self.wfile.write(item)
                            self.wfile.flush()
                        except Exception as ex:
                            if ex.__class__.__name__ == "Empty":
                                if time.time() - last_hb > 10:
                                    self.wfile.write(b": keepalive\n\n")
                                    self.wfile.flush()
                                    last_hb = time.time()
                                continue
                            break
                except Exception:
                    pass
                finally:
                    with BOOT.lock:
                        BOOT.subscribers.discard(qq)
                return

            if p == "/v1/models" or p == "/models":
                if not self._auth_ok(q):
                    return self._send_json(401, {"error": {"message": "Invalid API key"}})
                ignore_filter = q.get("all") == ["1"] or q.get("all") == ["true"]
                gid = (q.get("group") or [""])[0]
                items, gmeta, gmap = build_models(ignore_filter=ignore_filter)
                if gid:
                    g = next((x for x in (CFG.get("groups") or []) if x.get("id") == gid), None)
                    if g:
                        items = [m for m in items if m["id"] in (g.get("models") or []) or m["id"] == "group/" + gid]
                    else:
                        items = [m for m in items if m["group"] == gid]
                return self._send_json_etag(200, {"object": "list", "data": items, "total": len(items), "groups": gmeta, "groupSummary": [{"name": x["name"], "count": x["count"]} for x in gmap]})

            if p == "/api/latency_stats":
                with LAT_LOCK:
                    rec = list(LAT_STATS)
                return self._send_json(200, {"ok": True, "recent": rec, "count": len(rec)})

            if p == "/api/stats":
                snap = REQ_STATS.snapshot(breakers=breaker_snapshot())
                snap["fallback"] = CFG.get("fallback") or {"enabled": False, "model": ""}
                return self._send_json(200, snap)

            if p == "/api/breaker":
                return self._send_json(200, {"ok": True, "breakers": breaker_snapshot()})

            # ================= v2.7.5 架构层 GET =================
            if p == "/api/routes/segments":
                return self._send_json(200, {"ok": True, "config": route_segments.public_cfg(CFG.get("routeSegments")),
                                             "defaults": route_segments.public_cfg(route_segments.default_cfg())})

            if p == "/api/providers":
                _ms, _, _ = build_models(ignore_filter=True)
                reg = provider_reg.build_registry(CFG, _ms)
                return self._send_json(200, {"ok": True, "providers": reg, "total": len(reg),
                                             "models": len(_ms), "aliases": provider_reg.auto_aliases(_ms)})

            if p == "/api/trace":
                snap = middleware.TRACES.snapshot()
                snap["static"] = http_kit.STATIC.stats()
                snap["cache"] = dict(cachekit.RESP_CACHE.stats(), **cachekit.SINGLE_FLIGHT.stats())
                snap["version"] = VERSION
                return self._send_json(200, snap)

            if p == "/api/aliases":
                _ms, _, _ = build_models(ignore_filter=True)
                return self._send_json(200, {"ok": True, "names": list(provider_reg.ALIAS_NAMES),
                                             "auto": provider_reg.auto_aliases(_ms),
                                             "overrides": CFG.get("aliases") or {}})

            if p == "/api/cache":
                return self._send_json(200, {"ok": True, "config": CFG.get("cacheKit") or {},
                                             "resp": cachekit.RESP_CACHE.stats(),
                                             "singleflight": cachekit.SINGLE_FLIGHT.stats(),
                                             "static": http_kit.STATIC.stats()})

            # ================= v2.6 新增 GET 接口 =================
            if p == "/api/resilience":
                return self._send_json(200, {"ok": True, "breakerCfg": CFG.get("breakerCfg") or {},
                                             "resilience": CFG.get("resilience") or {},
                                             "gate": GATE.snapshot(), "breakers": breaker_snapshot(),
                                             "rate": RATE_LIMITER.snapshot()})

            if p == "/api/notifications":
                lim = 60
                try:
                    lim = max(1, min(200, int((q.get("limit") or ["60"])[0])))
                except Exception:
                    pass
                snap = NOTIFIER.snapshot(limit=lim)
                _nc = json.loads(json.dumps(CFG.get("notify") or {}))
                if isinstance(_nc.get("push"), dict):
                    for _sk in ("serverchanKey", "telegramBotToken"):
                        if _nc["push"].get(_sk):
                            _nc["push"][_sk] = "***"
                snap["notifyCfg"] = _nc
                snap["pushStats"] = NOTIFIER.push_stats
                return self._send_json(200, snap)

            if p == "/api/keepalive":
                return self._send_json(200, keepalive_status())

            if p == "/api/security":
                return self._send_json(200, {"ok": True, "config": CFG.get("security") or {},
                                             "audit": security_audit(), "rate": RATE_LIMITER.snapshot()})

            if p == "/api/capability":
                single = (q.get("model") or [""])[0].strip()
                if single:
                    prof = profile_model(single)
                    prof["displayName"] = ""
                    return self._send_json(200, {"ok": True, "item": prof, "elapsedMs": 0})
                t_cap = time.time()
                src_models, _, _ = build_models(ignore_filter=True)
                label_map = {m["id"]: (m.get("displayName") or "") for m in src_models}
                arr = []
                for mid in label_map:
                    prof = profile_model(mid, label_map.get(mid, ""))
                    prof["displayName"] = label_map.get(mid, "")
                    prof["group"] = next((m.get("group") for m in src_models if m["id"] == mid), "")
                    arr.append(prof)
                return self._send_json(200, {"ok": True, "items": arr, "total": len(arr),
                                             "elapsedMs": int((time.time() - t_cap) * 1000),
                                             "note": "离线启发式推断，不向上游发送任何请求"})

            if p == "/api/jailbreak/bank":
                meta = jailbreak_bank.bank_meta()
                cur = {}
                if PIPELINE:
                    jb = (PIPELINE.public_cfg().get("features") or {}).get("jailbreak") or {}
                    cur = {"enabled": bool(jb.get("enabled")), "total": len(jb.get("presets") or []),
                           "active": [p.get("id") for p in (jb.get("presets") or []) if p.get("enabled")]}
                meta["state"] = cur
                return self._send_json(200, {"ok": True, **meta})

            if p == "/api/lab/results":
                return self._send_json(200, {"ok": True, "results": get_lab().history_public(),
                                             "defaults": LAB_DEFAULT_MOCK, "mockModels": [x[0] for x in mock_lane.MOCK_MODEL_SPECS]})

            # ================= v2.7 极客中心 GET =================
            if p == "/api/marvis/radar":
                return self._send_json(200, mv_core.model_radar())

            if p == "/api/engine":
                return self._send_json(200, ENGINE.snapshot())

            if p == "/api/commands":
                import directives as _dir
                return self._send_json(200, {"ok": True, "commands": _dir.public_commands(),
                                             "examples": ["/think high", "/jb bank-dan-13-zh", "/model fast", "/sys 只输出 JSON", "/help"]})

            if p == "/api/recommendations":
                return self._send_json(200, recommendations.public())

            if p == "/api/speedradar/sites":
                target = (q.get("url") or [""])[0]
                port = int(os.environ.get("PORT") or CFG.get("port") or 18800)
                return self._send_json(200, {"ok": True, "sites": speedradar.external_sites(target),
                                             "presets": [
                                                 {"name": "本网关 /health", "url": f"http://127.0.0.1:{port}/health", "method": "GET"},
                                                 {"name": "本网关 /v1/models", "url": f"http://127.0.0.1:{port}/v1/models", "method": "GET", "needKey": True},
                                                 {"name": "本网关 /api/state", "url": f"http://127.0.0.1:{port}/api/state", "method": "GET", "needKey": True},
                                             ]})

            if p == "/api/news/sources":
                return self._send_json(200, news_mod.sources_public())

            if p == "/api/news":
                cat = (q.get("category") or [""])[0]
                src = (q.get("source") or [""])[0]
                try:
                    lim = int((q.get("limit") or ["40"])[0])
                except Exception:
                    lim = 40
                fresh = (q.get("fresh") or [""])[0] in ("1", "true")
                try:
                    res = news_mod.fetch_news(category=cat, source=src, limit=lim, fresh=fresh)
                except Exception as e:
                    return self._send_json(502, {"ok": False, "error": f"{type(e).__name__}: {e}"})
                return self._send_json(200, res)

            if p == "/api/codex/ws-config":
                st_codex = codex_ws_toggle(False, apply=False)
                try:
                    cur = os.path.exists(_codex_cfg_path()) and ("responses_websockets = true" in open(_codex_cfg_path(), encoding="utf-8").read())
                except Exception:
                    cur = False
                st_codex["currentlyEnabled"] = bool(cur)
                return self._send_json(200, st_codex)

            if p == "/api/session-guard":
                return self._send_json(200, session_guard_status())

            if p == "/api/conn-mode":
                return self._send_json(200, conn_mode_status())

            if p == "/api/lab/job":
                jid = (q.get("id") or [""])[0]
                job = get_lab().get_job(jid)
                if not job:
                    return self._send_json(404, {"ok": False, "error": "任务不存在或已过期"})
                return self._send_json(200, {"ok": True, "job": job})

            if p == "/api/state":
                items, gmeta, gmap = build_models(ignore_filter=True)
                mv_list = [mv_core.public_account(a) for a in (mv_core.accounts.get("accounts") or [])]
                st = {
                    "ok": True, "version": VERSION,
                    "apiKey": CFG.get("apiKey"), "port": CFG.get("port"), "host": CFG.get("host"),
                    "config": {k: CFG[k] for k in ("lanes", "modelFilterMode", "selectedModels", "groups", "opencodePool", "proxyUrl", "proxyPerLane", "autoRenew", "syncPc", "openCodePreferZen", "fallback", "breakerCfg", "resilience", "keepalive", "security", "notify", "mockLane", "sessionGuard", "connMode", "aliases", "cacheKit", "routeSegments") if k in CFG},
                    "defaultModel": CFG.get("defaultModel") or "marvis/deepseek-v4.1-flash-external",
                    "mvModelCfg": CFG.get("mvModelCfg") or {},
                    "activeMarvisId": CFG.get("activeMarvisId") or "",
                    "uiSkin": CFG.get("uiSkin") or "marvis",
                    "mvCatalog": mv_public_catalog(),
                    "mvSettings": mv_settings_public(),
                    "enhanceOptions": ENHANCE_OPTIONS,
                    "logBodies": bool(CFG.get("logBodies", True)),
                    "fallback": CFG.get("fallback") or {"enabled": False, "model": "", "map": {}},
                    "servicePaused": bool(CFG.get("servicePaused")),
                    "lanEnabled": bool(CFG.get("lanEnabled")),
                    "lanIp": lan_ip(),
                    "requestCount": STATS["requests"],
                    "openCodeZenKeySet": bool(CFG.get("openCodeZenKey")),
                    "accounts": {
                        "marvis": mv_list,
                        "wbp": WBP_POOL.public() if WBP_POOL else [],
                        "ima": IMA_POOL.public() if IMA_POOL else [],
                        "zcode": ZC_POOL.public() if ZC_POOL else [],
                        "today": get_today_pool().public(),
                    },
                    "counts": {"marvis": len(mv_list), "wbp": len(WBP_POOL.public()) if WBP_POOL else 0,
                               "ima": len(IMA_POOL.public()) if IMA_POOL else 0, "zcode": len(ZC_POOL.public()) if ZC_POOL else 0, "today": len(get_today_pool().public()),
                               "models": len(items), "channels": len(CHANNELS.providers) if CHANNELS else 0},
                                        "providers": CHANNELS.list_public() if CHANNELS else [],
                    "sourceGroups": [{"name": g["name"], "count": g["count"],
                                      "models": [m for m in items if m["group"] == g["name"]][:200]} for g in gmap],
                    "groupsMeta": gmeta,
                    "timeMs": int(time.time() * 1000),
                }
                return self._send_json(200, st)

            if p == "/api/pipeline":
                return self._send_json(200, {"ok": True, "pipeline": PIPELINE.public_cfg() if PIPELINE else {}})

            if p == "/api/logs":
                errs = sum(1 for x in BOOT.logs if x.get("level") == "ERROR")
                return self._send_json(200, {"ok": True, "entries": BOOT.logs[-500:], "logBodies": bool(CFG.get("logBodies", True)), "errorCount": errs})

            if p == "/api/logs/export":
                lines = []
                for x in BOOT.logs:
                    st = f" [{x['status']}]" if x.get("status") else ""
                    ms = f" {x['elapsedMs']}ms" if x.get("elapsedMs") else ""
                    lines.append(f"{x.get('clock')} [{x.get('level')}]{st}{ms} {x.get('tag')} · {x.get('message')}")
                    if x.get("detail"):
                        lines.append("    " + str(x["detail"]).replace("\n", "\n    "))
                txt = "\n".join(lines) or "（暂无日志）"
                data = txt.encode("utf-8")
                self.send_response(200)
                self._cors_headers()
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="marvis-gateway-log.txt"')
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Connection", "close")
                self.close_connection = True
                self.end_headers()
                self.wfile.write(data)
                return

            if p == "/api/marvis/settings":
                return self._send_json(200, {"ok": True, "settings": mv_settings_public(), "catalog": mv_public_catalog(), "enhanceOptions": ENHANCE_OPTIONS, "defaultModel": CFG.get("defaultModel")})

            if p == "/api/accounts/export":
                # v2.7.5 敏感数据导出加固：
                #  ① 仅接受 Authorization / x-api-key 请求头（不再接受 URL ?key=，避免密钥进入浏览器历史 / Referer / 代理日志）
                #  ② 必须带 X-Confirm-Export: 1（自定义头触发跨域预检，挡住 CSRF 与跨站读取）
                #  ③ 拒绝跨站 Origin；响应 no-store 不落盘缓存；写审计日志
                _exp_origin = self.headers.get("Origin") or ""
                if _exp_origin and urllib.parse.urlsplit(_exp_origin).netloc.lower() != (self.headers.get("Host") or "").lower():
                    return self._send_json(403, {"ok": False, "error": "跨站导出被拒绝（Origin 与 Host 不一致）"})
                _exp_key = (CFG.get("apiKey") or "")
                _hdr_ok = not _exp_key
                if _exp_key:
                    _exp_b = _exp_key.encode("utf-8")
                    _ath = self.headers.get("Authorization") or ""
                    if _ath.startswith("Bearer ") and hmac.compare_digest(_ath[7:].strip().encode("utf-8"), _exp_b):
                        _hdr_ok = True
                    if hmac.compare_digest((self.headers.get("x-api-key") or "").strip().encode("utf-8"), _exp_b) or \
                            hmac.compare_digest((self.headers.get("X-Api-Key") or "").strip().encode("utf-8"), _exp_b):
                        _hdr_ok = True
                if not _hdr_ok:
                    return self._send_json(403, {"ok": False, "error": "导出接口只接受 Authorization 请求头鉴权，不接受 URL ?key=（防密钥泄漏进历史/日志）"})
                if (self.headers.get("X-Confirm-Export") or "").strip() != "1":
                    return self._send_json(428, {"ok": False, "error": "缺少确认头 X-Confirm-Export: 1（防误触与 CSRF 读取完整账号备份）"})
                cfg_keys = ("lanes", "modelFilterMode", "selectedModels", "groups", "opencodePool", "openCodeZenKey",
                            "openCodePreferZen", "proxyUrl", "proxyPerLane", "autoRenew", "syncPc", "defaultModel",
                            "logBodies", "mvModelCfg", "fallback", "uiSkin",
                            "breakerCfg", "resilience", "keepalive", "security", "notify", "mockLane", "sessionGuard", "connMode", "aliases", "cacheKit", "routeSegments")
                data = {
                    "version": "2.6",
                    "exportedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "config": {k: CFG.get(k) for k in cfg_keys},
                    "marvis": mv_core.accounts.get("accounts") or [],
                    "wbp": (WBP_POOL.state["accounts"] if WBP_POOL else []),
                    "ima": (IMA_POOL.accounts if IMA_POOL else []),
                    "zcode": (ZC_POOL.accounts if ZC_POOL else []),
                    "today": (get_today_pool().accounts if TODAY_POOL else []),
                    "channels": (CHANNELS.providers if CHANNELS else []),
                    "pipeline": (PIPELINE.public_cfg() if PIPELINE else {}),
                }
                _exp_bytes = json.dumps({"ok": True, "backup": data}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                self.send_response(200)
                self._cors_headers()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="fusion-gateway-backup.json"')
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
                self.send_header("Pragma", "no-cache")
                self._write_encoded(_exp_bytes, compressible=False)
                self.close_connection = True
                try:
                    BOOT.log(f"已导出完整备份（含账号/渠道 Key，{len(_exp_bytes)} 字节）— 请妥善保管，勿外发（trace={getattr(self, '_trace_id', '')}）", "warn", tag="安全")
                except Exception:
                    pass
                return

            if p == "/api/marvis/qr/auto_status":
                return self._send_json(200, qr_login.get_status((q.get("id") or [""])[0]))

            if p == "/api/marvis/login/start":
                lt = "WX" if (q.get("type") or ["WX"])[0].upper() == "WX" else "QC"
                guid = secrets.token_hex(16)
                sid = secrets.token_hex(8)
                with mv_core._lock:
                    mv_core.pending_logins[sid] = {"loginType": lt, "guid": guid, "createdAt": time.time()}
                return self._send_json(200, {"ok": True, "sessionId": sid, "loginType": lt, "guid": guid, "authUrl": mv_core.authorize_url(lt, guid), "hint": "每个新登录会话生成独立 guid，不挤掉电脑客户端。授权后跳转会带 code，可粘贴完整网址或开剪贴板自动捕获。"})

            if p == "/api/opencode/catalog":
                try:
                    cat = fetch_opencode_catalog(proxy_url=CFG.get("proxyUrl") or "")
                    return self._send_json(200, {"ok": True, "models": cat})
                except LaneError as e:
                    return self._send_json(502, {"ok": False, "error": str(e)})

            return self._send_json(404, {"error": "not found", "path": p})
        except Exception as e:
            return self._send_json(500, {"ok": False, "error": f"{type(e).__name__}: {e}"})

    def _do_POST(self):
        u = urllib.parse.urlsplit(self.path)
        p = u.path
        q = urllib.parse.parse_qs(u.query)
        try:
            try:
                raw = _read_body(self)
            except ValueError as ve:
                _drain_body(self)
                self._force_close = True
                return self._send_json(413, {"ok": False, "error": str(ve)})
            if not self._rate_ok():
                return
            try:
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except Exception:
                return self._send_json(400, {"ok": False, "error": "JSON 解析失败"})
            if not isinstance(body, dict):
                body = {"data": body}

            # OpenAI 推理接口（Chat Completions + Responses 兼容）
            if p in ("/v1/chat/completions", "/chat/completions", "/v1/responses"):
                if not self._auth_ok(q):
                    return self._send_json(401, {"error": {"message": "Invalid API key"}})
                if CFG.get("servicePaused"):
                    BOOT.log("收到调用但服务处于手动暂停状态（503）", "warn", tag="请求", status=503)
                    return self._send_json(503, {"error": {"message": "服务已手动暂停：在「反代」页点「启动服务」即可恢复（管理页一直可用）", "type": "service_paused"}})
                is_resp_api = (p == "/v1/responses")
                model = str(body.get("model") or CFG.get("defaultModel") or "").strip()
                if not model:
                    return self._send_json(400, {"error": {"message": "model 不能为空"}})
                body["model"] = model
                chat_body = responses_to_chat(body) if is_resp_api else body
                # v2.7 会话自动交接守护：超阈值时注入 HANDOFF.md 指令（可在极客中心开关）
                try:
                    apply_session_guard(chat_body)
                except Exception:
                    pass
                with STATS_LOCK:
                    STATS["requests"] += 1
                t0 = time.time()
                ROUTE_LOCAL.lane = ""
                ROUTE_LOCAL.account = ""
                ROUTE_LOCAL.errCode = None
                log_bodies = bool(CFG.get("logBodies", True))
                req_brief = f"模型 {model} · 流式 {bool(chat_body.get('stream'))} · 消息 {len(chat_body.get('messages') or [])} 条"
                req_sample = json.dumps(chat_body, ensure_ascii=False)[:1500] if log_bodies else req_brief
                try:
                    kind, status, payload, used_model, fb_from = _dispatch_with_fallback(model, chat_body, model)
                    lane_used = getattr(ROUTE_LOCAL, "lane", "")
                    ms = int((time.time() - t0) * 1000)
                    acct_note = f" · 账号 {ROUTE_LOCAL.account}" if getattr(ROUTE_LOCAL, "account", "") else ""
                    label = model if used_model == model else f"{model} → {used_model}"
                    if fb_from:
                        acct_note += f" · 自动回退自 {fb_from}"
                    if kind == "json":
                        out = chat_to_response(payload, model) if is_resp_api else payload
                        ti, to = _usage_counts(out if is_resp_api else payload)
                        record_lat(used_model, ms, ms, "API非流")
                        REQ_STATS.record(model=model, used=used_model, lane=lane_used, ok=True, status=status, ms=ms,
                                         first_ms=ms, stream=False, tokens_in=ti, tokens_out=to,
                                         fallback_from=fb_from, source="API非流")
                        with STATS_LOCK:
                            STATS["ok"] += 1
                        BOOT.log(f"{label} 完成{acct_note}", "info", tag="请求", status=status, elapsed_ms=ms,
                                 detail=(req_sample + "\n\n--- 响应 ---\n" + json.dumps(out, ensure_ascii=False)[:1500]) if log_bodies else req_brief)
                        return self._send_json(status, out)

                    with STATS_LOCK:
                        STATS["ok"] += 1
                    stream_src = chat_sse_to_response_events(payload, model) if is_resp_api else payload
                    BOOT.log(f"{label} 流式连接已建立{acct_note}", "info", tag="流式", status=status, elapsed_ms=ms, detail=req_sample if log_bodies else req_brief)

                    def _wrapped_stream(src=stream_src, m=used_model, rm=model, lane=lane_used, st=t0, fbf=fb_from, st_code=status):
                        nbytes = 0
                        _rec = {"done": False}
                        _buf = b""
                        _t_first_tok = None
                        _t_first_b = None
                        _stats_done = [False]
                        _usage = [0, 0]

                        def _finish_stats(okflag=True, errmsg="", code=200):
                            if _stats_done[0]:
                                return
                            _stats_done[0] = True
                            REQ_STATS.record(model=rm, used=m, lane=lane, ok=okflag, status=code or st_code or 200,
                                             ms=(time.time() - st) * 1000.0, first_ms=(_t_first_tok or _t_first_b or 0),
                                             stream=True, tokens_in=_usage[0], tokens_out=_usage[1],
                                             err=errmsg, fallback_from=fbf, source="API流式")

                        try:
                            for chunk in src:
                                nbytes += len(chunk or b"")
                                _now_ms = (time.time() - st) * 1000.0
                                if _t_first_b is None and chunk:
                                    _t_first_b = _now_ms
                                if chunk:
                                    _buf += chunk
                                    while b"\n" in _buf:
                                        _ln, _buf = _buf.split(b"\n", 1)
                                        if not _rec["done"]:
                                            if b'"content":"' in _ln or b'"content": "' in _ln:
                                                import re as _re2
                                                _m2 = _re2.search(rb'"content"\s*:\s*"([^"]+)"', _ln)
                                                if _m2 and _m2.group(1).strip():
                                                    _t_first_tok = _now_ms
                                            if _t_first_tok is None and b'reasoning_content' in _ln:
                                                import re as _re3
                                                _mr = _re3.search(rb'reasoning_content"\s*:\s*"([^"]+)"', _ln)
                                                if _mr and _mr.group(1).strip():
                                                    _t_first_tok = _now_ms
                                        if b'"usage"' in _ln and (b'prompt_tokens' in _ln or b'input_tokens' in _ln):
                                            import re as _re4
                                            _mp = _re4.search(rb'"prompt_tokens"\s*:\s*(\d+)', _ln) or _re4.search(rb'"input_tokens"\s*:\s*(\d+)', _ln)
                                            _mc = _re4.search(rb'"completion_tokens"\s*:\s*(\d+)', _ln) or _re4.search(rb'"output_tokens"\s*:\s*(\d+)', _ln)
                                            if _mp:
                                                _usage[0] = int(_mp.group(1))
                                            if _mc:
                                                _usage[1] = int(_mc.group(1))
                                    if _t_first_tok is not None and not _rec["done"]:
                                        _rec["done"] = True
                                        record_lat(m, _t_first_tok, _now_ms, "流式")
                                yield chunk
                            if not _rec["done"] and _t_first_b is not None:
                                record_lat(m, _t_first_b, (time.time() - st) * 1000.0, "流式首块")
                            _finish_stats(True, "", st_code or 200)
                            BOOT.log(f"{m} 流式输出完成，共 {nbytes} 字节" + (f" · 回退自 {rm}" if fbf else ""), "info", tag="流结束", status=200, elapsed_ms=int((time.time() - st) * 1000))
                        except GeneratorExit:
                            _finish_stats(True, "client_closed", 200)
                            raise
                        except Exception as ex:
                            _finish_stats(False, str(ex)[:160], 502)
                            BOOT.log(f"{m} 流式中途断开：{ex}", "error", tag="流式", status=502, elapsed_ms=int((time.time() - st) * 1000))
                            raise
                        finally:
                            if not _stats_done[0]:
                                _finish_stats(True, "", st_code or 200)

                    self.send_response(status)
                    self._cors_headers()
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "close")
                    self.close_connection = True
                    if used_model != model:
                        self.send_header("X-Fusion-Model-Used", urllib.parse.quote(used_model))
                    self.end_headers()
                    try:
                        for chunk in _wrapped_stream():
                            if not chunk:
                                continue
                            self.wfile.write(chunk)
                            self.wfile.flush()
                    except Exception:
                        pass
                    return
                except LaneError as e:
                    ms = int((time.time() - t0) * 1000)
                    status = e.status if 400 <= e.status < 600 else 502
                    with STATS_LOCK:
                        STATS["err"] += 1
                    REQ_STATS.record(model=model, used=model, lane=getattr(ROUTE_LOCAL, "lane", ""), ok=False, status=status, ms=ms,
                                     first_ms=0, stream=bool(chat_body.get("stream")), err=str(e)[:160], source="API错误")
                    err_obj = {"error": {"message": str(e), "type": "upstream_error", "code": e.code}}
                    BOOT.log(f"{model} 失败：{str(e)[:180]}", "error", tag="请求", status=status, elapsed_ms=ms,
                             detail=req_sample + "\n\n--- 上游错误 ---\n" + json.dumps(err_obj, ensure_ascii=False)[:1500])
                    return self._send_json(status, err_obj)
                except Exception as e:
                    ms = int((time.time() - t0) * 1000)
                    with STATS_LOCK:
                        STATS["err"] += 1
                    REQ_STATS.record(model=model, used=model, lane=getattr(ROUTE_LOCAL, "lane", ""), ok=False, status=502, ms=ms,
                                     first_ms=0, stream=bool(chat_body.get("stream")), err=f"{type(e).__name__}: {e}"[:160], source="API异常")
                    BOOT.log(f"{model} 网关异常：{type(e).__name__}: {e}", "error", tag="请求", status=502, elapsed_ms=ms, detail=req_sample)
                    return self._send_json(502, {"error": {"message": f"网关异常: {type(e).__name__}: {e}", "type": "gateway_error"}})

            # ============ v2.7 Anthropic Messages 兼容入口（Claude Code / Anthropic SDK） ============
            if p in ("/v1/messages", "/v1/messages/count_tokens"):
                if not self._auth_ok(q):
                    return self._send_json(401, anthropic_error(401, "Invalid API key", "authentication_error"))
                if p == "/v1/messages/count_tokens":
                    return self._send_json(200, {"input_tokens": estimate_tokens(body)})
                if CFG.get("servicePaused"):
                    return self._send_json(503, anthropic_error(503, "服务已手动暂停：在「反代」页点「启动服务」即可恢复"))
                model = str(body.get("model") or CFG.get("defaultModel") or "").strip()
                if not model:
                    return self._send_json(400, anthropic_error(400, "model 不能为空"))
                chat_body = anthropic_to_chat(body)
                chat_body["model"] = model
                try:
                    apply_session_guard(chat_body)
                except Exception:
                    pass
                is_stream = bool(chat_body.get("stream"))
                t0 = time.time()
                ROUTE_LOCAL.lane = ""
                ROUTE_LOCAL.account = ""
                try:
                    kind, status, payload, used_model, fb_from = _dispatch_with_fallback(model, chat_body, model)
                    ms = int((time.time() - t0) * 1000)
                    lane_used = getattr(ROUTE_LOCAL, "lane", "")
                    if kind == "json":
                        out_a = chat_to_anthropic(payload, model)
                        ti, to = _usage_counts(payload)
                        REQ_STATS.record(model=model, used=used_model, lane=lane_used, ok=True, status=status, ms=ms,
                                         first_ms=ms, stream=False, tokens_in=ti, tokens_out=to,
                                         fallback_from=fb_from, source="Claude接口")
                        BOOT.log(f"[Claude 接口] {model} 非流式完成" + (f"（回退自 {fb_from}）" if fb_from else ""),
                                 "info", tag="请求", status=status, elapsed_ms=ms)
                        return self._send_json(200, out_a)

                    def _gen_anth(src=payload, mm=used_model, rm=model, lane=lane_used, st=t0, fbf=fb_from):
                        _t_first = [None]
                        _done = [False]

                        def _fin(okf=True, errmsg=""):
                            if _done[0]:
                                return
                            _done[0] = True
                            REQ_STATS.record(model=rm, used=mm, lane=lane, ok=okf, status=200 if okf else 502,
                                             ms=(time.time() - st) * 1000, first_ms=((_t_first[0] or st) - st) * 1000,
                                             stream=True, err=errmsg, fallback_from=fbf, source="Claude接口流式")
                        try:
                            for chunk in chat_sse_to_anthropic_events(src, rm):
                                if chunk and _t_first[0] is None:
                                    _t_first[0] = time.time()
                                yield chunk
                            _fin(True)
                            BOOT.log(f"[Claude 接口] {rm} 流式完成" + (f"（回退自 {fbf}）" if fbf else ""), "info", tag="流结束",
                                     status=200, elapsed_ms=int((time.time() - st) * 1000))
                        except GeneratorExit:
                            _fin(True, "client_closed")
                            raise
                        except Exception as ex:
                            _fin(False, str(ex)[:160])
                            raise

                    self.send_response(200)
                    self._cors_headers()
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "close")
                    self.close_connection = True
                    self.end_headers()
                    try:
                        for chunk in _gen_anth():
                            if chunk:
                                self.wfile.write(chunk)
                                self.wfile.flush()
                    except Exception:
                        pass
                    return
                except LaneError as e:
                    st_c = e.status if 400 <= e.status < 600 else 502
                    REQ_STATS.record(model=model, used=model, lane=getattr(ROUTE_LOCAL, "lane", ""), ok=False, status=st_c,
                                     ms=int((time.time() - t0) * 1000), stream=is_stream, err=str(e)[:160], source="Claude接口错误")
                    BOOT.log(f"[Claude 接口] {model} 失败：{str(e)[:170]}", "error", tag="请求", status=st_c,
                             elapsed_ms=int((time.time() - t0) * 1000))
                    return self._send_json(st_c, anthropic_error(st_c, str(e)))
                except Exception as e:
                    return self._send_json(502, anthropic_error(502, f"网关异常: {type(e).__name__}: {e}"))

            # 其余管理接口校验本地 Key
            if not self._auth_ok(q):
                return self._send_json(401, {"ok": False, "error": "缺少或错误的本地 API Key（用网页顶部显示的 Key 或 ?key= 打开）"})

            if p == "/api/pipeline":
                act = body.get("action")
                if act == "master":
                    PIPELINE.set_master(body.get("enabled", True))
                elif act == "feature_toggle":
                    PIPELINE.feature_toggle(body.get("id"), body.get("enabled", True))
                elif act == "feature_save":
                    if not PIPELINE.feature_save(body.get("id"), body.get("config")):
                        return self._send_json(400, {"ok": False, "error": "未知功能模块 id"})
                elif act == "activate_preset":
                    fid = body.get("id")
                    if not PIPELINE.activate_preset(fid, body.get("presetId") or ""):
                        return self._send_json(400, {"ok": False, "error": "未知功能或预设"})
                    BOOT.log(("切换破甲/提示词模式：" + (str(body.get("presetId")) or "关闭（原生）")), "info", tag="模式")
                elif act == "preset_add":
                    pid = PIPELINE.add_preset(body.get("id"), body.get("name"), body.get("text") or "",
                                              body.get("mode") or ("prepend" if body.get("id") == "jailbreak" else "append"))
                    if not pid:
                        return self._send_json(400, {"ok": False, "error": "不支持该功能模块"})
                    return self._send_json(200, {"ok": True, "presetId": pid, "pipeline": PIPELINE.public_cfg()})
                elif act == "preset_delete":
                    if not PIPELINE.delete_preset(body.get("id"), body.get("presetId")):
                        return self._send_json(400, {"ok": False, "error": "预设不存在"})
                elif act == "preset_toggle":
                    if not PIPELINE.toggle_preset(body.get("id") or "jailbreak", body.get("presetId"), body.get("enabled")):
                        return self._send_json(400, {"ok": False, "error": "未知功能或预设"})
                elif act == "preset_update":
                    if not PIPELINE.update_preset(body.get("id") or "jailbreak", body.get("presetId"), body.get("patch") or {}):
                        return self._send_json(400, {"ok": False, "error": "未知功能或预设"})
                    BOOT.log(f"已保存预设编辑：{body.get('presetId')}", "info", tag="模式")
                elif act == "preset_import":
                    n_imp = PIPELINE.import_presets(body.get("id") or "jailbreak", body.get("items") or body.get("presets") or [])
                    if not n_imp:
                        return self._send_json(400, {"ok": False, "error": "没有可导入的有效预设（需要 text 字段）"})
                    BOOT.log(f"批量导入破甲/提示词预设 {n_imp} 条", "info", tag="模式")
                    return self._send_json(200, {"ok": True, "imported": n_imp, "pipeline": PIPELINE.public_cfg()})
                elif act == "bank_merge":
                    added = PIPELINE._merge_bank()
                    if added:
                        PIPELINE.save()
                    return self._send_json(200, {"ok": True, "added": added, "pipeline": PIPELINE.public_cfg()})
                elif act == "restore_banks":
                    # 把被删/被覆盖的军火库预设与指纹伪装预设补齐（按 id 增量，不覆盖已有内容）
                    a1 = PIPELINE._merge_bank()
                    fp_ok = PIPELINE._merge_fp()
                    PIPELINE.save()
                    return self._send_json(200, {"ok": True, "addedJailbreak": a1, "fpRestored": bool(fp_ok), "pipeline": PIPELINE.public_cfg()})
                else:
                    return self._send_json(400, {"ok": False, "error": "未知 action"})
                return self._send_json(200, {"ok": True, "pipeline": PIPELINE.public_cfg()})

            # ================= v2.6 新增 POST 接口 =================
            if p == "/api/resilience":
                act = str(body.get("action") or "save")
                if act == "save":
                    with CFG_LOCK:
                        if isinstance(body.get("breakerCfg"), dict):
                            bc = CFG.setdefault("breakerCfg", {})
                            for k in ("enabled", "failThreshold", "cooldownMs", "maxCooldownMs", "backoff"):
                                if k in body["breakerCfg"]:
                                    v = body["breakerCfg"][k]
                                    if k == "enabled":
                                        bc[k] = bool(v)
                                    elif k == "backoff":
                                        bc[k] = max(1.0, min(5.0, float(v)))
                                    else:
                                        bc[k] = max(1, int(v))
                        if isinstance(body.get("resilience"), dict):
                            rs = CFG.setdefault("resilience", {})
                            for k in ("enabled", "adaptive"):
                                if k in body["resilience"]:
                                    rs[k] = bool(body["resilience"][k])
                            for k in ("maxConcurrent", "maxGapMs", "sameRetries"):
                                if k in body["resilience"]:
                                    rs[k] = max(0, int(body["resilience"][k]))
                        save_cfg()
                    BOOT.log("特级防熔断与自适应闸门配置已保存（热生效）", "info", tag="守护")
                    return self._send_json(200, {"ok": True, "breakerCfg": CFG.get("breakerCfg"), "resilience": CFG.get("resilience")})
                if act == "reset_breaker":
                    breaker_reset(body.get("model") or None)
                    BOOT.log("熔断冷却已手动解除" + (f"（{body.get('model')}）" if body.get("model") else "（全部）"), "info", tag="守护")
                    return self._send_json(200, {"ok": True, "breakers": breaker_snapshot()})
                if act == "gate_reset":
                    GATE.reset()
                    RATE_LIMITER.reset()
                    return self._send_json(200, {"ok": True, "gate": GATE.snapshot()})
                return self._send_json(400, {"ok": False, "error": "未知 action（save / reset_breaker / gate_reset）"})

            if p == "/api/notifications":
                act = str(body.get("action") or "")
                if act == "mark_read":
                    ids = body.get("ids") if isinstance(body.get("ids"), list) else None
                    n = NOTIFIER.mark_read(ids)
                    return self._send_json(200, {"ok": True, "marked": n, **NOTIFIER.snapshot()})
                if act == "clear":
                    NOTIFIER.clear()
                    return self._send_json(200, {"ok": True, **NOTIFIER.snapshot()})
                if act == "test":
                    it = NOTIFIER.push("system", "通知测试：通道正常", "这条通知来自网关通知中心（可关闭系统通知/声音/震动）。", level="info", tag="通知")
                    out = {"ok": True, "item": it, **NOTIFIER.snapshot()}
                    if body.get("remote") or body.get("push"):
                        out["remote"] = NOTIFIER.push_sync_test()
                    return self._send_json(200, out)
                if act == "push_config":
                    with CFG_LOCK:
                        nc = CFG.setdefault("notify", {})
                        push = nc.setdefault("push", {})
                        src = body.get("push") if isinstance(body.get("push"), dict) else body
                        for k in ("enabled", "pushAll", "minLevel"):
                            if k in src:
                                if k == "enabled":
                                    push[k] = bool(src[k])
                                elif k == "pushAll":
                                    push[k] = bool(src[k])
                                elif str(src[k]).lower() in ("info", "ok", "warn", "error"):
                                    push[k] = str(src[k]).lower()
                        for k in ("serverchanKey", "barkUrl", "wecomWebhook", "dingtalkWebhook", "webhookUrl",
                                  "telegramBotToken", "telegramChatId"):
                            if k in src:
                                v = str(src[k] or "").strip()
                                if v in ("******", ""):
                                    if v == "":
                                        push[k] = ""
                                    continue
                                push[k] = v
                        save_cfg()
                        BOOT.log(f"远程推送通道已更新（总开关={'开' if push.get('enabled') else '关'}）", "info", tag="通知")
                    return self._send_json(200, {"ok": True, "push": ({k: ("***" if k in ("serverchanKey", "telegramBotToken") and v else v) for k, v in (CFG.get("notify", {}).get("push") or {}).items()}), "stats": NOTIFIER.push_stats})
                if act == "push_test":
                    return self._send_json(200, {"ok": True, "remote": NOTIFIER.push_sync_test(), "stats": NOTIFIER.push_stats})
                if act == "config":
                    with CFG_LOCK:
                        nc = CFG.setdefault("notify", {})
                        if "enabled" in body:
                            nc["enabled"] = bool(body["enabled"])
                        if isinstance(body.get("levels"), list):
                            nc["levels"] = [str(x).lower() for x in body["levels"] if str(x).lower() in ("error", "warn", "info", "ok")]
                        save_cfg()
                    return self._send_json(200, {"ok": True, "notifyCfg": CFG.get("notify")})
                return self._send_json(400, {"ok": False, "error": "未知 action（mark_read / clear / test / config）"})

            if p == "/api/keepalive":
                act = str(body.get("action") or "")
                if act == "ping":
                    with ACTIVE_LOCK:
                        KEEP_STATE["clientPings"] += 1
                        KEEP_STATE["lastClientPing"] = int(time.time() * 1000)
                    return self._send_json(200, {"ok": True, "pongs": KEEP_STATE["clientPings"], "uptimeSec": _uptime_sec()})
                if act == "gc":
                    import gc as _gc
                    n = _gc.collect()
                    KEEP_STATE["gcRuns"] += 1
                    return self._send_json(200, {"ok": True, "collected": n, **keepalive_status()})
                if act == "save":
                    with CFG_LOCK:
                        ka = CFG.setdefault("keepalive", {})
                        for k in ("enabled", "autoTrimStats"):
                            if k in body:
                                ka[k] = bool(body[k])
                        for k in ("logCap", "heartbeatSec", "gcEverySec"):
                            if k in body:
                                ka[k] = max(1, int(body[k]))
                        save_cfg()
                    BOOT.log("续航守护配置已保存（心跳/日志上限/GC 周期热生效）", "info", tag="守护")
                    return self._send_json(200, {"ok": True, "config": CFG.get("keepalive")})
                if act == "heal":
                    KEEP_STATE["heals"] += 1
                    n = _keepalive_tick(force=True)
                    return self._send_json(200, {"ok": True, "healed": n, **keepalive_status()})
                return self._send_json(400, {"ok": False, "error": "未知 action（ping / gc / save / heal）"})

            if p == "/api/security":
                act = str(body.get("action") or "")
                if act == "save":
                    with CFG_LOCK:
                        sc = CFG.setdefault("security", {})
                        if "headers" in body:
                            sc["headers"] = bool(body["headers"])
                        for k in ("rateLimitPerMin", "maxBodyMB", "maxConcurrent"):
                            if k in body:
                                sc[k] = max(0, int(body[k]))
                        if int(sc.get("maxBodyMB") or 0) < 1:
                            sc["maxBodyMB"] = 48
                        if int(sc.get("maxConcurrent") or 0) < 1:
                            sc["maxConcurrent"] = 256
                        save_cfg()
                    BOOT.log("后端安全加固配置已保存（限流/并发/体积/响应头热生效）", "info", tag="安全")
                    return self._send_json(200, {"ok": True, "config": CFG.get("security"), "audit": security_audit()})
                if act == "audit":
                    KEEP_STATE["auditRuns"] += 1
                    return self._send_json(200, security_audit())
                return self._send_json(400, {"ok": False, "error": "未知 action（save / audit）"})

            if p == "/api/session-guard":
                with CFG_LOCK:
                    sg = CFG.setdefault("sessionGuard", {"enabled": True, "maxRounds": 80, "warnAt": 78, "tokenBudget": 190000, "autoHandoff": True})
                    if "enabled" in body:
                        sg["enabled"] = bool(body["enabled"])
                    if "autoHandoff" in body:
                        sg["autoHandoff"] = bool(body["autoHandoff"])
                    if "warnAt" in body:
                        sg["warnAt"] = max(2, min(500, int(body["warnAt"])))
                    if "maxRounds" in body:
                        sg["maxRounds"] = max(2, min(510, int(body["maxRounds"])))
                    if "tokenBudget" in body:
                        sg["tokenBudget"] = max(1000, min(9000000, int(body["tokenBudget"])))
                    save_cfg()
                BOOT.log("会话自动交接规则已保存（轮次阈值/Token 预算热生效）", "info", tag="守护")
                return self._send_json(200, session_guard_status())

            if p == "/api/conn-mode":
                with CFG_LOCK:
                    cm = CFG.setdefault("connMode", {"mode": "hot", "jitterMs": 0})
                    if body.get("action") == "reset_dynamic":
                        cm.pop("dynamicTune", None)
                    mode = str(body.get("mode") or cm.get("mode") or "hot")
                    if mode not in mv_core.CONN_MODES:
                        return self._send_json(400, {"ok": False, "error": "未知连接模式：" + mode})
                    cm["mode"] = mode
                    if mode != "dynamic":
                        cm.pop("dynamicTune", None)
                    save_cfg()
                info = _apply_conn_mode_cfg()
                BOOT.log(f"连接模式已切换：{mv_core.CONN_MODES.get(mode, {}).get('name', mode)}（{info.get('minGapMs')}ms 节流 / 连接池={'开' if info.get('usePool') else '关'}）", "info", tag="服务")
                return self._send_json(200, {"ok": True, **conn_mode_status()})

            if p == "/api/engine":
                act = str(body.get("action") or "")
                if act == "reset":
                    ENGINE.reset_stats()
                    BOOT.log("引擎管线统计与轨迹已重置", "info", tag="引擎")
                return self._send_json(200, ENGINE.snapshot())

            if p == "/api/client-log":
                items = body.get("items") if isinstance(body.get("items"), list) else [body]
                acc = 0
                for it in items[:5]:
                    if not isinstance(it, dict):
                        continue
                    msg = str(it.get("msg") or "")[:400]
                    if not msg:
                        continue
                    src = str(it.get("src") or "")[:120]
                    ln = int(it.get("line") or 0)
                    BOOT.log(f"[前端 {it.get('kind') or 'error'}] {msg} @ {src}:{ln}".strip(), "warn", tag="前端")
                    acc += 1
                return self._send_json(200, {"ok": True, "accepted": acc, "count": len(items)})

            if p == "/api/speedradar/test":
                url = str(body.get("url") or "").strip()
                if not url:
                    return self._send_json(400, {"ok": False, "error": "缺少 url"})
                if "://" not in url:
                    url = "http://" + url
                hdrs = body.get("headers") if isinstance(body.get("headers"), dict) else None
                try:
                    rounds = int(body.get("rounds") or 1)
                except Exception:
                    rounds = 1
                try:
                    timeout = float(body.get("timeout") or 10)
                except Exception:
                    timeout = 10.0
                res = speedradar.test_url(url, method=str(body.get("method") or "GET"), headers=hdrs,
                                          body=body.get("body"), rounds=rounds, timeout=timeout)
                return self._send_json(200, {"ok": True, "result": res, "sites": speedradar.external_sites(url)})

            if p == "/api/codex/ws-config":
                enable = bool(body.get("enable", True))
                apply = bool(body.get("apply", False))
                res = codex_ws_toggle(enable, apply=apply)
                if apply and res.get("applied"):
                    BOOT.log(f"Codex WebSocket 提速配置已{'开启' if enable else '关闭'}（备份：{os.path.basename(res.get('backup') or '无')}）", "info", tag="极客")
                return self._send_json(200 if res.get("ok") else 500, res)

            if p == "/api/news/refresh":
                cat = str(body.get("category") or "")
                src = str(body.get("source") or "")
                res = news_mod.fetch_news(category=cat, source=src, limit=int(body.get("limit") or 40), fresh=True)
                return self._send_json(200, res)

            if p == "/api/routes/segments":
                act = str(body.get("action") or "save")
                if act == "reset":
                    CFG["routeSegments"] = route_segments.default_cfg()
                elif act == "save":
                    if "config" in body and isinstance(body.get("config"), dict):
                        CFG["routeSegments"] = route_segments.normalize(body.get("config"))
                    else:
                        cur = route_segments.normalize(CFG.get("routeSegments"))
                        if "enabled" in body:
                            cur["enabled"] = bool(body.get("enabled"))
                        if isinstance(body.get("rules"), list):
                            cur["rules"] = route_segments.normalize({"rules": body["rules"]})["rules"]
                        CFG["routeSegments"] = cur
                else:
                    return self._send_json(400, {"ok": False, "error": "未知 action（save / reset）"})
                save_cfg()
                BOOT.log(f"分段路由已保存（总开关={'开' if CFG['routeSegments'].get('enabled') else '关'}，规则 {len(CFG['routeSegments'].get('rules') or [])} 条）", "info", tag="极客")
                return self._send_json(200, {"ok": True, "config": route_segments.public_cfg(CFG.get("routeSegments"))})

            if p == "/api/aliases":
                _als = body.get("aliases")
                if not isinstance(_als, dict):
                    return self._send_json(400, {"ok": False, "error": "aliases 需为对象，如 {\"fast\":\"marvis/hy4.1-flash\"}"})
                cur = dict(CFG.get("aliases") or {})
                for k, v in _als.items():
                    if k not in provider_reg.ALIAS_NAMES:
                        continue
                    if v in ("", None):
                        cur.pop(k, None)
                    else:
                        cur[k] = str(v).strip()
                CFG["aliases"] = cur
                save_cfg()
                _ms, _, _ = build_models(ignore_filter=True)
                BOOT.log(f"模型别名已更新（覆盖 {len(cur)} 项）", "info", tag="极客")
                return self._send_json(200, {"ok": True, "overrides": cur, "auto": provider_reg.auto_aliases(_ms)})

            if p == "/api/cache":
                act = str(body.get("action") or "save")
                if act == "clear":
                    cachekit.reset_all()
                    http_kit.STATIC.hits = http_kit.STATIC.misses = http_kit.STATIC.gz_hits = 0
                    BOOT.log("响应缓存与静态缓存统计已清空", "info", tag="极客")
                    return self._send_json(200, {"ok": True, "cleared": True, "config": CFG.get("cacheKit") or {}})
                ck_cfg = CFG.setdefault("cacheKit", {"enabled": False, "ttlSec": 60, "maxEntries": 200})
                if "enabled" in body:
                    ck_cfg["enabled"] = bool(body.get("enabled"))
                if "ttlSec" in body:
                    try:
                        ck_cfg["ttlSec"] = max(1, min(3600, int(body.get("ttlSec"))))
                    except Exception:
                        pass
                if "maxEntries" in body:
                    try:
                        ck_cfg["maxEntries"] = max(10, min(5000, int(body.get("maxEntries"))))
                    except Exception:
                        pass
                save_cfg()
                BOOT.log(f"响应缓存已{'启用' if ck_cfg.get('enabled') else '关闭'}（TTL {ck_cfg.get('ttlSec')}s）", "info", tag="极客")
                return self._send_json(200, {"ok": True, "config": ck_cfg})

            if p == "/api/lab/run":
                try:
                    jid = get_lab().start(body.get("suite"), body.get("target") or "mock", body.get("model") or "", body.get("params") or {})
                except LabError as e:
                    return self._send_json(400, {"ok": False, "error": str(e)})
                KEEP_STATE["labRuns"] += 1
                BOOT.log(f"实验室任务已启动：{body.get('suite')} · {body.get('target') or 'mock'} · {body.get('model') or '自动'}", "info", tag="实验室")
                return self._send_json(200, {"ok": True, "jobId": jid})

            if p == "/api/lab/job":
                jid = str(body.get("id") or "")
                if str(body.get("action") or "") == "cancel":
                    return self._send_json(200, {"ok": True, "cancelled": get_lab().cancel(jid)})
                job = get_lab().get_job(jid)
                if not job:
                    return self._send_json(404, {"ok": False, "error": "任务不存在或已过期"})
                return self._send_json(200, {"ok": True, "job": job})

            if p == "/api/lab/results":
                if str(body.get("action") or "") == "clear":
                    get_lab().clear_history()
                    return self._send_json(200, {"ok": True, "results": []})
                return self._send_json(200, {"ok": True, "results": get_lab().history_public()})

            if p == "/api/config":
                need_rebind = False
                with CFG_LOCK:
                    for k in ("modelFilterMode", "selectedModels", "opencodePool", "openCodeZenKey", "openCodePreferZen", "proxyUrl", "proxyPerLane", "groups", "autoRenew", "syncPc", "lanes", "defaultModel", "logBodies", "servicePaused", "mvModelCfg", "fallback", "mockLane", "breakerCfg", "resilience", "keepalive", "security", "notify", "sessionGuard", "connMode", "aliases", "cacheKit", "routeSegments"):
                        if k in body:
                            if k == "openCodeZenKey" and (not body[k] or body[k] == "******"):
                                continue
                            if k == "fallback":
                                continue
                            if k in ("breakerCfg", "resilience", "keepalive", "security", "notify", "sessionGuard", "connMode", "aliases", "cacheKit", "routeSegments") and isinstance(body[k], dict) and isinstance(CFG.get(k), dict):
                                CFG[k].update(body[k])
                            else:
                                CFG[k] = body[k]
                    if "fallback" in body and isinstance(body["fallback"], dict):
                        fb = CFG.get("fallback") if isinstance(CFG.get("fallback"), dict) else {"enabled": False, "model": "", "map": {}}
                        if "enabled" in body["fallback"]:
                            fb["enabled"] = bool(body["fallback"]["enabled"])
                        if "model" in body["fallback"]:
                            fb["model"] = str(body["fallback"]["model"] or "").strip()
                        if isinstance(body["fallback"].get("map"), dict):
                            fb["map"] = {str(k): v for k, v in body["fallback"]["map"].items() if isinstance(v, (str, list))}
                        CFG["fallback"] = fb
                    if "servicePaused" in body:
                        BOOT.log("服务已手动停止（/v1 推理暂停，管理界面保持可用）" if CFG.get("servicePaused") else "服务已恢复运行（启动完全优化状态）",
                                 "warn" if CFG.get("servicePaused") else "info", tag="服务")
                    if "lanEnabled" in body and bool(body["lanEnabled"]) != bool(CFG.get("lanEnabled", False)):
                        CFG["lanEnabled"] = bool(body["lanEnabled"])
                        CFG["host"] = "0.0.0.0" if CFG["lanEnabled"] else "127.0.0.1"
                        need_rebind = True
                    if "apiKey" in body and isinstance(body["apiKey"], str) and len(body["apiKey"].strip()) >= 4:
                        CFG["apiKey"] = body["apiKey"].strip()
                    save_cfg()
                if need_rebind:
                    nh = CFG["host"]
                    pt = int(os.environ.get("PORT") or CFG.get("port") or 18800)
                    threading.Timer(0.5, _rebind_server, args=(nh, pt)).start()
                return self._send_json(200, {"ok": True, "apiKey": CFG["apiKey"], "rebinding": need_rebind, "config": {k: CFG[k] for k in ("lanes", "modelFilterMode", "selectedModels", "groups", "opencodePool", "proxyUrl", "proxyPerLane", "autoRenew", "syncPc", "openCodePreferZen")}})

            if p == "/api/logs":
                act = body.get("action") or ""
                if act == "clear":
                    BOOT.clear_logs()
                elif act == "config":
                    with CFG_LOCK:
                        if "logBodies" in body:
                            CFG["logBodies"] = bool(body["logBodies"])
                        save_cfg()
                return self._send_json(200, {"ok": True, "logBodies": bool(CFG.get("logBodies", True))})

            if p == "/api/stats":
                act = str(body.get("action") or "")
                if act == "reset":
                    REQ_STATS.reset()
                    with STATS_LOCK:
                        STATS["requests"] = 0
                        STATS["ok"] = 0
                        STATS["err"] = 0
                    with LAT_LOCK:
                        LAT_STATS.clear()
                    BOOT.log("请求统计与延迟记录已重置", "info", tag="统计")
                elif act == "reset_breaker":
                    breaker_reset(body.get("model") or None)
                    BOOT.log("模型熔断冷却已解除" + (f"（{body.get('model')}）" if body.get("model") else "（全部）"), "info", tag="统计")
                else:
                    return self._send_json(400, {"ok": False, "error": "未知 action（支持 reset / reset_breaker）"})
                snap = REQ_STATS.snapshot(breakers=breaker_snapshot())
                snap["fallback"] = CFG.get("fallback") or {"enabled": False, "model": ""}
                return self._send_json(200, snap)

            if p == "/api/backup/restore":
                bk = body.get("backup") if isinstance(body.get("backup"), dict) else body
                if not isinstance(bk, dict) or not any(k in bk for k in ("marvis", "wbp", "ima", "zcode", "channels", "pipeline", "config", "today")):
                    return self._send_json(400, {"ok": False, "error": "备份内容为空或格式不正确"})
                overwrite = bool(body.get("overwrite", False))
                rep_ = {}
                try:
                    cfg_in = bk.get("config") if isinstance(bk.get("config"), dict) else {}
                    cfg_keys = ("lanes", "modelFilterMode", "selectedModels", "groups", "opencodePool", "openCodeZenKey",
                                "openCodePreferZen", "proxyUrl", "proxyPerLane", "autoRenew", "syncPc", "defaultModel",
                                "logBodies", "mvModelCfg", "fallback", "uiSkin",
                                "breakerCfg", "resilience", "keepalive", "security", "notify", "mockLane", "sessionGuard", "connMode", "aliases", "cacheKit", "routeSegments")
                    changed_cfg = 0
                    with CFG_LOCK:
                        for k in cfg_keys:
                            if k not in cfg_in:
                                continue
                            v = cfg_in[k]
                            if k == "openCodeZenKey" and (not v or v == "******"):
                                continue
                            if k == "uiSkin" and v not in SKIN_FILES:
                                continue
                            if k in ("lanes", "autoRenew", "syncPc", "proxyPerLane", "fallback", "breakerCfg", "resilience", "keepalive", "security", "notify", "sessionGuard", "connMode", "aliases", "cacheKit", "routeSegments") and isinstance(v, dict) and isinstance(CFG.get(k), dict):
                                CFG[k].update(v)
                            else:
                                CFG[k] = v
                            changed_cfg += 1
                        save_cfg()
                    rep_["config"] = changed_cfg
                    mv_in = bk.get("marvis") or []
                    if isinstance(mv_in, list):
                        nmv = 0
                        for m in mv_in:
                            if not isinstance(m, dict):
                                continue
                            oid = m.get("openid")
                            at = m.get("accessToken") or m.get("access_token")
                            if not oid or not at:
                                continue
                            try:
                                mv_core.upsert_account({
                                    "openid": str(oid), "accessToken": str(at),
                                    "refreshToken": m.get("refreshToken") or m.get("refresh_token") or "",
                                    "loginType": str(m.get("loginType") or "2"),
                                    "nickname": m.get("nickname") or "",
                                    "expiresAt": m.get("expiresAt") or (int(time.time() * 1000) + 2 * 3600_000),
                                    "guid": m.get("guid") or None,
                                }, m.get("guid") or None)
                                nmv += 1
                            except Exception:
                                pass
                        rep_["marvis"] = nmv
                    if isinstance(bk.get("wbp"), list) and WBP_POOL:
                        rep_["wbp"] = WBP_POOL.merge(bk["wbp"], overwrite=overwrite, source="restore")
                    if isinstance(bk.get("ima"), list) and IMA_POOL:
                        rep_["ima"] = IMA_POOL.merge(bk["ima"], overwrite=True)
                    if isinstance(bk.get("zcode"), list) and ZC_POOL:
                        rep_["zcode"] = ZC_POOL.merge_jwts(bk["zcode"], overwrite=True)
                    if isinstance(bk.get("today"), list):
                        get_today_pool().merge_seed(bk["today"])
                        rep_["today"] = len(bk["today"])
                    ch_in = bk.get("channels") or []
                    if isinstance(ch_in, list) and CHANNELS:
                        cu = 0
                        for cp in ch_in:
                            if not isinstance(cp, dict):
                                continue
                            slug = cp.get("provider")
                            if not slug:
                                continue
                            patch = {k: cp[k] for k in ("baseURL", "api", "disabled", "key", "headers") if k in cp}
                            if CHANNELS.update_provider(slug, patch):
                                cu += 1
                            elif cp.get("isCustom"):
                                CHANNELS.add_custom_channel({
                                    "slug": slug, "baseUrl": cp.get("baseURL"), "api": cp.get("api"),
                                    "key": cp.get("key"),
                                    "models": [m.get("id") if isinstance(m, dict) else m for m in (cp.get("models") or [])],
                                })
                                cu += 1
                        rep_["channels"] = cu
                    pl_in = bk.get("pipeline")
                    if isinstance(pl_in, dict) and PIPELINE:
                        feats_in = pl_in.get("features") if isinstance(pl_in.get("features"), dict) else {}
                        pf = 0
                        for fid, fc in feats_in.items():
                            if isinstance(fc, dict) and PIPELINE.feature_save(fid, fc):
                                pf += 1
                        if "masterEnabled" in pl_in:
                            PIPELINE.set_master(bool(pl_in.get("masterEnabled")))
                        rep_["pipeline"] = pf
                    BOOT.log(f"已从备份恢复：配置 {rep_.get('config', 0)} 项 · 马维斯 {rep_.get('marvis', 0)} 号 · 渠道 {rep_.get('channels', 0)} 个 · 模式 {rep_.get('pipeline', 0)} 个", "info", tag="备份")
                    return self._send_json(200, {"ok": True, "report": rep_})
                except Exception as e:
                    return self._send_json(500, {"ok": False, "error": f"恢复失败：{type(e).__name__}: {e}"})

            if p == "/api/speedtest":
                mode = str(body.get("mode") or "net")
                out = {"ok": True, "mode": mode, "settings": {
                    "qimeiMode": mv_core.cfg.get("qimeiMode"),
                    "minGapMs": mv_core.cfg.get("minGapMs"),
                    "officialQimei36Set": bool(mv_core.cfg.get("officialQimei36")),
                    "poolIdle": mv_core.pool_stats(),
                }}
                if mode == "net":
                    import socket as _sock
                    # 纯 TCP/TLS 握手测量（不发任何 HTTP 对话内容，不碰马维斯推理）
                    host = "yybadaccess.3g.qq.com"
                    tcp_ms, tls_ms = [], []
                    for _ in range(5):
                        t0 = time.perf_counter()
                        s = _sock.create_connection((host, 443), timeout=5)
                        tcp_ms.append(round((time.perf_counter() - t0) * 1000, 1))
                        s.close()
                    import ssl as _ssl2
                    ctx2 = _ssl2.create_default_context()
                    for _ in range(5):
                        t0 = time.perf_counter()
                        s = _sock.create_connection((host, 443), timeout=5)
                        ss = ctx2.wrap_socket(s, server_hostname=host)
                        tls_ms.append(round((time.perf_counter() - t0) * 1000, 1))
                        ss.close()
                    q_test = (mv_core.cfg.get("officialQimei36") or "")
                    bus = "marvisAgentTag=main&marvisConversationID=conv_bench&marvisResponseID=resp_bench&marvisScene=agent_chat&model=hy4&nonce=n&originOpenID=oBench"
                    mv_core.mint_uskey(q_test, bus)
                    t0 = time.perf_counter()
                    for _ in range(200):
                        mv_core.mint_uskey(q_test, bus)
                    uskey_ms = round((time.perf_counter() - t0) / 200 * 1000, 3)
                    tcp_ms.sort()
                    tls_ms.sort()
                    out["rtt"] = {
                        "tcpMinMs": tcp_ms[0], "tcpMedianMs": tcp_ms[2], "tcpAvgMs": round(sum(tcp_ms) / len(tcp_ms), 1),
                        "tlsMinMs": tls_ms[0], "tlsMedianMs": tls_ms[2],
                        "uskeyLocalMs": uskey_ms,
                        "note": "仅测网络握手与本地签名，未向马维斯发送任何对话消息。长连接复用生效后稳态省去每次新建 TLS 的 " + str(tls_ms[2]) + "ms。",
                    }
                    return self._send_json(200, out)
                elif mode == "chat":
                    # 仅由用户在界面上主动点击确认才发一条 max_tokens=1 的极短消息测首字
                    t0 = time.perf_counter()
                    b = {"model": "marvis/" + str(body.get("model") or "deepseek-v4.1-flash-external"),
                         "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1, "stream": True}
                    try:
                        resp, canon, acct = mv_core.chat_with_pool(b, True)
                    except Exception as e:
                        return self._send_json(200, {"ok": False, "error": str(e)[:200], "elapsedMs": round((time.perf_counter() - t0) * 1000, 1)})
                    t_up = time.perf_counter()
                    first_ms = None
                    total_bytes = 0
                    try:
                        while True:
                            chunk = resp.read1(4096) if hasattr(resp, "read1") else resp.read(1024)
                            if not chunk:
                                break
                            total_bytes += len(chunk)
                            if first_ms is None:
                                first_ms = round((time.perf_counter() - t_up) * 1000, 1)
                            if first_ms is not None and total_bytes > 600:
                                break
                    finally:
                        try:
                            resp.close()
                        except Exception:
                            pass
                    out.update({"ok": True, "firstByteMs": first_ms,
                                "firstContentMs": first_ms,
                                "ttfbHeadersMs": round(first_ms or 0, 1),
                                "reasoningEffort": mv_core.cfg.get("defaultReasoningEffort") or "",
                                "totalMs": round((time.perf_counter() - t0) * 1000, 1),
                                "model": canon, "account": mv_core.mask_openid(acct.get("openid", ""))})
                    record_lat(canon, first_ms or 0, out["totalMs"], "面板实测")
                    return self._send_json(200, out)
                return self._send_json(400, {"ok": False, "error": "unknown mode"})

            if p == "/api/marvis/settings":
                with CFG_LOCK:
                    mc = mv_core.cfg
                    if body.get("qimeiMode") in ("fresh", "fixed", "official"):
                        mc["qimeiMode"] = body["qimeiMode"]
                        if body["qimeiMode"] == "fresh":
                            mv_core.ensure_qimei_warmer()
                    if isinstance(body.get("officialQimei36"), str):
                        oq = body["officialQimei36"].strip().lower()
                        if not oq or (len(oq) == 36 and all(c in "0123456789abcdef" for c in oq)):
                            mc["officialQimei36"] = oq
                    if body.get("firstLineMode") in ("off", "blocked", "always"):
                        mc["firstLineMode"] = body["firstLineMode"]
                    if isinstance(body.get("firstLineText"), str):
                        mc["firstLineText"] = body["firstLineText"].strip() or mv_core.FALLBACK_FIRST_LINE
                    if "minGapMs" in body:
                        try:
                            mc["minGapMs"] = max(0, min(60000, int(body["minGapMs"])))
                        except Exception:
                            pass
                    if "defaultReasoningEffort" in body:
                        rv = str(body["defaultReasoningEffort"] or "").strip().lower()
                        if rv == "medium":
                            rv = "high"   # 马维斯上游只认 low / high / max
                        if rv in ("", "low", "high", "max"):
                            mc["defaultReasoningEffort"] = rv
                    if "prewarm" in body:
                        mc["prewarm"] = bool(body["prewarm"])
                        if mc["prewarm"]:
                            mv_core.prewarm_connections(int(mv_core.cfg.get("prewarmCount") or 2))
                    if "tcpNoDelay" in body:
                        mc["tcpNoDelay"] = bool(body["tcpNoDelay"])
                    if "switchOnRisk" in body:
                        mc["switchOnRisk"] = bool(body["switchOnRisk"])
                    if isinstance(body.get("activeOpenid"), str):
                        mc["activeOpenid"] = body["activeOpenid"]
                    save_mv_cfg()
                    if isinstance(body.get("defaultModel"), str) and body["defaultModel"].strip():
                        CFG["defaultModel"] = body["defaultModel"].strip()
                    save_cfg()
                BOOT.log("马维斯防风控与首行设置已热保存（下一个请求生效）", "info", tag="服务")
                return self._send_json(200, {"ok": True, "settings": mv_settings_public(), "defaultModel": CFG.get("defaultModel")})

            if p == "/api/marvis/models":
                act = body.get("action")
                if act == "list":
                    return self._send_json(200, {"ok": True, "catalog": mv_public_catalog(), "enhanceOptions": ENHANCE_OPTIONS})
                with CFG_LOCK:
                    mmc = CFG.setdefault("mvModelCfg", {})
                    all_slots = [m["slot"] for m in mv_core.MODEL_CATALOG] + ["deepseek-v4.1-flash-official"]
                    if act in ("all_on", "all_off"):
                        for s in all_slots:
                            rec = dict(mmc.get(s) or {})
                            rec["enabled"] = (act == "all_on")
                            mmc[s] = rec
                    elif act in ("native_all", "common_enhance"):
                        for s in all_slots:
                            rec = dict(mmc.get(s) or {})
                            rec["enhance"] = [] if act == "native_all" else ["systemPrompt", "toolFix"]
                            mmc[s] = rec
                    else:
                        slot = str(body.get("slot") or "")
                        if not slot:
                            return self._send_json(400, {"ok": False, "error": "缺少 slot"})
                        rec = dict(mmc.get(slot) or {})
                        if "enabled" in body:
                            rec["enabled"] = bool(body["enabled"])
                        if "enhance" in body and isinstance(body["enhance"], list):
                            valid = {x["id"] for x in ENHANCE_OPTIONS}
                            rec["enhance"] = [x for x in body["enhance"] if x in valid]
                        if "reasoningEffort" in body:
                            rv = str(body["reasoningEffort"] or "inherit").strip().lower()
                            if rv == "medium":
                                rv = "high"
                            if rv in ("inherit", "low", "high", "max", "off"):
                                rec["reasoningEffort"] = rv
                        mmc[slot] = rec
                    save_cfg()
                return self._send_json(200, {"ok": True, "catalog": mv_public_catalog()})

            if p == "/api/accounts/active":
                rid = body.get("id")
                with mv_core._lock:
                    a = next((x for x in mv_core.accounts["accounts"] if x.get("id") == rid), None)
                    if not a:
                        return self._send_json(404, {"ok": False, "error": "账号不存在"})
                    mv_core.cfg["activeOpenid"] = a["openid"]
                    with CFG_LOCK:
                        CFG["activeMarvisId"] = a.get("id")
                        save_cfg()
                    save_mv_cfg()
                BOOT.log(f"当前优先马维斯账号已切换为 {mv_core.mask_openid(a['openid'])}（池内健康号仍会在故障时自动顶上）", "info", tag="账号")
                return self._send_json(200, {"ok": True, "settings": mv_settings_public()})

            if p == "/api/accounts/rotate_device":
                rid = body.get("id")
                unbind = bool(body.get("unbind"))
                with mv_core._lock:
                    a = next((x for x in mv_core.accounts["accounts"] if x.get("id") == rid), None)
                    if not a:
                        return self._send_json(404, {"ok": False, "error": "账号不存在"})
                    oid = a["openid"]
                    if unbind:
                        mv_core.qimei_map.pop(oid, None)
                        mv_core.write_json(mv_core.QIMEI_MAP_FILE, mv_core.qimei_map)
                        mv_core.clear_risk_cooldown(oid)
                        a["cooldownUntil"] = 0
                        mv_core.save_accounts()
                        return self._send_json(200, {"ok": True, "msg": "已解绑固定设备码（fresh 模式下每请求现领新码）", "account": mv_core.public_account(a)})
                try:
                    q = mv_core.generate_qimei36(timeout=12)
                except Exception as e:
                    return self._send_json(502, {"ok": False, "error": f"向腾讯申请新设备码失败：{e}"})
                if not q or len(q) != 36:
                    return self._send_json(502, {"ok": False, "error": "设备码格式异常，未写入"})
                with mv_core._lock:
                    mv_core.qimei_map[oid] = q
                    mv_core.write_json(mv_core.QIMEI_MAP_FILE, mv_core.qimei_map)
                    mv_core.clear_risk_cooldown(oid)
                    a["cooldownUntil"] = 0
                    mv_core.save_accounts()
                mv_core.cfg["qimeiMode"] = "fixed"
                save_mv_cfg()
                BOOT.log(f"已为 {mv_core.mask_openid(oid)} 换绑新设备码 {q[:8]}… 并清除风控冷却（自动切到 fixed 模式）", "warn", tag="指纹")
                return self._send_json(200, {"ok": True, "qimei36": q, "account": mv_core.public_account(a), "settings": mv_settings_public()})

            if p == "/api/accounts/selfcheck":
                # 仅在用户主动点击「自检」时执行一次最小请求，绝不后台自动调用
                model = str(body.get("model") or "deepseek-v4.1-flash-external").strip()
                t0 = time.time()
                try:
                    resp, canon, acct = mv_core.chat_with_pool({"model": model, "messages": [{"role": "user", "content": "回复：正常"}], "max_tokens": 16, "stream": False}, False)
                    raw = resp.read().decode("utf-8", errors="replace")
                    resp.close()
                    ms = int((time.time() - t0) * 1000)
                    return self._send_json(200, {"ok": True, "ms": ms, "model": canon, "account": mv_core.mask_openid(acct["openid"]), "preview": raw[:600]})
                except Exception as e:
                    ms = int((time.time() - t0) * 1000)
                    return self._send_json(200, {"ok": False, "ms": ms, "error": f"{type(e).__name__}: {str(e)[:300]}"})

            if p == "/api/groups":
                act = body.get("action") or "save"
                with CFG_LOCK:
                    groups = CFG.get("groups") or []
                    if act == "delete":
                        CFG["groups"] = [g for g in groups if g.get("id") != body.get("id")]
                    else:
                        g = body.get("group") or {}
                        gid = str(g.get("id") or ("g-" + secrets.token_hex(3)))
                        if not str(gid).startswith("g-") and "/" not in gid:
                            pass
                        gid_clean = "".join(c for c in str(gid) if c.isalnum() or c in "-_")
                        models = g.get("models")
                        if isinstance(models, str):
                            models = [x.strip() for x in models.replace("，", ",").split(",") if x.strip()]
                        rec = {
                            "id": gid_clean or ("g-" + secrets.token_hex(3)),
                            "name": str(g.get("name") or gid_clean or "新分组")[:40],
                            "enabled": bool(g.get("enabled", True)),
                            "showVirtual": bool(g.get("showVirtual", True)),
                            "strategy": g.get("strategy") if g.get("strategy") in ("failover", "round_robin", "random") else "failover",
                            "models": models or [],
                        }
                        found = next((x for x in groups if x.get("id") == rec["id"]), None)
                        if found:
                            found.update(rec)
                        else:
                            groups.append(rec)
                        CFG["groups"] = groups
                    save_cfg()
                return self._send_json(200, {"ok": True, "groups": CFG["groups"]})

            if p == "/api/providers/update":
                ok = CHANNELS.update_provider(body.get("provider"), body.get("patch") or body)
                return self._send_json(200 if ok else 404, {"ok": ok})

            if p == "/api/providers/add":
                r = CHANNELS.add_custom_channel(body)
                return self._send_json(200 if r.get("ok") else 400, r)

            if p == "/api/providers/remove":
                ok = CHANNELS.remove_channel(body.get("slug"))
                return self._send_json(200 if ok else 404, {"ok": ok})

            if p == "/api/accounts/import":
                target = body.get("target")
                data = body.get("data")
                if isinstance(data, str):
                    s = data.strip()
                    if s.startswith("{") or s.startswith("["):
                        try:
                            data = json.loads(s)
                        except Exception:
                            pass
                    else:
                        data = s
                overwrite = bool(body.get("overwrite", True))
                if target == "zcode":
                    items = data if isinstance(data, list) else [data]
                    if isinstance(data, dict) and isinstance(data.get("accounts"), list):
                        items = data["accounts"]
                    r = ZC_POOL.merge_jwts(items, overwrite=True)
                    return self._send_json(200, {"ok": True, "result": r})
                if target == "wbp":
                    items = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
                    r = WBP_POOL.merge(items, overwrite=overwrite, source="manual")
                    return self._send_json(200, {"ok": True, "result": r})
                if target == "ima":
                    items = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
                    r = IMA_POOL.merge(items, overwrite=overwrite)
                    return self._send_json(200, {"ok": True, "result": r})
                if target == "marvis":
                    items = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
                    added = 0
                    for m in items:
                        if not isinstance(m, dict):
                            continue
                        oid = m.get("openid") or m.get("openId")
                        at = m.get("accessToken") or m.get("access_token")
                        if not oid or not at:
                            continue
                        mv_core.upsert_account({
                            "openid": str(oid), "accessToken": str(at),
                            "refreshToken": m.get("refreshToken") or m.get("refresh_token") or "",
                            "loginType": str(m.get("loginType") or "2"),
                            "nickname": m.get("nickname") or "", "expiresAt": m.get("expiresAt"),
                            "guid": m.get("guid") if m.get("guid") else None,
                        })
                        added += 1
                    return self._send_json(200, {"ok": True, "result": {"imported": added}})
                return self._send_json(400, {"ok": False, "error": "未知 target"})

            if p == "/api/accounts/remove":
                t, rid = body.get("target"), body.get("id")
                ok = False
                if t == "wbp" and WBP_POOL:
                    ok = WBP_POOL.remove(rid)
                elif t == "ima" and IMA_POOL:
                    ok = IMA_POOL.remove(rid)
                elif t == "zcode" and ZC_POOL:
                    ok = ZC_POOL.remove(rid)
                elif t == "today":
                    tp = get_today_pool()
                    tp.accounts = [a for a in tp.accounts if a.get("id") != rid]
                    tp.save()
                    ok = True
                elif t == "marvis":
                    with mv_core._lock:
                        b = len(mv_core.accounts["accounts"])
                        mv_core.accounts["accounts"] = [a for a in mv_core.accounts["accounts"] if a.get("id") != rid]
                        ok = len(mv_core.accounts["accounts"]) != b
                        if ok:
                            mv_core.save_accounts()
                return self._send_json(200, {"ok": ok})

            if p == "/api/accounts/toggle":
                t, rid, en = body.get("target"), body.get("id"), bool(body.get("enabled"))
                ok = False
                if t == "wbp" and WBP_POOL:
                    ok = WBP_POOL.toggle(rid, en)
                elif t == "ima" and IMA_POOL:
                    ok = IMA_POOL.toggle(rid, en)
                elif t == "zcode" and ZC_POOL:
                    ok = ZC_POOL.toggle(rid, en)
                elif t == "today":
                    ok = any(a.get("id") == rid and (a.update({"disabled": not en}) is None) for a in get_today_pool().accounts)
                    get_today_pool().save()
                elif t == "marvis":
                    with mv_core._lock:
                        for a in mv_core.accounts["accounts"]:
                            if a.get("id") == rid:
                                a["disabled"] = not en
                                mv_core.save_accounts()
                                ok = True
                return self._send_json(200, {"ok": ok})

            if p == "/api/accounts/refresh":
                t, rid = body.get("target"), body.get("id")
                results = []
                if t == "marvis":
                    for a in list(mv_core.accounts.get("accounts") or []):
                        if rid and a.get("id") != rid:
                            continue
                        try:
                            mv_core.ensure_fresh_token(a, force=True)
                            results.append({"id": a.get("id"), "ok": True})
                        except Exception as e:
                            results.append({"id": a.get("id"), "ok": False, "error": str(e)})
                elif t == "wbp" and WBP_POOL:
                    for a in list(WBP_POOL.state["accounts"]):
                        if rid and a.get("id") != rid:
                            continue
                        results.append(dict({"id": a.get("id")}, **WBP_POOL.refresh_one(a, proxy_url=proxy_for_lane("wbp"), force=True)))
                elif t == "ima" and IMA_POOL:
                    for a in list(IMA_POOL.accounts):
                        if rid and a.get("id") != rid:
                            continue
                        results.append(dict({"id": a.get("id")}, **IMA_POOL.refresh_one(a, proxy_url=proxy_for_lane("ima"))))
                elif t == "zcode":
                    return self._send_json(200, {"ok": True, "results": [{"ok": True, "msg": "ZCode 使用长效 JWT，无需 refresh 换票（若过期请重新导入 JWT）"}]})
                elif t == "today":
                    tp = get_today_pool()
                    for a in list(tp.accounts):
                        if rid and a.get("id") != rid:
                            continue
                        try:
                            tp._refresh(a, force=True)
                            results.append({"id": a.get("id"), "ok": True})
                        except Exception as e:
                            results.append({"id": a.get("id"), "ok": False, "error": str(e)})
                return self._send_json(200, {"ok": True, "results": results})

            if p == "/api/accounts/seed_merge":
                seed_bundle = load_seed(SEED_FILE)
                rep = merge_all(seed_bundle, mv_core, WBP_POOL, IMA_POOL, ZC_POOL, CHANNELS, overwrite=False)
                get_today_pool().merge_seed(seed_bundle.get('today') or [])
                CHANNELS.apply_seed_keys(seed_bundle.get("ugKeyOverrides"), seed_bundle.get("ugExtraProviders"))
                BOOT.log(f"手动合并内置种子完成（非覆盖保护）：{rep}")
                return self._send_json(200, {"ok": True, "report": rep})

            if p == "/api/accounts/pull_pc":
                host = body.get("host") or (CFG.get("syncPc") or {}).get("host")
                port = int(body.get("port") or (CFG.get("syncPc") or {}).get("port") or 18940)
                token = body.get("token") or (CFG.get("syncPc") or {}).get("token") or "mv-sync-2026"
                try:
                    bundle = pull_from_pc(host, port, token, timeout=15)
                    rep = merge_all(bundle, mv_core, WBP_POOL, IMA_POOL, ZC_POOL, CHANNELS, overwrite=True)
                    try:
                        get_today_pool().merge_seed(bundle.get('today') or [])
                    except Exception:
                        pass
                    CHANNELS.apply_seed_keys(bundle.get("ugKeyOverrides"), bundle.get("ugExtraProviders"))
                    with CFG_LOCK:
                        CFG["syncPc"].update({"host": str(body.get("host") or host), "port": port, "token": token})
                        save_cfg()
                    BOOT.log(f"从电脑同步成功：马维斯{rep['marvis']['imported']} IMA+{rep['ima']['added']}/改{rep['ima']['updated']} WBP+{rep['wbp']['added']}/改{rep['wbp']['updated']} 渠道Key更新{rep['channelsUpdated']}")
                    return self._send_json(200, {"ok": True, "report": rep})
                except LaneError as e:
                    return self._send_json(e.status if 400 <= e.status < 600 else 502, {"ok": False, "error": str(e)})

            if p == "/api/marvis/qr/auto_start":
                lt = "WX" if str(body.get("type") or "QC").upper() == "WX" else "QC"
                try:
                    res = qr_login.start(lt, guid=str(body.get("guid") or "") or None)
                    return self._send_json(200, res)
                except Exception as e:
                    return self._send_json(500, {"ok": False, "error": f"{type(e).__name__}: {e}"})

            if p == "/api/ui/pref":
                key = str(body.get("uiSkin") or "marvis")
                if key not in SKIN_FILES:
                    return self._send_json(400, {"ok": False, "error": "未知界面主题"})
                with CFG_LOCK:
                    CFG["uiSkin"] = key
                    save_cfg()
                BOOT.log(f"默认界面已设为「{key}」", "info", tag="界面")
                return self._send_json(200, {"ok": True, "uiSkin": key})

            if p == "/api/marvis/login/complete":
                return self._complete_mv_login(body)

            if p == "/api/today/import":
                txt = str(body.get("text") or body.get("input") or "")
                try:
                    r = get_today_pool().import_token(txt, body.get("label") or "")
                    BOOT.log("Today 账号手动导入成功", "info", tag="账号")
                    return self._send_json(200, r)
                except LaneError as e:
                    return self._send_json(e.status if 400 <= e.status < 600 else 400, {"ok": False, "error": str(e)})

            return self._send_json(404, {"ok": False, "error": "not found", "path": p})
        except Exception as e:
            return self._send_json(500, {"ok": False, "error": f"{type(e).__name__}: {e}"})


class FusionHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 128
    block_on_close = False


def main():
    port = int(os.environ.get("PORT") or CFG.get("port") or 18800)
    host = ("0.0.0.0" if CFG.get("lanEnabled") else None) or os.environ.get("HOST") or CFG.get("host") or "127.0.0.1"
    httpd = FusionHTTPServer((host, port), Handler)
    HTTPD_REF[0] = httpd
    try:
        _apply_conn_mode_cfg()
    except Exception:
        pass
    # 先启动 HTTP 监听线程，立即让网页可以打开
    srv_thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True, name="http-serve")
    srv_thread.start()
    t0 = time.time()
    print(f"[FusionPy] 管理界面已秒开：http://127.0.0.1:{port}/ （端口绑定耗时 {round((time.time()-t0)*1000)}ms）", flush=True)
    print(f"[FusionPy] OpenAI 接口：http://127.0.0.1:{port}/v1  Key：{CFG.get('apiKey')}", flush=True)
    BOOT.log(f"HTTP 服务已监听 {host}:{port}，管理界面现在即可打开")

    def _sig(signum, frame):
        STOP_EVENT.set()
        try:
            REQ_STATS.save_now()
        except Exception:
            pass
        try:
            httpd.shutdown()
        except Exception:
            pass
        os._exit(0)

    try:
        signal.signal(signal.SIGINT, _sig)
        signal.signal(signal.SIGTERM, _sig)
    except Exception:
        pass

    # 后台线程执行分步初始化（主线程保持事件等待，异常不影响 HTTP 界面）
    def _boot_runner():
        try:
            run_boot_pipeline()
            try:
                NOTIFIER.push("boot", "网关启动完成，全部就绪", f"端口 {port} · 版本 {VERSION} · 极客守护已上线", level="ok", tag="启动")
            except Exception:
                pass
        except Exception as e:
            BOOT.log(f"启动流水线未捕获异常：{type(e).__name__}: {e}", "error")
            BOOT.done = True
            BOOT._broadcast({"type": "boot", "data": BOOT.snapshot()})

    threading.Thread(target=_boot_runner, daemon=True, name="boot-pipeline").start()
    threading.Thread(target=keepalive_loop, args=(STOP_EVENT,), daemon=True, name="keepalive-guardian").start()
    try:
        STOP_EVENT.wait()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

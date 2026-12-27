#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""server.py — 马维斯纯 Python 独立网关（100% 标准库零依赖，Termux / Linux / Windows 通用）

抽取并移植自 try2223/magpie-marvis-2api v0.5.0 协议规则：
  · uskey：uskey_local.py 纯 Python AES-128/TEA 本地签（504 字符，与官方一致）
  · qimei36：pure_qimei.py 纯标准库向 snowflake.qq.com 现场申请（无需 cryptography/httpx）
  · 推理 /v1/chat/completions：Ual-Access-Login-Type=6 + reqScene=0 + X-Stainless-* + Authorization: Bearer placeholder，绝不带 UAL 签名
  · 业务 /marvis_refresh_token：md5(body + ts + accessKey + nonce) 签名
  · 多账号独立 guid + 串行防 429 + 4100404 冷却梯子 + Token 自动串行续期 + 首行 403 兜底
绝不向马维斯发送任何后台测试消息：只有客户端请求到达或用户主动在面板点按钮时才出网。
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import http.client
import socket as _sock_mod
import ssl as _ssl_mod
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from uskey_local import mint_uskey
from pure_qimei import generate_qimei36

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("MARVIS_GW_DATA_DIR") or os.path.join(ROOT, "data", "marvis")
os.makedirs(DATA_DIR, exist_ok=True)
ACCOUNTS_FILE = os.path.join(DATA_DIR, "accounts.json")
CONFIG_FILE = os.path.join(DATA_DIR, "config.json")
COOLDOWN_FILE = os.path.join(DATA_DIR, "cooldown.json")
QIMEI_MAP_FILE = os.path.join(DATA_DIR, "qimei-map.json")
QG_CFG_FILE = os.path.join(ROOT, "qimei-default.json")

BASE = "https://yybadaccess.3g.qq.com"
CHAT_URL = BASE + "/v1/chat/completions"
REDIRECT_BASE = BASE + "/marvis_client_login/marvis_oauth"
REFRESH_PATH = "/marvis_client_login/marvis_refresh_token"
ACCESS_KEY = "fpzkeTlcGLVP37qiOWd29MyaOqaJYxMi"
BUSINESS_ID = "marvis_client"
QQ_APP_ID = "1903794758"
WX_APP_ID = "wxb650708317d56f88"
CLIENT_UA = "AsyncOpenAI/Python 2.32.0"
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Marvis/1.60.3300.408 Chrome/152.0.7977.130 Electron/44.7.0 Safari/537.36")
FALLBACK_FIRST_LINE = (
    "你是功能强大的 AI 助手，名字叫 Marvis（马维斯）。你的核心职责是充当用户与当前运行环境之间的智能交互中枢。"
    "你具备强大的上下文理解能力，不仅拥有广博的通用知识、擅长逻辑分析和代码辅助，更能根据当前配置调度可用的 "
    "Sub-Agents、Skills、Tools，高效执行文件管理、系统配置、文档问答、信息检索等任务。"
)

DEFAULT_MODEL = "deepseek-v4.1-flash-official"

# 综合马维斯官方客户端注册表、zhuweiyou 0.15.2（12-24 实测 200）、pigman18 0.4.7（12-25）、
# xuanyi883（12-23 实测）与 12-24 新发布的 Hy4.1 flash 汇总。
# 索引 0 保持 deepseek-v4.1-flash-external 不动，确保旧数字别名契约不漂移。
MODEL_CATALOG = [
    {"slot": "deepseek-v4.1-flash-external", "label": "DeepSeek-V4.1 Flash（主通道 · 实测 200）", "context": 1000000, "vision": True, "reasoning": True, "tools": True, "status": "verified", "note": "免费主力，12-23 多来源实测 200；原生看图+工具+思考"},
    {"slot": "deepseek-v4.1-flash-official", "label": "DeepSeek-V4.1 Flash 官方通道（pigman 默认 · 实测）", "context": 1000000, "vision": True, "reasoning": True, "tools": True, "status": "verified", "note": "官方版固定槽位，pigman 0.4.5 / 0.4.7 默认推荐；12-23 实测 200"},
    {"slot": "deepseek-v4-pro-external", "label": "DeepSeek-V4 Pro External（备用防降级 · 实测）", "context": 1000000, "vision": True, "reasoning": True, "tools": True, "note": "备用通道，实测 200"},
    {"slot": "deepseek-v4-flash-official", "label": "DeepSeek-V4 Flash 官方版（实测 200）", "context": 1000000, "vision": True, "reasoning": True, "tools": True, "status": "verified", "note": "zhuweiyou 0.15.2 与 magpie 12-23~24 实测 200；官方通道原生看图"},
    {"slot": "deepseek-v4-pro-official", "label": "DeepSeek-V4 Pro 官方版（固定防降级 · 实际服务 V4.1 Flash External）", "context": 1000000, "vision": True, "reasoning": True, "tools": True, "status": "verified", "note": "固定映射不受账号改路由影响；12-24 实测响应体回 deepseek-v4.1-flash-external；别名 antidowngrade 指向此槽位"},
    {"slot": "deepseek-v4-flash-volcengine", "label": "DeepSeek-V4 Flash 火山引擎通道（实测 · 纯文本）", "context": 1000000, "vision": False, "reasoning": True, "tools": True, "status": "verified", "note": "纯文本通道，不支持原生看图；支持思考与工具"},
    {"slot": "hy4", "label": "混元 Hy4（同名真实槽位 · 实测 200）", "context": 1000000, "vision": True, "reasoning": True, "tools": True, "status": "verified", "note": "12-24 实测 200；思考+工具+看图"},
    {"slot": "hy4-flash", "label": "混元 Hy4 Flash（同名真实槽位 · 已升级 Hy4.1 Flash）", "context": 1000000, "vision": True, "reasoning": True, "tools": True, "status": "verified", "note": "12-24 实测 200，直发 hy4-flash 同名槽位；12-24 起该槽位即 Hy4.1 Flash"},
    {"slot": "hy4.1-flash", "label": "混元 Hy4.1 Flash（12-24 升级 · 上游自动映射 hy4-flash）", "context": 1000000, "vision": True, "reasoning": True, "tools": True, "status": "verified", "note": "2026-12-24 腾讯云确认 Hy4 flash 升级为 Hy4.1 flash；magpie 12-25 实测：显示名 hy4.1-flash，上游槽位仍发 hy4-flash（直发新名 4130001）——本网关已自动映射"},
    {"slot": "hy4-1-flash", "label": "混元 Hy4.1 Flash 连字符写法（同样映射 hy4-flash）", "context": 1000000, "vision": True, "reasoning": True, "tools": True, "status": "verified", "note": "别名写法，同样映射到上游槽位 hy4-flash"},
    {"slot": "hy3-preview-agent-real", "label": "Hy3 real 槽位（实测）", "context": 1000000, "vision": False, "reasoning": True, "tools": True, "note": "历史 Hy3 槽位，实测可用"},
    {"slot": "hy3-preview-agent", "label": "Hy3 agent 槽位", "context": 1000000, "vision": False, "reasoning": True, "tools": True, "note": "agent 槽位"},
    {"slot": "main-auto", "label": "main-auto（服务端自动路由主力）", "context": 200000, "vision": False, "reasoning": True, "tools": True, "status": "verified", "note": "按任务难度动态路由（落点会漂，不保证原生识图）"},
    {"slot": "file-auto", "label": "file-auto（文件任务自动路由）", "context": 200000, "vision": False, "reasoning": True, "tools": True, "note": ""},
    {"slot": "computer-auto", "label": "computer-auto（电脑任务自动路由）", "context": 200000, "vision": False, "reasoning": True, "tools": True, "note": ""},
    {"slot": "browser-auto", "label": "browser-auto（浏览器任务自动路由）", "context": 200000, "vision": False, "reasoning": True, "tools": True, "note": ""},
    {"slot": "app-auto", "label": "app-auto（应用任务自动路由）", "context": 200000, "vision": False, "reasoning": True, "tools": True, "note": ""},
    {"slot": "hunyuan-turbos-vision", "label": "HY-Vision-2.0-instruct（混元视觉）", "context": 32000, "vision": True, "reasoning": False, "tools": False, "status": "verified", "note": "纯视觉理解（不思考、不调工具）"},
    {"slot": "venus-vision-llm", "label": "qwen3-vision / venus-vision-llm（视觉+工具）", "context": 32000, "vision": True, "reasoning": False, "tools": True, "status": "verified", "note": "社区称 qwen3-vision；上游响应自报 server:279790"},
    {"slot": "hunyuan-2.0-instruct-20251111", "label": "hunyuan-2.0-instruct-20251111", "context": 200000, "vision": False, "reasoning": True, "tools": False, "note": ""},
    {"slot": "claude-sonnet-4-6", "label": "claude-sonnet-4-6（灰度 · 免费号实测 4130001）", "context": 1000000, "vision": True, "reasoning": True, "tools": True, "status": "gray", "note": "社区 12-23 实测免费号一律 4130001 无效模型 id；仅个别灰度账号可用，失败不影响账号"},
    {"slot": "claude-opus-4-6", "label": "claude-opus-4-6（灰度 · 免费号实测 4130001）", "context": 1000000, "vision": True, "reasoning": True, "tools": True, "status": "gray", "note": "社区 12-23 实测免费号 4130001；仅灰度账号可用"},
    {"slot": "claude-opus-4-6-thinking", "label": "claude-opus-4-6-thinking（灰度 · 免费号实测 4130001）", "context": 1000000, "vision": True, "reasoning": True, "tools": True, "status": "gray", "note": "社区 12-23 实测免费号 4130001；仅灰度账号可用"},
    {"slot": "gpt-5.4", "label": "gpt-5.4（灰度 · 免费号实测 4130001）", "context": 1000000, "vision": True, "reasoning": True, "tools": True, "status": "gray", "note": "社区 12-23 实测免费号 4130001；仅灰度账号可用"},
    {"slot": "kimi-k2.5", "label": "kimi-k2.5（灰度 · 免费号实测 4130001）", "context": 200000, "vision": False, "reasoning": True, "tools": True, "status": "gray", "note": "社区报告部分账号 404/4130001，失败不影响账号"},
    {"slot": "glm-5v-turbo-thinking", "label": "glm-5v-turbo-thinking", "context": 200000, "vision": True, "reasoning": True, "tools": False, "note": "历史槽位"},
    {"slot": "memory-compress", "label": "memory-compress（记忆压缩内部槽位）", "context": 32000, "vision": False, "reasoning": False, "tools": False, "note": "内部压缩槽位"},
]
MODEL_LIST = [m["slot"] for m in MODEL_CATALOG]
if "deepseek-v4.1-flash-official" not in MODEL_LIST:
    MODEL_LIST.append("deepseek-v4.1-flash-official")

MODEL_ALIASES = {str(i): m["slot"] for i, m in enumerate(MODEL_CATALOG[:19])}
MODEL_ALIASES.update({
    "default": "deepseek-v4.1-flash-official",
    "auto": "main-auto",
    "deepseek-v4-flash": "deepseek-v4-flash-official",
    "deepseek-v4": "deepseek-v4-flash-official",
    "deepseek-v4-pro-202606": "deepseek-v4-pro-external",
    "deepseek-v4-1-flash-261017": "deepseek-v4.1-flash-external",
    "deepseek-v4.1-flash-1017": "deepseek-v4.1-flash-external",
    "deepseek-v4.1-flash-1214": "deepseek-v4.1-flash-official",
    "deepseek-v4-flash-1214": "deepseek-v4.1-flash-official",
    "deepseek-v4.1-flash-external-antidowngrade": "deepseek-v4-pro-official",
    "deepseek-v4.1-flash-1017-antidowngrade": "deepseek-v4-pro-official",
    "deepseek-v4-flash-ga-260731": "hy3-preview-agent",
    "deepseek-v4flash-260731": "hy3-preview-agent",
    "hy3": "hy3-preview-agent-real",
    "hy4flash": "hy4-flash",
    "hunyuan-hy4-flash": "hy4-flash",
    "hy4.1": "hy4.1-flash",
    "hy4.1flash": "hy4.1-flash",
    "hunyuan-hy4.1-flash": "hy4.1-flash",
    "hy4-1": "hy4-1-flash",
    "hy4-1flash": "hy4-1-flash",
    "gpt-3.5-turbo": "deepseek-v4.1-flash-external",
    "gpt-4o": "deepseek-v4-pro-external",
})

EVENT_HOOK = None  # 外部注入 fn(text, level="info", **kw)，仅记录本地事件，不发任何网络请求


def emit_event(text, level="info", tag="马维斯", status=0, elapsed_ms=0, detail=""):
    if callable(EVENT_HOOK):
        try:
            EVENT_HOOK(text, level, tag=tag, status=status, elapsed_ms=elapsed_ms, detail=detail)
        except Exception:
            pass

# 官方 qimei36（公开版留空：默认 fresh 模式按需动态申请，本地私有版可自行填入/由登录账号绑定）
DEFAULT_OFFICIAL_QIMEI36 = ""

DEFAULT_CFG = {
    "apiKey": os.environ.get("MARVIS_GW_KEY", ""),
    "qimeiMode": "fresh",   # official=官方码本地2ms直签(零联网申请) / fixed=账号绑定码 / fresh=预热池新码
    "officialQimei36": DEFAULT_OFFICIAL_QIMEI36,
    "firstLineMode": "blocked",
    "firstLineText": FALLBACK_FIRST_LINE,
    "minGapMs": 120,            # 原 1100ms 每请求硬睡 1.1~1.3s；调低至 120ms（可设 0 完全关闭）
    "defaultReasoningEffort": "low",  # 客户端未指定时默认低思考直接出正文（避免长思维链导致正文迟迟不出）
    "prewarm": True,            # 后台预热 TCP/TLS 长连接（只握手不发 HTTP）
    "tcpNoDelay": True,         # 双向 TCP_NODELAY 减少小分片合并延迟
    "switchOnRisk": True,
    "speedCfgVer": 2,
}

_lock = threading.RLock()
_gate_lock = threading.Lock()
_last_up_at = [0.0]
_refresh_locks = {}
_refresh_locks_guard = threading.Lock()


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    try:
        os.chmod(tmp, 0o600)
    except Exception:
        pass
    os.replace(tmp, path)


cfg = {**DEFAULT_CFG, **read_json(CONFIG_FILE, {})}
if cfg.get("speedCfgVer") != 2:
    if int(cfg.get("minGapMs", 1100) or 0) >= 1000:
        cfg["minGapMs"] = 120
    if cfg.get("qimeiMode") == "fresh" and cfg.get("officialQimei36"):
        cfg["qimeiMode"] = "official"
    cfg["speedCfgVer"] = 2
    try:
        write_json(CONFIG_FILE, cfg)
    except Exception:
        pass
accounts = read_json(ACCOUNTS_FILE, {"accounts": []})
if not isinstance(accounts.get("accounts"), list):
    accounts = {"accounts": []}
cooldowns = read_json(COOLDOWN_FILE, {})  # openid -> {until, step, at}
qimei_map = read_json(QIMEI_MAP_FILE, {})  # openid -> qimei36
pending_logins = {}


def save_accounts():
    write_json(ACCOUNTS_FILE, accounts)


_save_debounce = {"timer": None}
_SAVE_LOCK = threading.Lock()


def save_accounts_debounced(delay=2.0):
    """热路径成功状态防抖异步落盘（不阻塞首字返回；账号/登录等关键变更仍走同步 save_accounts）。"""
    with _SAVE_LOCK:
        t = _save_debounce.get("timer")
        if t is not None and t.is_alive():
            return

        def _do():
            try:
                write_json(ACCOUNTS_FILE, accounts)
            except Exception:
                pass

        nt = threading.Timer(delay, _do)
        nt.daemon = True
        _save_debounce["timer"] = nt
        nt.start()


# 成功后 lastOkAt / 清风控冷却一律走防抖异步写盘（正则精准只替换 lastOkAt 紧随的 save_accounts）
import re as _re_mod
mv_src_global = None


# v2.7.6：对外显示名 → 上游真实槽位（2026-12-24 Hy4 flash 升级 Hy4.1 flash，直发新名 4130001）
MODEL_UPSTREAM_SLOT = {
    "hy4.1-flash": "hy4-flash",
    "hy4-1-flash": "hy4-flash",
    "deepseek-v4.1-flash-external-antidowngrade": "deepseek-v4-pro-official",
}

# v2.7.6 模型雷达：2026-12-23~27 社区/官方实测快照（只做静态展示，绝不自动发探测请求）
MODEL_RADAR_UPDATED = "2026-12-27"
MODEL_RADAR_NOTE = "来源：粉丝社区 magpie-marvis（pigman18 0.4.5 / xuanyi883 12-23~25 两账号实测）+ 腾讯云 TokenHub 产品动态 12-24；本网关不自动探测，未知槽位请自行验证。"
MODEL_RADAR = [
    {"slot": "hy4.1-flash", "upstream": "hy4-flash", "label": "混元 Hy4.1 Flash", "status": "verified",
     "source": "腾讯云 12-24 升级公告 + magpie 12-25 实测", "desc": "12-24 由 Hy4 Flash 升级；显示名 hy4.1-flash，上游槽位仍发 hy4-flash（直发新名 4130001）。本网关自动映射。"},
    {"slot": "hy4-flash", "upstream": "hy4-flash", "label": "混元 Hy4 Flash / Hy4.1 Flash 真实槽位", "status": "verified",
     "source": "magpie 12-23 实测 200", "desc": "思考 + 工具 + 看图，1M 上下文，思考档 low/high/max"},
    {"slot": "hy4", "upstream": "hy4", "label": "混元 Hy4", "status": "verified",
     "source": "magpie 12-23 实测 200", "desc": "思考 + 工具 + 看图，1M 上下文"},
    {"slot": "deepseek-v4.1-flash-official", "upstream": "deepseek-v4.1-flash-official", "label": "DeepSeek V4.1 Flash 官方通道", "status": "verified",
     "source": "pigman18 0.4.5 默认 / 12-23 实测", "desc": "优先派遣；思考 + 工具 + 看图，1M"},
    {"slot": "deepseek-v4.1-flash-external", "upstream": "deepseek-v4.1-flash-external", "label": "DeepSeek V4.1 Flash 外部通道", "status": "verified",
     "source": "12-23 两账号实测 200", "desc": "与 official 同模型独立通道；思考 + 工具 + 看图，1M"},
    {"slot": "deepseek-v4-flash-official", "upstream": "deepseek-v4-flash-official", "label": "DeepSeek V4 Flash 官方版（上一代）", "status": "verified",
     "source": "12-23 实测 200", "desc": "上一代 V4 Flash，官方通道原生看图；与 V4.1 Flash 不是同一模型"},
    {"slot": "deepseek-v4-pro-official", "upstream": "deepseek-v4-pro-official", "label": "DeepSeek V4 Pro 官方固定防降级槽位", "status": "verified",
     "source": "12-24 实测响应体=deepseek-v4.1-flash-external", "desc": "固定映射不受账号级改路由影响，可作兜底；别名 deepseek-v4.1-flash-external-antidowngrade"},
    {"slot": "deepseek-v4-flash-volcengine", "upstream": "deepseek-v4-flash-volcengine", "label": "DeepSeek V4 Flash 火山引擎通道", "status": "verified",
     "source": "12-23 实测", "desc": "纯文本（不支持图片），支持思考 + 工具，1M"},
    {"slot": "hunyuan-turbos-vision", "upstream": "hunyuan-turbos-vision", "label": "HY-Vision-2.0-instruct", "status": "verified",
     "source": "12-23 实测", "desc": "纯视觉理解模型，不思考、不调工具，32k"},
    {"slot": "venus-vision-llm", "upstream": "venus-vision-llm", "label": "Qwen3-Vision", "status": "verified",
     "source": "12-23 实测", "desc": "看图 + 工具（不思考），32k；上游响应叫 server:279790"},
    {"slot": "claude-sonnet-4-6", "upstream": "claude-sonnet-4-6", "label": "Claude Sonnet 4.6（灰度已失效）", "status": "gray",
     "source": "12-23 社区实测免费号 4130001", "desc": "免费账号一律 4130001 无效模型 id；仅在灰度账号可用"},
    {"slot": "gpt-5.4", "upstream": "gpt-5.4", "label": "GPT-5.4 / kimi / glm 灰度槽位", "status": "gray",
     "source": "12-23 社区实测 4130001", "desc": "free 账号无权限；保留槽位仅用于探测灰度账号，失败不影响其他模型"},
    {"slot": "hy5 / deepseek-v4.2 等", "upstream": "-", "label": "尚未出现的候选名", "status": "unknown",
     "source": "社区 12-27 尚无实测命中", "desc": "上游注册表加密下发，无法静态读取；上新后由社区实测确认再纳入目录"},
]


def upstream_slot(model):
    """把对外显示槽位映射为上游真实槽位（Hy4.1 Flash → hy4-flash）。"""
    s = resolve_model(model)
    return MODEL_UPSTREAM_SLOT.get(s, s)


def model_radar():
    return {"ok": True, "updatedAt": MODEL_RADAR_UPDATED, "note": MODEL_RADAR_NOTE, "items": MODEL_RADAR,
            "verifiedCount": sum(1 for x in MODEL_RADAR if x["status"] == "verified"),
            "mappings": MODEL_UPSTREAM_SLOT}


def resolve_model(m):
    s = str(m or DEFAULT_MODEL).strip()
    if s.startswith("marvis/"):
        s = s[7:]
    return MODEL_ALIASES.get(s, s)


def mask_openid(s):
    return (s[:4] + "…" + s[-4:]) if s and len(s) > 8 else (s or "")


# ── 冷却梯子（与 pigman18 / try2223 一致：10→20→40→80→120min，保留窗口 2h）──
def risk_cooldown_left(openid):
    rec = cooldowns.get(openid)
    if not rec:
        return 0
    return max(0, int(rec.get("until", 0) - time.time() * 1000))


def note_risk_cooldown(openid):
    now = time.time() * 1000
    prev = cooldowns.get(openid) or {}
    step = 0
    if prev.get("until"):
        if now < prev["until"]:
            return max(0, int(prev["until"] - now))
        until_prev = prev["until"] + 2 * 3600_000
        if now < until_prev:
            step = min(10, int(prev.get("step", 0)) + 1)
    ms = min(10 * 60_000 * (2 ** step), 120 * 60_000)
    cooldowns[openid] = {"until": int(now + ms), "step": step, "at": int(now)}
    write_json(COOLDOWN_FILE, cooldowns)
    return ms


def clear_risk_cooldown(openid):
    if openid in cooldowns:
        cooldowns.pop(openid, None)
        write_json(COOLDOWN_FILE, cooldowns)


# ── 协议头构造 ──────────────────────────────────────────────────
def bus_info_of(*, agent_tag, conversation_id, response_id, scene, model, nonce, openid):
    return (f"marvisAgentTag={agent_tag or 'main'}&marvisConversationID={conversation_id or ''}"
            f"&marvisResponseID={response_id or ''}&marvisScene={scene or 'agent_chat'}"
            f"&model={model or 'main-auto'}&nonce={nonce or ''}&originOpenID={openid or ''}")


def save_qimei_map():
    write_json(QIMEI_MAP_FILE, qimei_map)


def bind_qimei36(openid, qimei):
    q = str(qimei or "").strip().lower()
    if not openid or not (len(q) == 36 and all(c in "0123456789abcdef" for c in q)):
        return False
    qimei_map[openid] = q
    save_qimei_map()
    return True


def unbind_qimei36(openid):
    if openid in qimei_map:
        qimei_map.pop(openid, None)
        save_qimei_map()


def mint_ticket_pair(bus_info, openid):
    """返回 (qimei36, uskey)。优先级：账号绑定码 → 官方可信码(零网络直签) → fresh 预热池新码 → 同步申请兜底。"""
    q = ""
    bound = qimei_map.get(openid, "")
    mode = cfg.get("qimeiMode") or "official"
    official = str(cfg.get("officialQimei36") or "").strip().lower()
    if bound and len(bound) == 36:
        q = bound
    elif mode in ("official", "fixed") and len(official) == 36:
        q = official
    elif mode == "fixed" and str(cfg.get("fixedQimei36") or "").strip():
        q = str(cfg.get("fixedQimei36")).strip().lower()
    else:
        # fresh 模式：优先从后台预热池取「刚申请好且未使用」的码（0 网络等待）
        try:
            item = _QIMEI_WARM_Q.get_nowait()
            q, ts_mint = item[0], item[1]
            if time.time() - ts_mint > 60:
                q = ""  # 存放超 60s 视为不够「刚申请」，丢弃另取
        except Exception:
            q = ""
        if not q:
            last_err = None
            for _ in range(2):
                try:
                    q = generate_qimei36(timeout=10)
                    if q and len(q) == 36:
                        break
                except Exception as e:
                    last_err = e
            if not q:
                if len(official) == 36:
                    q = official
                elif bound:
                    q = bound
                else:
                    raise RuntimeError(f"qimei36 申请失败: {last_err}")
    uskey = mint_uskey(q, bus_info)
    if len(uskey) != 504:
        raise RuntimeError(f"uskey 长度异常: {len(uskey)}")
    return q, uskey


def llm_headers(acct, meta, stream=False):
    nonce = str(uuid4())
    bus = bus_info_of(agent_tag=meta["agentTag"], conversation_id=meta["conversationId"],
                      response_id=meta["responseId"], scene=meta["scene"], model=meta["model"],
                      nonce=nonce, openid=acct["openid"])
    q, uk = mint_ticket_pair(bus, acct["openid"])
    ext = {
        "qimei36": q, "osVersion": "Windows-10-10.0.20348", "guid": acct.get("guid", ""),
        "uskey": uk, "nonce": nonce, "reqScene": 0 if meta["scene"] == "agent_chat" else 1,
        "taskType": "user", "clientVersion": acct.get("clientVersion") or "1.60.3800.870",
        "clientPlatform": "Windows", "clientPlatformVersion": "1.60.3800.108", "isIoa": False,
    }
    return {
        "Accept": "text/event-stream" if stream else "application/json",
        "Accept-Encoding": "identity",
        "Content-Type": "application/json",
        "User-Agent": CLIENT_UA,
        "X-Stainless-Lang": "python",
        "X-Stainless-Package-Version": "2.32.0",
        "X-Stainless-OS": "Windows",
        "X-Stainless-Arch": "other:amd64",
        "X-Stainless-Runtime": "CPython",
        "X-Stainless-Runtime-Version": "3.11.9",
        "X-Stainless-Async": "async:asyncio",
        "X-Stainless-Raw-Response": "true",
        "X-Stainless-Read-Timeout": "600.0",
        "X-Stainless-Retry-Count": "0",
        "Authorization": "Bearer placeholder",
        "Ual-Access-Openid": acct["openid"],
        "Ual-Access-Access-Token": acct["accessToken"],
        "Ual-Access-Login-Type": "6",
        "Ual-Access-Guid": acct.get("guid", ""),
        "Ual-Access-Requestid": meta["responseId"],
        "Marvis-AgentTag": meta["agentTag"],
        "Marvis-Conversation-ID": meta["conversationId"],
        "Marvis-Response-ID": meta["responseId"],
        "Marvis-Scene": meta["scene"],
        "Marvis-Protocol-Version": "1000",
        "X-Device-GUID": acct.get("guid", ""),
        "Ual-Access-MarvisExt": json.dumps(ext, separators=(",", ":"), ensure_ascii=False),
    }


def uuid4():
    import uuid
    return uuid.uuid4()


def business_headers(acct, query_body, method="GET"):
    ts = str(int(time.time() * 1000))
    nonce = str(1000 + random.randint(0, 8999))
    sig = hashlib.md5((query_body + ts + ACCESS_KEY + nonce).encode("utf-8")).hexdigest()
    return {
        "Accept": "*/*",
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": BROWSER_UA,
        "Ual-Access-Businessid": BUSINESS_ID,
        "Ual-Access-Timestamp": ts,
        "Ual-Access-Nonce": nonce,
        "Ual-Access-Signature": sig,
        "Ual-Access-Guid": acct.get("guid", ""),
        "Ual-Access-Access-Token": acct.get("accessToken", ""),
        "Ual-Access-Login-Type": str(acct.get("loginType") or "1"),
        "Ual-Access-Openid": acct.get("openid", ""),
    }


# ── 底层 HTTP（抽出来方便离线 Mock 自测；全部禁环境代理）──
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)

# ---------------- HTTP/1.1 Keep-Alive 连接池（纯标准库 http.client，免每请求 TCP+TLS 握手） ----------------
_POOL_LOCK = threading.Lock()
_POOL_IDLE = {}
_POOL_MAX_IDLE = 8
_POOL_IDLE_TTL = 90.0
_STALE_EXC = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError,
              http.client.RemoteDisconnected, http.client.BadStatusLine, _ssl_mod.SSLEOFError)


def _open_new_conn(host, port, is_ssl, timeout):
    """直连新连接（不走连接池），供 cold/stealth 模式与池耗尽时使用。"""
    if is_ssl:
        class _NodelayHTTPS(http.client.HTTPSConnection):
            def connect(self):
                super().connect()
                try:
                    if cfg.get("tcpNoDelay", True):
                        self.sock.setsockopt(_sock_mod.IPPROTO_TCP, _sock_mod.TCP_NODELAY, 1)
                except Exception:
                    pass
        return _NodelayHTTPS(host, port, timeout=timeout)
    class _NodelayHTTP(http.client.HTTPConnection):
        def connect(self):
            super().connect()
            try:
                if cfg.get("tcpNoDelay", True):
                    self.sock.setsockopt(_sock_mod.IPPROTO_TCP, _sock_mod.TCP_NODELAY, 1)
            except Exception:
                pass
    return _NodelayHTTP(host, port, timeout=timeout)


def _pool_get(key, host, port, is_ssl, timeout):
    now = time.time()
    with _POOL_LOCK:
        lst = _POOL_IDLE.get(key) or []
        while lst:
            conn, ts = lst.pop()
            if now - ts > _POOL_IDLE_TTL:
                try:
                    conn.close()
                except Exception:
                    pass
                continue
            try:
                conn.timeout = timeout
                if conn.sock is not None:
                    conn.sock.settimeout(timeout)
                    if cfg.get("tcpNoDelay", True):
                        conn.sock.setsockopt(_sock_mod.IPPROTO_TCP, _sock_mod.TCP_NODELAY, 1)
            except Exception:
                pass
            return conn, True
    if is_ssl:
        class _NodelayHTTPS(http.client.HTTPSConnection):
            def connect(self):
                super().connect()
                try:
                    if cfg.get("tcpNoDelay", True):
                        self.sock.setsockopt(_sock_mod.IPPROTO_TCP, _sock_mod.TCP_NODELAY, 1)
                except Exception:
                    pass
        conn = _NodelayHTTPS(host, port, timeout=timeout)
    else:
        class _NodelayHTTP(http.client.HTTPConnection):
            def connect(self):
                super().connect()
                try:
                    if cfg.get("tcpNoDelay", True):
                        self.sock.setsockopt(_sock_mod.IPPROTO_TCP, _sock_mod.TCP_NODELAY, 1)
                except Exception:
                    pass
        conn = _NodelayHTTP(host, port, timeout=timeout)
    return conn, False


def _pool_put(key, conn):
    try:
        if getattr(conn, "sock", None) is None:
            return
        with _POOL_LOCK:
            lst = _POOL_IDLE.setdefault(key, [])
            if len(lst) < _POOL_MAX_IDLE:
                lst.append((conn, time.time()))
            else:
                conn.close()
    except Exception:
        try:
            conn.close()
        except Exception:
            pass


class PooledResponse:
    """兼容 urllib 响应接口（status/headers/read/read1/readline/close），读完 EOF 才归还连接池。"""
    def __init__(self, conn, resp, key):
        self._conn = conn
        self._r = resp
        self._key = key
        self._done = False
        self.status = resp.status
        self.code = resp.status
        self.headers = resp.headers

    def _finish(self, reusable):
        if self._done:
            return
        self._done = True
        c = self._conn
        self._conn = None
        if c is None:
            return
        if reusable and self._key is not None and cfg.get("usePool", True):
            _pool_put(self._key, c)
        else:
            try:
                c.close()
            except Exception:
                pass

    def read(self, n=None):
        try:
            data = self._r.read() if (n is None or n < 0) else self._r.read(n)
            if self._r.isclosed() or not data or n is None or n < 0:
                self._finish(not self._r.will_close)
            return data
        except Exception:
            self._finish(False)
            raise

    def read1(self, n=16384):
        try:
            b = self._r.read1(n) if hasattr(self._r, "read1") else self._r.read(n)
            if not b:
                self._finish(not self._r.will_close)
            return b
        except Exception:
            self._finish(False)
            raise

    def readline(self, limit=-1):
        try:
            b = self._r.readline() if (limit is None or limit < 0) else self._r.readline(limit)
            if not b:
                self._finish(not self._r.will_close)
            return b
        except Exception:
            self._finish(False)
            raise

    def close(self):
        if not self._done:
            self._finish(False)


# v2.7 连接模式矩阵（冷直连 / 快直连 / 热直连 / 动态直连 / 涡轮直连 / 隐身直连 / 保温直连）
CONN_MODES = {
    "cold": {"name": "冷直连", "usePool": False, "prewarm": False, "minGapMs": 0, "jitterMs": 0, "maxIdle": 0, "ttl": 5,
             "desc": "每次新建 TCP/TLS，不复用连接；最干净，首字最慢"},
    "fast": {"name": "快直连", "usePool": True, "prewarm": True, "minGapMs": 120, "jitterMs": 0, "maxIdle": 8, "ttl": 90,
             "desc": "HTTP/1.1 Keep-Alive 连接池 + 预热 2 条，120ms 节流（旧默认）"},
    "hot": {"name": "热直连", "usePool": True, "prewarm": True, "minGapMs": 0, "jitterMs": 0, "maxIdle": 8, "ttl": 180,
            "desc": "连接池常驻 + 预热，零节流，首字最快（当前默认）"},
    "dynamic": {"name": "动态直连", "usePool": True, "prewarm": True, "minGapMs": 40, "jitterMs": 0, "maxIdle": 8, "ttl": 120,
                "desc": "守护线程每秒看最近错误率自动在 热直连 ↔ 快直连 间切换：健康就零节流，异常自动加间隔"},
    "turbo": {"name": "涡轮直连", "usePool": True, "prewarm": True, "minGapMs": 0, "jitterMs": 0, "maxIdle": 16, "ttl": 300,
              "desc": "最大 16 空闲连接 + 300s TTL + 零节流，为并发/批量场景榨干上游"},
    "stealth": {"name": "隐身直连", "usePool": False, "prewarm": False, "minGapMs": 250, "jitterMs": 150, "maxIdle": 0, "ttl": 5,
                "desc": "冷连接 + 250ms 基础间隔 + 0~150ms 随机抖动，降频降特征防风控"},
    "warm": {"name": "保温直连", "usePool": True, "prewarm": True, "minGapMs": 30, "jitterMs": 0, "maxIdle": 4, "ttl": 600,
             "desc": "小连接池长时间保温（10 分钟 TTL）+ 低频保活，闲时不断链、随时秒回"},
    "hedge": {"name": "对冲直连（终极速度）", "usePool": True, "prewarm": True, "prewarmCount": 4, "minGapMs": 0, "jitterMs": 0,
              "maxIdle": 16, "ttl": 300,
              "desc": "预热 4 条连接 + 16 条空闲池 + 零节流 + 300s TTL：为单请求首字与并发批量同时榨干上游"},
}


def apply_conn_mode(mode, dynamic_tune=None):
    """切换连接模式（热生效）。dynamic_tune 可覆盖 minGapMs/prewarm/usePool 供动态模式使用。"""
    global _POOL_MAX_IDLE, _POOL_IDLE_TTL
    m = CONN_MODES.get(mode) or CONN_MODES["hot"]
    use_pool = bool(m["usePool"])
    prewarm = bool(m["prewarm"])
    gap = int(m["minGapMs"])
    jitter = int(m["jitterMs"])
    max_idle = int(m["maxIdle"]) or _POOL_MAX_IDLE
    if isinstance(dynamic_tune, dict):
        use_pool = bool(dynamic_tune.get("usePool", use_pool))
        prewarm = bool(dynamic_tune.get("prewarm", prewarm))
        gap = int(dynamic_tune.get("minGapMs", gap))
    cfg["usePool"] = use_pool
    cfg["prewarm"] = prewarm
    cfg["prewarmCount"] = int(m.get("prewarmCount") or 2)
    cfg["minGapMs"] = max(0, gap)
    cfg["jitterMs"] = max(0, jitter)
    cfg["connMode"] = mode
    with _POOL_LOCK:
        _POOL_IDLE_TTL = float(m.get("ttl") or 90)
        if max_idle > 0:
            _POOL_MAX_IDLE = max_idle
    return {"mode": mode, "name": m["name"], "usePool": use_pool, "prewarm": prewarm, "prewarmCount": cfg["prewarmCount"],
            "minGapMs": cfg["minGapMs"], "jitterMs": cfg["jitterMs"], "maxIdle": _POOL_MAX_IDLE, "ttl": _POOL_IDLE_TTL}


def http_request(method, url, headers=None, body_bytes=None, timeout=300):
    """池化直连：复用已握手 TLS 连接；遇到空闲被服务端掐断的陈旧连接自动换全新连接重试一次。"""
    u = urllib.parse.urlsplit(url)
    is_ssl = (u.scheme == "https")
    host = u.hostname
    port = u.port or (443 if is_ssl else 80)
    path = u.path or "/"
    if u.query:
        path += "?" + u.query
    key = (host, port, is_ssl)
    hdrs = {str(k): str(v) for k, v in (headers or {}).items()
            if str(k).lower() not in ("connection", "keep-alive")}
    pool_on = bool(cfg.get("usePool", True))
    hdrs["Connection"] = "keep-alive" if pool_on else "close"
    for attempt in (0, 1):
        if pool_on:
            conn, reused = _pool_get(key, host, port, is_ssl, timeout)
        else:
            conn, reused = _open_new_conn(host, port, is_ssl, timeout), False
        try:
            conn.request(method, path, body=body_bytes, headers=hdrs)
            resp = conn.getresponse()
            return PooledResponse(conn, resp, key if pool_on else None)
        except _STALE_EXC:
            try:
                conn.close()
            except Exception:
                pass
            if attempt == 0:
                continue
            raise
        except Exception:
            try:
                conn.close()
            except Exception:
                pass
            raise


# ---------------- fresh 模式后台 qimei36 预热池 ----------------
import queue as _queue_mod
_QIMEI_WARM_Q = _queue_mod.Queue(maxsize=3)
_QIMEI_WARMER_STARTED = [False]


def _qimei_warmer_loop():
    while True:
        try:
            if (cfg.get("qimeiMode") == "fresh") and _QIMEI_WARM_Q.qsize() < 2:
                q = generate_qimei36(timeout=8)
                if q and len(q) == 36:
                    try:
                        _QIMEI_WARM_Q.put_nowait((q, time.time()))
                    except Exception:
                        pass
                    continue
            time.sleep(2.0)
        except Exception:
            time.sleep(5.0)


def ensure_qimei_warmer():
    if not _QIMEI_WARMER_STARTED[0]:
        _QIMEI_WARMER_STARTED[0] = True
        t = threading.Thread(target=_qimei_warmer_loop, daemon=True)
        t.start()


def prewarm_connections(n=2):
    """后台预建 n 条到马维斯上游的已握手 TCP/TLS 连接放入池内（绝不发送任何 HTTP 请求或聊天消息）。"""
    if not cfg.get("prewarm", True):
        return

    def _do():
        u = urllib.parse.urlsplit(CHAT_URL)
        host, port = u.hostname, u.port or 443
        key = (host, port, True)
        for _ in range(max(0, min(4, n))):
            try:
                with _POOL_LOCK:
                    cur = len(_POOL_IDLE.get(key) or [])
                if cur >= n:
                    break
                conn, _ = _pool_get(key, host, port, True, 20)
                if getattr(conn, "sock", None) is None:
                    conn.connect()
                _pool_put(key, conn)
            except Exception:
                time.sleep(0.5)

    t = threading.Thread(target=_do, daemon=True)
    t.start()


def pool_stats():
    with _POOL_LOCK:
        return {f"{k[0]}:{k[1]}": len(v) for k, v in _POOL_IDLE.items()}


# ── Token 续期（串行）──
class FatalAuthError(RuntimeError):
    pass


def do_refresh(acct):
    body = json.dumps({"userInfo": {"openId": acct["openid"], "refreshToken": acct.get("refreshToken", ""),
                                   "accessToken": acct.get("accessToken", ""), "loginType": "Marvis"}},
                      separators=(",", ":"))
    try:
        r = http_request("POST", BASE + REFRESH_PATH, business_headers(acct, body, "POST"), body.encode("utf-8"), 30)
        raw = r.read().decode("utf-8", errors="replace")
        r.close()
        j = json.loads(raw)
    except urllib.error.HTTPError as he:
        txt = he.read().decode("utf-8", errors="replace")
        he.close()
        try:
            j = json.loads(txt)
        except Exception:
            raise RuntimeError(f"续期 HTTP {he.code}: {txt[:140]}")
        code = int(j.get("code") or he.code)
        err = FatalAuthError(f"续期失败 code={code} {j.get('msg', '')}")
        if code in (-107, -101):
            err.fatal = True
        raise err
    except Exception as e:
        if isinstance(e, RuntimeError):
            raise
        raise RuntimeError(f"续期网络错误: {e}")
    info = j.get("user_info") or j.get("data") or {}
    access = info.get("access_token") or info.get("accessToken") or ""
    code = int(j.get("code") or 0)
    if not access or code != 0:
        err = FatalAuthError(f"续期失败 code={code} {j.get('msg', '')}")
        if code in (-107, -101):
            err.fatal = True
        raise err
    acct["accessToken"] = access
    acct["refreshToken"] = info.get("refresh_token") or info.get("refreshToken") or acct.get("refreshToken", "")
    abs_exp = int(info.get("access_token_expire_time") or 0)
    rel_exp = int(info.get("expires_in") or 0)
    if abs_exp > 0:
        acct["expiresAt"] = abs_exp if abs_exp > 1e12 else abs_exp * 1000
    elif rel_exp > 0:
        acct["expiresAt"] = int(time.time() * 1000) + rel_exp * 1000
    else:
        acct["expiresAt"] = int(time.time() * 1000) + 2 * 3600_000
    acct["needsLogin"] = False
    save_accounts()
    return True


def ensure_fresh_token(acct, force=False):
    if not acct.get("refreshToken"):
        return False
    if not force and acct.get("expiresAt", 0) - time.time() * 1000 > 15 * 60_000:
        return False
    with _refresh_locks_guard:
        lk = _refresh_locks.setdefault(acct["openid"], threading.Lock())
    with lk:
        if not force and acct.get("expiresAt", 0) - time.time() * 1000 > 15 * 60_000:
            return False
        return do_refresh(acct)


# ── 上游对话 + 账号池调度 ───────────────────────────────────────
class GatewayError(Exception):
    def __init__(self, message, status=502, err_type="upstream_error", upstream_code=None):
        super().__init__(message)
        self.status, self.err_type, self.upstream_code = status, err_type, upstream_code


def with_object_type(schema):
    """递归补齐 JSON Schema 里缺失的 type:"object"（对齐社区实测 Marvis 严格校验规则）。"""
    if isinstance(schema, list):
        return [with_object_type(x) for x in schema]
    if isinstance(schema, dict):
        out = {k: with_object_type(v) for k, v in schema.items()}
        if ("properties" in out or "additionalProperties" in out) and "type" not in out:
            out["type"] = "object"
        return out
    return schema


def normalize_tools(tools):
    """马维斯上游严格工具校验（zhuweiyou tool-schema.mjs 实测）：
    - 缺 parameters / 空 {} 必须补成 {"type":"object","properties":{}}，否则 403 非法请求
    - properties 存在但缺 type 的要补 type:"object"
    - description:null 要去掉"""
    if not isinstance(tools, list):
        return tools
    out = []
    for t in tools:
        if not isinstance(t, dict):
            out.append(t)
            continue
        if isinstance(t.get("function"), dict):
            fn = dict(t["function"])
            if not isinstance(fn.get("name"), str) or not fn.get("name"):
                out.append(t)
                continue
            params = fn.get("parameters")
            if not params or (isinstance(params, dict) and not params):
                params = {"type": "object", "properties": {}}
            elif isinstance(params, dict):
                params = with_object_type(params)
                if "type" not in params:
                    params = {**params, "type": "object"}
                if set(params.keys()) <= {"type"}:
                    # 空对象 schema（上游严格要求必须有 properties 字段）
                    params = dict(params, properties={})
            fn["parameters"] = params
            if fn.get("description") is None and "description" in fn:
                fn.pop("description", None)
            nt = dict(t)
            nt["function"] = fn
            out.append(nt)
        else:
            out.append(t)
    return out


def _as_arg_str(v):
    if isinstance(v, str):
        return v
    if v is None:
        return "{}"
    try:
        return json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        return "{}"


def _flatten_text_parts(content, only_if_text=False):
    """把 OpenAI 数组型 content 转成字符串：system/tool 严格上游通常只认 string；
    若 only_if_text=True 且含图片等非文本块则原样保留数组。"""
    if not isinstance(content, list):
        return content
    parts = []
    has_nontext = False
    for blk in content:
        if isinstance(blk, dict):
            if isinstance(blk.get("text"), str):
                parts.append(blk["text"])
            elif blk.get("type") in ("image_url", "image", "input_image"):
                has_nontext = True
                break
            else:
                parts.append(json.dumps(blk, ensure_ascii=False, separators=(",", ":")))
        elif blk is not None:
            parts.append(str(blk))
    if has_nontext:
        return content if only_if_text else json.dumps(content, ensure_ascii=False, separators=(",", ":"))
    return "\n".join(parts)


def sanitize_messages_for_upstream(messages):
    """多轮/工具调用消息规范化，避免上游严格校验拒收：
    - developer → system
    - system / tool 的数组型 content 扁平化成字符串（严格上游只认 string）
    - assistant 仅文本的数组 content 也扁平化（含图片时保留多模态数组）
    - 剥离历史消息里回传的 reasoning_content / reasoning / thinking 字段
    - assistant.tool_calls 的 function.arguments 必须是字符串（客户端回传成对象时转 JSON 字符串）
    - tool 消息补 tool_call_id（若客户端用 id / call_id 字段）
    - 移除会干扰严格上游的额外字段"""
    if not isinstance(messages, list):
        return messages
    out = []
    for m in messages:
        if not isinstance(m, dict):
            out.append(m)
            continue
        nm = dict(m)
        role = nm.get("role")
        if role == "developer":
            nm["role"] = role = "system"
        for k in ("refusal", "audio", "annotations", "parsed", "reasoning_content", "reasoning", "thinking"):
            nm.pop(k, None)
        if role == "assistant" and isinstance(nm.get("tool_calls"), list):
            tcs = []
            for tc in nm["tool_calls"]:
                if not isinstance(tc, dict):
                    continue
                ntc = dict(tc)
                ntc.setdefault("type", "function")
                if not ntc.get("id"):
                    ntc["id"] = "call_" + os.urandom(6).hex()
                fn = dict(ntc.get("function") or {})
                fn["name"] = str(fn.get("name") or "")
                fn["arguments"] = _as_arg_str(fn.get("arguments"))
                ntc["function"] = fn
                tcs.append(ntc)
            nm["tool_calls"] = tcs
        if role == "tool":
            if not nm.get("tool_call_id"):
                nm["tool_call_id"] = str(nm.get("id") or nm.get("call_id") or "")
            nm.pop("id", None)
            nm.pop("call_id", None)
            if not isinstance(nm.get("name"), str):
                nm.pop("name", None)
            c = nm.get("content")
            if c is None:
                nm["content"] = ""
            else:
                nm["content"] = _flatten_text_parts(c)
        elif role == "system":
            if isinstance(nm.get("content"), list):
                nm["content"] = _flatten_text_parts(nm["content"])
        elif role == "assistant" and isinstance(nm.get("content"), list):
            nm["content"] = _flatten_text_parts(nm["content"], only_if_text=True)
        out.append(nm)
    return out


def normalize_params(body_obj):
    """马维斯上游参数准入清洗（zhuweiyou params.mjs 实测规则）：
    - 严禁 stream_options：上游见到直接回 403 4100404 风控（OpenAI SDK/Codex 默认会带）
    - role developer 必须转 system（否则 400 code 3000101 invalid parameter）
    - max_completion_tokens 合并进 max_tokens 并删除；驼峰 reasoningEffort 转 reasoning_effort
    - reasoning_effort 只认 low/high/max（medium 映射 high；off/none 删除）
    - instructions 合并为 system 消息（Responses 风格字段不能直传 Chat 网关）
    - 多轮工具调用消息严格规范化
    """
    b = json.loads(json.dumps(body_obj, ensure_ascii=False))
    if isinstance(b.get("messages"), list):
        b["messages"] = sanitize_messages_for_upstream(b["messages"])
    if "max_completion_tokens" in b:
        if b.get("max_tokens") is None and b.get("max_completion_tokens") is not None:
            b["max_tokens"] = b["max_completion_tokens"]
        b.pop("max_completion_tokens", None)
    if "reasoningEffort" in b:
        if b.get("reasoning_effort") is None and b.get("reasoningEffort") is not None:
            b["reasoning_effort"] = b["reasoningEffort"]
        b.pop("reasoningEffort", None)
    re_val = str(b.get("reasoning_effort") or "").strip().lower()
    if re_val in ("off", "none", ""):
        b.pop("reasoning_effort", None)
    elif re_val == "medium":
        b["reasoning_effort"] = "high"
    elif re_val in ("low", "high", "max"):
        b["reasoning_effort"] = re_val
    elif re_val:
        b.pop("reasoning_effort", None)
    b.pop("stream_options", None)
    for k in ("metadata", "store", "include", "prompt_cache_key"):
        b.pop(k, None)
    ins = b.pop("instructions", None)
    if isinstance(ins, str) and ins.strip():
        b["messages"] = [{"role": "system", "content": ins.strip()}] + list(b.get("messages") or [])
    return b


def normalize_images_basic(messages):
    """把 Anthropic image block / 裸 base64 图片归一成 OpenAI data:image 形态；纯文本与标准 image_url 不动。"""
    if not isinstance(messages, list):
        return messages
    import base64 as _b64
    out = []
    for m in messages:
        if not isinstance(m, dict) or not isinstance(m.get("content"), list):
            out.append(m)
            continue
        blocks = []
        changed = False
        for blk in m["content"]:
            if isinstance(blk, dict) and blk.get("type") == "image" and isinstance(blk.get("source"), dict):
                src = blk["source"]
                data = src.get("data") or ""
                mt = src.get("media_type") or "image/png"
                blocks.append({"type": "image_url", "image_url": {"url": f"data:{mt};base64,{data}"}})
                changed = True
            elif isinstance(blk, dict) and blk.get("type") == "image_url":
                iu = blk.get("image_url")
                url = iu.get("url") if isinstance(iu, dict) else (iu if isinstance(iu, str) else "")
                if isinstance(url, str) and len(url) > 80 and not url.startswith(("http://", "https://", "data:")):
                    blocks.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + url}})
                    changed = True
                else:
                    blocks.append(blk)
            else:
                blocks.append(blk)
        nm = dict(m)
        nm["content"] = blocks
        out.append(nm)
    return out


def with_first_line(body, text):
    """替换首行身份句；支持 str 与多模态 list 文本块；若无 system 消息则插入官方首行。"""
    if not isinstance(body, dict) or not text:
        return body
    msgs = body.get("messages")
    if not isinstance(msgs, list):
        msgs = []
    out = []
    touched = False
    for m in msgs:
        if not touched and isinstance(m, dict) and m.get("role") in ("system", "developer"):
            c = m.get("content")
            if isinstance(c, str):
                lines = c.split("\n")
                first = lines[0] if lines else ""
                if first.strip() != text.strip():
                    nm = dict(m)
                    rest = "\n".join(lines[1:]).strip()
                    nm["content"] = text + ("\n\n" + rest if rest else "")
                    out.append(nm)
                    touched = True
                    continue
            elif isinstance(c, list):
                bi = next((i for i, b in enumerate(c) if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)), None)
                if bi is not None:
                    t0 = c[bi]["text"]
                    if t0.split("\n", 1)[0].strip() != text.strip():
                        tlines = t0.split("\n")
                        trest = "\n".join(tlines[1:]).strip()
                        new_blocks = list(c)
                        nb = dict(c[bi])
                        nb["text"] = text + ("\n\n" + trest if trest else "")
                        new_blocks[bi] = nb
                        nm = dict(m)
                        nm["content"] = new_blocks
                        out.append(nm)
                        touched = True
                        continue
        out.append(m)
    if not touched:
        # 无 system 消息时主动插入官方首行（避免缺首行被风控或内容过滤）
        out = [{"role": "system", "content": text}] + out
        touched = True
    return {**body, "messages": out} if touched else body


def send_one_upstream(acct, body_obj, stream, extra_headers=None):
    rid = secrets.token_hex(16)
    meta = {"scene": "agent_chat", "agentTag": "main", "conversationId": "conv_" + rid,
            "responseId": "resp_" + rid, "model": body_obj["model"]}
    headers = llm_headers(acct, meta, stream=stream)
    if extra_headers:
        # 保护签名与身份头不被指纹伪装覆盖，其余自定义头允许附加
        low = {k.lower(): k for k in headers}
        for k, v in extra_headers.items():
            kl = str(k).lower()
            if kl in low or kl.startswith("ual-access-") or kl.startswith("marvis-") or kl in ("authorization", "user-agent", "content-type"):
                continue
            headers[str(k)] = str(v)
    payload = dict(body_obj)
    payload["stream"] = bool(stream)
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    gap_ms = max(0, int(cfg.get("minGapMs", 120) or 0))
    if gap_ms > 0:
        # 无锁预约时间片：计算并占用下一个发车槽位后立刻释放锁，只在锁外等待自己的时间片。
        # 这样并发请求按间隔依次发出，但不会互相阻塞在全局锁上（旧实现在锁内 sleep）。
        with _gate_lock:
            now = time.time()
            slot = max(now, _last_up_at[0] + gap_ms / 1000.0)
            _last_up_at[0] = slot
        wait = slot - time.time()
        if wait > 0:
            time.sleep(wait)
    jit = max(0, int(cfg.get("jitterMs", 0) or 0))
    if jit > 0:
        time.sleep(random.uniform(0, jit) / 1000.0)

    return http_request("POST", CHAT_URL, headers, raw, timeout=300)


def chat_with_pool(input_body, stream, extra_headers=None, skip_effort_default=False):
    # 协议准入规范化（默认执行：去掉会触发 4100404 的 stream_options 等；非提示词改包）
    body = normalize_params(input_body)
    if not skip_effort_default and not body.get("reasoning_effort"):
        _de = cfg.get("defaultReasoningEffort", "low")
        if _de:
            body = dict(body)
            body["reasoning_effort"] = _de
    body["messages"] = normalize_images_basic(body.get("messages"))
    model = resolve_model(body.get("model"))
    body["model"] = MODEL_UPSTREAM_SLOT.get(model, model)
    if isinstance(body.get("tools"), list):
        body["tools"] = normalize_tools(body["tools"])
    rewritten = False
    if cfg.get("firstLineMode") == "always":
        body = with_first_line(body, cfg.get("firstLineText"))
        rewritten = True

    with _lock:
        accts = [a for a in accounts["accounts"]
                 if not a.get("disabled") and not a.get("needsLogin")
                 and risk_cooldown_left(a["openid"]) <= 0 and a.get("cooldownUntil", 0) <= time.time() * 1000]
    preferred = cfg.get("activeOpenid") or ""
    if preferred:
        accts.sort(key=lambda a: 0 if a.get("openid") == preferred else 1)
    if not accts:
        if not accounts["accounts"]:
            raise GatewayError("还没有添加任何马维斯账号。请点「QQ 登录 / 微信登录」扫码，或用「鱼登录」App 复制凭证粘贴导入。", 503, "no_account")
        reasons = []
        now_ms = time.time() * 1000
        for a in accounts["accounts"]:
            cool = max(risk_cooldown_left(a["openid"]), int(a.get("cooldownUntil", 0) - now_ms))
            if a.get("disabled"):
                reasons.append(mask_openid(a["openid"]) + ":已停用")
            elif a.get("needsLogin"):
                reasons.append(mask_openid(a["openid"]) + ":需重登")
            elif cool > 0:
                reasons.append(mask_openid(a["openid"]) + f":冷却剩余{max(1, round(cool/60000))}分钟")
        raise GatewayError("池内账号暂不可用（" + "；".join(reasons[:4]) + "）。请等冷却结束或重新扫码。", 429, "pool_busy")

    max_accts = min(len(accts), 3) if cfg.get("switchOnRisk") else 1
    last_err = None

    for ai in range(max_accts):
        acct = accts[ai]
        tried401 = False
        tried_line = False
        while True:
            try:
                ensure_fresh_token(acct)
            except Exception as e:
                last_err = GatewayError(f"自动续期失败：{str(e)[:200]}。请重新扫码登录该账号（或用鱼登录复制新凭证粘贴）。",
                                        401, "sign_in_expired", 4100403)
                if getattr(e, "fatal", False):
                    acct["needsLogin"] = True
                    save_accounts()
                    emit_event(f"{mask_openid(acct['openid'])} 登录态刷新失败（{str(e)[:120]}），标记需重新登录", "warn", status=401)
                    break
                break

            _up_t0 = time.time()
            try:
                resp = send_one_upstream(acct, body, stream, extra_headers=extra_headers)
            except urllib.error.HTTPError as he:
                err_bytes = he.read()
                he.close()
                status, txt = he.code, err_bytes.decode("utf-8", errors="replace")
            except Exception as e:
                msg = str(e)
                if "qimei36" in msg:
                    last_err = GatewayError(f"设备指纹(qimei36)申请失败：{msg}。可到「设置 → 防风控」切换 qimei 模式或粘贴鱼登录的 qimei36 绑定。", 503, "header_unavailable")
                    emit_event(msg, "error", tag="指纹", status=503)
                else:
                    last_err = GatewayError(f"上游连接失败: {msg}", 502, "network_error")
                    emit_event(f"{mask_openid(acct['openid'])} 连接上游失败：{msg}", "error", status=502)
                break
            else:
                if 200 <= resp.status < 300:
                    if not stream:
                        # 非流式先读出来检查是否 200 包错误码（4100404/4100403/4130001 等）
                        raw_body = resp.read()
                        try:
                            resp.close()
                        except Exception:
                            pass
                        btxt = raw_body.decode("utf-8", errors="replace")
                        bcode = None
                        try:
                            bj = json.loads(btxt)
                            bcode = bj.get("code") if isinstance(bj, dict) else None
                            if isinstance(bcode, int) and bcode not in (0, 200) and "choices" not in bj:
                                status, txt, code = 200, btxt, bcode
                                # 落入下方统一错误处理
                                resp = None
                            else:
                                # 正常 JSON：包装成可直接消费的对象返回
                                class _MemResp:
                                    def __init__(self, data, status=200):
                                        self.status = status
                                        self.headers = {"Content-Type": "application/json"}
                                        self._d = data
                                    def read(self, n=None):
                                        if n is None:
                                            d, self._d = self._d, b""
                                            return d
                                        d, self._d = self._d[:n], self._d[n:]
                                        return d
                                    def close(self):
                                        pass
                                clear_risk_cooldown(acct["openid"])
                                acct["cooldownUntil"] = 0
                                acct["lastOkAt"] = int(time.time() * 1000)
                                save_accounts_debounced()
                                emit_event(f"{model} 上游已接通（{mask_openid(acct['openid'])}）", "info", tag="请求",
                                           status=200, elapsed_ms=int((time.time() - _up_t0) * 1000), detail=f"canon_model={model}")
                                return _MemResp(raw_body, 200), model, acct
                        except ValueError:
                            pass
                        if resp is not None and code is None:
                            # 非 JSON 响应原样包装返回
                            class _RawMemResp:
                                def __init__(self, data):
                                    self.status = 200
                                    self.headers = {"Content-Type": "application/json"}
                                    self._d = data
                                def read(self, n=None):
                                    d, self._d = self._d, b""
                                    return d
                                def close(self):
                                    pass
                            clear_risk_cooldown(acct["openid"])
                            acct["cooldownUntil"] = 0
                            acct["lastOkAt"] = int(time.time() * 1000)
                            save_accounts_debounced()
                            return _RawMemResp(raw_body), model, acct
                    else:
                        clear_risk_cooldown(acct["openid"])
                        acct["cooldownUntil"] = 0
                        acct["lastOkAt"] = int(time.time() * 1000)
                        save_accounts_debounced()
                        emit_event(f"{model} 上游流式已接通（{mask_openid(acct['openid'])}）", "info", tag="流式",
                                   status=200, elapsed_ms=int((time.time() - _up_t0) * 1000), detail=f"canon_model={model}")
                        return resp, model, acct
                else:
                    status = resp.status
                    txt = resp.read().decode("utf-8", errors="replace")
                    resp.close()

            code = None
            try:
                bj = json.loads(txt)
                if isinstance(bj, dict):
                    code = bj.get("code") or (bj.get("error") or {}).get("code")
                    code = int(code) if code is not None and str(code).lstrip("-").isdigit() else None
            except Exception:
                pass

            # 模型级权限/槽位不存在：404 原样抛给客户端，绝不冷却或误标账号失效、不浪费重试
            if code == 4130001 or status == 404 or "无效模型" in txt or "模型不存在" in txt or "model_not_found" in txt.lower():
                last_err = GatewayError(f"模型 {model} 在当前账号不可用（{code or status}：模型权限或灰度槽位未开放）。账号本身正常，请换其他模型槽位。",
                                        404, "model_unavailable", code or 4130001)
                emit_event(f"模型 {model} 不可用（{code or status}）——账号保持健康，请换槽位", "warn", tag="模型", status=404)
                raise last_err

            last_err = GatewayError(txt[:350] or f"HTTP {status}", status, "upstream_error", code)

            # 4100404 设备/指纹/出口风控：本号进入冷却梯子并切下一个号（新号会配新 qimei36）
            if code == 4100404 or (status == 403 and "风控" in txt):
                ms = note_risk_cooldown(acct["openid"])
                acct["cooldownUntil"] = int(time.time() * 1000) + ms
                save_accounts()
                # 若本号用的是绑定 qimei 且报风控，解绑坏指纹让后续 fresh 申请新码
                if acct["openid"] in qimei_map:
                    unbind_qimei36(acct["openid"])
                    emit_event("已解绑该账号触发风控的固定 qimei36，下次将用 fresh 新码", "warn", tag="指纹", status=403)
                emit_event(f"{mask_openid(acct['openid'])} 触发 4100404 设备/出口风控 → 冷却 {round(ms / 60000)} 分钟并切号", "warn", status=403, detail=txt[:600])
                last_err = GatewayError(f"上游设备指纹/出口风控拦截 (4100404)，非登录失效。已冷却该号 {round(ms/60000)} 分钟" +
                                        (f"，自动换其他账号重试。" if ai + 1 < max_accts else "；请等待冷却结束、换 qimei 模式或点「换设备码」。"), 403, "risk_blocked", 4100404)
                break

            # 401 / 4100403 登录态过期：强制 refresh 重试一次
            if status == 401 or code == 4100403 or "登录态过期" in txt:
                if not tried401 and acct.get("refreshToken"):
                    tried401 = True
                    emit_event(f"{mask_openid(acct['openid'])} 登录态过期（{code or status}），自动续期后重试", "warn", status=401)
                    try:
                        ensure_fresh_token(acct, force=True)
                        continue
                    except Exception as re_e:
                        emit_event(f"自动续期失败：{re_e}", "warn", tag="账号", status=401)
                acct["needsLogin"] = True
                save_accounts()
                last_err = GatewayError("登录态已失效且自动续期失败，请重新扫码登录该账号（或粘贴鱼登录新凭证）。", 401, "sign_in_expired", 4100403)
                emit_event(f"{mask_openid(acct['openid'])} 登录态已失效，请重新登录", "error", status=401)
                break

            # 429 / 额度不足：短冷却切号
            if status == 429 or code == 3000001 or status == 402:
                acct["cooldownUntil"] = int(time.time() * 1000) + 45_000
                save_accounts()
                emit_event(f"{mask_openid(acct['openid'])} 触发限流/额度不足（{status}），冷却 45 秒并切号", "warn", status=429)
                break

            # 403 内容过滤 / 4100406 非法请求：换官方首行重发一次（每次循环都重新签 uskey）
            if (status == 403 or code == 4100406) and not tried_line and cfg.get("firstLineMode") != "off" and not rewritten:
                nxt = with_first_line(body, cfg.get("firstLineText"))
                nxt["model"] = model
                tried_line = True
                rewritten = True
                body = nxt
                emit_event("system 首行内容过滤（4100406/403），换官方首行并重新出票重发一次", "warn", status=403)
                continue

            emit_event(f"{model} 上游返回 HTTP {status}（code={code}）：{txt[:160]}", "error", status=status or 502)
            break

        if last_err and last_err.status in (403, 400, 404) and last_err.upstream_code not in (4100404,):
            break  # 非账号类错误（内容过滤/参数错误）不盲目切号放大请求

    if last_err:
        raise last_err
    raise GatewayError("上游请求失败", 502)


# ── 登录与账号池管理 ─────────────────────────────────────────────
def authorize_url(login_type, guid):
    if login_type == "WX":
        q = urllib.parse.urlencode({"appid": WX_APP_ID, "redirect_uri": REDIRECT_BASE + "?login_type=WX",
                                    "response_type": "code", "scope": "snsapi_login", "state": guid})
        return f"https://open.weixin.qq.com/connect/qrconnect?{q}"
    q = urllib.parse.urlencode({"which": "Login", "display": "pc", "response_type": "code",
                                "client_id": QQ_APP_ID, "redirect_uri": REDIRECT_BASE + "?login_type=QC",
                                "state": str(random.random() * 100)})
    return f"https://graph.qq.com/oauth2.0/authorize?{q}"


def extract_code(text):
    s = (text or "").strip()
    if not s:
        return None
    try:
        u = urllib.parse.urlparse(s)
        q = urllib.parse.parse_qs(u.query)
        if q.get("code"):
            return q["code"][0]
    except Exception:
        pass
    m = re.search(r"(?:^|[?&])code=([^&\s]+)", s)
    if m:
        return urllib.parse.unquote(m.group(1))
    if s.startswith("{"):
        try:
            j = json.loads(s)
            c = (j.get("user_info") or j.get("data") or j).get("code")
            if isinstance(c, str) and len(c) > 4:
                return c
        except Exception:
            pass
    return s if re.fullmatch(r"[A-Za-z0-9_-]{8,}", s) else None


def state_of(text):
    try:
        return (urllib.parse.parse_qs(urllib.parse.urlparse(text).query).get("state") or [""])[0]
    except Exception:
        m = re.search(r"[?&]state=([^&\s#]+)", text or "")
        return m.group(1) if m else ""


def exchange_code(code, login_type, guid, state=""):
    if not code:
        raise RuntimeError("换取登录态失败：没有授权码（回调地址里取不到 code=）。请用内置一键扫码自动登录。")
    if not guid:
        raise RuntimeError("换取登录态失败：缺少设备 guid（服务端会报 -109）。")
    params = {"login_type": login_type, "code": code}
    if state:
        params["state"] = str(state)
    url = REDIRECT_BASE + "?" + urllib.parse.urlencode(params)
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "User-Agent": BROWSER_UA,
        "Ual-Access-Guid": str(guid),
    }
    try:
        r = http_request("GET", url, headers, None, 30)
        status = r.status
        raw_headers = r.headers
        text = r.read().decode("utf-8", errors="replace")
        r.close()
    except urllib.error.HTTPError as he:
        status = he.code
        raw_headers = he.headers
        text = he.read().decode("utf-8", errors="replace")
        he.close()

    jar = {}
    try:
        set_cookies = raw_headers.get_all("Set-Cookie") or []
    except Exception:
        set_cookies = [raw_headers.get("Set-Cookie")] if raw_headers.get("Set-Cookie") else []
    for sc in set_cookies:
        pair = str(sc).split(";")[0]
        if "=" in pair:
            k, v = pair.split("=", 1)
            k, v = k.strip(), v.strip()
            if k not in jar:  # 同名 cookie 保留第一个（对齐 login.mjs）
                jar[k] = v
    # 大小写不敏感查找
    jar_low = {k.lower(): v for k, v in jar.items()}

    at = jar_low.get("accesstoken") or jar_low.get("access_token")
    oid = jar_low.get("openid")
    if at and oid:
        lt_raw = str(jar_low.get("logintype") or login_type).upper()
        lt = "2" if (lt_raw in ("2", "WX", "WXAPP")) else "1"
        nick = jar_low.get("nickname", "")
        try:
            nick = urllib.parse.unquote(nick)
        except Exception:
            pass
        abs_exp = jar_low.get("access_token_expire_time", "")
        # access_token 寿命实测约 2 小时；拿不到绝对时间时兜底 2 小时（不再按 30 天误判）
        expires_at = int(abs_exp) * (1 if int(abs_exp) > 1e12 else 1000) if abs_exp.isdigit() else (
            int(time.time() * 1000) + 2 * 3600_000)
        return {"openid": oid, "accessToken": at, "refreshToken": jar_low.get("refreshtoken", ""),
                "nickname": nick, "loginType": lt, "expiresAt": expires_at, "guid": guid}

    if status >= 300 and status < 400:
        loc = raw_headers.get("Location") or ""
        raise RuntimeError(f"登录失败：服务端返回 {status} 跳转但未下发登录 Cookie（Location={loc[:80] or '空'}）。可能是风控页或 code 已被消费，请改用内置一键扫码或鱼登录 JSON。")

    # 抠第一个 { 到最后一个 } 解析 JSON（兼容 HTML 包裹的 JSON）
    a, b = text.find("{"), text.rfind("}")
    if a >= 0 and b > a:
        try:
            j = json.loads(text[a:b + 1])
            info = j.get("user_info") or j.get("data") or j
            at2 = info.get("access_token") or info.get("accessToken")
            oid2 = info.get("openid") or info.get("openId") or info.get("open_id")
            biz = int(j.get("code") or 0)
            if at2 and oid2 and biz == 0:
                lt = "2" if login_type == "WX" else "1"
                abs_e = int(info.get("access_token_expire_time") or 0)
                rel_e = int(info.get("expires_in") or 0)
                if abs_e > 0:
                    exp = abs_e if abs_e > 1e12 else abs_e * 1000
                elif rel_e > 0:
                    exp = int(time.time() * 1000) + rel_e * 1000
                else:
                    exp = int(time.time() * 1000) + 2 * 3600_000
                return {"openid": str(oid2), "accessToken": str(at2), "refreshToken": info.get("refresh_token") or info.get("refreshToken") or "",
                        "nickname": info.get("nick_name", ""), "loginType": lt, "expiresAt": exp, "guid": guid}
            if biz in (-109, -107):
                msg = ("参数检查未通过(-109)：通常缺 guid 或 login_type 不对。" if biz == -109
                       else "授权码无效/过期/已被浏览器消费(-107)：请改用本页「一键扫码自动登录」（后端直接换票不经过浏览器消耗 code），或粘贴鱼登录 App 复制的 JSON 凭证。")
                raise RuntimeError(msg + f"（上游 msg: {str(j.get('msg', ''))[:80]}）")
            raise RuntimeError(f"登录失败 code={biz}: {str(j.get('msg', ''))[:120]}")
        except json.JSONDecodeError:
            pass
    raise RuntimeError(f"换取登录态失败 HTTP {status}（非 302 Cookie 也非 JSON）：{text[:120]}。建议用一键扫码或鱼登录 App。")


def upsert_account(raw, fixed_guid=None):
    with _lock:
        a = next((x for x in accounts["accounts"] if x["openid"] == str(raw["openid"])), None)
        if not a:
            a = {"id": secrets.token_hex(6), "cooldownUntil": 0, "disabled": False, "needsLogin": False,
                 "createdAt": int(time.time() * 1000)}
            accounts["accounts"].append(a)
        a.update(raw)
        a["accessToken"] = raw["accessToken"]
        if raw.get("refreshToken"):
            a["refreshToken"] = raw["refreshToken"]
        a["guid"] = raw.get("guid") or fixed_guid or a.get("guid") or secrets.token_hex(16)
        a["expiresAt"] = raw.get("expiresAt") or a.get("expiresAt") or int(time.time() * 1000) + 30 * 86400_000
        a["needsLogin"] = False
        a["disabled"] = False
        a["cooldownUntil"] = 0
        save_accounts()
        clear_risk_cooldown(a["openid"])
        return a


def public_account(a):
    cool = risk_cooldown_left(a["openid"])
    return {
        "id": a["id"], "nickname": a.get("nickname", ""),
        "openidMasked": mask_openid(a["openid"]), "openidTail": a["openid"][-6:],
        "loginType": a.get("loginType", "1"), "guid": a.get("guid", ""), "expiresAt": a.get("expiresAt", 0),
        "hasRefreshToken": bool(a.get("refreshToken")), "disabled": bool(a.get("disabled")),
        "needsLogin": bool(a.get("needsLogin")), "riskCooldownMs": cool,
        "shortCooldownMs": max(0, int(a.get("cooldownUntil", 0) - time.time() * 1000)),
        "fixedQimei36": qimei_map.get(a["openid"], ""), "lastOkAt": a.get("lastOkAt", 0),
    }


def mask_model_stream_lines(byte_iter, model):
    """逐行替换上游 model 字段回显为请求的模型名。"""
    buf = b""
    for chunk in byte_iter:
        buf += chunk
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            yield patch_line(line + b"\n", model)
    if buf:
        yield patch_line(buf, model)


def patch_line(line, model):
    return re.sub(rb'"model"\s*:\s*"(?:default|hy3|hy4-flash|deepseek-v4\.1-flash-external|deepseek-v4\.1-flash-official)"',
                  lambda _: b'"model":' + json.dumps(model).encode(), line)


# ── HTTP 服务 ───────────────────────────────────────────────────
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send_json(self, status, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _read_body(self, limit=60 * 1024 * 1024):
        length = int(self.headers.get("Content-Length") or 0)
        if length > limit:
            raise ValueError("请求体过大")
        return self.rfile.read(length) if length else b""

    def _auth_ok(self, query):
        key = cfg.get("apiKey") or ""
        if not key:
            return True
        qs = urllib.parse.parse_qs(query)
        supplied = (qs.get("key") or [""])[0] or self.headers.get("X-Api-Key") or ""
        auth = self.headers.get("Authorization") or ""
        if auth.lower().startswith("bearer "):
            supplied = supplied or auth[7:].strip()
        return supplied == key

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        p = u.path.rstrip("/") or "/"
        if p in ("/", "/admin"):
            data = open(os.path.join(ROOT, "index.html"), "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if p == "/qrcode.js":
            data = open(os.path.join(ROOT, "qrcode.js"), "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if p == "/v1/models":
            if not self._auth_ok(u.query):
                return self._send_json(401, {"error": {"message": "Invalid API key", "type": "invalid_request_error"}})
            return self._send_json(200, {"object": "list", "data": [{"id": m, "object": "model", "created": 1730000000, "owned_by": "marvis"} for m in MODEL_LIST]})
        if p == "/admin/api/state":
            if not self._auth_ok(u.query):
                return self._send_json(401, {"ok": False, "error": "需要 API 密钥（URL 加 ?key=...）"})
            return self._send_json(200, {
                "ok": True, "config": cfg, "apiBase": f"http://127.0.0.1:{self.server.server_port}/v1",
                "port": self.server.server_port, "models": [{"id": m} for m in MODEL_LIST],
                "accounts": [public_account(a) for a in accounts["accounts"]],
            })
        self._send_json(404, {"error": {"message": "not found"}})

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        p = u.path.rstrip("/")
        try:
            raw = self._read_body()
            body = json.loads(raw.decode("utf-8")) if raw else {}
            if p in ("/v1/chat/completions", "/chat/completions"):
                if not self._auth_ok(u.query):
                    return self._send_json(401, {"error": {"message": "Invalid API key"}})
                stream = bool(body.get("stream"))
                try:
                    resp, model, _ = chat_with_pool(body, stream)
                except GatewayError as e:
                    return self._send_json(e.status, {"error": {"message": str(e), "type": e.err_type, "code": e.upstream_code or e.status}})
                if stream:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.close_connection = True
                    try:
                        for line in mask_model_stream_lines(lambda: iter(lambda: resp.read(4096), b""), model):
                            self.wfile.write(line)
                            self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    finally:
                        resp.close()  # 客户端断开立即关闭上游连接，不留僵尸流
                    return
                data = resp.read()
                resp.close()
                try:
                    j = json.loads(data.decode("utf-8"))
                    j["model"] = model
                    data = json.dumps(j, ensure_ascii=False).encode("utf-8")
                except Exception:
                    pass
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if not p.startswith("/admin/api/") or not self._auth_ok(u.query):
                return self._send_json(404 if not p.startswith("/admin/api/") else 401, {"ok": False, "error": "not found / unauthorized"})

            if p == "/admin/api/login/start":
                lt = "WX" if body.get("loginType") == "WX" else "QC"
                guid = secrets.token_hex(16)
                sid = secrets.token_hex(8)
                pending_logins[sid] = {"loginType": lt, "guid": guid, "createdAt": time.time()}
                for k, v in list(pending_logins.items()):
                    if time.time() - v["createdAt"] > 900:
                        pending_logins.pop(k, None)
                return self._send_json(200, {"ok": True, "sessionId": sid, "loginType": lt, "guid": guid, "authUrl": authorize_url(lt, guid)})

            if p == "/admin/api/login/complete":
                sess = pending_logins.get(str(body.get("sessionId") or ""))
                if not sess:
                    return self._send_json(400, {"ok": False, "error": "登录会话不存在或已过期，请重新点「开始登录」"})
                inp = str(body.get("input") or "").strip()
                if inp.startswith("{"):
                    try:
                        j = json.loads(inp)
                        info = j.get("user_info") or j.get("data") or j
                        at = info.get("access_token") or info.get("accessToken")
                        oid = info.get("openid") or info.get("openId")
                        if at and oid:
                            lt = "2" if (info.get("login_type") == 2 or sess["loginType"] == "WX") else "1"
                            a = upsert_account({"openid": str(oid), "accessToken": str(at),
                                                "refreshToken": info.get("refresh_token") or info.get("refreshToken") or "",
                                                "loginType": lt, "nickname": info.get("nick_name") or ""}, sess["guid"])
                            pending_logins.pop(body["sessionId"], None)
                            return self._send_json(200, {"ok": True, "account": public_account(a)})
                    except Exception:
                        pass
                code = extract_code(inp)
                if not code:
                    return self._send_json(400, {"ok": False, "error": "没识别到 code= 参数，请粘贴授权后地址栏的完整网址"})
                st = state_of(inp)
                try:
                    raw_acct = exchange_code(code, sess["loginType"], sess["guid"], st)
                except Exception as e:
                    return self._send_json(400, {"ok": False, "error": str(e)})
                a = upsert_account(raw_acct, sess["guid"])
                pending_logins.pop(body["sessionId"], None)
                return self._send_json(200, {"ok": True, "account": public_account(a)})

            if p == "/admin/api/accounts/import":
                oid, at = str(body.get("openid") or "").strip(), str(body.get("accessToken") or body.get("access_token") or "").strip()
                if not oid or not at:
                    return self._send_json(400, {"ok": False, "error": "openid 与 accessToken 必填"})
                a = upsert_account({"openid": oid, "accessToken": at, "refreshToken": body.get("refreshToken") or "",
                                    "loginType": str(body.get("loginType") or "1"), "nickname": body.get("nickname") or "",
                                    "guid": body.get("guid") if re.fullmatch(r"[0-9a-f]{32}", str(body.get("guid") or "")) else None})
                return self._send_json(200, {"ok": True, "account": public_account(a)})

            if p == "/admin/api/accounts/action":
                a = next((x for x in accounts["accounts"] if x["id"] == body.get("id")), None)
                if not a:
                    return self._send_json(404, {"ok": False, "error": "账号不存在"})
                act = body.get("action")
                if act == "delete":
                    accounts["accounts"] = [x for x in accounts["accounts"] if x["id"] != a["id"]]
                    save_accounts()
                    return self._send_json(200, {"ok": True})
                if act == "toggle":
                    a["disabled"] = not a.get("disabled")
                    save_accounts()
                    return self._send_json(200, {"ok": True, "account": public_account(a)})
                if act == "clear_cooldown_local":
                    a["cooldownUntil"] = 0
                    save_accounts()
                    return self._send_json(200, {"ok": True})
                if act == "refresh":
                    try:
                        ensure_fresh_token(a, force=True)
                        return self._send_json(200, {"ok": True, "account": public_account(a)})
                    except Exception as e:
                        return self._send_json(400, {"ok": False, "error": str(e)})
                if act == "rotate_qimei":
                    try:
                        q = generate_qimei36(timeout=12)
                    except Exception as e:
                        return self._send_json(400, {"ok": False, "error": f"qimei36 申请失败: {e}"})
                    qimei_map[a["openid"]] = q
                    write_json(QIMEI_MAP_FILE, qimei_map)
                    return self._send_json(200, {"ok": True, "qimei36": q, "account": public_account(a)})
                if act == "set_qimei":
                    q = str(body.get("qimei36") or "").strip().lower()
                    if q and not re.fullmatch(r"[0-9a-f]{36}", q):
                        return self._send_json(400, {"ok": False, "error": "qimei36 须为 36 位十六进制"})
                    qimei_map[a["openid"]] = q
                    write_json(QIMEI_MAP_FILE, qimei_map)
                    return self._send_json(200, {"ok": True, "account": public_account(a)})
                return self._send_json(400, {"ok": False, "error": "未知 action"})

            if p == "/admin/api/config":
                if isinstance(body.get("apiKey"), str):
                    cfg["apiKey"] = body["apiKey"].strip()
                if body.get("qimeiMode") in ("fresh", "fixed"):
                    cfg["qimeiMode"] = body["qimeiMode"]
                if body.get("firstLineMode") in ("off", "blocked", "always"):
                    cfg["firstLineMode"] = body["firstLineMode"]
                if isinstance(body.get("firstLineText"), str) and body["firstLineText"].strip():
                    cfg["firstLineText"] = body["firstLineText"].strip().replace("\n", " ")
                if body.get("minGapMs") is not None and float(body["minGapMs"]) >= 0:
                    cfg["minGapMs"] = min(10000, int(float(body["minGapMs"])))
                if isinstance(body.get("switchOnRisk"), bool):
                    cfg["switchOnRisk"] = body["switchOnRisk"]
                write_json(CONFIG_FILE, cfg)
                return self._send_json(200, {"ok": True, "config": cfg})

            self._send_json(404, {"ok": False, "error": "not found"})
        except Exception as e:
            self._send_json(500, {"error": {"message": str(e), "type": "gateway_error"}})


def make_server(port=None, host=None):
    return ThreadingHTTPServer((host or os.environ.get("HOST", "127.0.0.1"),
                                int(port if port is not None else os.environ.get("PORT", 18788))), Handler)


if __name__ == "__main__":
    srv = make_server()
    print(f"[Marvis-Py-Gateway] 已启动: http://127.0.0.1:{srv.server_port}/")
    print(f"[Marvis-Py-Gateway] OpenAI 接口: http://127.0.0.1:{srv.server_port}/v1")
    print(f"[Marvis-Py-Gateway] 账号池: {len(accounts['accounts'])} 个 | qimei 模式: {cfg['qimeiMode']}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass

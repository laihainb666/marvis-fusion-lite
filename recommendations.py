# -*- coding: utf-8 -*-
"""v2.7 极客推荐中心：本机已装军火 + 推荐补充 + 测速站/新闻源/客户端清单（全部来自本机记忆与实测）。"""

SECTIONS = [
    {
        "id": "deployed", "name": "已部署军火（来自本机记忆，直接可用）", "icon": "🧰",
        "items": [
            {"name": "统一网关 18489", "status": "已装", "path": "<local-path>", "cmd": "phone-gateway.mjs · 0.0.0.0:18489",
             "desc": "52 家渠道 / 1031 模型 · 支持 /v1/responses、/v1/images、多账号池、/admin/providers 热刷新；开机自启 VBS：统一网关-18489-全渠道.vbs", "tags": ["网关", "聚合", "已实测"]},
            {"name": "Marvis bridge_v5（4605）", "status": "已装", "path": "<local-path>", "cmd": "bridge_v5.mjs + watchdog.py + 计划任务 MarvisWatchdog / MarvisBridge / MarvisCDP-Launch",
             "desc": "走客户端本地 agent-bridge WS 10123（CDP 9224 取 token），绕过 4100403；watchdog 每 5 分钟自愈，新版本自动适配。", "tags": ["马维斯", "自愈"]},
            {"name": "zcode2api v1.7.7", "status": "已装", "path": "<local-path>", "cmd": "控制台 6789 · 网关 6780 · 每日 19:02 自动领卡（Startup/zcode2api-v177.vbs）",
             "desc": "白嫖 ZCode：每晚 19:00 领 GLOBAL BUILD（工作日 3 亿/周末 5 亿 GLM-5.3-Flash），周五 21:00 WEEKEND BUILD 1 亿 GLM-5.4。admin 密码在 data/admin-password.txt。", "tags": ["ZCode", "白嫖"]},
            {"name": "IMA 反代", "status": "已装", "path": "<local-path>", "cmd": "scan_and_validate.py（拉起→等 25s→全量扫→逐候选直连验证→code=0 写入）",
             "desc": "IMA token 内存扫描提取三定律固化脚本；14 个 IMA 模型已继承进本网关种子。", "tags": ["IMA", "反代"]},
            {"name": "DSH（DeepSeek Harness）", "status": "已装", "path": "<local-path>", "cmd": "env -u ELECTRON_RUN_AS_NODE -u NODE_OPTIONS cmd //c start \"\" \"<local-path> Harness.exe\" --disable-gpu --no-sandbox",
             "desc": "已配 tokenrouter provider、专业3D建模师人设、blender-skills 技能；unified 指向 18489（914 聊天模型）。", "tags": ["客户端", "3D"]},
            {"name": "Codex CLI 0.180.0", "status": "已装", "path": "<local-path>", "cmd": "17 profiles 经 pw18489；索引 ~/.codex/PROFILES-INDEX.tsv",
             "desc": "1047+ 自动 profile（m- 前缀）；推荐开启 Responses WebSocket 提速（本工具极客中心可一键生成配置）。", "tags": ["Codex", "CLI"]},
            {"name": "Blender 4.5.9 + BlenderMCP", "status": "已装", "path": "<local-path>", "cmd": "BlenderMCP 插件已装 · 端口 9876 在线 · blender-kit（95 技能包 + mcp venv）",
             "desc": "AI 驱动建模：专业3D建模师人设 + 三视图/海报出图流程已固化（3D建模-示例）。", "tags": ["3D", "建模"]},
            {"name": "WorkBuddy 双版本（国服 5.11.3 + 国际版 5.8.4）", "status": "已装", "path": "~/.workbuddy / ~/.workbuddy-ai", "cmd": "升级前备份 models.json，首启后回填（<local-path> 脚本已固化）",
             "desc": "55 条模型表；升级会重置 models.json 属已知坑。", "tags": ["WorkBuddy"]},
            {"name": "每天 19:00 自动领卡 / 开机自启全家桶", "status": "已装", "path": "Startup 文件夹", "cmd": "启动文件夹 VBS：统一网关-18489-全渠道.vbs / zcode2api-v177.vbs（沙箱 & 会被回收，必须用 Startup 或计划任务保活）",
             "desc": "reg/sc/schtasks 在沙箱内被拦；长驻进程一律 Startup VBS 或 run_in_background。", "tags": ["续航", "自启"]},
        ],
    },
    {
        "id": "recommended", "name": "推荐补齐（打造完整武装）", "icon": "🎯",
        "items": [
            {"name": "x64dbg MCP + pyghidra_mcp", "status": "推荐", "path": "工作区 pyghidra_mcp_projects/ 已存在", "cmd": "MCP x64dbg：attach / read_memory / disassemble / set_breakpoint",
             "desc": "逆向调试双件套：x64dbg 动态 + Ghidra 反编译静态，做免杀/脱壳/协议逆向时直接调用。", "tags": ["逆向", "MCP"]},
            {"name": "MuMu 模拟器 12 NX（Android 15）", "status": "推荐", "path": "E:/Program Files/Netease/MuMu/nx_main/", "cmd": "MuMuManager.exe info -v all / adb -v 0 / sh",
             "desc": "APK 真机验证（MarvisProxy / 鱼登录 / 本网关手机端）；若 control launch 失败检查安全中心是否拦了 wmic.exe。", "tags": ["模拟器", "测试"]},
            {"name": "ripgrep + Everything + 7-Zip + curl + ffmpeg", "status": "推荐", "path": "全局 PATH", "cmd": "rg / es / 7z / curl / ffmpeg",
             "desc": "极客四件套：秒搜代码、秒搜磁盘、秒压包、录屏/转码；本工具发布包脚本已内置 zipfile 不依赖 7z。", "tags": ["效率"]},
            {"name": "Wireshark + mitmproxy（抓包复核）", "status": "可选", "path": "自备", "cmd": "zcode-mitm 基建可复用（<local-path> 下已有痕迹）",
             "desc": "遇到 4100403/指纹类“桥复刻被拒”问题时抓真包定位头差异（星驰案例已证实：卡的是 User-Agent 不在提示词）。", "tags": ["抓包"]},
        ],
    },
    {
        "id": "sites_speed", "name": "全国 / 全球多地区测速站（聚合入口）", "icon": "🛰️",
        "items": [
            {"name": "itdog.cn（全国 HTTP/TCP/Ping 拨测）", "status": "网站", "path": "https://www.itdog.cn/http/", "cmd": "复制目标 URL 粘贴即可触发全国 30+ 节点",
             "desc": "全国地区测你的 API 接口；同站 /tcping/ 测端口、/ping/ 测延迟。", "tags": ["全国"]},
            {"name": "boce.com（博测 全国多线路）", "status": "网站", "path": "https://www.boce.com/", "cmd": "http://<host> 直达",
             "desc": "电信/联通/移动/海外多线路 HTTP 与 DNS 监测。", "tags": ["全国"]},
            {"name": "17ce.com（全国+海外节点）", "status": "网站", "path": "https://www.17ce.com/", "cmd": "HTTP 测速 / DNS 查询",
             "desc": "老牌多节点拨测，支持持续监控。", "tags": ["全国", "海外"]},
            {"name": "check-host.net（全球节点）", "status": "网站", "path": "https://check-host.net/check-http?host={ENC_URL}", "cmd": "本工具已自动拼好目标 URL 深链",
             "desc": "全球 50+ 国家节点 HTTP/TCP/Ping/DNS。", "tags": ["全球"]},
            {"name": "ping.pe / fast.com / speed.cloudflare.com", "status": "网站", "path": "https://ping.pe/{HOST} · https://fast.com · https://speed.cloudflare.com/", "cmd": "测端口、测带宽、测丢包",
             "desc": "补全带宽与端口层视野；本工具「测速雷达」里直接出深链。", "tags": ["全球", "带宽"]},
        ],
    },
    {
        "id": "news_sources", "name": "全球新闻 / 科技 / 安全频道（新闻聚合已内置）", "icon": "📰",
        "items": [
            {"name": "国际：BBC / NPR / The Guardian / Al Jazeera / DW / France24 / NYT World", "status": "已内置 RSS", "path": "/api/news?category=国际", "cmd": "新闻页签 · 可按来源/分类筛选",
             "desc": "英文原源直连，标题+摘要+时间，点开跳原站。", "tags": ["国际"]},
            {"name": "科技：Hacker News / The Verge / Ars Technica / TechCrunch / MIT Tech Review", "status": "已内置 RSS", "path": "/api/news?category=科技", "cmd": "极客入口第一屏",
             "desc": "HN 前排 + 深度科技评论，适合每天开机扫一眼。", "tags": ["科技"]},
            {"name": "安全：The Hacker News / BleepingComputer / Krebs on Security", "status": "已内置 RSS", "path": "/api/news?category=安全", "cmd": "安全圈每日情报",
             "desc": "最新漏洞/勒索/供应链事件。", "tags": ["安全"]},
            {"name": "中文：少数派 / 36氪 / Solidot / V2EX / 机器之心", "status": "已内置 RSS", "path": "/api/news?category=中文", "cmd": "中文科技与社区热帖",
             "desc": "少派教程、Solidot 奇客、V2EX 热帖、机器之心 AI 资讯。", "tags": ["中文"]},
            {"name": "财经：CNBC / MarketWatch / 华尔街见闻", "status": "已内置 RSS", "path": "/api/news?category=财经", "cmd": "宏观与市场快讯",
             "desc": "24 小时滚动。", "tags": ["财经"]},
        ],
    },
    {
        "id": "clients", "name": "支持的 API 入口形态与客户端", "icon": "🔌",
        "items": [
            {"name": "OpenAI Chat Completions（/v1/chat/completions）", "status": "已支持", "path": "POST /v1/chat/completions", "cmd": "Bearer <本地 Key>",
             "desc": "流式/非流式、多工具并行、多模态图片、reasoning_effort、usage；兼容任意 OpenAI SDK / Cherry Studio / ChatBox / LobeChat。", "tags": ["OpenAI"]},
            {"name": "OpenAI Responses（/v1/responses）", "status": "已支持", "path": "POST /v1/responses", "cmd": "Codex CLI / DSH / 任意 Responses 客户端",
             "desc": "流式事件齐全（created/output_item/function_call_arguments/completed）；极客中心可一键生成 Codex WebSocket 提速 config.toml。", "tags": ["Responses", "Codex"]},
            {"name": "Anthropic Messages（/v1/messages）", "status": "v2.7 新增", "path": "POST /v1/messages", "cmd": "x-api-key: <本地 Key> 或 Authorization: Bearer",
             "desc": "Claude Code / Claude SDK 直连：system 数组、tool_use/tool_result、非流式+Anthropic SSE 事件（message_start/content_block_delta/message_stop）。", "tags": ["Claude"]},
            {"name": "模型列表 /v1/models + 分组", "status": "已支持", "path": "GET /v1/models?all=1&group=...", "cmd": "543+ 模型 + mock/* 9 个模拟模型",
             "desc": "按来源 API 自动分组：马维斯 / XDPOOL / IMA / Today / ZCode / OpenCode / 42 渠道 / 本地模拟器。", "tags": ["目录"]},
        ],
    },
]


def public():
    return {"ok": True, "sections": SECTIONS, "total": sum(len(s["items"]) for s in SECTIONS),
            "updatedAt": "2026-12-27", "note": "来自本机记忆与实测的军火清单，随版本更新"}

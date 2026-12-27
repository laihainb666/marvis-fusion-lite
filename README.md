# Marvis Fusion Lite · 极客轻量版（v2.8）

本仓库是 [marvis-fusion-gateway](https://github.com/laihainb666/marvis-fusion-gateway) 的**极客轻量版**：保留全部核心网关能力与极客前端，去掉设计技能资料等大体积文件，克隆即跑、方便二次开发与教学。界面右上角的 **极客中心** 可在 **新手模式 / 老手模式** 之间一键切换：新手只看常用项，老手解锁指纹伪装、防熔断、续航加固、连接模式等全部配置。


## 🧬 v2.8「引擎内核 · 指令中心 · 热键中枢 · 前端守护」更新

- **引擎内核** `engine.py`：五阶段管线（指令层 → 分段路由 → 别名解析 → 响应缓存/合并 → 弹性调度），阶段级计时/命中/异常隔离；`GET/POST /api/engine` 阶段统计 + 最近轨迹（悬浮窗「🧬 引擎链路」）。
- **会话指令中心** `directives.py`：消息开头 `/help` `/status` `/presets` `/model` `/think` `/temp` `/maxtok` `/jb` `/fp` `/sys` `/handoff` `/say`；单次生效不写盘，`/help` `/status` `/presets` 本地即时应答零上游请求。
- **全域热键中枢** `web/hotkeys.js`：统一注册表 + 冲突检测 + 自定义重绑 + 热键帮助面板（`Ctrl/⌘+/`）；`Alt+M` 悬浮窗、`Alt+C` 对比、`Ctrl/⌘+K` 命令面板、`Alt+1/2` 极速中心；终端 F1~F10 配 Alt 备用键，不再抢占 F11/F12。
- **前端守护** `web/guard.js`：错误边界回传 `/api/client-log`、悬浮层被删 3 秒自愈、离线提示条；注入顺序 hotkeys→guard→overlay→compare。
- **自检**：71/71 PASS + CDP 实拍 12/12 PASS。

## 包含什么

- 纯 Python 单进程网关：`server.py` + `mv_core.py` + `lanes.py` + `pipeline.py` + `channels.py` 等，零 pip 依赖。
- 三协议入站：OpenAI Chat `/v1/chat/completions`、OpenAI Responses `/v1/responses`、Anthropic Messages `/v1/messages`；另有 `/v1/ws` Responses WebSocket 服务端。
- **五阶段引擎内核**（`engine.py`：指令 → 分段路由 → 别名 → 缓存/合并 → 弹性调度）+ **会话指令中心**（`/help` `/status` `/presets` `/model` `/think` `/jb` `/fp` `/sys` `/handoff`…）+ **全域热键中枢**（`Ctrl/⌘+/` 冲突检测与重绑）+ **前端守护自愈**（`guard.js`）。
- 4 套 UI（原版红 / 经典 / 博朗 / 琥珀终端）+ 极客悬浮层（悬浮球·画中画·通知·心跳）+ 破甲军火库 + 模型实验室 + 极客中心（测速雷达 / 全球新闻 / 推荐军火）。
- 内置 `mock/*` 模拟车道：零账号、零外网、零额度即可跑通全链路与全部测试。
- `selftest.py` 71 项离线自检与 `tools/watchdog.py` 看门狗。
- 与完整版相同的脱敏种子（账号/渠道 Key 全空），首次运行自动生成本地 API Key。

## 30 秒跑起来

```bash
git clone https://github.com/laihainb666/marvis-fusion-lite.git
cd marvis-fusion-lite
python server.py                 # http://127.0.0.1:18800/
python selftest.py               # 71 项离线自检
```

- 打开首页 → 右下角红色悬浮球（或 Alt+M）→ 极客中心右上角切换「新手 / 老手」。
- 不登录也能玩：对话页/实验室里选 `mock/echo`、`mock/toolchain` 等模拟模型。
- 手机 Termux：`pkg install -y python unzip` → 传到手机解压 → `python3 server.py` 或 `bash keepalive-termux.sh`。

## 完整版额外有什么

- `skills/` 设计技能文档、`tools/` 中电脑同步与更多模板、更多预览与历史说明；完整手册见仓库内 `完整使用指南.md`（§16 为 v2.8 引擎内核 / 指令中心 / 热键中枢 / 前端守护）。
- 完整版仓库：[marvis-fusion-gateway](https://github.com/laihainb666/marvis-fusion-gateway)

## 路线图

- [ ] 桌面端（Windows / macOS 托盘应用）
- [ ] 手机端（Android 一键安装器 / Termux 封装 / PWA 增强）
- 目标：做**最好用的本地 AI 网关 Web 管理**。

## 脱敏与合规

仓库不含任何真实账号、Token、API Key 或个人指纹；请只接入你自己拥有或已获授权的服务。MIT License。

## v2.8（2026-12-27）
- **引擎内核** `engine.py`：五阶段管线，阶段级计时/命中/异常隔离；`GET/POST /api/engine`。
- **会话指令中心** `directives.py`：`/help` `/status` `/presets` `/model` `/think` `/temp` `/maxtok` `/jb` `/fp` `/sys` `/handoff` `/say`，单次生效不写盘。
- **全域热键中枢** `web/hotkeys.js`：冲突检测、自定义重绑、`Ctrl/⌘+/` 帮助面板。
- **前端守护** `web/guard.js`：错误边界回传 `/api/client-log`、悬浮层 3 秒自愈、离线提示。
- 离线自检 **71/71 PASS**；CDP 实拍 **12/12 PASS**。

## v2.7.6（2026-12-27）
- 马维斯 **Hy4.1 Flash 上游映射**（显示名 hy4.1-flash → 实际发 hy4-flash）与 **模型雷达**（`GET /api/marvis/radar`，13 项实测快照）。
- 修复 **测速结果几秒消失**（localStorage 持久化 + 回填）与 **原生下拉被定时刷新关闭**（4 套 UI 交互守卫 `MvKeepBusy`）。
- 新增自绘选择页：设置页（设备码/首行/思考/连接方式/皮肤）、模型雷达页、**Ctrl/⌘+K 命令面板**、极速中心全屏模型选择。
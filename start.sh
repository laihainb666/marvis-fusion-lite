#!/data/data/com.termux/files/usr/bin/sh
# AI 融合网关（纯 Python 版）启动脚本 —— 100% 标准库，零 pip 依赖
cd "$(dirname "$0")"
# 尝试获取唤醒锁（未安装 termux-api 也不影响运行）
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock 2>/dev/null || true

export PORT="${PORT:-18800}"
export HOST="${HOST:-127.0.0.1}"

echo "================================================"
echo " AI 融合网关（纯 Python 单进程）正在启动…"
echo " 管理界面: http://127.0.0.1:${PORT}/"
echo " OpenAI 接口: http://127.0.0.1:${PORT}/v1"
echo " 打开浏览器即可看到启动进度与实时日志！"
echo "================================================"
exec python server.py

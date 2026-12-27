#!/data/data/com.termux/files/usr/bin/sh
# 后台守护启动：关闭 Termux 终端窗口后网关仍在后台运行（除非系统清理后台）
cd "$(dirname "$0")"
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock 2>/dev/null || true
mkdir -p logs
nohup python server.py >> logs/server.log 2>&1 &
echo $! > server.pid
echo "已在后台启动，PID=$(cat server.pid)，日志：$(pwd)/logs/server.log"
echo "浏览器打开 http://127.0.0.1:${PORT:-18800}/ 查看实时启动进度"

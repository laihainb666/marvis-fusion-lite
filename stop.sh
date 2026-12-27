#!/data/data/com.termux/files/usr/bin/sh
cd "$(dirname "$0")"
if [ -f server.pid ]; then
  PID=$(cat server.pid)
  kill "$PID" 2>/dev/null || true
  sleep 1
  kill -9 "$PID" 2>/dev/null || true
  rm -f server.pid
  echo "已停止 PID=$PID"
else
  pkill -f "python server.py" 2>/dev/null || true
  echo "已尝试按进程名停止"
fi

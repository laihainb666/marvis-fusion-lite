#!/data/data/com.termux/files/usr/bin/bash
# v2.7 Marvis Fusion 无敌续航：Termux 看门狗 + 唤醒锁 + 断电续跑
# 用法：bash keepalive-termux.sh   （首次建议 termux-setup-storage 后放入 ~/.termux/boot/ 实现开机自启）
cd "$(dirname "$0")"
export PYTHONUNBUFFERED=1
PORT="${PORT:-18800}"
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock && echo "[续航] termux-wake-lock 已获取（防止 CPU 休眠）"
command -v termux-battery-status >/dev/null 2>&1 && echo "[续航] 提示：系统设置里把 Termux 加入「电池不优化/允许后台」白名单"
while true; do
  echo "[续航] $(date '+%F %T') 启动看门狗（端口 $PORT）"
  python3 tools/watchdog.py --port "$PORT" --interval 5
  echo "[续航] 看门狗退出，3 秒后拉起…"
  sleep 3
done

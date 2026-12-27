#!/data/data/com.termux/files/usr/bin/sh
# 安装检查（纯标准库，无需 pip install 任何东西）
set -e
cd "$(dirname "$0")"
if ! command -v python >/dev/null 2>&1; then
  echo "未检测到 python，正在通过 pkg 安装 python…"
  pkg install -y python
fi
chmod +x start.sh start-bg.sh stop.sh install-termux.sh 2>/dev/null || true
python -c "import uskey_local, pure_qimei, common, lanes, pipeline, channels, mv_core, responses_compat, qr_login, today_lane, stats; print('核心模块导入自检 OK')"
echo "自检完成！运行 sh start.sh 即可启动（或在后台用 sh start-bg.sh）"

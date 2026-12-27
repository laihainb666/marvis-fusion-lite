#!/data/data/com.termux/files/usr/bin/bash
# Marvis Fusion 无冲突升级（Termux 手机端）
# 用法：bash upgrade-termux.sh [新版zip路径] [目标目录，默认 ~/fusion]
# 不用再手工把 zip 移进 fusion 覆盖解压：本脚本会保留 data/、真实账号种子、预设与技能，
# 自动备份旧版代码、清理旧版残留、校验新版本，必要时可回滚。
set -e
ZIP="${1:-}"
TARGET="${2:-$HOME/fusion}"
if [ -z "$ZIP" ]; then
  ZIP="$(ls -t "$HOME/storage/downloads"/Marvis-Fusion*.zip 2>/dev/null | head -1 || true)"
fi
if [ -z "$ZIP" ] || [ ! -f "$ZIP" ]; then
  echo "未找到升级包：请把 Marvis-Fusion*.zip 放到 ~/storage/downloads（或 bash upgrade-termux.sh 包.zip 指定）"
  exit 1
fi
command -v python >/dev/null 2>&1 || { echo "正在安装 python…"; pkg install -y python; }
TMP="$(mktemp -d)"
python - "$ZIP" "$TMP" <<'PY'
import sys, zipfile
zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])
PY
SRC="$(python - "$TMP" <<'PY'
import os, sys
root = sys.argv[1]
hits = []
for dp, dn, fn in os.walk(root):
    if "server.py" in fn:
        hits.append(dp)
print(sorted(hits, key=len)[0] if hits else "")
PY
)"
if [ -z "$SRC" ]; then echo "压缩包里没有 server.py，不是有效升级包"; rm -rf "$TMP"; exit 1; fi
python "$SRC/upgrade.py" --from "$SRC" --to "$TARGET"
rm -rf "$TMP"
echo ""
echo "完成。启动/重启网关： cd \"$TARGET\" && bash start.sh"
echo "旧版代码备份在 $TARGET/.upgrade-backup/（回滚命令会在上方升级报告里打印）"

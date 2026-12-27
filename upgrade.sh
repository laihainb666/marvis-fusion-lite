#!/usr/bin/env bash
# Marvis Fusion 无冲突升级（Linux / macOS / Termux 通用）
# 用法：bash upgrade.sh [新版zip路径] [目标目录，默认 $FUSION_DIR 或 ~/fusion]
set -e
ZIP="${1:-}"
TARGET="${2:-${FUSION_DIR:-$HOME/fusion}}"
if [ -z "$ZIP" ] || [ ! -f "$ZIP" ]; then
  echo "用法：bash upgrade.sh 新包.zip [目标fusion目录]"
  echo "（zip 既可以是本机完整包，也可以是脱敏公开包：本地真实账号种子会被自动保留，不会被空种子覆盖）"
  exit 1
fi
TMP="$(mktemp -d)"
python3 - "$ZIP" "$TMP" <<'PY'
import sys, zipfile
zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])
PY
SRC="$(python3 - "$TMP" <<'PY'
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
python3 "$SRC/upgrade.py" --from "$SRC" --to "$TARGET"
rm -rf "$TMP"
echo ""
echo "完成。启动/重启网关： cd \"$TARGET\" && bash start.sh"

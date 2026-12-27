#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v2.7 Codex WebSocket 提速一键配置（离线脚本，等价于极客中心「一键开启」）。

用法：
  python tools/codex_ws_toggle.py            # 预览 config.toml 片段
  python tools/codex_ws_toggle.py --apply    # 写入 ~/.codex/config.toml（自动备份）
  python tools/codex_ws_toggle.py --disable --apply   # 关闭 WebSocket 提速
只修改 [features].responses_websockets 与 [model_providers.fusion_ws] 段，不动其它配置。
"""
import argparse
import os
import shutil
import sys
import time


def snippet(port=18800, key="<本地 Key>"):
    return (
        "[features]\n"
        "responses_websockets = true\n\n"
        "[model_providers.fusion_ws]\n"
        'name = "Fusion Gateway (Responses)"\n'
        f'base_url = "http://127.0.0.1:{port}/v1"\n'
        'wire_api = "responses"\n'
        "supports_websockets = true\n"
        'env_key = "FUSION_API_KEY"\n'
    ) + f"# 环境变量：set FUSION_API_KEY={key}\n"


def apply(path, enable):
    old = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            old = f.read()
    lines = old.splitlines()
    val = "true" if enable else "false"
    fi = next((i for i, l in enumerate(lines) if l.strip().lower() == "[features]"), None)
    if fi is None:
        if enable:
            lines += ["", "[features]", f"responses_websockets = {val}"]
    else:
        end = next((j for j in range(fi + 1, len(lines)) if lines[j].strip().startswith("[")), len(lines))
        ki = next((j for j in range(fi + 1, end) if lines[j].split("=", 1)[0].strip() == "responses_websockets"), None)
        if ki is not None:
            lines[ki] = f"responses_websockets = {val}"
        else:
            lines.insert(fi + 1, f"responses_websockets = {val}")
    new = "\n".join(lines).strip("\n") + ("\n" if lines else "")
    if enable and "[model_providers.fusion_ws]" not in new:
        new += "\n" + "\n".join(snippet().splitlines()[4:]) + "\n"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path) and old != new:
        bk = path + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(path, bk)
        print("已备份原配置 →", bk)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(new)
    os.replace(path + ".tmp", path)
    print(("已开启" if enable else "已关闭"), "Codex WebSocket 提速：", path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--disable", action="store_true")
    ap.add_argument("--port", type=int, default=18800)
    ap.add_argument("--path", default=os.path.expanduser("~/.codex/config.toml"))
    a = ap.parse_args()
    if not a.apply:
        print("# 预览（加 --apply 写入 " + a.path + "）\n")
        print(snippet(a.port))
        return
    apply(a.path, not a.disable)


if __name__ == "__main__":
    main()

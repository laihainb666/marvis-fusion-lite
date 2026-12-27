#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v2.7 进程外看门狗（无敌续航层 1）：拉起 server.py，崩溃秒级重启 + /health 僵死检测重启。
纯标准库，Windows / Termux / Linux / macOS 通用。

用法：
  python tools/watchdog.py                 # 默认守护上级目录 server.py，端口取 PORT 或 18800
  python tools/watchdog.py --port 18800 --interval 5
"""
import argparse
import http.client
import os
import signal
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def log(msg):
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [watchdog] {msg}"
    print(line, flush=True)
    try:
        os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
        with open(os.path.join(ROOT, "data", "watchdog.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def health_ok(port, timeout=4.0):
    try:
        c = http.client.HTTPConnection("127.0.0.1", int(port), timeout=timeout)
        c.request("GET", "/health")
        r = c.getresponse()
        raw = r.read(4096)
        c.close()
        return r.status == 200 and b'"ok":true' in raw.replace(b" ", b"")
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT") or 18800))
    ap.add_argument("--interval", type=int, default=5)
    ap.add_argument("--max-restart", type=int, default=0, help="重启次数上限，0=无限")
    ap.add_argument("--child", default=os.path.join(ROOT, "server.py"))
    args = ap.parse_args()
    stop = [False]

    def _sig(signum, frame):
        stop[0] = True
        log(f"收到信号 {signum}，准备退出并停止子进程")
    for sg in ("SIGTERM", "SIGINT"):
        try:
            signal.signal(getattr(signal, sg), _sig)
        except Exception:
            pass

    env = dict(os.environ)
    env["PORT"] = str(args.port)
    env.setdefault("PYTHONUNBUFFERED", "1")
    restarts = 0
    proc = None
    while not stop[0]:
        try:
            if proc is None or proc.poll() is not None:
                if proc is not None:
                    log(f"服务进程已退出（code={proc.poll()}），立即重启")
                    restarts += 1
                if args.max_restart and restarts > args.max_restart:
                    log("达到最大重启次数，看门狗退出")
                    break
                proc = subprocess.Popen([sys.executable, args.child], cwd=ROOT, env=env)
                log(f"已拉起服务 pid={proc.pid}（第 {restarts + 1} 次启动）port={args.port}")
                time.sleep(2.0)
            fails = 0
            while not stop[0] and proc.poll() is None:
                time.sleep(args.interval)
                if proc.poll() is not None:
                    break
                if not health_ok(args.port):
                    fails += 1
                    log(f"/health 探测失败 {fails}/3")
                    if fails >= 3:
                        log("连续 3 次健康检查失败，判定僵死 → 强制重启")
                        try:
                            proc.kill()
                        except Exception:
                            pass
                        break
                else:
                    fails = 0
        except Exception as e:
            log(f"看门狗异常：{type(e).__name__}: {e}")
            time.sleep(3)
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    log("看门狗退出")


if __name__ == "__main__":
    main()

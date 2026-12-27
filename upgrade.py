# -*- coding: utf-8 -*-
"""v2.7.5 无冲突升级引擎（Termux 手机 / Windows / Linux / macOS 通用，纯标准库）。

解决「新版直接覆盖 fusion 目录会不会冲突 / 丢账号数据」：
  1. 新旧版本检测（manifest.json 优先，没有则解析 server.py 版本串）
  2. 升级前自动备份旧版代码到 <目标>/.upgrade-backup/<时间>-<旧版本>/（可一键回滚）
  3. 新文件原子写入（临时文件 + os.replace），逐个比对 sha256，只更新真正变化的文件
  4. 清理旧版残留：仅清理「旧 manifest 记录过 / 根目录旧 .py 与 web/ 旧脚本」且新包已不存在的文件，
     绝不碰 data/、presets/、skills/、logs/ 与用户自定义文件
  5. 本地真实凭证保护：inherited-accounts.json / ug-seed.json / ima-models-seed.json / zcode-profile.json
     本地非空时一律保留（升级包里的空种子、示例种子不会覆盖你的账号）；本地为空时才用新包的
  6. data/ 目录完整保留（web 配置、用量统计、通知、对话记录、渠道均不丢）
  7. 升级后自检（server.py 可编译 + 关键文件在位）并输出变更报告

用法：
  python upgrade.py --from <新包zip 或 解压后的目录> --to <fusion目录> [--dry-run] [--no-backup]
  python upgrade.py --rollback <备份目录> --to <fusion目录>
  python upgrade.py --version-dir <目录>
"""
import argparse
import hashlib
import json
import os
import py_compile
import re
import shutil
import sys
import tempfile
import time
import zipfile

PRESERVE_DIRS = {"data", "presets", "skills", "logs", ".upgrade-backup", ".git", "__pycache__"}
PROTECTED_SEED_FILES = {"inherited-accounts.json", "ug-seed.json", "ima-models-seed.json", "zcode-profile.json"}
CODE_EXTS = (".py", ".js", ".html", ".css", ".cmd", ".sh", ".bat", ".ps1", ".md", ".txt", ".json", ".service", ".plist", ".vbs")
# 仅这些「代码/脚本类」旧文件会被自动清理（.md/.txt/.json 一律视为用户资料，不删）
DELETE_EXTS = (".py", ".js", ".html", ".css", ".cmd", ".sh", ".bat", ".ps1", ".vbs", ".service", ".plist")
USER_FILES = {"hub-config.json", "mcp.json"}
SKIP_NAMES = {".git", "__pycache__", ".upgrade-backup", "node_modules"}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def version_of(d):
    """读取目录版本：manifest.json → server.py 版本串 → 未知。"""
    mp = os.path.join(d, "manifest.json")
    if os.path.exists(mp):
        try:
            j = json.load(open(mp, encoding="utf-8"))
            if j.get("version"):
                return str(j["version"])
        except Exception:
            pass
    sp = os.path.join(d, "server.py")
    if os.path.exists(sp):
        try:
            t = open(sp, encoding="utf-8", errors="ignore").read(300000)
            m = re.search(r'"version":\s*"([0-9]+\.[0-9]+(?:\.[0-9]+)?)-py"', t)
            if m:
                return m.group(1) + "-py"
            m = re.search(r"fusion-py/([0-9.]+)", t)
            if m:
                return m.group(1) + "-py"
        except Exception:
            pass
    return "unknown"


def write_manifest(d, version=None, built_at=None):
    """给安装目录生成 manifest.json（供下次升级做精确差分与清理）。"""
    version = version or version_of(d)
    files = {}
    for dp, dn, fn in os.walk(d):
        dn[:] = [x for x in dn if x not in SKIP_NAMES]
        for f in fn:
            rel = os.path.relpath(os.path.join(dp, f), d).replace("\\", "/")
            top = rel.split("/", 1)[0]
            if top in PRESERVE_DIRS or rel in ("manifest.json",):
                continue
            if top == "data":
                continue
            files[rel] = sha256_file(os.path.join(dp, f))
    man = {"version": version, "builtAt": built_at or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "fileCount": len(files), "files": files}
    tmp = os.path.join(d, "manifest.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(man, fh, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, os.path.join(d, "manifest.json"))
    return man


def _walk_files(root):
    out = {}
    for dp, dn, fn in os.walk(root):
        dn[:] = [x for x in dn if x not in SKIP_NAMES]
        for f in fn:
            if f.endswith((".tmp", ".bak")) or f.startswith("~$"):
                continue
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, root).replace("\\", "/")
            out[rel] = p
    return out


def _seed_is_real(path):
    """判断本地种子是否含真实数据（应保护不被新包覆盖）。"""
    try:
        if os.path.getsize(path) < 8:
            return False
        j = json.load(open(path, encoding="utf-8"))
    except Exception:
        return os.path.getsize(path) > 64
    if isinstance(j, dict):
        if "marvis" in j and (len(j.get("marvis") or []) > 0 or len(j.get("ugKeyOverrides") or {}) > 0
                              or any(len(v or []) > 0 for k, v in j.items() if k in ("ima", "zcode", "wbp", "today", "ugExtraProviders"))):
            return True
        if "accounts" in j and len(j.get("accounts") or []) > 0:
            return True
        # 渠道种子：任意 provider 带非空 key 视为真实
        if isinstance(j, list):
            return any(isinstance(x, dict) and (x.get("key") or x.get("apiKey")) for x in j)
        if any(isinstance(v, list) and v and isinstance(v[0], dict) and (v[0].get("key") or v[0].get("apiKey") or v[0].get("accessToken"))
               for v in j.values()):
            return True
    return False


def _extract(src, tmp_root):
    if os.path.isdir(src):
        return src
    ext = os.path.splitext(src)[1].lower()
    if ext not in (".zip",):
        raise SystemExit(f"不支持的升级包格式：{src}（需要 .zip 或已解压目录）")
    dest = os.path.join(tmp_root, "stage")
    with zipfile.ZipFile(src) as z:
        names = z.namelist()
        # 防止 zip 目录轰炸 / 路径穿越
        for n in names:
            if n.startswith("/") or ".." in n.replace("\\", "/").split("/"):
                raise SystemExit(f"升级包包含非法路径：{n}")
        z.extractall(dest)
    # 单层包裹目录（如 Marvis-Fusion-Python网关/）时下钻
    entries = [x for x in os.listdir(dest) if not x.startswith("__MACOSX")]
    if len(entries) == 1 and os.path.isdir(os.path.join(dest, entries[0])):
        dest = os.path.join(dest, entries[0])
    return dest


def install_into(src_dir, target, backup=True, dry_run=False, prune=True):
    """把 src_dir 无冲突合并到 target，返回报告 dict。"""
    if not os.path.exists(os.path.join(src_dir, "server.py")):
        raise SystemExit(f"升级包不完整：{src_dir} 里没有 server.py")
    new_ver = version_of(src_dir)
    rep = {"ok": True, "target": os.path.abspath(target), "fromVersion": version_of(target) if os.path.exists(target) else "",
           "toVersion": new_ver, "freshInstall": not os.path.exists(os.path.join(target, "server.py")),
           "backupDir": "", "updated": [], "added": [], "keptLocal": [], "removed": [], "unchanged": 0,
           "dryRun": bool(dry_run), "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    os.makedirs(target, exist_ok=True)
    target = os.path.abspath(target)
    src_files = _walk_files(src_dir)
    # 升级包不携带 data/ 运行时目录
    src_files = {k: v for k, v in src_files.items() if k.split("/", 1)[0] != "data"}

    old_manifest = {}
    mp = os.path.join(target, "manifest.json")
    if os.path.exists(mp):
        try:
            old_manifest = {k: v for k, v in (json.load(open(mp, encoding="utf-8")).get("files") or {}).items()}
        except Exception:
            old_manifest = {}
    old_files = _walk_files(target) if os.path.exists(os.path.join(target, "server.py")) else {}

    # 1) 备份旧版代码（不含 data/presets/skills/旧备份）
    if old_files and backup and not dry_run:
        bk_root = os.path.join(target, ".upgrade-backup")
        bk = os.path.join(bk_root, time.strftime("%Y%m%d-%H%M%S") + "-" + (rep["fromVersion"] or "old"))
        n_bk = 0
        for rel, p in old_files.items():
            top = rel.split("/", 1)[0]
            if top in PRESERVE_DIRS or rel in PROTECTED_SEED_FILES:
                continue
            dst = os.path.join(bk, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            try:
                shutil.copy2(p, dst); n_bk += 1
            except Exception:
                pass
        rep["backupDir"] = bk
        rep["backupFiles"] = n_bk

    # 2) 写入新文件
    for rel, sp in sorted(src_files.items()):
        if rel in ("manifest.json",):
            continue
        top = rel.split("/", 1)[0]
        if top in PRESERVE_DIRS:
            continue
        dp = os.path.join(target, rel)
        if rel in PROTECTED_SEED_FILES and os.path.exists(dp) and _seed_is_real(dp):
            rep["keptLocal"].append(rel)
            continue
        new_hash = sha256_file(sp)
        old_hash = sha256_file(dp) if os.path.exists(dp) else None
        if old_hash is None:
            if not dry_run:
                os.makedirs(os.path.dirname(dp), exist_ok=True)
                tmp = dp + ".upgrade-tmp"
                shutil.copy2(sp, tmp)
                os.replace(tmp, dp)
            rep["added"].append(rel)
        elif old_hash != new_hash:
            if not dry_run:
                os.makedirs(os.path.dirname(dp), exist_ok=True)
                tmp = dp + ".upgrade-tmp"
                shutil.copy2(sp, tmp)
                os.replace(tmp, dp)
            rep["updated"].append(rel)
        else:
            rep["unchanged"] += 1

    # 3) 清理旧版残留（只删代码类；只删旧 manifest 记录或旧版根目录 .py/web 脚本）
    if prune and old_files:
        for rel in sorted(old_files.keys()):
            if rel in src_files or rel in ("manifest.json",):
                continue
            top = rel.split("/", 1)[0]
            if top in PRESERVE_DIRS or rel in PROTECTED_SEED_FILES or rel in USER_FILES:
                continue
            # 只清理已知代码/文档类，保留用户自定义文件
            lower = rel.lower()
            managed = rel in old_manifest
            code_like = (rel.endswith(".py") and "/" not in rel) or (rel.startswith("web/") and rel.endswith((".js", ".html", ".css"))) \
                        or (rel.startswith("tools/") and rel.endswith(".py"))
            if not (managed or code_like):
                continue
            if not rel.lower().endswith(DELETE_EXTS):
                continue
            if not dry_run:
                try:
                    os.remove(os.path.join(target, rel))
                except Exception:
                    pass
            rep["removed"].append(rel)

    # 4) 新 manifest + 确保 data 目录存在
    if not dry_run:
        os.makedirs(os.path.join(target, "data"), exist_ok=True)
        write_manifest(target, version=new_ver)
    # 5) 升级后校验
    checks = {}
    for f in ("server.py", "mv_core.py"):
        p = os.path.join(target, f)
        checks[f] = os.path.exists(p)
    if not dry_run and checks.get("server.py"):
        try:
            py_compile.compile(os.path.join(target, "server.py"), doraise=True)
            checks["serverCompile"] = True
        except Exception as e:
            checks["serverCompile"] = False
            checks["compileError"] = str(e)[:200]
    rep["checks"] = checks
    rep["ok"] = all(bool(v) for k, v in checks.items() if k in ("server.py", "mv_core.py", "serverCompile"))
    rep["preservedDirs"] = sorted([d for d in ("data", "presets", "skills") if os.path.isdir(os.path.join(target, d))])
    return rep


def rollback(backup_dir, target):
    if not os.path.isdir(backup_dir):
        raise SystemExit(f"备份目录不存在：{backup_dir}")
    n = 0
    for rel, p in _walk_files(backup_dir).items():
        dp = os.path.join(target, rel)
        os.makedirs(os.path.dirname(dp), exist_ok=True)
        tmp = dp + ".rollback-tmp"
        shutil.copy2(p, tmp)
        os.replace(tmp, dp)
        n += 1
    write_manifest(target, version=version_of(target))
    return {"ok": True, "restoredFiles": n, "backupDir": backup_dir, "target": os.path.abspath(target),
            "version": version_of(target), "note": "已回滚代码文件；data/ 数据从未被改动，无需回滚"}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Marvis Fusion 无冲突升级引擎")
    ap.add_argument("--from", dest="src", help="新包 zip 或已解压目录")
    ap.add_argument("--to", dest="target", default=os.environ.get("FUSION_DIR") or os.path.join(os.path.expanduser("~"), "fusion"),
                    help="目标 fusion 目录（默认 $FUSION_DIR 或 ~/fusion）")
    ap.add_argument("--dry-run", action="store_true", help="只演练不写入")
    ap.add_argument("--no-backup", action="store_true", help="不备份旧版代码（不推荐）")
    ap.add_argument("--rollback", metavar="BACKUP_DIR", help="从备份目录回滚")
    ap.add_argument("--version-dir", metavar="DIR", help="只输出版本信息")
    ap.add_argument("--json", action="store_true", help="输出 JSON 报告")
    a = ap.parse_args(argv)
    if a.version_dir:
        d = a.version_dir
        mp = os.path.join(d, "manifest.json")
        info = {"dir": os.path.abspath(d), "version": version_of(d), "manifest": os.path.exists(mp)}
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    if a.rollback:
        rep = rollback(a.rollback, a.target)
        print(json.dumps(rep, ensure_ascii=False, indent=2) if a.json else
              f"已回滚 {rep['restoredFiles']} 个文件 → {rep['target']}（版本 {rep['version']}）")
        return 0
    if not a.src:
        ap.print_help()
        return 2
    tmp_root = tempfile.mkdtemp(prefix="fusion-upgrade-")
    try:
        src_dir = _extract(a.src, tmp_root)
        rep = install_into(src_dir, a.target, backup=not a.no_backup, dry_run=a.dry_run)
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        tag = "（演练，未写入）" if rep.get("dryRun") else ""
        print(f"[升级]{tag} {rep['fromVersion'] or '全新安装'} → {rep['toVersion']}  @ {rep['target']}")
        print(f"  新增 {len(rep['added'])} · 更新 {len(rep['updated'])} · 不变 {rep['unchanged']} · 清理旧文件 {len(rep['removed'])} · 保护本地文件 {len(rep['keptLocal'])}")
        if rep.get("keptLocal"):
            print("  已保留本地真实数据：" + ", ".join(rep["keptLocal"]))
        if rep.get("backupDir"):
            print(f"  旧版备份：{rep['backupDir']}（回滚：python upgrade.py --rollback \"{rep['backupDir']}\" --to \"{rep['target']}\"）")
        if rep.get("removed"):
            print("  清理残留：" + ", ".join(rep["removed"][:12]) + (" …" if len(rep["removed"]) > 12 else ""))
        print(f"  校验：{rep.get('checks')}")
        if rep["ok"]:
            print("  ✔ 升级完成。启动：python server.py（Windows 可双击 start-win.cmd）")
        else:
            print("  ✘ 校验失败，可用 --rollback 回滚")
    return 0 if rep.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())

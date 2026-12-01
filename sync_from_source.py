#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sync_from_source.py — 单一真源同步器（v1.2.0 / P0-4 防呆）

背景：旧流程用手工 ``cp C盘技能目录 → F盘开源仓库`` 同步，曾把已净化掉的内部生态
术语带回 GitHub，导致开源表述与 README「独立可用」承诺不一致。

本脚本把同步固化为「白名单复制 + 术语净化闸门 + 文档契约校验」三步：
  1. 只复制受管文件白名单（绝不碰 .git / dist / __pycache__）；
  2. 复制前扫描真源文本，若含内部生态术语 → 立即中止（先修真源，不把脏内容带过去）；
  3. 复制后调用目标仓库的 _check_docs.py，全部 PASS 才算同步成功。

默认：
  SOURCE = C:/Users/yongx/.workbuddy/skills/product-auto-verify
  TARGET = 本脚本所在目录（F 盘开源仓库）

用法：
  python sync_from_source.py                    # 用默认路径同步
  python sync_from_source.py --source <路径> --target <路径>
  python sync_from_source.py --dry-run          # 只列出将复制的文件，不落盘
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_SOURCE = Path(r"C:/Users/yongx/.workbuddy/skills/product-auto-verify")

# 受管文件白名单（相对路径）。新增文件必须显式加入，避免误带内部产物。
MANAGED = [
    "SKILL.md", "README.md", "README_EN.md", "使用说明.txt", "CHANGELOG.md",
    "PROVENANCE.md", "LICENSE", "icon-512.png", "_check_docs.py",
    "sync_from_source.py",
    "scripts/pav.py", "scripts/package.py",
    "scripts/pav_common.py", "scripts/pav_scanners.py", "scripts/pav_scanners_wx.py",
    "scripts/pav_scanners_webpy.py", "scripts/pav_fixers.py", "scripts/pav_reporters.py",
    "scripts/pav_commands.py", "scripts/pav_engine.py", "scripts/pav_cli.py",
    "scripts/pav_selftest.py",
    "references/issue-codes.md", "references/fix-permission-matrix.md",
    "templates/校验报告-模板.md", "templates/交接报告-模板.md",
]

TEXT_SUFFIX = (".md", ".py", ".txt")

# 检查器自身文件：其 INTERNAL_TERMS 列表必然含术语字面量，属于规则定义而非内部引用，豁免扫描。
SELF_CHECKERS = {"_check_docs.py", "sync_from_source.py"}

# 内部生态术语：真源中一旦出现即中止同步（防止回流到开源仓库）
INTERNAL_TERMS = [
    "vague-to-product", "fuzzy-reverse-flow", "v2p gate", "v2p ",
    "rfe pitfall", "PIT-0020", "PIT-",
]


def scan_terms(files: list[Path]) -> list[str]:
    hits = []
    for p in files:
        if not p.is_file() or p.suffix not in TEXT_SUFFIX:
            continue
        if p.name in SELF_CHECKERS:
            continue  # 检查器自身豁免
        low = p.read_text(encoding="utf-8", errors="replace").lower()
        for term in INTERNAL_TERMS:
            if term.lower() in low:
                hits.append("%s 含 '%s'" % (p.name, term))
    return hits


def main() -> int:
    ap = argparse.ArgumentParser(prog="sync_from_source")
    ap.add_argument("--source", default=str(DEFAULT_SOURCE), help="真源目录")
    ap.add_argument("--target", default=str(Path(__file__).resolve().parent), help="目标开源仓库目录")
    ap.add_argument("--dry-run", action="store_true", help="只列出将复制的文件，不落盘")
    args = ap.parse_args()

    src, dst = Path(args.source), Path(args.target)
    if not src.is_dir():
        print("ERROR: 真源目录不存在: %s" % src)
        return 2
    if not dst.is_dir():
        print("ERROR: 目标目录不存在: %s" % dst)
        return 2

    src_files = [src / rel for rel in MANAGED]
    missing = [str(p) for p in src_files if not p.is_file()]
    if missing:
        print("ERROR: 真源缺少受管文件: %s" % missing)
        return 2

    # 闸门 1：术语净化（真源必须干净）
    hits = scan_terms(src_files)
    if hits:
        print("ABORT: 真源含内部生态术语，请先净化真源再同步：")
        for h in hits:
            print("  - " + h)
        return 1
    print("[sync] 闸门1 术语净化：真源无内部生态术语 ✓")

    # 闸门 2：白名单复制
    for rel in MANAGED:
        s, d = src / rel, dst / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        if args.dry_run:
            print("[sync] (dry-run) would copy %s" % rel)
            continue
        if s.suffix in TEXT_SUFFIX:
            # newline='' 保留真源换行符，避免 Windows 默认 CRLF 转换造成逐字节 diff
            with open(s, "r", encoding="utf-8", newline="") as fh:
                content = fh.read()
            with open(d, "w", encoding="utf-8", newline="") as fh:
                fh.write(content)
        else:
            shutil.copy2(s, d)
        print("[sync] copied %s" % rel)
    if args.dry_run:
        return 0
    print("[sync] 闸门2 白名单复制：%d 个文件已同步 ✓" % len(MANAGED))

    # 闸门 3：目标仓库文档契约校验
    checker = dst / "_check_docs.py"
    if not checker.is_file():
        print("ERROR: 目标仓库缺少 _check_docs.py，无法执行契约校验")
        return 2
    r = subprocess.run([sys.executable, str(checker)],
                       capture_output=True, text=True, cwd=str(dst))
    tail = "\n".join(r.stdout.strip().splitlines()[-6:])
    print("[sync] 闸门3 文档契约校验：")
    print(tail)
    if r.returncode != 0:
        print("ABORT: 目标仓库 _check_docs.py 未全部通过，禁止视为同步成功。")
        return 1
    print("[sync] ✅ 同步完成，目标仓库可提交推送。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

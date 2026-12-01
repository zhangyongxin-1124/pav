#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""package.py — pav 技能可分发/可上架打包（零依赖）

用法：
    python scripts/package.py                 # 结构+市场字段检查 → 打包 → 回读校验 → 文档一致性校验
    python scripts/package.py --list          # 只列出会打进包的文件
    python scripts/package.py --out <路径>    # 指定输出 zip
    python scripts/package.py --no-check      # 跳过前置检查（不建议）

WorkBuddy 技能市场上架要求（本脚本强制校验）：
  1. ZIP 内只有一层顶层目录，目录名 = frontmatter 的 name
  2. <name>/SKILL.md 位于包根
  3. 层级不超过「根 / 二级目录 / 文件」（深度 ≤ 2）
  4. 含中文的文件名必须以 UTF-8 存储并带 UTF-8 标志位
  5. SKILL.md frontmatter 必填：name / display_name / display_name_en /
     description / description_zh / description_en / version / author
可复现：zip 内时间戳固定为 1980-01-01，同一份源码两次打包 SHA256 一致。
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPTS.parent

EXCLUDE_DIRS = {"__pycache__", ".git", ".github", "dist", "node_modules", ".vscode",
                ".idea", ".pav", "backup"}
EXCLUDE_GLOBS = ("*.pyc", "*.pyo", "*.tmp", "*.bak", "*.bak-*", ".DS_Store", "Thumbs.db",
                 "desktop.ini")

# 技能根目录允许出现的散文件（其余散落产物一律不打包）
ROOT_ALLOW = {"SKILL.md", "README.md", "README_EN.md", "使用说明.txt",
              "LICENSE", "CHANGELOG.md", "PROVENANCE.md", "_check_docs.py",
              "icon-512.png"}

# 上架 WorkBuddy 技能市场要求的 frontmatter 必填字段
MARKET_REQUIRED = ["name", "display_name", "display_name_en", "description",
                   "description_zh", "description_en", "version", "author"]

REQUIRED = ["SKILL.md", "README.md", "README_EN.md", "使用说明.txt", "LICENSE",
            "CHANGELOG.md", "PROVENANCE.md", "_check_docs.py",
            "scripts/pav.py", "scripts/pav_common.py", "scripts/pav_scanners.py",
            "scripts/pav_scanners_wx.py", "scripts/pav_scanners_webpy.py",
            "scripts/pav_fixers.py", "scripts/pav_reporters.py", "scripts/pav_commands.py",
            "scripts/pav_engine.py", "scripts/pav_cli.py", "scripts/pav_selftest.py",
            "scripts/package.py",
            "references/issue-codes.md", "references/fix-permission-matrix.md",
            "templates/校验报告-模板.md", "templates/交接报告-模板.md"]

FIXED_DATE = (1980, 1, 1, 0, 0, 0)


def log(msg: str) -> None:
    print(msg, flush=True)


def parse_frontmatter(text: str) -> dict:
    """轻量 frontmatter 解析（只取顶部标量键，够用于版本/字段校验）。"""
    meta = {}
    if not text.startswith("---"):
        return meta
    for line in text.split("\n")[1:]:
        if line.strip() == "---":
            break
        if not line or line.startswith((" ", "\t", "-")) or ":" not in line:
            continue
        k, _, v = line.partition(":")
        meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta


def structure_check() -> int:
    bad = 0
    for rel in REQUIRED:
        if not (SKILL_ROOT / rel).is_file():
            log(f"  [缺失] {rel}")
            bad += 1
    for py in sorted((SKILL_ROOT / "scripts").glob("*.py")):
        r = subprocess.run([sys.executable, "-m", "py_compile", str(py)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            log(f"  [编译失败] {py.name}:\n{r.stderr.strip()[:400]}")
            bad += 1
    meta = parse_frontmatter((SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8"))
    if not meta.get("version"):
        log("  [缺失] SKILL.md 无 version")
        bad += 1
    log(f"结构检查：{'通过' if not bad else '%d 项问题' % bad}（版本 {meta.get('version', '?')}）")
    return bad


def market_check() -> int:
    text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    meta = parse_frontmatter(text)
    bad = 0
    for f in MARKET_REQUIRED:
        if not meta.get(f):
            log(f"  [市场必填缺失] {f}")
            bad += 1
    if len(meta.get("description", "")) > 1200:
        log(f"  [警告] description 长度 {len(meta.get('description', ''))}，市场展示可能被截断")
    try:
        yaml = __import__("yaml")
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
        if not m:
            log("  [YAML] frontmatter 缺失")
            bad += 1
        else:
            try:
                data = yaml.safe_load(m.group(1))
                if not isinstance(data, dict):
                    log("  [YAML] frontmatter 未解析为键值映射")
                    bad += 1
            except yaml.YAMLError as e:
                log(f"  [YAML] 严格解析失败: {str(e)[:200]}")
                bad += 1
    except ImportError:
        log("  [提示] 未安装 PyYAML，跳过严格 YAML 校验")
    log(f"市场字段检查：{'通过' if not bad else '%d 项问题' % bad}")
    return bad


def verify_zip(zip_path: Path, name: str) -> int:
    bad = 0
    with zipfile.ZipFile(zip_path) as z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        tops = {n.split("/")[0] for n in names}
        if tops != {name}:
            log(f"  [顶层目录异常] 期望 {name}，实际 {tops}")
            bad += 1
        if f"{name}/SKILL.md" not in names:
            log("  [缺少] SKILL.md 不在包根目录")
            bad += 1
        too_deep = [n for n in names if n.strip("/").count("/") > 2]
        if too_deep:
            log(f"  [层级] {len(too_deep)} 个条目超过两级目录，示例: {too_deep[0]}")
            bad += 1
        for i in infos:
            if all(ord(c) < 128 for c in i.filename):
                continue
            if not (i.flag_bits & 0x800):
                log(f"  [编码] 中文名缺少 UTF-8 标志位：{i.filename}")
                bad += 1
        junk = [n for n in names if "__pycache__" in n or n.endswith((".pyc", ".tmp", ".bak"))]
        if junk:
            log(f"  [残留] 缓存/临时文件：{junk[:3]}")
            bad += 1
        zh = sum(1 for n in names if any("\u4e00" <= c <= "\u9fff" for c in n))
        log(f"回读校验：{len(infos)} 条目，其中含中文名的 {zh} 个"
            f" — {'通过' if not bad else '%d 项问题' % bad}")
    return bad


def iter_files():
    for p in sorted(SKILL_ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(SKILL_ROOT)
        if any(part in EXCLUDE_DIRS for part in rel.parts):
            continue
        if any(p.match(g) for g in EXCLUDE_GLOBS):
            continue
        if len(rel.parts) == 1 and rel.name not in ROOT_ALLOW:
            log(f"  [跳过根目录散文件] {rel.name}")
            continue
        yield p, rel


def pack(dist: Path, name: str, version: str, out_path: Path | None = None) -> Path:
    dist.mkdir(exist_ok=True)
    out = out_path if out_path else dist / f"{name}-v{version}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p, rel in iter_files():
            zi = zipfile.ZipInfo(f"{name}/" + str(rel).replace("\\", "/"), date_time=FIXED_DATE)
            zi.external_attr = 0o644 << 16
            z.writestr(zi, p.read_bytes())
    return out


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(prog="package")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--no-check", action="store_true")
    ap.add_argument("--out", help="指定输出 zip 路径")
    args = ap.parse_args()

    meta = parse_frontmatter((SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8"))
    name = meta.get("name", "").strip() or SKILL_ROOT.name
    version = meta.get("version", "0.0.0")

    if args.list:
        n = 0
        for _, rel in iter_files():
            print(f"  {rel}")
            n += 1
        log(f"共 {n} 个文件")
        return 0

    log(f"打包 {name} v{version}")
    if not args.no_check:
        log("— 结构检查 —")
        if structure_check():
            return 1
        log("— 市场字段检查 —")
        if market_check():
            return 1
        log("— 文档一致性检查 —")
        r = subprocess.run([sys.executable, str(SKILL_ROOT / "_check_docs.py")])
        if r.returncode != 0:
            log("文档一致性未通过，停止打包（版本号/说明文档必须与代码一致）。")
            return 1

    out = pack(SKILL_ROOT / "dist", name, version, Path(args.out) if args.out else None)
    log(f"已生成：{out}")
    log(f"大小：{out.stat().st_size / 1024:.1f} KB")
    log(f"SHA256：{sha256(out)}")
    log("— 回读校验 —")
    if verify_zip(out, name):
        log("回读校验未通过：请勿上传。")
        return 1
    log("— 包内文档一致性 —")
    r = subprocess.run([sys.executable, str(SKILL_ROOT / "_check_docs.py"), "--zip", str(out)])
    if r.returncode != 0:
        log("包内文档与代码不一致，请勿上传。")
        return 1
    log("✅ 可上传：结构、市场字段、编码、版本一致性全部通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

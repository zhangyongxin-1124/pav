#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_check_docs.py — pav 发版文档一致性校验（零依赖）

用法：
    python _check_docs.py                     # 校验源码目录内文档与代码一致
    python _check_docs.py --zip dist/xxx.zip  # 额外校验发布包内的文档与代码一致

校验项：
  1. SKILL.md frontmatter 具备市场上架必填字段，name 与技能目录名一致
  2. 版本号三处一致：SKILL.md / scripts/pav_common.py 的 VERSION / CHANGELOG.md 首条
  3. README.md、README_EN.md、使用说明.txt 均声明同一版本号
  4. 文档中出现的命令名在 CLI 中真实存在（防"写了不存在的命令"）
  5. --zip：包内全部 .py 与本地逐字节一致（防止打进旧版）
  6. 开源净化：SKILL.md / scripts / references 不含内部生态术语
  7. 可执行契约：真实调用 CLI 验证 sense 退出码=0、--json 可被 json.loads 解析

v1.2.0：适配模块化拆分 —— 代码检查跨 scripts/ 下全部 .py 文件合并扫描。

任一项不过 → 退出码 1，禁止发布。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILL_MD = ROOT / "SKILL.md"
ENTRY_PY = ROOT / "scripts" / "pav.py"
SCRIPTS_DIR = ROOT / "scripts"
CHANGELOG = ROOT / "CHANGELOG.md"
DOCS = ["README.md", "README_EN.md", "使用说明.txt"]

# 参与代码一致性校验的模块（v1.2.0 模块化拆分）
CODE_MODULES = ["pav.py", "pav_common.py", "pav_scanners.py", "pav_scanners_wx.py",
                "pav_scanners_webpy.py", "pav_fixers.py", "pav_reporters.py",
                "pav_commands.py", "pav_engine.py", "pav_cli.py", "pav_selftest.py",
                "package.py"]

MARKET_REQUIRED = ["name", "display_name", "display_name_en", "description",
                   "description_zh", "description_en", "version", "author"]

# 开源副本禁止出现的内部生态术语（只在本工作流内有意义的名称/命令）
INTERNAL_TERMS = [
    "vague-to-product", "fuzzy-reverse-flow", "v2p gate", "v2p ",
    "rfe pitfall", "PIT-0020", "PIT-",
]

results: list[tuple[bool, str]] = []


def check(ok: bool, msg: str) -> None:
    results.append((ok, msg))
    print(("PASS  " if ok else "FAIL  ") + msg, flush=True)


def frontmatter(text: str) -> dict:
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


def code_version(text: str) -> str | None:
    m = re.search(r'^VERSION\s*=\s*"([\d.]+)"', text, re.M)
    return m.group(1) if m else None


def changelog_version(text: str) -> str | None:
    m = re.search(r"^##\s*v?([\d.]+)", text, re.M)
    return m.group(1) if m else None


def cli_commands(text: str) -> set[str]:
    return set(re.findall(r'add_parser\(\s*"([a-z_]+)"', text))


def doc_commands(*texts: str) -> set[str]:
    found = set()
    for t in texts:
        found |= set(re.findall(r"pav\.py[^\n]*?\b(sense|diagnose|evaluate|plan|fix|verify|loop|optimize|report|selftest|rollback)\b", t))
    return found


def all_code_text() -> str:
    """合并 scripts/ 下全部 .py 源码文本（模块化后行为跨模块）。"""
    parts = []
    for m in CODE_MODULES:
        p = SCRIPTS_DIR / m
        if p.is_file():
            parts.append(p.read_text(encoding="utf-8"))
    return "\n".join(parts)


def oss_purity_check(texts: dict[str, str]) -> None:
    hits = []
    for rel, text in texts.items():
        low = text.lower()
        for term in INTERNAL_TERMS:
            if term.lower() in low:
                hits.append("%s 含 '%s'" % (rel, term))
    check(not hits, "开源净化：无内部生态术语（命中: %s）" % (hits or "无"))


def executable_contract_check() -> None:
    with tempfile.TemporaryDirectory(prefix="pav_contract_") as td:
        proj = Path(td)
        (proj / "app.json").write_text('{"pages": []}', encoding="utf-8")
        py = sys.executable
        r = subprocess.run([py, str(ENTRY_PY), "sense", "--project", str(proj)],
                           capture_output=True, text=True)
        check(r.returncode == 0, "契约：sense 退出码=0（实际 %d，stderr=%s）" % (
            r.returncode, r.stderr.strip()[:80]))
        rj = subprocess.run([py, str(ENTRY_PY), "sense", "--project", str(proj), "--json"],
                            capture_output=True, text=True)
        try:
            payload = json.loads(rj.stdout)
            ok = rj.returncode == 0 and isinstance(payload.get("issues"), list)
        except Exception as e:
            ok = False
            payload = {"err": str(e)}
        check(ok, "契约：sense --json 输出可解析且含 issues 列表（实际 rc=%d, %s）" % (
            rj.returncode, str(payload)[:80]))


def local_checks() -> str | None:
    skill_text = SKILL_MD.read_text(encoding="utf-8")
    code_text = all_code_text()
    meta = frontmatter(skill_text)

    for f in MARKET_REQUIRED:
        check(bool(meta.get(f)), "frontmatter 必填字段 %s = %s" % (f, meta.get(f, "（缺失）")[:60]))
    check(meta.get("name") == ROOT.name, "frontmatter name(%s) 与目录名(%s) 一致" % (meta.get("name"), ROOT.name))

    v_skill = meta.get("version")
    v_code = code_version(code_text)
    v_log = changelog_version(CHANGELOG.read_text(encoding="utf-8"))
    check(v_skill == v_code, "SKILL.md 版本(%s) == 代码 VERSION(%s)" % (v_skill, v_code))
    check(v_skill == v_log, "SKILL.md 版本(%s) == CHANGELOG 首条(%s)" % (v_skill, v_log))

    for d in DOCS:
        p = ROOT / d
        if not p.is_file():
            check(False, "文档存在：%s" % d)
            continue
        t = p.read_text(encoding="utf-8")
        check(v_skill in t, "%s 声明版本 %s" % (d, v_skill))

    cmds_code = cli_commands(code_text)
    used = doc_commands(skill_text, (ROOT / "使用说明.txt").read_text(encoding="utf-8"),
                        (ROOT / "README_EN.md").read_text(encoding="utf-8"))
    missing = sorted(used - cmds_code)
    check(not missing, "文档提到的命令在 CLI 中均存在（缺失: %s）" % (missing or "无"))

    # 关键行为描述与代码一致（模块化后跨模块合并文本检查）
    check("MAX_FIX_ATTEMPTS = 3" in code_text, "代码中 3 次尝试上限存在（文档承诺）")
    check('"utf-8-sig"' in code_text and code_text.index('"utf-8-sig"') < code_text.index('"utf-8", "gbk"'),
          "read_text 编码顺序为 utf-8-sig 优先（文档承诺 BOM 兼容）")
    check("is_junk_file" in code_text, "临时/锁文件过滤函数存在（文档承诺）")
    check("PROFILES" in code_text and "detect_profile" in code_text,
          "生态 profile 分包存在（v1.2.0/A1 承诺）")
    check("IGNORE_MARKERS" in code_text, "行内 pav:ignore 豁免存在（v1.2.0/A3 承诺）")

    # 开源净化检查（覆盖 SKILL.md / scripts / references 全部文本）
    oss_texts = {"SKILL.md": skill_text}
    for m in CODE_MODULES:
        p = SCRIPTS_DIR / m
        if p.is_file():
            oss_texts["scripts/" + m] = p.read_text(encoding="utf-8")
    ref_dir = ROOT / "references"
    if ref_dir.is_dir():
        for p in ref_dir.glob("*.md"):
            oss_texts["references/" + p.name] = p.read_text(encoding="utf-8")
    oss_purity_check(oss_texts)

    executable_contract_check()
    return v_skill


def zip_checks(zip_path: Path, expect_version: str | None) -> None:
    if not zip_path.is_file():
        check(False, "发布包存在：%s" % zip_path)
        return
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        tops = {n.split("/")[0] for n in names}
        check(len(tops) == 1, "包内顶层目录唯一：%s" % (tops,))
        top = next(iter(tops))
        check(top + "/SKILL.md" in names, "包根存在 SKILL.md")
        check(not [n for n in names if n.strip("/").count("/") > 2], "包内层级不超过两级")
        check(not [n for n in names if "__pycache__" in n or n.endswith(".pyc")], "无缓存残留")

        for rel in ("SKILL.md", "README.md", "使用说明.txt", "LICENSE",
                    "scripts/pav.py", "references/issue-codes.md"):
            check(top + "/" + rel in names, "包内含 %s" % rel)
        # 模块化后：所有代码模块都必须在包内且与本地逐字节一致
        for m in CODE_MODULES:
            rel = "scripts/" + m
            check(top + "/" + rel in names, "包内含 %s" % rel)
            if top + "/" + rel in names:
                z_bytes = z.read(top + "/" + rel)
                local_bytes = (SCRIPTS_DIR / m).read_bytes()
                check(hashlib.sha256(z_bytes).hexdigest() == hashlib.sha256(local_bytes).hexdigest(),
                      "包内 %s 与本地逐字节一致（非旧版）" % m)

        z_skill = z.read(top + "/SKILL.md").decode("utf-8")
        z_ver = frontmatter(z_skill).get("version")
        check(z_ver == expect_version, "包内 SKILL.md 版本(%s) == 本地(%s)" % (z_ver, expect_version))
        z_common = z.read(top + "/scripts/pav_common.py").decode("utf-8")
        check(code_version(z_common) == expect_version,
              "包内 pav_common.py VERSION(%s) == 本地(%s)" % (code_version(z_common), expect_version))
        z_doc = z.read(top + "/使用说明.txt").decode("utf-8")
        check(expect_version in z_doc, "包内使用说明声明版本 %s" % expect_version)


def main() -> int:
    ap = argparse.ArgumentParser(prog="_check_docs")
    ap.add_argument("--zip", help="发布包路径，额外校验包内文档")
    args = ap.parse_args()

    print("— pav 文档一致性校验 —")
    version = local_checks()
    if args.zip:
        print("— 发布包内容校验 —")
        zip_checks(Path(args.zip), version)

    bad = [m for ok, m in results if not ok]
    print("\n结果：%d 项通过，%d 项未通过" % (len(results) - len(bad), len(bad)))
    if bad:
        print("未通过项：")
        for m in bad:
            print("  - " + m)
        return 1
    print("✅ 全部 PASS，可发布。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

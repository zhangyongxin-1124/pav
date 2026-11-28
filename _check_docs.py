#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""_check_docs.py — pav 发版文档一致性校验（零依赖）

用法：
    python _check_docs.py                     # 校验源码目录内文档与代码一致
    python _check_docs.py --zip dist/xxx.zip  # 额外校验发布包内的文档与代码一致

校验项：
  1. SKILL.md frontmatter 具备市场上架必填字段，name 与技能目录名一致
  2. 版本号三处一致：SKILL.md / scripts/pav.py 的 VERSION / CHANGELOG.md 首条
  3. README.md、README_EN.md、使用说明.txt 均声明同一版本号
  4. 文档中出现的命令名在 CLI 中真实存在（防"写了不存在的命令"）
  5. --zip：包内 SKILL.md 与 pav.py 的版本、内容哈希与本地一致（防止打进旧版）
  6. 开源净化：SKILL.md / pav.py / references 不含内部生态术语（v1.1.2/P0-4）
  7. 可执行契约：真实调用 CLI 验证 sense 退出码=0、--json 可被 json.loads 解析（v1.1.2/P0-1、P1-7）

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
PAV_PY = ROOT / "scripts" / "pav.py"
CHANGELOG = ROOT / "CHANGELOG.md"
DOCS = ["README.md", "README_EN.md", "使用说明.txt"]

MARKET_REQUIRED = ["name", "display_name", "display_name_en", "description",
                   "description_zh", "description_en", "version", "author"]

# v1.1.2/P0-4：开源副本禁止出现的内部生态术语（只在本工作流内有意义的名称/命令）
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


def code_version(pav_py_text: str) -> str | None:
    m = re.search(r'^VERSION\s*=\s*"([\d.]+)"', pav_py_text, re.M)
    return m.group(1) if m else None


def changelog_version(text: str) -> str | None:
    m = re.search(r"^##\s*v?([\d.]+)", text, re.M)
    return m.group(1) if m else None


def cli_commands(pav_py_text: str) -> set[str]:
    """从 argparse 注册处提取子命令名。"""
    return set(re.findall(r'add_parser\(\s*"([a-z_]+)"', pav_py_text))


def doc_commands(*texts: str) -> set[str]:
    found = set()
    for t in texts:
        found |= set(re.findall(r"pav\.py[^\n]*?\b(sense|diagnose|evaluate|plan|fix|verify|loop|optimize|report|selftest|rollback)\b", t))
    return found


def oss_purity_check(texts: dict[str, str]) -> None:
    """v1.1.2/P0-4：开源副本（SKILL.md/pav.py/references）不得含内部生态术语。"""
    hits = []
    for rel, text in texts.items():
        low = text.lower()
        for term in INTERNAL_TERMS:
            if term.lower() in low:
                hits.append("%s 含 '%s'" % (rel, term))
    check(not hits, "开源净化：无内部生态术语（命中: %s）" % (hits or "无"))


def executable_contract_check() -> None:
    """v1.1.2/P0-1、P1-7：真正调用 CLI，验证行为契约而非硬编码字符串。"""
    with tempfile.TemporaryDirectory(prefix="pav_contract_") as td:
        proj = Path(td)
        (proj / "app.json").write_text('{"pages": []}', encoding="utf-8")
        py = sys.executable
        # 契约 1：sense 退出码必须为 0（旧版因 lambda 元组返回被 sys.exit 当错误消息 → 退出 1）
        r = subprocess.run([py, str(PAV_PY), "sense", "--project", str(proj)],
                           capture_output=True, text=True)
        check(r.returncode == 0, "契约：sense 退出码=0（实际 %d，stderr=%s）" % (
            r.returncode, r.stderr.strip()[:80]))
        # 契约 2：sense --json 输出必须是可解析 JSON 且含 issues 字段
        rj = subprocess.run([py, str(PAV_PY), "sense", "--project", str(proj), "--json"],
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
    pav_text = PAV_PY.read_text(encoding="utf-8")
    meta = frontmatter(skill_text)

    for f in MARKET_REQUIRED:
        check(bool(meta.get(f)), "frontmatter 必填字段 %s = %s" % (f, meta.get(f, "（缺失）")[:60]))
    check(meta.get("name") == ROOT.name, "frontmatter name(%s) 与目录名(%s) 一致" % (meta.get("name"), ROOT.name))

    v_skill = meta.get("version")
    v_code = code_version(pav_text)
    v_log = changelog_version(CHANGELOG.read_text(encoding="utf-8"))
    check(v_skill == v_code, "SKILL.md 版本(%s) == pav.py VERSION(%s)" % (v_skill, v_code))
    check(v_skill == v_log, "SKILL.md 版本(%s) == CHANGELOG 首条(%s)" % (v_skill, v_log))

    for d in DOCS:
        p = ROOT / d
        if not p.is_file():
            check(False, "文档存在：%s" % d)
            continue
        t = p.read_text(encoding="utf-8")
        check(v_skill in t, "%s 声明版本 %s" % (d, v_skill))

    cmds_code = cli_commands(pav_text)
    used = doc_commands(skill_text, (ROOT / "使用说明.txt").read_text(encoding="utf-8"),
                        (ROOT / "README_EN.md").read_text(encoding="utf-8"))
    missing = sorted(used - cmds_code)
    check(not missing, "文档提到的命令在 CLI 中均存在（缺失: %s）" % (missing or "无"))

    # 关键行为描述与代码一致（防止文档承诺了代码没做的铁边界）
    check("MAX_FIX_ATTEMPTS = 3" in pav_text, "代码中 3 次尝试上限存在（文档承诺）")
    check('"utf-8-sig"' in pav_text and pav_text.index('"utf-8-sig"') < pav_text.index('"utf-8", "gbk"'),
          "read_text 编码顺序为 utf-8-sig 优先（文档承诺 BOM 兼容）")
    check("is_junk_file" in pav_text, "临时/锁文件过滤函数存在（文档承诺）")

    # v1.1.2/P0-4：开源净化检查（覆盖 SKILL.md / pav.py / references 全部文本）
    oss_texts = {"SKILL.md": skill_text, "scripts/pav.py": pav_text}
    ref_dir = ROOT / "references"
    if ref_dir.is_dir():
        for p in ref_dir.glob("*.md"):
            oss_texts["references/" + p.name] = p.read_text(encoding="utf-8")
    oss_purity_check(oss_texts)

    # v1.1.2/P0-1、P1-7：可执行契约测试（文档承诺 → 代码行为）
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

        z_skill = z.read(top + "/SKILL.md").decode("utf-8")
        z_pav = z.read(top + "/scripts/pav.py").decode("utf-8")
        z_ver = frontmatter(z_skill).get("version")
        check(z_ver == expect_version, "包内 SKILL.md 版本(%s) == 本地(%s)" % (z_ver, expect_version))
        check(code_version(z_pav) == expect_version,
              "包内 pav.py VERSION(%s) == 本地(%s)" % (code_version(z_pav), expect_version))
        check(hashlib.sha256(z_pav.encode("utf-8")).hexdigest()
              == hashlib.sha256(PAV_PY.read_bytes()).hexdigest(),
              "包内 pav.py 与本地逐字节一致（非旧版）")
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

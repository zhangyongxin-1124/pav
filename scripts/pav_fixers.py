#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pav_fixers — 受控修复层（v1.2.0/A4：精确替换 + https 探测 + diff 附件）。

铁边界落地：
  - 改动前沙箱备份（sandbox_backup），可一键回滚（restore_backup）
  - fix_typo 按命中行精确替换（不再全文 re.sub，避免误改合法第三方/自定义 API）
  - http→https 先 HEAD 探测目标是否真支持 https，探测失败降级 L1 补丁（不自动改）
  - 每次自动修复默认生成 unified diff 附件到 .pav/diffs/，随报告交付
"""

import difflib
import json
import os
import re
import shutil
import time

from pav_common import MAX_FIX_ATTEMPTS, now, pav_dir, read_text, save_json, load_json

try:
    import urllib.request
    _HAS_URLLIB = True
except Exception:  # pragma: no cover
    _HAS_URLLIB = False


def sandbox_backup(project, rel_files):
    """改动前备份原文件到 .pav/backup/<ts>/，返回备份目录。"""
    ts = time.strftime("%Y%m%d-%H%M%S")
    bdir = os.path.join(pav_dir(project), "backup", ts)
    for rel in rel_files:
        src = os.path.join(project, rel.replace("/", os.sep))
        if not os.path.exists(src):
            continue
        dst = os.path.join(bdir, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
    return bdir


def restore_backup(project, bdir):
    for root, _, files in os.walk(bdir):
        for f in files:
            src = os.path.join(root, f)
            rel = os.path.relpath(src, bdir)
            dst = os.path.join(project, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)


def write_diff(project, bdir, rel):
    """生成 unified diff 附件（原备份 vs 当前文件），写入 .pav/diffs/。返回路径或 None。"""
    old_path = os.path.join(bdir, rel.replace("/", os.sep))
    cur_path = os.path.join(project, rel.replace("/", os.sep))
    old, _ = read_text(old_path)
    cur, _ = read_text(cur_path)
    if old is None or cur is None or old == cur:
        return None
    diff = list(difflib.unified_diff(old.splitlines(), cur.splitlines(),
                                     fromfile="a/" + rel, tofile="b/" + rel, lineterm=""))
    if not diff:
        return None
    ddir = os.path.join(pav_dir(project), "diffs")
    os.makedirs(ddir, exist_ok=True)
    dname = "%s_%s.diff" % (time.strftime("%Y%m%d-%H%M%S"), os.path.basename(rel).replace(".", "_"))
    dpath = os.path.join(ddir, dname)
    with open(dpath, "w", encoding="utf-8") as f:
        f.write("\n".join(diff) + "\n")
    return dpath


def https_available(url, timeout=3):
    """HEAD 探测 https 版 URL 是否可用。返回 True/False；无法探测（离线/库缺失）返回 None。"""
    if not _HAS_URLLIB:
        return None
    target = "https://" + url[len("http://"):] if url.startswith("http://") else url
    req = urllib.request.Request(target, method="HEAD",
                                 headers={"User-Agent": "pav-https-probe/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status < 400
    except Exception:
        # 无法确认（离线 / 目标不支持 HEAD / 证书问题）→ 视为"不确定"，不自动改
        return None


def gen_patch(project, iss, suggestion_lines=None):
    """L1：生成 unified diff 补丁到 .pav/patches/，不落真实文件。"""
    full = os.path.join(project, iss["file"].replace("/", os.sep))
    old, _ = read_text(full)
    if old is None:
        return None
    old_lines = old.splitlines(keepends=True)
    if iss["fix"] == "patch" and iss["code"] in ("PAV-S-001", "PAV-U-001", "PAV-S-002"):
        new_lines = list(old_lines)
        idx = min(iss["line"] - 1, len(new_lines) - 1)
        if 0 <= idx < len(new_lines):
            new_lines[idx] = "// [pav L1 待审批] " + new_lines[idx].lstrip() if not new_lines[idx].lstrip().startswith("//") else new_lines[idx]
    else:
        new_lines = old_lines
    diff = difflib.unified_diff(old_lines, new_lines,
                                fromfile="a/" + iss["file"], tofile="b/" + iss["file"])
    pdir = os.path.join(pav_dir(project), "patches")
    os.makedirs(pdir, exist_ok=True)
    pname = "%s_%s_L%s.diff" % (iss["code"].replace("-", "_"), os.path.basename(iss["file"]), iss["level"][1])
    with open(os.path.join(pdir, pname), "w", encoding="utf-8") as f:
        f.write("".join(diff) if any(diff) else "# 无自动差异可生成，需人工修改。提示：%s" % iss["hint"])
    return os.path.join(pdir, pname)


def _apply_console_clean(text, hits):
    """移除指定行号的 console.log / print 调试行（v1.2.0 扩展：同时支持 Python print）。"""
    lines = text.splitlines()
    removed = 0
    pat = re.compile(r"^\s*(?:console\.log\s*\(.*\)\s*;?|print\s*\(.*\))\s*$")
    out = []
    for no, ln in enumerate(lines, 1):
        if no in hits and pat.match(ln):
            removed += 1
            continue
        out.append(ln)
    return "\n".join(out), removed


def _apply_typo_line(text, wrong_name, right, line_no):
    """v1.2.0/A4：只替换命中行内的 wx.<wrong>，不全文 re.sub（避免误改第三方/自定义 wx API）。"""
    lines = text.splitlines()
    if line_no < 1 or line_no > len(lines):
        return None, 0
    line = lines[line_no - 1]
    pat = re.compile(r"\bwx\.%s\b" % re.escape(wrong_name))
    if not pat.search(line):
        return None, 0
    new_line = pat.sub("wx." + right, line, count=1)
    if new_line == line:
        return None, 0
    lines[line_no - 1] = new_line
    return "\n".join(lines), 1


def apply_fix(ctx, iss):
    """应用 L0 修复。返回 (ok, detail, diff_path)。失败抛异常由调用方计数。"""
    rel = iss["file"]
    full = os.path.join(ctx["project"], rel.replace("/", os.sep))
    text, enc = read_text(full)
    if text is None:
        return False, "文件不可读", None
    diff_path = None

    if iss["fix"] == "remove_console_log":
        hits = json.loads(iss.get("hint") or "[]")
        if not hits:
            return False, "无目标行", None
        new_text, removed = _apply_console_clean(text, hits)
        if removed == 0:
            return False, "目标行已不存在（可能已被修复）", None
        with open(full, "w", encoding=enc or "utf-8") as f:
            f.write(new_text)
        return True, "移除 %d 行调试输出" % removed, None

    if iss["fix"] == "fix_typo":
        wrong = re.search(r"wx\.([A-Za-z_][A-Za-z0-9_]*)", iss["evidence"])
        right = iss.get("hint")
        line_no = iss.get("line", 0)
        if not (wrong and right):
            return False, "缺少替换目标", None
        new_text, n = _apply_typo_line(text, wrong.group(1), right, line_no)
        if not new_text or n == 0:
            return False, "命中行内未找到替换目标（可能已修复或行号漂移）", None
        with open(full, "w", encoding=enc or "utf-8") as f:
            f.write(new_text)
        return True, "第 %d 行 wx.%s → wx.%s" % (line_no, wrong.group(1), right), None

    if iss["fix"] in ("create_missing_page", "create_missing_component"):
        created = []
        for raw in iss["evidence"].replace("缺少: ", "").split(","):
            path = raw.strip()
            if not path or path in ctx["files"]:
                continue
            fullp = os.path.join(ctx["project"], path.replace("/", os.sep))
            os.makedirs(os.path.dirname(fullp), exist_ok=True)
            if path.endswith(".js"):
                body = ("Component({\n  data: {},\n  methods: {}\n})\n"
                        if iss["fix"] == "create_missing_component"
                        else "Page({\n  data: {},\n  onLoad(options) {}\n})\n")
            elif path.endswith(".wxml"):
                body = '<view class="pav-placeholder">页面/组件建设中（pav 自动补齐占位，请替换为真实实现）</view>\n'
            elif path.endswith(".wxss"):
                body = '.pav-placeholder { padding: 32rpx; color: #999; }\n'
            else:
                body = '{\n  "usingComponents": {}\n}\n'
            with open(fullp, "w", encoding="utf-8") as f:
                f.write(body)
            created.append(path)
        if not created:
            return False, "无缺失文件可创建（可能已存在）", None
        return True, "已创建占位: " + ", ".join(created), None

    if iss["fix"] == "http_to_https":
        url = iss.get("evidence", "")
        if not url.startswith("http://"):
            return False, "证据不含明文 http URL", None
        # v1.2.0/A4：先探测 https 是否可用，不可用/不确定 → 不自动改，由调用方降级 L1
        probe = https_available(url)
        if probe is not True:
            return False, "https 探测未通过（不可用或离线无法确认），降级 L1 补丁待人工确认", None
        new_text = text.replace(url, "https://" + url[len("http://"):], 1)
        if new_text == text:
            return False, "未发生替换", None
        with open(full, "w", encoding=enc or "utf-8") as f:
            f.write(new_text)
        return True, "%s → https（已探测可用）" % url[:60], None

    return False, "该问题无 L0 修复动作", None


def write_handover(project, record):
    """B3：超限交接报告。"""
    hp = os.path.join(pav_dir(project), "交接报告.md")
    lines = ["# 修复交接报告（pav 自动生成 %s）" % now(), "",
             "以下问题自动修复尝试已达上限 %d 次，交回人工处理：" % MAX_FIX_ATTEMPTS, ""]
    for r in record:
        lines.append("- **%s** `%s:%s` — %s\n  - 尝试记录：%s\n  - 建议：%s" % (
            r["code"], r["file"], r["line"], r["msg"],
            "；".join(r["attempts"]) or "（无成功尝试）", r["hint"] or "见改进方案"))
    lines += ["", "> 边界：本工具在达到尝试上限后停止，不做无限循环，也不静默放弃。"]
    with open(hp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return hp

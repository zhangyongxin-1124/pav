#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pav_scanners_webpy — Web 前端 / Python 后端专属扫描器（v1.2.0 生态分包新增）。

让非小程序项目不再"失明"（解劣势 1）。
"""

import json
import os
import re

from pav_common import issue


# ---------------------------------------------------------------- Web 前端专属

def scan_web_deadlink(ctx):
    """HTML 引用的本地资源（img src / link href / script src）不存在 → 破图/样式失效。"""
    out = []
    ref_pat = re.compile(r"""(?:src|href)\s*=\s*["']([^"']+)["']""")
    for rel, text in ctx["files"].items():
        if not rel.endswith((".html", ".vue")):
            continue
        for m in ref_pat.finditer(text):
            ref = m.group(1).strip()
            if not ref or ref.startswith(("http://", "https://", "//", "#", "data:", "javascript:", "{{")):
                continue
            path = ref.split("?")[0].split("#")[0]
            if not path or path.startswith(("/@", "@", "~")):
                continue
            if path.startswith("/"):
                path = path[1:]
            else:
                base = os.path.dirname(rel)
                path = os.path.normpath((base + "/" + path) if base else path).replace("\\", "/")
            if path and not os.path.exists(os.path.join(ctx["project"], path)):
                line = text[:m.start()].count("\n") + 1
                out.append(issue("PAV-W-001", "amber", "L2", rel, line,
                                 "引用的本地资源不存在（破图/样式或脚本失效）", ref,
                                 "补资源文件或修正路径", fix="none"))
    return out


# ---------------------------------------------------------------- Python 专属

def scan_py_print_debug(ctx):
    """Python print 调试残留（≥3 处）。"""
    out = []
    pat = re.compile(r"^\s*print\s*\(.*\)\s*$")
    for rel, text in ctx["files"].items():
        if not rel.endswith(".py"):
            continue
        hits = [i + 1 for i, ln in enumerate(text.splitlines()) if pat.match(ln)]
        if len(hits) >= 3:
            out.append(issue("PAV-P-001", "yellow", "L0", rel, hits[0],
                             "print 调试残留 %d 处（泄露内部信息+噪音）" % len(hits),
                             "行: " + ",".join(map(str, hits[:10])),
                             fix="remove_console_log", hint=json.dumps(hits)))
    return out


def scan_py_bare_except(ctx):
    """裸 except: 吞掉所有异常（掩盖错误，难排查）。"""
    out = []
    pat = re.compile(r"^\s*except\s*:\s*$")
    for rel, text in ctx["files"].items():
        if not rel.endswith(".py"):
            continue
        hits = [i + 1 for i, ln in enumerate(text.splitlines()) if pat.match(ln)]
        if hits:
            out.append(issue("PAV-P-002", "yellow", "L2", rel, hits[0],
                             "裸 except 吞异常 %d 处（掩盖错误，难以排查）" % len(hits),
                             "首现行 %d" % hits[0], "至少捕获具体异常类型并记录日志", fix="none"))
    return out


WEB_SCANNERS = [scan_web_deadlink]

PY_SCANNERS = [scan_py_print_debug, scan_py_bare_except]

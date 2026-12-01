#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pav_scanners — 通用扫描器 + 生态分组注册（v1.2.0 生态分包）。

分组策略（解劣势 1「生态强绑小程序」）：
  - 本文件 COMMON：任何生态都适用（JSON 语法/密钥/明文 http/本地地址/调试残留/TODO/热点/宽松相等/重复代码）
  - pav_scanners_wx：仅微信小程序（页面/导航/wx API/组件/UI 层）
  - pav_scanners_webpy：Web 前端 + Python 后端专属
"""

import json
import re

from pav_common import SECRETS_PAT, issue, issue_key
from pav_scanners_wx import WECHAT_SCANNERS
from pav_scanners_webpy import WEB_SCANNERS, PY_SCANNERS


# ---------------------------------------------------------------- 通用扫描器

def scan_json_syntax(ctx):
    out = []
    for item in ctx["errors"]:
        rel = item.get("file", "?") if isinstance(item, dict) else str(item)
        err = item.get("error", "") if isinstance(item, dict) else ""
        out.append(issue("PAV-F-001", "red", "L1", rel, 0,
                         "JSON 解析失败（语法错误），页面/配置可能整体失效",
                         err, "修正 JSON 语法（常见：尾逗号、单引号、注释）"))
    return out


def scan_secrets(ctx):
    out = []
    for rel, text in ctx["files"].items():
        if not rel.endswith((".js", ".ts", ".json", ".py", ".vue", ".html")):
            continue
        for m in SECRETS_PAT.finditer(text):
            line = text[:m.start()].count("\n") + 1
            out.append(issue("PAV-S-001", "red", "L1", rel, line,
                             "疑似密钥/凭证硬编码在前端代码（泄露即事故）",
                             m.group(0)[:80].replace(m.group(2), "***"),
                             "移到后端/云函数或环境配置，前端不得持有", fix="patch"))
    return out


def scan_insecure_http(ctx):
    out = []
    pat = re.compile(r"""['"`](http://(?!localhost|127\.0\.0\.1)[^'"`\s]{6,})['"`]""")
    for rel, text in ctx["files"].items():
        if not rel.endswith((".js", ".ts", ".wxml", ".json", ".py", ".vue", ".html")):
            continue
        for m in pat.finditer(text):
            line = text[:m.start()].count("\n") + 1
            out.append(issue("PAV-S-002", "amber", "L1", rel, line,
                             "明文 http 请求（小程序正式版强制 https，会被拦截）",
                             m.group(1), "改为 https 或配置合法域名", fix="http_to_https"))
    return out


def scan_localhost_hardcode(ctx):
    """本地地址硬编码：本地测试通过≠线上可用，上线后必炸。"""
    out = []
    pat = re.compile(r"""['"`](https?://(?:localhost|127\.0\.0\.1)[^'"`\s]*)['"`]""")
    for rel, text in ctx["files"].items():
        if not rel.endswith((".js", ".ts", ".json", ".py", ".vue")):
            continue
        for m in pat.finditer(text):
            line = text[:m.start()].count("\n") + 1
            out.append(issue("PAV-U-001", "red", "L1", rel, line,
                             "硬编码本地地址（本地测试通过≠线上可用，历史高频坑）",
                             m.group(1), "提取为环境配置/全局 BASE_URL", fix="patch"))
    return out


def scan_console_log(ctx):
    out = []
    pat = re.compile(r"^\s*console\.log\s*\(.*\)\s*;?\s*$")
    for rel, text in ctx["files"].items():
        if not rel.endswith((".js", ".ts")):
            continue
        hits = [i + 1 for i, ln in enumerate(text.splitlines()) if pat.match(ln)]
        if len(hits) >= 3:
            out.append(issue("PAV-M-001", "yellow", "L0", rel, hits[0],
                             "console.log 调试残留 %d 处（泄露内部实现+噪音）" % len(hits),
                             "行: " + ",".join(map(str, hits[:10])),
                             fix="remove_console_log", hint=json.dumps(hits)))
    return out


def scan_todo(ctx):
    out = []
    pat = re.compile(r"(TODO|FIXME|HACK|XXX)\b[:：]?(.{0,60})")
    for rel, text in ctx["files"].items():
        if rel.endswith(".json"):
            continue
        for m in pat.finditer(text):
            line = text[:m.start()].count("\n") + 1
            out.append(issue("PAV-M-002", "info", "L2", rel, line,
                             "未完成标记 %s" % m.group(1), (m.group(2) or "").strip(),
                             "纳入改进计划逐条消化", fix="none"))
    return out


def _complexity(text):
    n = 1
    for pat in (r"\bif\b", r"\bfor\b", r"\bwhile\b", r"\bcase\b", r"\bcatch\b",
                r"&&", r"\|\|", r"\?\s*[^:]+\s*:"):
        n += len(re.findall(pat, text))
    return n


def scan_hotspots(ctx, long_file=400, long_func=60, cx=15):
    out = []
    for rel, text in ctx["files"].items():
        if not rel.endswith((".js", ".ts", ".py", ".vue")):
            continue
        lines = text.splitlines()
        if len(lines) > long_file:
            out.append(issue("PAV-M-003", "amber", "L2", rel, 0,
                             "超长文件 %d 行（> %d），改动热点、缺陷密度高" % (len(lines), long_file),
                             "", "拆分模块（见改进方案）", fix="plan_only"))
        if rel.endswith((".js", ".ts")):
            func_pat = re.compile(r"^\s*(?:async\s+)?(?:function\s+(\w+)|(\w+)\s*\([^)]*\)\s*\{)", re.M)
            for m in func_pat.finditer(text):
                name = m.group(1) or m.group(2) or "(anonymous)"
                start = text.find("{", m.start())
                if start < 0:
                    continue
                depth, i = 1, start + 1
                while i < len(text) and depth:
                    if text[i] == "{":
                        depth += 1
                    elif text[i] == "}":
                        depth -= 1
                    i += 1
                body = text[start:i]
                fl = body.count("\n")
                c = _complexity(body)
                if fl > long_func or c > cx:
                    line = text[:m.start()].count("\n") + 1
                    out.append(issue("PAV-M-004", "yellow", "L2", rel, line,
                                     "函数 %s 过长/过复杂（%d 行, 复杂度≈%d）" % (name, fl, c),
                                     "", "拆分职责、提前返回、提取子函数", fix="plan_only"))
    return out


def scan_loose_equality(ctx):
    out = []
    pat = re.compile(r"[^=!<>]==[^=]")
    for rel, text in ctx["files"].items():
        if not rel.endswith((".js", ".ts")):
            continue
        hits = [ln_no for ln_no, ln in enumerate(text.splitlines(), 1) if pat.search(ln)]
        if len(hits) >= 5:
            out.append(issue("PAV-M-005", "yellow", "L2", rel, hits[0],
                             "宽松相等(==) %d 处（隐式类型转换易埋雷）" % len(hits),
                             "首现行 %d" % hits[0], "统一改 === / !==", fix="none"))
    return out


def scan_duplication(ctx, min_block=8):
    out = []
    seen = {}
    for rel, text in ctx["files"].items():
        if not rel.endswith((".js", ".ts", ".wxss", ".css", ".py")):
            continue
        lines = [l.strip() for l in text.splitlines() if len(l.strip()) > 20]
        for i in range(len(lines) - min_block + 1):
            block = "\n".join(lines[i:i + min_block])
            h = hash(block)
            if h in seen and seen[h][0] != rel:
                prev_rel, prev_ln = seen[h]
                out.append(issue("PAV-M-006", "yellow", "L2", rel, i + 1,
                                 "与 %s:%d 存在 ≥%d 行重复代码" % (prev_rel, prev_ln, min_block),
                                 "", "提取公共函数/ mixin", fix="none"))
                break
            elif h not in seen:
                seen[h] = (rel, i + 1)
    return out


# ---------------------------------------------------------------- 分组注册

COMMON_SCANNERS = [
    scan_json_syntax, scan_secrets, scan_insecure_http, scan_localhost_hardcode,
    scan_console_log, scan_todo, scan_hotspots, scan_loose_equality, scan_duplication,
]

ALL_SCANNERS = COMMON_SCANNERS + WECHAT_SCANNERS + WEB_SCANNERS + PY_SCANNERS


def scanners_for_profile(profile):
    if profile == "wechat-miniprogram":
        return COMMON_SCANNERS + WECHAT_SCANNERS
    if profile == "web-frontend":
        return COMMON_SCANNERS + WEB_SCANNERS
    if profile == "python-backend":
        return COMMON_SCANNERS + PY_SCANNERS
    if profile == "all":
        return ALL_SCANNERS
    # 兜底：全量
    return COMMON_SCANNERS + WECHAT_SCANNERS


def run_all_scanners(ctx, profile=None):
    """按生态 profile 运行对应扫描器。扫描器自身故障降级 PAV-X-999，不中断闭环。"""
    prof = profile or ctx.get("profile") or "wechat-miniprogram"
    issues = []
    for s in scanners_for_profile(prof):
        try:
            issues.extend(s(ctx))
        except Exception as e:
            issues.append(issue("PAV-X-999", "info", "L2", "(scanner)", 0,
                                "扫描器 %s 异常: %s" % (s.__name__, e), "", "", fix="none"))
    # 行内豁免过滤（v1.2.0/A3）：命中 pav:ignore 标记行的 issue 一律剔除
    if ctx.get("ignored"):
        ignored = ctx["ignored"]
        issues = [i for i in issues
                  if not (i["file"] in ignored and i["line"] in ignored[i["file"]])]
    # 去重
    uniq, seen = [], set()
    for i in issues:
        k = issue_key(i)
        if k not in seen:
            seen.add(k)
            uniq.append(i)
    sev_rank = {"red": 0, "amber": 1, "yellow": 2, "info": 3}
    uniq.sort(key=lambda x: (sev_rank.get(x["severity"], 9), x["file"], x["line"]))
    return uniq

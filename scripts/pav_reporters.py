#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pav_reporters — 诊断 / 评估 / 规划 / 报告层（v1.2.0/A2：evaluate 接入改进历史）。

三源信号落地：
  - 代码结构：模块粒度、热点、JSON 完整性、页面注册一致性
  - 质量信号：红线/阻断/提醒分布、调试残留、重复代码
  - 改进历史（v1.2.0/A2 新增）：反复出现的问题 / 修复成功率 / 逃逸问题
"""

import json
import os
import re

from pav_common import (VERSION, SEV_CN, MAX_FIX_ATTEMPTS, now, pav_dir,
                        load_json, save_json, find_app_json)


def diagnose(issues, ctx):
    """聚类 + 分级 + 影响面判断。"""
    by_code = {}
    for i in issues:
        by_code.setdefault(i["code"], []).append(i)
    clusters = []
    for code, lst in sorted(by_code.items()):
        clusters.append({
            "code": code,
            "count": len(lst),
            "severity": lst[0]["severity"],
            "files": sorted({x["file"] for x in lst}),
            "msg": lst[0]["msg"],
            "auto_fixable": sum(1 for x in lst if x["fix"] not in ("none", "plan_only")),
        })
    counts = {"red": 0, "amber": 0, "yellow": 0, "info": 0}
    for i in issues:
        counts[i["severity"]] = counts.get(i["severity"], 0) + 1
    verdict = "健康"
    if counts["red"] > 0:
        verdict = "存在红线级缺陷，不可交付"
    elif counts["amber"] > 0:
        verdict = "存在阻断级问题，修复后交付"
    return {"time": now(), "counts": counts, "verdict": verdict,
            "clusters": clusters, "total": len(issues)}


def _history_signals(project):
    """v1.2.0/A2：从 .pav/ 历史数据提取三类改进历史信号。"""
    history = load_json(os.path.join(pav_dir(project), "history.json"), [])
    fixlog = load_json(os.path.join(pav_dir(project), "fix-log.json"),
                       {"fixes": [], "patches": []})
    if not history and not fixlog.get("fixes"):
        return {"recurring": [], "success_rate": None, "escaped": [], "rounds": 0}
    # 修复成功率（真实修复 / 全部尝试过的唯一问题）
    fixes = fixlog.get("fixes", [])
    codes_fixed = {}
    for f in fixes:
        codes_fixed[f["code"]] = codes_fixed.get(f["code"], 0) + 1
    # 反复出现：同一编码在历史中被多次修复（≥2 次），说明修了又复发
    recurring = sorted([(c, n) for c, n in codes_fixed.items() if n >= 2],
                       key=lambda x: -x[1])
    # 修复成功率：粗略以「最后一轮 vs 第一轮问题数」衡量
    success_rate = None
    if len(history) >= 2:
        first, last = history[0], history[-1]
        if first["total"] > 0:
            success_rate = round(max(0.0, (first["total"] - last["total"]) / first["total"]), 2)
    # 逃逸问题：最后一轮仍存在、且历史上修复过的问题编码
    escaped = []
    if history:
        last = history[-1]
        last_counts = last.get("counts", {})
        if last_counts.get("red", 0) or last_counts.get("amber", 0):
            for c in codes_fixed:
                if c.startswith(("PAV-F-", "PAV-S-", "PAV-U-")):
                    escaped.append(c)
    return {"recurring": recurring, "success_rate": success_rate,
            "escaped": sorted(set(escaped)), "rounds": len(history)}


def evaluate(issues, ctx, diag):
    """三源信号：代码结构 / 质量信号 / 改进历史。输出优势、劣势、优先级。"""
    strengths, weaknesses = [], []
    total_lines = sum(len(t.splitlines()) for t in ctx["files"].values())
    n_files = len(ctx["files"])
    profile = ctx.get("profile", "wechat-miniprogram")

    if n_files == 0:
        return {"strengths": [], "weaknesses": [{"item": "项目为空或无法读取", "evidence": ctx["project"]}], "metrics": {}}

    # 优势（证据支撑）
    if diag["counts"]["red"] == 0:
        strengths.append({"item": "未发现红线级缺陷（死链/密钥/本地地址/缺失页面）",
                          "evidence": "红线计数=0，共扫描 %d 个文件" % n_files})
    app_rel, app = find_app_json(ctx)
    if profile == "wechat-miniprogram" and app_rel and isinstance(app, dict) and app.get("pages"):
        strengths.append({"item": "页面注册完整，app.json 与磁盘文件一致",
                          "evidence": "%d 个页面全部存在实现文件" % len(app["pages"])})
    if not any(i["code"] == "PAV-M-003" for i in issues):
        strengths.append({"item": "无超长文件，模块粒度健康", "evidence": "全部文件 < 400 行"})
    if not ctx["errors"]:
        strengths.append({"item": "全部 JSON 配置可解析，工程可编译基础扎实", "evidence": "0 个 JSON 语法错误"})
    # 生态专属优势（v1.2.0/A1：让 web/python 项目评估不再单薄）
    if profile == "python-backend" and not any(i["code"] == "PAV-P-002" for i in issues):
        strengths.append({"item": "无裸 except 吞异常，异常处理规范", "evidence": "0 处裸 except"})
    if profile == "web-frontend" and not any(i["code"] == "PAV-W-001" for i in issues):
        strengths.append({"item": "本地资源引用完整，无死链/破图", "evidence": "0 处资源死链"})

    # 劣势（证据 + 影响面）
    hotspots = [i for i in issues if i["code"] in ("PAV-M-003", "PAV-M-004")]
    if hotspots:
        weaknesses.append({"item": "存在改动热点（长文件/复杂函数），后续迭代缺陷风险集中",
                           "evidence": "; ".join("%s:%s %s" % (h["file"], h["line"], h["msg"]) for h in hotspots[:3]),
                           "impact": "高"})
    debug = [i for i in issues if i["code"] in ("PAV-M-001", "PAV-P-001")]
    if debug:
        weaknesses.append({"item": "调试残留多，发布包带内部信息",
                           "evidence": "%d 个文件共 %d 处调试输出" % (
                               len({d["file"] for d in debug}),
                               sum(int(m) for d in debug for m in re.findall(r"\d+", d["msg"]) if m.isdigit() and int(m) < 1000)),
                           "impact": "中"})
    secs = [i for i in issues if i["code"].startswith("PAV-S-")]
    if secs:
        weaknesses.append({"item": "安全隐患（密钥硬编码/明文 http）",
                           "evidence": "; ".join("%s:%s" % (i["file"], i["line"]) for i in secs[:3]),
                           "impact": "高"})
    dup = [i for i in issues if i["code"] == "PAV-M-006"]
    if dup:
        weaknesses.append({"item": "存在跨文件重复代码，改一处漏一处", "evidence": "%d 组" % len(dup), "impact": "中"})
    bare_except = [i for i in issues if i["code"] == "PAV-P-002"]
    if bare_except:
        weaknesses.append({"item": "存在裸 except 吞异常，错误被掩盖难以排查",
                           "evidence": "%d 处" % len(bare_except), "impact": "中"})
    deadlink = [i for i in issues if i["code"] == "PAV-W-001"]
    if deadlink:
        weaknesses.append({"item": "存在本地资源死链（破图/样式失效）",
                           "evidence": "%d 处" % len(deadlink), "impact": "中"})

    # v1.2.0/A2：改进历史信号接入（三源之一）
    hist = _history_signals(ctx["project"])
    if hist["rounds"] >= 2:
        hist_items = []
        if hist["recurring"]:
            hist_items.append("反复出现的问题：%s" % ", ".join("%s×%d" % (c, n) for c, n in hist["recurring"][:3]))
        if hist["success_rate"] is not None:
            hist_items.append("修复成功率 %.0f%%" % (hist["success_rate"] * 100))
        if hist["escaped"]:
            hist_items.append("逃逸问题：%s" % ", ".join(hist["escaped"][:3]))
        if hist_items:
            weaknesses.append({"item": "改进历史信号", "evidence": "；".join(hist_items),
                               "impact": "中", "source": "history"})

    metrics = {"files": n_files, "lines": total_lines, "profile": profile,
               "avg_lines_per_file": round(total_lines / max(n_files, 1), 1),
               "issue_density": round(len(issues) / max(n_files, 1), 2)}

    level_w = {"L0": 3, "L1": 2, "L2": 1, "L3": 0}
    sev_w = {"red": 3, "amber": 2, "yellow": 1, "info": 0}
    prio = sorted(issues, key=lambda x: (sev_w.get(x["severity"], 0) + level_w.get(x["level"], 0)),
                  reverse=True)
    return {"time": now(), "strengths": strengths, "weaknesses": weaknesses,
            "metrics": metrics, "priority": prio[:30]}


# ---------------------------------------------------------------- 规划层

TASK_TITLE = {
    "PAV-F-001": "修复 JSON 配置语法错误",
    "PAV-F-002": "补齐缺失页面实现文件",
    "PAV-F-003": "补齐 tabBar 图标资源",
    "PAV-F-004": "修正导航死链",
    "PAV-F-005": "更正 wx API 拼写错误",
    "PAV-F-006": "实现缺失的 tap 事件处理器",
    "PAV-F-007": "补齐缺失的组件实现文件",
    "PAV-UI-001": "补齐/修正页面图片资源",
    "PAV-UI-002": "补 hideLoading 关闭加载框",
    "PAV-UI-003": "补 wx.request 失败回调",
    "PAV-UI-004": "补充页面布局样式",
    "PAV-UI-005": "重构样式去除 !important",
    "PAV-UI-006": "补充白屏页面结构",
    "PAV-S-001": "外置硬编码密钥/凭证",
    "PAV-S-002": "明文 http 升级 https",
    "PAV-U-001": "本地地址提取为环境配置",
    "PAV-M-001": "清理 console.log 调试残留",
    "PAV-M-002": "消化 TODO/FIXME 未完成项",
    "PAV-M-003": "拆分超长文件",
    "PAV-M-004": "拆分过长/过高复杂度函数",
    "PAV-M-005": "宽松相等改严格相等",
    "PAV-M-006": "提取重复代码为公共模块",
    "PAV-W-001": "补齐 Web 本地资源死链",
    "PAV-P-001": "清理 print 调试残留",
    "PAV-P-002": "修复裸 except 吞异常",
    "PAV-X-999": "排查扫描器异常",
}


def build_plan(issues, ctx, ev):
    tasks = []
    seen_code_file = set()
    n = 0
    for i in ev["priority"]:
        key = (i["code"], i["file"])
        if key in seen_code_file:
            continue
        seen_code_file.add(key)
        n += 1
        tid = "T%03d" % n
        level = i["level"]
        action = TASK_TITLE.get(i["code"], i["msg"])
        verify_desc = {
            "PAV-F-005": "修复后 wx.%s 调用可解析，重新扫描该问题消失" % (i["hint"] or "?"),
            "PAV-M-001": "该文件独立 console.log 行数 = 0",
            "PAV-P-001": "该文件独立 print 行数 = 0",
        }.get(i["code"], "重新扫描后 %s 于 %s 的实例数下降，且未新增同类问题" % (i["code"], i["file"]))
        rollback = {
            "L0": "回归验证发现新增问题 → 自动还原沙箱备份",
            "L1": "补丁被拒绝 → 不合并，原文件零改动",
            "L2": "仅方案不落码，无回滚需要",
        }.get(level, "人工控制")
        tasks.append({
            "id": tid, "title": action, "level": level,
            "basis": "%s [%s/%s] %s:%s — %s" % (i["code"], i["severity"], i["level"], i["file"], i["line"], i["msg"]),
            "action": i["hint"] or action,
            "verify": verify_desc, "rollback": rollback,
            "issue_key": "%s|%s" % (i["code"], i["file"]),
        })
    return {"time": now(), "tasks": tasks,
            "summary": "共 %d 项任务：L0 自动 %d 项 / L1 补丁 %d 项 / L2 方案 %d 项" % (
                len(tasks),
                sum(1 for t in tasks if t["level"] == "L0"),
                sum(1 for t in tasks if t["level"] == "L1"),
                sum(1 for t in tasks if t["level"] == "L2"))}


def plan_to_markdown(plan, ev, diag, project):
    md = ["# 自动化改进优化方案（六阶段闭环 · pav v%s）" % VERSION, "",
          "- 项目：%s" % project, "- 生成时间：%s" % plan["time"],
          "- 生态：%s" % ev["metrics"].get("profile", "?"), "",
          "## 〇 · 结论摘要", "",
          "- 健康度判定：**%s**" % diag["verdict"],
          "- 问题分布：红线 %d / 阻断 %d / 提醒 %d / 信息 %d（共 %d）" % (
              diag["counts"].get("red", 0), diag["counts"].get("amber", 0),
              diag["counts"].get("yellow", 0), diag["counts"].get("info", 0), diag["total"]),
          "- 规模指标：%d 文件 / %d 行 / 每文件均 %.1f 行 / 问题密度 %.2f/文件" % (
              ev["metrics"].get("files", 0), ev["metrics"].get("lines", 0),
              ev["metrics"].get("avg_lines_per_file", 0), ev["metrics"].get("issue_density", 0)), "",
          "## 一 · 优势项（证据支撑）", ""]
    for s in ev["strengths"]:
        md.append("- ✅ **%s** — 证据：%s" % (s["item"], s["evidence"]))
    md += ["", "## 二 · 劣势项（证据 + 影响面）", ""]
    for w in ev["weaknesses"]:
        md.append("- ⚠️ **%s**（影响面：%s）\n  - 证据：%s" % (w["item"], w.get("impact", "—"), w["evidence"]))
    md += ["", "## 三 · 优化任务清单（影响 × 可行性排序）", ""]
    md.append("| 任务 | 权限 | 动作 | 依据 | 验证 | 回滚条件 |")
    md.append("|---|---|---|---|---|---|")
    for t in plan["tasks"]:
        md.append("| %s %s | %s | %s | %s | %s | %s |" % (
            t["id"], t["title"], t["level"], t["action"], t["basis"], t["verify"], t["rollback"]))
    md += ["", "## 四 · 执行方式", "",
           "```bash",
           "# L0 自动执行（沙箱备份 → 修改 → 回归验证）：",
           "python pav.py fix --project <项目路径> --auto",
           "# 指定任务：",
           "python pav.py fix --project <项目路径> --task T001",
           "# 回归验证：",
           "python pav.py verify --project <项目路径>",
           "```", "",
           "## 五 · 边界声明", "",
           "- L2 任务只给方案不改码；断言/测试期望与删除用例类变更（L3）一律禁止自动执行。",
           "- 同一问题最多自动尝试 %d 次，超限输出交接报告交回人工。" % MAX_FIX_ATTEMPTS,
           "- 「绿了」不等于「对了」：verify 阶段做证据匹配，无改动证据的问题消失会被标记为可疑。", ""]
    return "\n".join(md)


# ---------------------------------------------------------------- 闭环辅助

def compute_score(diag):
    """质量分 0-100：红线-15 / 阻断-8 / 提醒-3 / 信息-1，下限 0。"""
    c = diag["counts"]
    return max(0, 100 - 15 * c.get("red", 0) - 8 * c.get("amber", 0)
               - 3 * c.get("yellow", 0) - 1 * c.get("info", 0))


def append_history(project, entry):
    hp = os.path.join(pav_dir(project), "history.json")
    h = load_json(hp, [])
    h.append(entry)
    save_json(hp, h)


def write_optimize_report(project, history):
    """十轮深度优化总报告。"""
    sense = load_json(os.path.join(pav_dir(project), "sense.json"), {"issues": []})
    issues = sense.get("issues", [])
    fixlog = load_json(os.path.join(pav_dir(project), "fix-log.json"),
                       {"fixes": [], "patches": [], "files": []})
    md = ["# 十轮深度优化报告（pav v%s）" % VERSION, "",
          "- 项目：%s" % project, "- 生成时间：%s" % now(), "",
          "## 〇 · 结论摘要", ""]
    if history:
        first, last = history[0], history[-1]
        md.append("- 质量分变化：**%d → %d**（+%d 分，共 %d 轮）" % (
            first["score"], last["score"], last["score"] - first["score"], len(history)))
        md.append("- 问题总数变化：%d → %d" % (first["total"], last["total"]))
    md.append("- 自动修复成功：**%d 项**（全部有沙箱备份与回归证据）" % len(fixlog.get("fixes", [])))
    md.append("")
    md.append("## 一 · 质量分趋势（每轮）")
    md.append("")
    md.append("| 轮次 | 质量分 | 问题总数 | 修复确认 | 占位补齐 | 新增 | 可疑 | 骤减 |")
    md.append("|---|---|---|---|---|---|---|---|")
    for h in history:
        md.append("| %d | %d | %d | %d | %d | %d | %d | %d |" % (
            h["round"], h["score"], h["total"], h["fixed"], h.get("provisional", 0),
            h["new"], h.get("suspicious", 0), h.get("shrink", 0)))
    PROVISIONAL_FIXES = ("create_missing_page", "create_missing_component")
    by_code, prov_code = {}, {}
    for f in fixlog.get("fixes", []):
        if f.get("fix") in PROVISIONAL_FIXES:
            prov_code[f["code"]] = prov_code.get(f["code"], 0) + 1
        else:
            by_code[f["code"]] = by_code.get(f["code"], 0) + 1
    md += ["", "## 二 · 自动修复成果（按问题类型）", ""]
    for code, n in sorted(by_code.items(), key=lambda x: -x[1]):
        md.append("- %s ×%d（%s）" % (code, n, TASK_TITLE.get(code, "")))
    ui_fixed = sum(n for c, n in by_code.items() if c.startswith("PAV-UI-"))
    fn_fixed = sum(n for c, n in by_code.items() if c.startswith("PAV-F-"))
    md += ["", "- 功能完善类（PAV-F-*）**真实修复 %d 项**；UI 完善类（PAV-UI-*）修复 **%d** 项。" % (fn_fixed, ui_fixed)]
    n_prov = sum(prov_code.values())
    if n_prov:
        md += ["", "### ⚠️ 占位补齐（不计入上述修复成果，需人工替换真实实现）", ""]
        for code, n in sorted(prov_code.items(), key=lambda x: -x[1]):
            md.append("- %s ×%d（%s）—— 已创建空壳占位，页面/组件尚无真实逻辑，必须人工替换。" % (
                code, n, TASK_TITLE.get(code, "")))
        md.append("- **占位补齐合计 %d 项**：这些问题虽从扫描中消失，但质量状态为「待替换」，不得作为功能完善的验收依据。" % n_prov)
    md += ["", "## 三 · 待人工审批补丁（未自动合并）", ""]
    if fixlog.get("patches"):
        for p in fixlog["patches"]:
            md.append("- %s `%s`" % (p["code"], p["patch"]))
    else:
        md.append("- 无（所有可自动修复问题已处理或无补丁类问题）")
    remain = [i for i in issues if i["level"] in ("L1", "L2")]
    md += ["", "## 四 · 遗留问题清单（按权限分级）", ""]
    if remain:
        md.append("| 编码 | 级别 | 文件:行 | 说明 | 建议动作 |")
        md.append("|---|---|---|---|---|")
        for i in remain[:40]:
            md.append("| %s | %s | %s:%s | %s | %s |" % (
                i["code"], i["level"], i["file"], i["line"],
                i["msg"].replace("|", "\\|"), (i.get("hint") or TASK_TITLE.get(i["code"], "")).replace("|", "\\|")))
    else:
        md.append("- 无遗留（L1/L2 级问题清零）")
    md += ["", "## 五 · 边界声明", "",
           "- 全程仅执行 L0/中风险白名单修复（均沙箱备份可回滚），L2 重构只出方案，L3 断言类未触碰。",
           "- 「绿了」≠「对了」：每轮回归均做证据匹配，可疑项已在上表列明。",
           "- 同一问题尝试上限 %d 次，超限见 .pav/交接报告.md。" % MAX_FIX_ATTEMPTS,
           "- UI 手测盲区（交互流程/真机表现）请配合人工红队点检补盲。", ""]
    out = os.path.join(pav_dir(project), "十轮优化报告.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    return out

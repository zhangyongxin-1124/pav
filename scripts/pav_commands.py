#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pav_commands — 单阶段命令实现（fix / verify / rollback / report）。"""

import json
import os
from collections import Counter

from pav_common import (SEV_CN, MAX_FIX_ATTEMPTS, FIX_TIER, now, pav_dir,
                        load_json, save_json, load_project, issue_key, read_text)
from pav_scanners import run_all_scanners
from pav_reporters import diagnose, evaluate, build_plan, plan_to_markdown
from pav_fixers import (sandbox_backup, restore_backup, gen_patch, apply_fix,
                        write_handover, write_diff)


# ---------------------------------------------------------------- 执行（fix）

def cmd_fix(args):
    project = args.project
    profile = getattr(args, "profile", "auto")
    state_p = os.path.join(pav_dir(project), "attempts.json")
    state = load_json(state_p, {})
    issues = load_json(os.path.join(pav_dir(project), "sense.json"), {}).get("issues", [])
    fixlog = load_json(os.path.join(pav_dir(project), "fix-log.json"),
                       {"fixes": [], "patches": [], "handover": [], "files": []})
    if not issues:
        print("[fix] 未找到 sense.json 或无问题记录，请先运行 sense")
        return 1
    todo = []
    if args.task:
        plan = load_json(os.path.join(pav_dir(project), "plan.json"), {})
        todo = [i for i in issues if issue_key(i) in [t.get("issue_key") for t in plan.get("tasks", []) if t["id"] == args.task]]
        if not todo:
            todo = [i for i in issues if i["file"] == args.task or i["code"] == args.task]
    else:
        auto_level = getattr(args, "auto_level", "low")
        for i in issues:
            fix = i.get("fix")
            tier = FIX_TIER.get(fix)
            if tier == "low":
                todo.append(i)
            elif tier == "medium" and auto_level == "medium":
                todo.append(i)
            elif i.get("level") == "L1" and fix == "patch":
                if state.get(issue_key(i), {"n": 0})["n"] == 0:
                    todo.append(i)
    # --auto 语义：未显式 --auto 且未指定 --task → 只预演、不落码
    explicit_auto = bool(getattr(args, "auto", False)) or bool(getattr(args, "task", None))
    if not explicit_auto:
        print("[fix] 未指定 --auto：预演模式，仅列出计划操作，不修改任何文件（确认请加 --auto）。")
        if not todo:
            print("[fix] 当前无可自动修复项（low/medium 白名单内）。")
        for i in todo:
            print("  · [%s/%s] %s %s:%s — %s（动作:%s）" % (
                i["severity"], i["level"], i["code"], i["file"], i["line"], i["msg"], i.get("fix")))
        print("[fix] 共 %d 项待执行（预演，未落码）。" % len(todo))
        return 0
    applied, patched, handed = 0, 0, []
    touched = set()
    for i in todo:
        k = issue_key(i)
        att = state.get(k, {"n": 0, "attempts": []})
        if att["n"] >= MAX_FIX_ATTEMPTS:
            continue
        fix = i.get("fix")
        tier = FIX_TIER.get(fix)
        if tier in ("low", "medium"):
            bdir = sandbox_backup(project, [i["file"]])
            try:
                ok, detail, _ = apply_fix(load_project(project, profile=profile), i)
            except Exception as e:
                ok, detail = False, "异常: %s" % e
            # v1.2.0/A4：http→https 探测失败 → 降级 L1 补丁，不自动改
            if fix == "http_to_https" and not ok and "降级 L1" in detail:
                p = gen_patch(project, i)
                att["n"] += 1
                att["attempts"].append("[%s] 降级 L1 补丁: %s" % (now(), p))
                state[k] = att
                if p:
                    fixlog["patches"].append({"time": now(), "key": k, "patch": p, "code": i["code"]})
                    patched += 1
                continue
            att["n"] += 1
            att["attempts"].append("[%s] %s: %s" % (now(), "OK" if ok else "FAIL", detail))
            state[k] = att
            if ok:
                touched.add(i["file"])
                dpath = write_diff(project, bdir, i["file"])
                fixlog["fixes"].append({"time": now(), "key": k, "backup": bdir, "detail": detail,
                                        "file": i["file"], "code": i["code"], "fix": fix,
                                        "diff": dpath})
                fixlog["files"].append(i["file"])
                applied += 1
            elif att["n"] >= MAX_FIX_ATTEMPTS:
                handed.append({"code": i["code"], "file": i["file"], "line": i["line"],
                               "msg": i["msg"], "hint": i["hint"], "attempts": att["attempts"]})
        elif fix == "patch":
            p = gen_patch(project, i)
            att["n"] += 1
            att["attempts"].append("[%s] PATCH 生成: %s" % (now(), p))
            state[k] = att
            if p:
                fixlog["patches"].append({"time": now(), "key": k, "patch": p, "code": i["code"]})
                patched += 1
            if att["n"] >= MAX_FIX_ATTEMPTS and p is None:
                handed.append({"code": i["code"], "file": i["file"], "line": i["line"],
                               "msg": i["msg"], "hint": i["hint"], "attempts": att["attempts"]})
        else:
            continue
    save_json(state_p, state)
    save_json(os.path.join(pav_dir(project), "fix-log.json"), fixlog)
    if handed:
        hp = write_handover(project, handed)
        fixlog["handover"].append({"time": now(), "report": hp})
        save_json(os.path.join(pav_dir(project), "fix-log.json"), fixlog)
        print("[fix] 已生成交接报告: %s" % hp)
    print("[fix] 完成：L0 自动修复 %d 项，L1 补丁生成 %d 项（待人工审批），失败/超限 %d 项" % (
        applied, patched, len(handed)))
    print("[fix] 沙箱备份目录示例：%s" % os.path.join(project, ".pav", "backup"))
    return 0


# ---------------------------------------------------------------- 验证（verify）

def cmd_verify(args):
    project = args.project
    profile = getattr(args, "profile", "auto")
    before = load_json(os.path.join(pav_dir(project), "sense.json"), {"issues": []})
    before_issues = before.get("issues", [])
    ctx = load_project(project, profile=profile)
    issues = run_all_scanners(ctx)
    save_json(os.path.join(pav_dir(project), "sense.json"),
              {"time": now(), "project": project, "issues": issues})
    diag = diagnose(issues, ctx)
    save_json(os.path.join(pav_dir(project), "diagnose.json"), diag)

    fixlog = load_json(os.path.join(pav_dir(project), "fix-log.json"), {})
    modified = set(fixlog.get("files", [])) | {b.get("file") for b in fixlog.get("fixes", []) if b.get("file")}
    cb = Counter((i["code"], i["file"]) for i in before_issues)
    ca = Counter((i["code"], i["file"]) for i in issues)
    fixed = ["%s|%s" % k for k in sorted(set(cb) | set(ca)) if ca[k] < cb[k]]
    new = ["%s|%s" % k for k in sorted(set(cb) | set(ca)) if ca[k] > cb[k]]
    PROVISIONAL_FIXES = ("create_missing_page", "create_missing_component")
    prov_keys = {"%s|%s" % (b["code"], b["file"]) for b in fixlog.get("fixes", [])
                 if b.get("fix") in PROVISIONAL_FIXES}
    provisional = [k for k in sorted(fixed) if k in prov_keys]
    confirmed = [k for k in sorted(fixed) if k not in prov_keys]
    suspicious = [k for k in sorted(fixed) if k.split("|")[1] not in modified]
    shrink = []
    for b in fixlog.get("fixes", []):
        f = b.get("file")
        bdir = b.get("backup")
        if not (f and bdir):
            continue
        old = os.path.join(bdir, f.replace("/", os.sep))
        cur = os.path.join(project, f.replace("/", os.sep))
        if os.path.exists(old) and os.path.exists(cur):
            o = read_text(old)[0] or ""
            c = read_text(cur)[0] or ""
            if o and c and len(o.splitlines()) >= 50 and (len(o.splitlines()) - len(c.splitlines())) / len(o.splitlines()) > 0.3:
                shrink.append(f)
    result = {"time": now(), "fixed": sorted(confirmed), "provisional": provisional,
              "new": sorted(new), "suspicious": suspicious, "shrink": shrink,
              "verdict": diag["verdict"]}
    save_json(os.path.join(pav_dir(project), "verify.json"), result)
    print("[verify] 修复确认 %d 项 / 占位补齐 %d 项（待人工替换真实实现，不计入确认修复）/ 新增 %d 项 / 可疑消失 %d 项 / 骤减文件 %d 个" % (
        len(confirmed), len(provisional), len(new), len(suspicious), len(shrink)))
    if provisional:
        print("[verify] ⚠️ 以下为自动补齐的占位文件，页面/组件仍为空壳，必须人工替换为真实实现：")
        for k in provisional[:10]:
            print("   - " + k)
    if suspicious or shrink:
        print("[verify] ↩️ 如需回滚本次改动：python pav.py rollback --project <项目路径> --backup <时间戳目录名>")
        print("[verify]    可用备份：.pav/backup/ 下的时间戳目录（'all' = 全部回滚）")
    if suspicious:
        print("[verify] ⚠️ 以下问题消失但对应文件无修复改动记录（绿了≠对了，需人工确认）：")
        for k in suspicious[:10]:
            print("   - " + k)
    if shrink:
        print("[verify] ⚠️ 以下改动文件行数骤降 >30%%，确认不是靠删代码变绿：%s" % ", ".join(shrink))
    print("[verify] 当前判定：%s" % diag["verdict"])
    return 0 if not suspicious and not shrink else 2


# ---------------------------------------------------------------- 回滚

def cmd_rollback(args):
    project = args.project
    broot = os.path.join(pav_dir(project), "backup")
    if not os.path.isdir(broot):
        print("[rollback] 未找到备份目录：%s（尚无自动修复发生）" % broot)
        return 1
    batches = sorted(d for d in os.listdir(broot) if os.path.isdir(os.path.join(broot, d)))
    if not batches:
        print("[rollback] 备份目录为空，无可还原内容。")
        return 1
    want = getattr(args, "backup", None)
    if not want or want == "all":
        bdir = os.path.join(broot, batches[-1])
    else:
        bdir = os.path.join(broot, want)
        if not os.path.isdir(bdir):
            print("[rollback] 备份批次不存在：%s\n可用批次：%s" % (want, ", ".join(batches)))
            return 1
    fixlog = load_json(os.path.join(pav_dir(project), "fix-log.json"), {})
    removed = []
    for b in fixlog.get("fixes", []):
        if b.get("backup") != bdir or b.get("fix") not in ("create_missing_page", "create_missing_component"):
            continue
        for raw in (b.get("detail") or "").replace("已创建占位: ", "").split(","):
            rel = raw.strip()
            if not rel:
                continue
            full = os.path.join(project, rel.replace("/", os.sep))
            if os.path.isfile(full):
                os.remove(full)
                removed.append(rel)
                pdir = os.path.dirname(full)
                try:
                    if pdir and not os.listdir(pdir):
                        os.rmdir(pdir)
                except OSError:
                    pass
    restore_backup(project, bdir)
    print("[rollback] 已从 %s 还原原文件%s。" % (
        os.path.relpath(bdir, project),
        ("，并移除 %d 个自动占位文件" % len(removed)) if removed else ""))
    print("[rollback] 完成。建议重新运行 sense + verify 确认状态。")
    return 0


# ---------------------------------------------------------------- 报告

def cmd_report(args):
    project = args.project
    profile = getattr(args, "profile", "auto")
    sense = load_json(os.path.join(pav_dir(project), "sense.json"), {"issues": []})
    issues = sense.get("issues", [])
    ctx = load_project(project, profile=profile)
    diag = diagnose(issues, ctx)
    ev = evaluate(issues, ctx, diag)
    plan = build_plan(issues, ctx, ev)
    md = plan_to_markdown(plan, ev, diag, project)
    md += "\n\n## 附录 · 问题明细\n\n| 编码 | 级别 | 权限 | 文件:行 | 说明 |\n|---|---|---|---|---|"
    for i in issues:
        md += "\n| %s | %s | %s | %s:%s | %s |" % (
            i["code"], SEV_CN.get(i["severity"], i["severity"]), i["level"],
            i["file"], i["line"], i["msg"].replace("|", "\\|"))
    out = args.out or os.path.join(pav_dir(project), "校验报告.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    print("[report] 校验报告已生成: %s" % out)
    return 0

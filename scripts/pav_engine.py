#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pav_engine — 六阶段闭环引擎（loop / optimize / run_round）。"""

import os

from pav_common import (MAX_FIX_ATTEMPTS, FIX_TIER, now, pav_dir, load_json,
                        save_json, load_project)
from pav_scanners import run_all_scanners
from pav_reporters import (diagnose, evaluate, build_plan, compute_score,
                           append_history, write_optimize_report)
from pav_commands import cmd_fix, cmd_verify, cmd_report


class _Args:
    """轻量参数对象（替代临时的 class A / class B）。"""

    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


def run_round(project, rnd, rounds, dry, auto_level="low", profile="auto"):
    ctx = load_project(project, profile=profile)
    issues = run_all_scanners(ctx)
    save_json(os.path.join(pav_dir(project), "sense.json"),
              {"time": now(), "project": project, "issues": issues})
    print("[① 感知] 扫描 %d 文件（生态 %s），发现问题 %d 项" % (len(ctx["files"]), ctx["profile"], len(issues)))
    diag = diagnose(issues, ctx)
    save_json(os.path.join(pav_dir(project), "diagnose.json"), diag)
    print("[② 诊断] %s（红 %d/阻 %d/提 %d/信 %d）" % (
        diag["verdict"], diag["counts"]["red"], diag["counts"]["amber"],
        diag["counts"]["yellow"], diag["counts"]["info"]))
    ev = evaluate(issues, ctx, diag)
    save_json(os.path.join(pav_dir(project), "evaluate.json"), ev)
    print("[③ 评估] 优势 %d 项 / 劣势 %d 项 / 优先级清单 %d 项" % (
        len(ev["strengths"]), len(ev["weaknesses"]), len(ev["priority"])))
    plan = build_plan(issues, ctx, ev)
    save_json(os.path.join(pav_dir(project), "plan.json"), plan)
    print("[④ 规划] %s" % plan["summary"])
    if dry:
        print("[⑤ 执行] dry-run 跳过")
    else:
        fa = _Args(project=project, auto=True, task=None, auto_level=auto_level, profile=profile)
        cmd_fix(fa)
    va = _Args(project=project, profile=profile)
    cmd_verify(va)
    post_diag = load_json(os.path.join(pav_dir(project), "diagnose.json"), diag)
    verify = load_json(os.path.join(pav_dir(project), "verify.json"), {})
    score = compute_score(post_diag)
    print("[本轮小结] 质量分 %d/100（修复确认 %d / 新增 %d / 可疑 %d）" % (
        score, len(verify.get("fixed", [])), len(verify.get("new", [])),
        len(verify.get("suspicious", []))))
    return {"round": rnd, "time": now(), "score": score, "counts": post_diag["counts"],
            "total": post_diag["total"],
            "fixed": len(verify.get("fixed", [])), "provisional": len(verify.get("provisional", [])),
            "new": len(verify.get("new", [])),
            "suspicious": len(verify.get("suspicious", [])),
            "shrink": len(verify.get("shrink", []))}


def cmd_loop(args):
    project = args.project
    profile = getattr(args, "profile", "auto")
    print("=" * 60)
    print("pav 六阶段闭环 | %s | 项目: %s" % (now(), project))
    print("=" * 60)
    auto_level = getattr(args, "auto_level", "low")
    for rnd in range(1, args.rounds + 1):
        print("\n—— 第 %d/%d 轮 ——" % (rnd, args.rounds))
        s = run_round(project, rnd, args.rounds, args.dry, auto_level, profile)
        append_history(project, s)
        remain = [i for i in load_json(os.path.join(pav_dir(project), "sense.json"), {}).get("issues", [])
                  if FIX_TIER.get(i.get("fix"))]
        if not remain:
            print("\n[闭环] 可自动修复问题清零，提前收敛。")
            break
    cmd_report(args)
    print("\n[闭环] 完成。总报告：%s" % os.path.join(pav_dir(project), "校验报告.md"))
    print("[闭环] 铁边界执行情况：断言类变更=L3禁止自动｜超限=%d次交接｜回归证据匹配已启用" % MAX_FIX_ATTEMPTS)
    return 0


def cmd_optimize(args):
    project = args.project
    rounds = args.rounds
    auto_level = args.auto_level
    profile = getattr(args, "profile", "auto")
    print("=" * 60)
    print("pav 深度优化模式 | %s | 项目: %s" % (now(), project))
    print("轮次: %d | 自动级别: %s | 生态: %s | 模式: 感知→诊断→评估→规划→执行→验证 循环" % (
        rounds, auto_level, profile))
    print("=" * 60)
    for rnd in range(1, rounds + 1):
        print("\n—— 优化轮次 %d/%d ——" % (rnd, rounds))
        s = run_round(project, rnd, rounds, False, auto_level, profile)
        append_history(project, s)
        h = load_json(os.path.join(pav_dir(project), "history.json"), [])
        if rnd >= 2 and h[-2]["score"] == s["score"] and s["fixed"] == 0 and s["new"] == 0:
            print("\n[优化] 连续无改进，提前收敛于第 %d 轮。" % rnd)
            break
    report = write_optimize_report(project, load_json(os.path.join(pav_dir(project), "history.json"), []))
    print("\n[优化] 完成。总报告：%s" % report)
    print("[优化] 铁边界：L2 只出方案｜L3 断言类禁改｜3 次上限交接｜证据匹配已启用")
    return 0

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pav_cli — CLI 入口（argparse 定义 + 单阶段轻命令分发）。

重型逻辑已下沉：commands（fix/verify/rollback/report）、engine（loop/optimize）、
selftest（自测）。本文件只做参数解析与 sense/diagnose/evaluate/plan 四个轻命令。
"""

import argparse
import json
import os
import sys

from pav_common import (VERSION, PROFILES, now, pav_dir, load_json, save_json,
                        load_project)
from pav_scanners import run_all_scanners
from pav_reporters import diagnose, evaluate, build_plan, plan_to_markdown
from pav_commands import cmd_fix, cmd_verify, cmd_rollback, cmd_report
from pav_engine import cmd_loop, cmd_optimize
from pav_selftest import cmd_selftest


def main():
    ap = argparse.ArgumentParser(prog="pav", description="产品自动化校验与修复（六阶段闭环）")
    ap.add_argument("--version", action="version", version="pav %s" % VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add_common(p):
        p.add_argument("--project", required=True, help="项目根目录路径")
        p.add_argument("--profile", choices=list(PROFILES.keys()), default="auto",
                       help="生态选择（默认 auto 自动检测）：" + " / ".join(PROFILES.keys()))
        p.add_argument("--exclude", nargs="*", default=None,
                       help="额外排除的目录（v1.2.0/A3：如 tests fixture）")

    def print_issues(a, iss):
        for i in iss:
            print("[%s/%s] %s %s:%s — %s" % (i["severity"], i["level"], i["code"], i["file"], i["line"], i["msg"]))
        print("共 %d 项。明细: .pav/sense.json" % len(iss))

    def _sense(a):
        iss = run_all_scanners(load_project(a.project, profile=a.profile, exclude=a.exclude))
        save_json(os.path.join(pav_dir(a.project), "sense.json"),
                  {"time": now(), "project": a.project, "issues": iss})
        if getattr(a, "json", False):
            print(json.dumps({"time": now(), "project": a.project,
                              "total": len(iss), "issues": iss}, ensure_ascii=False))
        else:
            print_issues(a, iss)
        return 0

    p = sub.add_parser("sense", help="① 感知：全量扫描（功能/安全/维护性）")
    add_common(p); p.add_argument("--json", action="store_true", help="输出机器可读 JSON（供 CI/脚本消费）")
    p.set_defaults(fn=_sense)

    p = sub.add_parser("diagnose", help="② 诊断：聚类分级")
    add_common(p)
    def _diag(a):
        iss = load_json(os.path.join(pav_dir(a.project), "sense.json"), {}).get("issues", [])
        d = diagnose(iss, {})
        save_json(os.path.join(pav_dir(a.project), "diagnose.json"), d)
        print("[诊断] %s | %s" % (d["verdict"], json.dumps(d["counts"], ensure_ascii=False)))
        for c in d["clusters"]:
            print("  %s ×%d  %s  %s" % (c["code"], c["count"], c["severity"], c["msg"]))
        return 0
    p.set_defaults(fn=_diag)

    p = sub.add_parser("evaluate", help="③ 评估：优劣势（证据支撑）")
    add_common(p)
    def _eval(a):
        iss = load_json(os.path.join(pav_dir(a.project), "sense.json"), {}).get("issues", [])
        ctx = load_project(a.project, profile=a.profile)
        d = diagnose(iss, {})
        ev = evaluate(iss, ctx, d)
        save_json(os.path.join(pav_dir(a.project), "evaluate.json"), ev)
        print("[评估] 规模: %s" % json.dumps(ev["metrics"], ensure_ascii=False))
        print("优势：")
        for s in ev["strengths"]:
            print("  ✅ %s（证据：%s）" % (s["item"], s["evidence"]))
        print("劣势：")
        for w in ev["weaknesses"]:
            print("  ⚠️ %s（影响面 %s；证据：%s）" % (w["item"], w.get("impact", "—"), w["evidence"]))
        return 0
    p.set_defaults(fn=_eval)

    p = sub.add_parser("plan", help="④ 规划：生成改进优化方案")
    add_common(p); p.add_argument("--out", default=None)
    def _plan(a):
        iss = load_json(os.path.join(pav_dir(a.project), "sense.json"), {}).get("issues", [])
        ctx = load_project(a.project, profile=a.profile)
        d = diagnose(iss, {})
        ev = evaluate(iss, ctx, d)
        pl = build_plan(iss, ctx, ev)
        save_json(os.path.join(pav_dir(a.project), "plan.json"), pl)
        md = plan_to_markdown(pl, ev, d, a.project)
        out = a.out or os.path.join(pav_dir(a.project), "改进优化方案.md")
        with open(out, "w", encoding="utf-8") as f:
            f.write(md)
        print("[规划] %s" % pl["summary"])
        print("[规划] 方案已生成: %s" % out)
        for t in pl["tasks"][:10]:
            print("  %s [%s] %s" % (t["id"], t["level"], t["title"]))
        return 0
    p.set_defaults(fn=_plan)

    p = sub.add_parser("fix", help="⑤ 执行：L0 自动修复（沙箱备份）/ L1 生成补丁")
    add_common(p); p.add_argument("--auto", action="store_true", help="确认执行修复；不加则只预演（打印计划、不落码）")
    p.add_argument("--task", default=None)
    p.add_argument("--auto-level", choices=["low", "medium"], default="low",
                   help="low=仅低风险；medium=含中风险（补页面/组件占位、http→https）")
    p.set_defaults(fn=cmd_fix)

    p = sub.add_parser("rollback", help="回滚：从沙箱备份还原")
    add_common(p); p.add_argument("--backup", default=None, help="备份批次时间戳目录名；省略或 all = 最近一次")
    p.set_defaults(fn=cmd_rollback)

    p = sub.add_parser("verify", help="⑥ 验证：回归 + 证据匹配（绿了≠对了守卫）")
    add_common(p)
    p.set_defaults(fn=cmd_verify)

    p = sub.add_parser("loop", help="普通闭环：六阶段自动跑 N 轮（默认 low 级别）")
    add_common(p); p.add_argument("--rounds", type=int, default=2); p.add_argument("--dry", action="store_true"); p.add_argument("--out", default=None)
    p.add_argument("--auto-level", choices=["low", "medium"], default="low")
    p.set_defaults(fn=cmd_loop)

    p = sub.add_parser("optimize", help="深度优化模式：全自动十轮校验+修复+优化（默认 10 轮，medium 级别）")
    add_common(p); p.add_argument("--rounds", type=int, default=10)
    p.add_argument("--auto-level", choices=["low", "medium"], default="medium")
    p.set_defaults(fn=cmd_optimize)

    p = sub.add_parser("report", help="生成总校验报告")
    add_common(p); p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_report)

    sub.add_parser("selftest", help="端到端自测（临时 fixture）").set_defaults(fn=cmd_selftest)

    args = ap.parse_args()
    rc = args.fn(args)
    sys.exit(rc if isinstance(rc, int) else 0)


if __name__ == "__main__":
    main()

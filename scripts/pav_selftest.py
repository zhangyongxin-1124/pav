#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pav_selftest — 端到端自测（fixture 回归 + CLI 契约 + 生态分包回归）。"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

from pav_common import load_json, load_project
from pav_scanners import run_all_scanners
from pav_fixers import apply_fix
from pav_engine import cmd_loop, cmd_optimize


class _Args:
    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


def _selftest_cli_exit_codes():
    tmp = tempfile.mkdtemp(prefix="pav_exit_")
    try:
        with open(os.path.join(tmp, "app.json"), "w", encoding="utf-8") as f:
            f.write('{"pages": []}')
        entry = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "pav.py")
        rc_cases = [
            ("sense", ["sense", "--project", tmp]),
            ("diagnose", ["diagnose", "--project", tmp]),
            ("evaluate", ["evaluate", "--project", tmp]),
            ("plan", ["plan", "--project", tmp]),
            ("verify", ["verify", "--project", tmp]),
            ("report", ["report", "--project", tmp]),
        ]
        for name, argv in rc_cases:
            r = subprocess.run([sys.executable, entry] + argv, capture_output=True, text=True)
            assert r.returncode == 0, "%s 退出码应为 0，实际 %d（stderr=%s）" % (name, r.returncode, r.stderr[:120])
        rj = subprocess.run([sys.executable, entry, "sense", "--project", tmp, "--json"],
                            capture_output=True, text=True)
        payload = json.loads(rj.stdout)
        assert rj.returncode == 0 and isinstance(payload.get("issues"), list), "sense --json 输出异常"
        with open(os.path.join(tmp, "app.js"), "w", encoding="utf-8") as f:
            f.write("\n".join(["console.log(%d)" % i for i in range(5)]))
        subprocess.run([sys.executable, entry, "sense", "--project", tmp], capture_output=True, text=True)
        before_txt = open(os.path.join(tmp, "app.js"), encoding="utf-8").read()
        subprocess.run([sys.executable, entry, "fix", "--project", tmp], capture_output=True, text=True)
        after_txt = open(os.path.join(tmp, "app.js"), encoding="utf-8").read()
        assert before_txt == after_txt, "fix 未加 --auto 却修改了文件（预演语义未生效）"
        rrb = subprocess.run([sys.executable, entry, "rollback", "--project", tmp],
                             capture_output=True, text=True)
        assert rrb.returncode in (0, 1), "rollback 退出码异常: %d" % rrb.returncode
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _selftest_ecosystem():
    """v1.2.0/A1/A3/A4：Web/Python 生态扫描、行内豁免、精确替换回归。"""
    tmp = tempfile.mkdtemp(prefix="pav_eco_")
    try:
        os.makedirs(os.path.join(tmp, "web"), exist_ok=True)
        with open(os.path.join(tmp, "web", "index.html"), "w", encoding="utf-8") as f:
            f.write('<html><body><img src="missing.png" /><img src="/nope.jpg" /></body></html>')
        ctx = load_project(os.path.join(tmp, "web"))
        assert ctx["profile"] == "web-frontend", "Web 生态未正确识别: %s" % ctx["profile"]
        issues = run_all_scanners(ctx)
        codes = {i["code"] for i in issues}
        assert "PAV-W-001" in codes, "Web 资源死链扫描器未生效"

        os.makedirs(os.path.join(tmp, "py"), exist_ok=True)
        py_src = "\n".join(["print('a')", "print('b')", "print('c')", "try:", "    x = 1", "except:", "    pass"])
        with open(os.path.join(tmp, "py", "app.py"), "w", encoding="utf-8") as f:
            f.write(py_src)
        ctx = load_project(os.path.join(tmp, "py"))
        assert ctx["profile"] == "python-backend", "Python 生态未正确识别: %s" % ctx["profile"]
        issues = run_all_scanners(ctx)
        codes = {i["code"] for i in issues}
        assert "PAV-P-001" in codes, "Python print 调试残留扫描器未生效"
        assert "PAV-P-002" in codes, "Python 裸 except 扫描器未生效"
        assert "PAV-F-002" not in codes, "小程序扫描器错误地在 Python 生态运行"

        os.makedirs(os.path.join(tmp, "ig"), exist_ok=True)
        with open(os.path.join(tmp, "ig", "app.py"), "w", encoding="utf-8") as f:
            f.write("api = 'http://127.0.0.1:3000/x'  # pav:ignore 这是测试 fixture\n")
        ctx = load_project(os.path.join(tmp, "ig"))
        issues = run_all_scanners(ctx)
        assert not any(i["code"] == "PAV-U-001" for i in issues), "pav:ignore 行内豁免未生效"

        os.makedirs(os.path.join(tmp, "typo"), exist_ok=True)
        with open(os.path.join(tmp, "typo", "app.json"), "w", encoding="utf-8") as f:
            f.write('{"pages": []}')
        with open(os.path.join(tmp, "typo", "a.js"), "w", encoding="utf-8") as f:
            f.write("wx.navigatTo({url:'/x'})\n")
        ctx = load_project(os.path.join(tmp, "typo"))
        issues = run_all_scanners(ctx)
        typo = [i for i in issues if i["code"] == "PAV-F-005"]
        assert typo, "wx 拼写错误未检出"
        ok, detail, _ = apply_fix(ctx, typo[0])
        assert ok, "fix_typo 精确替换失败: %s" % detail
        fixed = open(os.path.join(tmp, "typo", "a.js"), encoding="utf-8").read()
        assert "wx.navigateTo" in fixed, "拼写未更正: %s" % fixed
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def cmd_selftest(args):
    tmp = tempfile.mkdtemp(prefix="pav_selftest_")
    os.makedirs(os.path.join(tmp, "pages", "index"), exist_ok=True)
    with open(os.path.join(tmp, "app.json"), "w", encoding="utf-8") as f:
        f.write('{"pages": ["pages/index/index", "pages/ghost/ghost"], "tabBar": {"list": [{"pagePath": "pages/index/index", "text": "首页", "iconPath": "no.png"}]}}')
    with open(os.path.join(tmp, "pages", "index", "index.js"), "w", encoding="utf-8") as f:
        f.write("Page({\n  goHome() { wx.navigatTo({url:'/pages/index/index'}) },\n  onLoad(){ console.log('a')\n    console.log('b')\n    console.log('c')\n    console.log('d')\n  },\n  api(){ return 'http://127.0.0.1:3000/x' },\n  submit(){ wx.showLoading({title:'x'})\n    wx.request({url:'http://example.com/api', success(){}}) }\n})\n")
    with open(os.path.join(tmp, "pages", "index", "index.wxml"), "w", encoding="utf-8") as f:
        f.write('<view bindtap="goHome">go</view>\n<image src="/img/missing.png" />\n<image src="" />')
    with open(os.path.join(tmp, "pages", "index", "index.json"), "w", encoding="utf-8") as f:
        f.write('{"usingComponents": {"ghost-comp": "/components/ghostcomp/ghostcomp"}}')
    with open(os.path.join(tmp, "pages", "index", "bom.json"), "w", encoding="utf-8-sig") as f:
        f.write('{"component": true}')
    with open(os.path.join(tmp, "pages", "index", "~$draft.json"), "w", encoding="utf-8-sig") as f:
        f.write('{"pages": [')
    with open(os.path.join(tmp, "pages", "index", "index.json.bak"), "w", encoding="utf-8-sig") as f:
        f.write('{broken')
    with open(os.path.join(tmp, "pages", "index", "utf16.json"), "w", encoding="utf-16") as f:
        f.write('{"ok": 1}')
    print("[selftest] fixture: %s" % tmp)
    la = _Args(project=tmp, rounds=1, dry=True, out=None, auto_level="low", profile="wechat-miniprogram")
    cmd_loop(la)
    sense_dry = load_json(os.path.join(tmp, ".pav", "sense.json"), {})
    codes_dry = {i["code"] for i in sense_dry.get("issues", [])}
    expect = {"PAV-F-002", "PAV-F-003", "PAV-F-005", "PAV-F-007", "PAV-M-001",
              "PAV-U-001", "PAV-S-002", "PAV-UI-001", "PAV-UI-002", "PAV-UI-003"}
    miss = expect - codes_dry
    assert not miss, "扫描器漏检: %s" % miss
    assert "PAV-F-001" not in codes_dry, "BOM 文件被误报为 JSON 语法错误（假红线未修复）"
    junk_hits = [i for i in sense_dry.get("issues", []) if "~$" in i["file"] or i["file"].endswith((".bak", ".tmp"))]
    assert not junk_hits, "临时/备份文件未被跳过: %s" % junk_hits
    oa = _Args(project=tmp, rounds=3, auto_level="medium", profile="wechat-miniprogram")
    cmd_optimize(oa)
    sense = load_json(os.path.join(tmp, ".pav", "sense.json"), {})
    codes = {i["code"] for i in sense.get("issues", [])}
    assert "PAV-F-002" not in codes, "缺失页面自动补齐未生效"
    assert "PAV-F-007" not in codes, "缺失组件自动补齐未生效"
    assert "PAV-M-001" not in codes, "console.log 自动修复未生效"
    assert "PAV-F-005" not in codes, "wx API 拼写自动修复未生效"
    assert os.path.exists(os.path.join(tmp, "pages", "ghost", "ghost.js")), "占位页面文件未创建"
    assert os.path.exists(os.path.join(tmp, "components", "ghostcomp", "ghostcomp.js")), "占位组件文件未创建"
    assert "PAV-UI-001" in codes and "PAV-UI-002" in codes, "UI 类问题应保留待人工（L2 不允许自动改）"
    verify = load_json(os.path.join(tmp, ".pav", "verify.json"), {})
    assert not verify.get("suspicious"), "出现无证据修复（绿了≠对了守卫未生效）"
    fixlog = load_json(os.path.join(tmp, ".pav", "fix-log.json"), {})
    prov_fixes = [f for f in fixlog.get("fixes", []) if f.get("fix") in ("create_missing_page", "create_missing_component")]
    assert prov_fixes, "缺失页面/组件占位补齐未记录于 fix-log"
    assert {"PAV-F-002", "PAV-F-007"} <= {f["code"] for f in prov_fixes}, "占位补齐编码不全"
    report_md = open(os.path.join(tmp, ".pav", "十轮优化报告.md"), encoding="utf-8").read()
    assert "占位补齐" in report_md and "待替换" in report_md, "优化报告未单列占位补齐（假绿口径未同步）"
    confirmed = verify.get("fixed", [])
    assert not any("PAV-F-002" in k or "PAV-F-007" in k for k in confirmed), "占位补齐被错误计入 confirmed fixed（假绿回归）"
    state = load_json(os.path.join(tmp, ".pav", "attempts.json"), {})
    assert state and all(len(k.split("|")) == 2 for k in state), "attempts key 仍含行号（未与 verify 对齐）"
    history = load_json(os.path.join(tmp, ".pav", "history.json"), [])
    assert len(history) >= 2 and all("score" in h for h in history), "质量分历史未记录"
    assert all("provisional" in h for h in history), "质量分历史未记录占位补齐计数"
    assert os.path.exists(os.path.join(tmp, ".pav", "十轮优化报告.md")), "优化总报告未生成"
    shutil.rmtree(tmp, ignore_errors=True)

    _selftest_ecosystem()
    _selftest_cli_exit_codes()
    print("[selftest] ✅ 10 类问题检出 + BOM/临时文件/UTF-16 假红线回归 + 功能/UI 自动补齐 + 占位 provisional 隔离 + 回归证据匹配 + 质量分趋势 + 优化报告 全部通过")
    print("[selftest] ✅ 生态分包（Web/Python 扫描器 + pav:ignore 豁免 + fix_typo 精确替换）全部通过")
    return 0

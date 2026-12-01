#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pav_scanners_wx — 微信小程序专属扫描器（v1.2.0 生态分包）。

仅 wechat-miniprogram 生态启用；对 Web/Python 项目不运行，避免生态绑定误报。
"""

import difflib
import os
import re

from pav_common import WX_API, find_app_json, issue


def scan_pages_exist(ctx):
    out = []
    app_rel, app = find_app_json(ctx)
    if not app:
        return out
    base = os.path.dirname(app_rel)
    for p in app.get("pages", []):
        rel = (base + "/" + p + ".js") if base else p + ".js"
        rel2 = (base + "/" + p + ".wxml") if base else p + ".wxml"
        if rel not in ctx["files"] or rel2 not in ctx["files"]:
            missing = [x for x in (rel, rel2) if x not in ctx["files"]]
            out.append(issue("PAV-F-002", "red", "L1", app_rel, 0,
                             "app.json 声明的页面缺少实现文件，跳转即报错",
                             "缺少: " + ", ".join(missing),
                             "补齐页面文件或移除该页面声明", fix="create_missing_page"))
    tb = app.get("tabBar", {})
    for item in tb.get("list", []):
        for k in ("iconPath", "selectedIconPath"):
            icon = item.get(k)
            if not icon:
                continue
            icon_rel = (base + "/" + icon) if base else icon
            full = os.path.join(ctx["project"], icon_rel)
            if not os.path.exists(full):
                out.append(issue("PAV-F-003", "amber", "L1", app_rel, 0,
                                 "tabBar 图标文件不存在，编译期报警/不显示",
                                 icon_rel, "补齐图标文件或改路径", fix="patch"))
    return out


def scan_nav_deadlink(ctx):
    out = []
    app_rel, app = find_app_json(ctx)
    pages = set()
    if app:
        for p in app.get("pages", []):
            pages.add(p)
    pat = re.compile(r"""(?:navigateTo|redirectTo|reLaunch|switchTab)\s*\(\s*\{\s*url\s*:\s*['"`]([^'"`]+)""")
    for rel, text in ctx["files"].items():
        if not rel.endswith((".js", ".ts", ".wxml")):
            continue
        for m in pat.finditer(text):
            url = m.group(1)
            path = url.split("?")[0]
            if path.startswith("/"):
                path = path[1:]
            if path and pages and path not in pages:
                line = text[:m.start()].count("\n") + 1
                out.append(issue("PAV-F-004", "amber", "L0", rel, line,
                                 "导航死链：目标页面未在 app.json 中声明",
                                 url, "修正路径或补页面声明", fix="none"))
    return out


def scan_wx_api_typo(ctx):
    out = []
    pat = re.compile(r"\bwx\.([A-Za-z_][A-Za-z0-9_]*)")
    for rel, text in ctx["files"].items():
        if not rel.endswith((".js", ".ts")):
            continue
        for m in pat.finditer(text):
            name = m.group(1)
            if name in WX_API:
                continue
            close = difflib.get_close_matches(name, WX_API, n=1, cutoff=0.82)
            if close:
                line = text[:m.start()].count("\n") + 1
                out.append(issue("PAV-F-005", "red", "L0", rel, line,
                                 "疑似 wx API 拼写错误（运行时 undefined 报错），更正为 wx.%s" % close[0],
                                 "wx.%s → 疑似 wx.%s" % (name, close[0]),
                                 fix="fix_typo", hint=close[0]))
    return out


def scan_bindtap_handler(ctx):
    out = []
    pat = re.compile(r"""(?:bindtap|catchtap)\s*=\s*["']([A-Za-z_$][\w$]*)["']""")
    for rel, text in ctx["files"].items():
        if not rel.endswith(".wxml"):
            continue
        js_rel = rel[:-5] + ".js"
        js_text = ctx["files"].get(js_rel)
        if js_text is None:
            continue
        for m in pat.finditer(text):
            handler = m.group(1)
            if not re.search(r"\b" + re.escape(handler) + r"\s*[:(=]", js_text):
                line = text[:m.start()].count("\n") + 1
                out.append(issue("PAV-F-006", "amber", "L0", rel, line,
                                 "tap 事件处理器在对应 JS 中未找到，点击无响应",
                                 handler, "实现该方法或修正绑定名", fix="none"))
    return out


def scan_components(ctx):
    out = []
    for rel, data in ctx["jsons"].items():
        if not isinstance(data, dict):
            continue
        ucs = data.get("usingComponents")
        if not isinstance(ucs, dict):
            continue
        base = os.path.dirname(rel)
        for name, cpath in ucs.items():
            if not isinstance(cpath, str) or not cpath.strip():
                continue
            p = cpath[1:] if cpath.startswith("/") else ((base + "/" + cpath) if base else cpath)
            p = os.path.normpath(p).replace("\\", "/")
            if p + ".js" not in ctx["files"] or p + ".wxml" not in ctx["files"]:
                missing = [x for x in (p + ".js", p + ".wxml", p + ".json", p + ".wxss") if x not in ctx["files"]]
                out.append(issue("PAV-F-007", "red", "L1", rel, 0,
                                 "usingComponents 组件 %s 缺少实现文件，页面渲染即报错" % name,
                                 "缺少: " + ", ".join(missing),
                                 "补齐组件文件或移除引用", fix="create_missing_component"))
    return out


def scan_ui_images(ctx):
    out = []
    tag_pat = re.compile(r"<image\b[^>]*>")
    src_pat = re.compile(r"""src\s*=\s*["']([^"']*)["']""")
    for rel, text in ctx["files"].items():
        if not rel.endswith(".wxml"):
            continue
        for m in tag_pat.finditer(text):
            tag = m.group(0)
            sm = src_pat.search(tag)
            line = text[:m.start()].count("\n") + 1
            if not sm or not sm.group(1).strip():
                out.append(issue("PAV-UI-001", "yellow", "L2", rel, line,
                                 "<image> 缺少 src，渲染空白占位", tag[:80],
                                 "补 src 或改用占位组件", fix="none"))
                continue
            src = sm.group(1)
            if src.startswith(("http://", "https://", "wxfile://", "cloud://", "data:")) or "{{" in src:
                continue
            path = src.split("?")[0]
            if path.startswith("/"):
                path = path[1:]
            else:
                base = os.path.dirname(rel)
                path = os.path.normpath((base + "/" + path) if base else path).replace("\\", "/")
            if not os.path.exists(os.path.join(ctx["project"], path)):
                out.append(issue("PAV-UI-001", "amber", "L2", rel, line,
                                 "图片资源不存在，界面显示破图", src,
                                 "补图片或改路径", fix="none"))
    return out


def scan_loading_pair(ctx):
    out = []
    for rel, text in ctx["files"].items():
        if not rel.endswith((".js", ".ts")):
            continue
        if "wx.showLoading" in text and "wx.hideLoading" not in text:
            line = text[:text.index("wx.showLoading")].count("\n") + 1
            out.append(issue("PAV-UI-002", "amber", "L2", rel, line,
                             "showLoading 无对应 hideLoading，加载框永不关闭",
                             "wx.showLoading", "在请求 complete 中调用 wx.hideLoading()", fix="none"))
    return out


def scan_request_fail(ctx):
    out = []
    pat = re.compile(r"wx\.request\s*\(")
    for rel, text in ctx["files"].items():
        if not rel.endswith((".js", ".ts")):
            continue
        for m in pat.finditer(text):
            seg = text[m.end():m.end() + 600]
            depth, endpos = 1, 0
            for idx, ch in enumerate(seg):
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                    if depth == 0:
                        endpos = idx
                        break
            block = seg[:endpos]
            if "fail" not in block and "complete" not in block:
                line = text[:m.start()].count("\n") + 1
                out.append(issue("PAV-UI-003", "amber", "L2", rel, line,
                                 "wx.request 无 fail/complete 回调，网络异常时用户无反馈",
                                 "wx.request({...})", "补 fail 回调提示用户", fix="none"))
    return out


def scan_empty_style(ctx):
    out = []
    for rel, text in ctx["files"].items():
        if not rel.endswith(".wxss") or rel.endswith("app.wxss"):
            continue
        if not text.strip():
            out.append(issue("PAV-UI-004", "info", "L2", rel, 0,
                             "页面样式文件为空（页面可能未做布局）", "", "补充布局样式", fix="none"))
    return out


def scan_important(ctx):
    out = []
    for rel, text in ctx["files"].items():
        if not rel.endswith((".wxss", ".css")):
            continue
        n = text.count("!important")
        if n >= 3:
            out.append(issue("PAV-UI-005", "yellow", "L2", rel, 0,
                             "!important 使用 %d 处（样式优先级失控信号）" % n, "",
                             "用选择器特异性替代", fix="plan_only"))
    return out


def scan_empty_page(ctx):
    out = []
    app_rel, app = find_app_json(ctx)
    if not app:
        return out
    base = os.path.dirname(app_rel)
    for p in app.get("pages", []):
        wxml = (base + "/" + p + ".wxml") if base else p + ".wxml"
        t = ctx["files"].get(wxml)
        if t is not None and not t.strip():
            out.append(issue("PAV-UI-006", "amber", "L2", wxml, 0,
                             "页面 wxml 为空（白屏页面）", "", "补充页面结构", fix="none"))
    return out


WECHAT_SCANNERS = [
    scan_pages_exist, scan_nav_deadlink, scan_wx_api_typo, scan_bindtap_handler,
    scan_components, scan_ui_images, scan_loading_pair, scan_request_fail,
    scan_empty_style, scan_important, scan_empty_page,
]

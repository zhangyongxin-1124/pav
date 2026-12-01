#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pav_common — 常量、基础工具、生态 profile 定义（v1.2.0 模块化拆分）。

本模块零依赖（仅 Python 3.8+ 标准库），供 scanners / fixers / reporters / pav 主入口共用。
"""

import hashlib
import json
import os
import time

VERSION = "1.2.0"
PSEUDO_EXT = (".js", ".ts", ".wxml", ".wxss", ".json", ".html", ".css", ".py", ".vue")
SKIP_DIRS = {".pav", "node_modules", "miniprogram_npm", ".git", "dist", "unpackage",
             "__pycache__", ".idea", ".vscode", "__MACOSX"}
# 临时/锁/备份文件不参与校验（PowerShell 重定向、Office 锁文件、编辑器备份常带 BOM 或半成品内容，
# 扫描它们会产出假红线；这类文件不是产品代码，不应计入质量判定）
SKIP_FILE_PREFIX = ("~$", ".~", "#")
SKIP_FILE_SUFFIX = (".tmp", ".temp", ".bak", ".orig", ".swp", ".swo", ".crdownload", ".partial")
SKIP_FILE_NAMES = {"desktop.ini", "thumbs.db", ".ds_store"}
SEV_CN = {"red": "红线", "amber": "阻断", "yellow": "提醒", "info": "信息"}
LEVEL_CN = {"L0": "自动执行（沙箱备份+事后评审）", "L1": "生成补丁待审批", "L2": "只出方案人工改", "L3": "禁止自动"}
MAX_FIX_ATTEMPTS = 3

# 修复动作分级：low=L0 任何自动模式都执行；medium=仅 --auto-level medium（十轮优化模式默认）
FIX_TIER = {
    "remove_console_log": "low",
    "fix_typo": "low",
    "create_missing_page": "medium",
    "create_missing_component": "medium",
    "http_to_https": "medium",
}

# 已知 wx API（用于拼写检查；不全，只列高频）
WX_API = {
    "navigateTo", "redirectTo", "switchTab", "navigateBack", "reLaunch",
    "request", "uploadFile", "downloadFile", "getStorageSync", "setStorageSync",
    "removeStorageSync", "clearStorageSync", "showToast", "showModal", "showLoading",
    "hideLoading", "setNavigationBarTitle", "stopPullDownRefresh", "login", "getUserProfile",
    "createSelectorQuery", "createIntersectionObserver", "vibrateShort", "makePhoneCall",
    "previewImage", "chooseImage", "saveImageToPhotosAlbum", "getSystemInfoSync", "canIUse",
}

SECRETS_PAT = __import__("re").compile(
    r"(?i)(secret|appsecret|access[_-]?key|api[_-]?key|apikey|private[_-]?key|token)\s*[:=]\s*['\"]([A-Za-z0-9_\-]{16,})['\"]"
)

# 行内豁免标记（v1.2.0/A3：一行注释即可让该行的扫描命中被忽略，用于 fixture/第三方代码）
IGNORE_MARKERS = ("pav:ignore", "pav:disable", "pav:skip")

# ---------------------------------------------------------------- 生态 profile（v1.2.0/A1）

PROFILES = {
    "auto": "自动检测项目生态（默认）",
    "wechat-miniprogram": "微信小程序（wx.* / app.json / wxml / wxss）",
    "web-frontend": "Web 前端（html / css / js / vue）",
    "python-backend": "Python 后端 / 脚本",
    "all": "全量扫描（所有生态规则都启用）",
}

# 各生态的"特征文件"：用于 auto 检测（命中任一即判定为该生态）
PROFILE_HINTS = {
    "wechat-miniprogram": ("app.json", "project.config.json", "sitemap.json"),
    "web-frontend": ("package.json", "vite.config", "vue.config", ".html"),
    "python-backend": ("requirements.txt", "pyproject.toml", "setup.py", ".py"),
}


def detect_profile(files):
    """根据文件清单自动判定生态。files 为相对路径集合。"""
    names = {f.split("/")[-1] for f in files}
    exts = {os.path.splitext(f)[1] for f in files}
    has_wxml = any(f.endswith(".wxml") for f in files)
    has_app = "app.json" in names or "project.config.json" in names
    if has_app or has_wxml:
        return "wechat-miniprogram"
    if ".py" in exts and not (".html" in exts or ".vue" in exts):
        return "python-backend"
    if any(f.endswith((".html", ".vue", ".js", ".ts", ".css")) for f in files):
        return "web-frontend"
    return "web-frontend"


# ---------------------------------------------------------------- 基础工具

def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def pav_dir(project):
    d = os.path.join(project, ".pav")
    os.makedirs(d, exist_ok=True)
    return d


def load_json(path, default=None):
    try:
        # utf-8-sig 可同时兼容「有 BOM」与「无 BOM」两种文件
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def read_text(path):
    """带编码兜底读取。返回 (text, encoding_used) 或 (None, None)。

    编码尝试顺序必须先 utf-8-sig：带 BOM 的文件用 utf-8 也能「成功」解码（BOM 残留），
    永远不会轮到 utf-8-sig，导致 json.loads 抛 "Unexpected UTF-8 BOM" 产出假红线。
    """
    for enc in ("utf-8-sig", "utf-8", "gbk", "utf-16"):
        try:
            with open(path, "r", encoding=enc) as f:
                text = f.read()
        except UnicodeDecodeError:
            continue
        except OSError:
            return None, None
        if text.startswith("\ufeff"):
            text = text.lstrip("\ufeff")
            enc = "utf-8-sig"
        return text, enc
    return None, None


def is_junk_file(name):
    """临时/锁/备份文件判定（假红线主要来源）。"""
    low = name.lower()
    if low in SKIP_FILE_NAMES:
        return True
    if name.startswith(SKIP_FILE_PREFIX):
        return True
    if low.endswith(SKIP_FILE_SUFFIX):
        return True
    return False


# ---------------------------------------------------------------- 增量读取缓存（v1.2.0/B1）

_FILE_TEXT_CACHE = {}  # key=绝对路径 -> (mtime_ns, size, text)


def file_sig(path):
    try:
        st = os.stat(path)
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


def walk_files(project, exts=PSEUDO_EXT, extra_skip_dirs=None):
    skip = set(SKIP_DIRS)
    if extra_skip_dirs:
        skip |= set(extra_skip_dirs)
    for root, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if d not in skip and not d.startswith(".")]
        for name in files:
            if is_junk_file(name):
                continue
            if name.lower().endswith(exts):
                full = os.path.join(root, name)
                rel = os.path.relpath(full, project).replace("\\", "/")
                yield full, rel


def load_project(project, profile=None, exclude=None, use_cache=True):
    """感知数据装载：文件文本 + JSON 解析结果 + 行内豁免标记。

    use_cache=True 时启用进程内文本缓存（B1）：同一文件 mtime+size 未变则复用上次解码结果，
    避免十轮优化中反复读盘 + 反复编码探测（对大项目/云函数项目是显著提速）。
    """
    ctx = {"project": os.path.abspath(project), "files": {}, "jsons": {}, "errors": [],
           "ignored": {}, "cache_hits": 0}
    for full, rel in walk_files(project, extra_skip_dirs=exclude):
        sig = file_sig(full)
        if use_cache and sig and full in _FILE_TEXT_CACHE:
            csig, text = _FILE_TEXT_CACHE[full][0], _FILE_TEXT_CACHE[full][2]
            if csig == sig:
                ctx["cache_hits"] += 1
            else:
                text, _ = read_text(full)
                if text is not None:
                    _FILE_TEXT_CACHE[full] = (sig[0], sig[1], text)
        else:
            text, _ = read_text(full)
            if text is not None and sig:
                _FILE_TEXT_CACHE[full] = (sig[0], sig[1], text)
        if text is None:
            continue
        ctx["files"][rel] = text
        # 行内豁免行号收集（v1.2.0/A3）
        for no, ln in enumerate(text.splitlines(), 1):
            if any(mk in ln for mk in IGNORE_MARKERS):
                ctx["ignored"].setdefault(rel, set()).add(no)
        if rel.endswith(".json"):
            try:
                ctx["jsons"][rel] = json.loads(text)
            except Exception as e:
                retry = text.lstrip("\ufeff")
                if retry != text:
                    try:
                        ctx["jsons"][rel] = json.loads(retry)
                        ctx["files"][rel] = retry
                        continue
                    except Exception as e2:
                        e = e2
                ctx["jsons"][rel] = None
                ctx["errors"].append({"file": rel, "error": str(e)})
    # 生态判定
    if profile in (None, "auto"):
        ctx["profile"] = detect_profile(list(ctx["files"].keys()))
    else:
        ctx["profile"] = profile
    return ctx


def find_app_json(ctx):
    cands = ["app.json", "miniprogram/app.json"]
    for c in cands:
        if c in ctx["jsons"] and ctx["jsons"][c]:
            return c, ctx["jsons"][c]
    for rel, data in ctx["jsons"].items():
        if rel.endswith("app.json") and isinstance(data, dict):
            return rel, data
    return None, None


def issue(code, severity, level, file, line, msg, evidence="", hint="", fix="none"):
    """fix: none | remove_console_log | fix_typo | patch | plan_only | http_to_https"""
    return {
        "code": code, "severity": severity, "level": level,
        "file": file, "line": line, "msg": msg,
        "evidence": evidence[:400], "hint": hint, "fix": fix,
    }


def issue_key(i):
    """稳定键：code|file（去掉行号，与 verify 多重集口径对齐；行号只作展示）。"""
    return "%s|%s" % (i["code"], i["file"])


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()

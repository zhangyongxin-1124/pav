#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pav — Product Auto Verify 产品自动化校验与修复（v1.2.0 薄入口）。

实现拆分为五个模块（消除单文件 1647 行热点，见 SKILL.md v1.2.0）：
  - pav_common.py    常量 / 工具 / 生态 profile / 增量缓存 / 行内豁免
  - pav_scanners.py  全部扫描规则（按生态分组）
  - pav_fixers.py    受控修复（沙箱备份 / 精确替换 / https 探测 / diff 附件）
  - pav_reporters.py 诊断 / 评估（含改进历史）/ 规划 / 报告
  - pav_cli.py       命令层 + 闭环引擎 + 自测 + CLI 入口

用法示例：
  python pav.py optimize --project D:/path/to/project --profile auto
  python pav.py sense    --project D:/path/to/project --json
  python pav.py fix      --project D:/path/to/project --auto
  python pav.py verify   --project D:/path/to/project
  python pav.py selftest
"""

import os
import sys

# 确保同目录模块可被导入（无论从何处调用本入口）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pav_cli import main  # noqa: E402

if __name__ == "__main__":
    main()

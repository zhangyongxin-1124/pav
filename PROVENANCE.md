# PROVENANCE · 溯源声明

## 结论

本技能为原创实现，**不包含任何第三方代码**。全部代码由作者（张勇鑫）编写，采用 MIT 许可分发。

## 逐项溯源

| 文件 | 来源 | 说明 |
|---|---|---|
| `scripts/pav.py`（薄入口）+ `pav_common` / `pav_scanners` / `pav_scanners_wx` / `pav_scanners_webpy` / `pav_fixers` / `pav_reporters` / `pav_commands` / `pav_engine` / `pav_cli` / `pav_selftest` | 原创 | 六阶段闭环引擎（v1.2.0 模块化拆分为 11 个模块）：扫描器、权限分级、沙箱备份、回归证据匹配、十轮优化模式，全部为本项目自行实现的标准库代码（仅用 `os / re / json / shutil / argparse / difflib / zipfile` 等 Python 标准库） |
| `SKILL.md` | 原创 | 方法论与使用文档 |
| `references/fix-permission-matrix.md` | 原创 | L0–L3 修复权限分级表 |
| `references/issue-codes.md` | 原创 | 问题编码注册表（PAV-F/UI/W/P/S/U/M/X） |
| `templates/*.md` | 原创 | 报告章节验收标准与交接报告格式 |
| `README.md` / `README_EN.md` / `使用说明.txt` | 原创 | 中英文说明 |
| `scripts/package.py` / `_check_docs.py` | 原创 | 打包与版本一致性校验 |

## 方法与理念参考（非代码引用）

设计取舍参考了业界公开讨论的工程实践（AI 辅助 CI 测试、自动修复的权限分级、测试自愈的风险），并以本项目自己的编码体系与实现落地：

- **断言变更必须人工介入**：自动放松断言让用例变绿，是测试自愈最隐蔽的失败模式；
- **"绿了"不等于"对了"**：因此引入证据匹配守卫与文件骤减守卫；
- **受约束的自治才可运维**：因此设置单问题 3 次尝试上限与交接报告；
- **可观测性是闭环前提**：因此每一阶段、每次修复、每个备份路径都落盘。

以上均为工程原则层面的借鉴，不涉及任何第三方源代码复制。

## 依赖

- 运行环境：Python 3.8+
- 第三方依赖：**无**（零依赖，全部标准库）
- 网络请求：**无**（纯本地文件分析，不上传任何项目内容）

## 隐私与安全

- 扫描在本地完成，项目代码不会离开本机；
- 扫描结果写入项目内 `.pav/` 目录，作者不收集任何数据；
- 自动修复前强制沙箱备份（`.pav/backup/<时间戳>/`），可整体回滚。

## 许可

MIT License © 张勇鑫（Yongxin Zhang）

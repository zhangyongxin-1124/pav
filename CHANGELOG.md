# Changelog

## v1.2.0 (2026-12-01)

针对 7 项劣势与 13 条建议（A/B/C 三级）的优化落地：生态扩容、评估更可信、修复更安全、架构可维护。

### 新增（生态扩容）
- **生态分包 `--profile`（劣势①/建议 A1）**：`auto` 自动探测项目类型，按 `wechat-miniprogram` / `web-frontend` / `python-backend` / `all` 加载对应专属扫描器，不再把「小程序专属规则」硬套到所有项目上。
- **Web 前端扫描器 `PAV-W-001`**：`src`/`href` 指向不存在的本地资源（图片/脚本/样式死链）。
- **Python 后端扫描器 `PAV-P-001` / `PAV-P-002`**：`print(...)` 调试残留 ≥3 行（L0 可自动清理）、裸 `except:` 吞异常（L2 只出方案）。
- **行内豁免 `pav:ignore`（建议 A3）**：某行注释含 `pav:ignore`/`pav:disable`/`pav:skip`，该行扫描命中被剔除，用于 fixture/第三方内嵌代码。
- **目录豁免 `--exclude`（建议 A3）**：可重复指定目录整目录排除（如 `tests`、`vendor`）。

### 改进（更可信、更安全）
- **evaluate 历史信号（劣势②/建议 A2）**：复用 `.pav/` 历史数据，识别「反复出现的问题 / 修复成功率 / 逃逸问题」三类信号，评估不再只依赖当次扫描。
- **修复安全化（劣势⑥/建议 A4）**：`fix_typo` 精确到命中行内替换（不再全文 re.sub 误伤自定义/第三方 wx API）；http→https 先 HEAD 探测，探测失败/不确定则**降级 L1 出 diff 补丁**而非自动改；L1 补丁附带 diff 附件。
- **增量缓存（劣势⑦/建议 B1）**：进程内文件文本缓存（key = `mtime_ns + size`），多扫描器复用同一文件不再重复读盘。

### 架构（劣势③/建议 A5）
- **模块化拆分**：1647 行单体 `pav.py` 拆为 11 个模块（`pav_common` / `pav_scanners` / `pav_scanners_wx` / `pav_scanners_webpy` / `pav_fixers` / `pav_reporters` / `pav_commands` / `pav_engine` / `pav_cli` / `pav_selftest` / 薄入口 `pav.py`），每个模块 <400 行。
- **selftest 扩展（建议 B2）**：新增生态回归断言（Web/Python 扫描器生效、`pav:ignore` 豁免、`fix_typo` 精确替换）。

## v1.1.2 (2026-11-28)

### 修复（CI 契约 + 假绿治理 + 可回滚，最小修复集）
- **P0-1 `sense` 退出码恒为 1**：根因是 `set_defaults(fn=lambda ... (save_json(...), print_issues(a)) or 0)`——`(None, 0)` 元组为真值，`or 0` 不生效，`main()` 的 `sys.exit(元组)` 把元组当错误消息打印并以 1 退出，CI 阶段恒红。改为普通函数 `_sense()` 显式 `return 0`；`cmd_report` 返回路径字符串导致 `sys.exit(str)` 误退 1 的同源问题一并修复；`main()` 对非整数返回值归一为 0。
- **P0-2 占位补齐制造假绿**：`create_missing_page/create_missing_component` 补出空壳页，旧逻辑计为 confirmed fixed、质量分 +15、报告写「功能完善 N 项」。现引入 `provisional` 状态：这类修复单列、不计入确认修复、不算功能完善，verify/报告/质量分趋势口径同步标注「待替换」，人工替换为真实实现后才算真修复。
- **P0-3 `fix --auto` 安慰剂**：`cmd_fix` 从未读取 `args.auto`，不带 `--auto` 也会落码。现未显式 `--auto` 且未指定 `--task` 时只预演（打印计划、不落码），help 文本同步。
- **P0-4 开源净化回退**：`_check_docs.py` 新增「开源副本禁止内部生态术语」检查项（覆盖 SKILL.md/pav.py/references）；清理 SKILL.md/pav.py/issue-codes.md 里残留的内部术语，改为通用表述，避免手工同步回流。
- **P1-6 无 rollback 命令**：新增 `pav rollback --project X --backup <时间戳>`，复用 `restore_backup()`，还原原文件并移除本批次自动占位；verify 可疑/骤减时打印回滚提示。
- **P1-7 `sense --json` 无效**：`--json` 现在真正输出 `{"time","project","total","issues"}` 机器可读 JSON，不打印人类摘要。
- **P2-12 attempts key 含行号**：`issue_key()` 由 `code|file|line` 改为 `code|file`，与 verify 多重集口径对齐，行号漂移不再重置 3 次上限。

### 新增
- `_check_docs.py` 可执行契约测试：真实调用 CLI 验证 sense 退出码=0、`sense --json` 可被 `json.loads` 解析（不再只靠硬编码字符串检查）
- `cmd_selftest` 增加子进程 CLI 退出码契约（sense/diagnose/evaluate/plan/verify/report）、`sense --json` 可解析、`fix` 预演语义、`rollback` 可用、provisional 隔离、attempts key 两段式等回归断言

## v1.1.1 (2026-11-08)

### 修复（假红线治理）
- **带 BOM 文件被误报为 JSON 语法错误（PAV-F-001）**：`read_text` 的编码尝试顺序原为 `utf-8 → utf-8-sig`，而带 BOM 的文件用 `utf-8` 也能"成功"解码（BOM 变成 `\ufeff` 留在字符串里），永远不会轮到 `utf-8-sig`，导致 `json.loads` 抛 `Unexpected UTF-8 BOM`。现改为 `utf-8-sig → utf-8 → gbk → utf-16`，并强制剥除任何残留 BOM。
- **`ctx["errors"]` 被当元组解包**：错误的 `for rel, err in ctx["errors"]` 会迭代出字典键名 `file`/`error`，产出无意义的红线记录。改为显式取字典字段并做类型守卫。
- **临时/锁/备份文件进入扫描范围**：新增 `is_junk_file()` 过滤 `~$*`、`.~*`、`#*`、`*.tmp/.temp/.bak/.orig/.swp/.swo/.crdownload/.partial`、`desktop.ini`、`thumbs.db`、`.ds_store`；目录忽略新增 `__MACOSX`。

### 新增
- JSON 解析失败且文本以 BOM 开头时自动剥除重试一次，仍失败才计入 PAV-F-001
- `load_json` 改用 `utf-8-sig`，同时兼容有/无 BOM 的状态文件
- selftest 增加三类回归 fixture 与断言：UTF-8-BOM 的合法 JSON 不得报红、`~$`/`.bak` 临时文件不得进入扫描、UTF-16 JSON 必须能正确回读
- **可上架打包支持**：`scripts/package.py`（单层顶层目录、层级≤2、UTF-8 中文名、可复现构建、回读校验）；`_check_docs.py`（frontmatter 必填字段 + 版本三处一致 + 文档命令与代码行为一致性，支持 `--zip` 校验包内文档）；SKILL.md 补齐市场必填字段（display_name / display_name_en / description_zh / description_en / author / category）；新增 README_EN.md、使用说明.txt、PROVENANCE.md、icon-512.png

## v1.1.0 (2026-11-07)

### 新增
- **十轮深度优化模式 `optimize`**：全自动最多 10 轮「校验→修复→优化」循环，每轮记录质量分（0–100），连续 2 轮无改进自动收敛
- **UI 完善层扫描**（PAV-UI-001~006）：图片资源缺失/破图、showLoading 无 hideLoading、wx.request 无失败回调、空样式文件、!important 失控、白屏页面
- **组件缺失检测 PAV-F-007**：usingComponents 引用的组件缺实现文件，可自动补占位四件套
- **中风险白名单自动修复**（`--auto-level medium`，optimize 默认）：补缺失页面/组件占位、明文 http→https，均沙箱备份可回滚
- **质量分趋势与历史**：`.pav/history.json`，《十轮优化报告.md》总汇报
- selftest 升级：10 类缺陷 fixture 端到端验证（检出→修复→回归→守卫→报告）

### 变更
- PAV-S-002（明文 http）由 L1 补丁升级为 L0m 自动修复
- verify 回归对比改为（编码+文件）多重集，对行号漂移稳健

## v1.0.0 (2026-11-06)

- 六阶段闭环：感知 → 诊断 → 评估 → 规划 → 执行 → 验证
- 28 项静态扫描编码（PAV-F/S/U/M/X）
- L0–L3 修复权限分级 + 修复权限矩阵文档
- 沙箱备份、同一问题 3 次上限自动交接、《交接报告》
- 回归验证「绿了≠对了」证据匹配守卫、文件骤减守卫
- 零依赖 Python CLI，selftest 端到端自测

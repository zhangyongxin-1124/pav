---
name: product-auto-verify
display_name: 产品自动化校验与修复
display_name_en: Product Auto Verify
description: "产品自动化校验与修复（六阶段闭环）。给一个项目路径，自动执行：感知扫描 → 缺陷诊断 → 优劣势评估 → 改进方案生成 → 受控修复（沙箱备份+权限分级）→ 回归验证，一条命令可跑十轮深度优化。覆盖功能正确性（死链、缺页面、缺组件、事件处理器缺失、API 拼写）、UI 完善层（破图、加载框卡死、请求无失败回调、白屏页、空样式）、安全与稳定（密钥硬编码、明文 http、本地地址硬编码）、可维护性（超长文件/函数热点、重复代码）。核心铁边界：断言变更禁止自动、绿了不等于对了（证据匹配）、同一问题最多 3 次尝试后交接。触发词：自动化校验、自动测bug、自动修复、产品体检、质量闭环、改进优化方案、回归验证、十轮优化、pav。"
description_zh: "六阶段闭环（感知→诊断→评估→规划→执行→验证）+ 十轮深度优化：自动查功能与 UI 缺陷、按权限分级修复、评估优劣势、产出带质量分趋势的优化报告；所有改动先沙箱备份可回滚，断言类变更永不自动改。"
description_en: "Six-stage closed-loop product verification and repair for mini programs, web frontends and Python backends (auto-detected via --profile): sense, diagnose, evaluate, plan, fix under permission tiers, verify. Ships a 10-round deep-optimization mode with per-round quality scoring. Every automated edit is sandbox-backed and rollbackable; test-assertion changes are never automated (hard boundary), and green is not treated as correct without evidence matching."
version: 1.2.0
author: "张勇鑫"
license: MIT
category: 开发工具
tags: 自动化测试, 代码质量, 缺陷修复, 回归验证, 小程序
examples_zh:
  - "用 pav 给我的小程序做一次产品体检"
  - "帮我对这个项目跑十轮自动化校验修复优化"
  - "校验一下这个项目，把能自动修的 bug 修掉，剩下的给我方案"
examples_en:
  - "Run a product health check on my mini program with pav."
  - "Run 10 rounds of automated verification and repair on this project."
  - "Verify this project, auto-fix what is safe, and give me a plan for the rest."
---

# 产品自动化校验与修复（Product Auto Verify，内部代号 pav）

> **一句话定位**：给一个项目路径，还一份带证据的校验报告 + 权限分级的修复执行 + 回归验证闭环。
> **核心信念**：闭环的价值不是“全自动”，而是**每一环都有可观测的输入、证据和退出条件**。绿了不等于对了。
>
> **v1.1.0 新增：十轮深度优化模式（optimize）**——一条命令全自动跑最多 10 轮「校验→修复→优化」，覆盖功能完善（自动补齐缺失页面/组件占位）、UI 完善层扫描（破图/空 src/加载框卡死/无失败回调/白屏页/空样式/!important 失控）、bug 修复、基于优劣势的逐轮改进，带质量分趋势与收敛判定，产出《十轮优化报告》。
>
> **v1.2.0 升级（生态扩容 + 修复安全化 + 模块化）**：①**生态分包 `--profile`**——`auto` 自动识别「微信小程序 / Web 前端 / Python 后端 / 通用工程」，新增 Web 本地资源死链 `PAV-W-001`、Python print 调试残留 `PAV-P-001`、裸 `except` 吞异常 `PAV-P-002` 三类扫描器；②**evaluate 历史信号**——复用 `.pav/` 历史数据识别「反复出现的问题 / 修复成功率 / 逃逸问题」，评估不再只靠当次扫描；③**行内豁免 `pav:ignore` + `--exclude`**——一行注释即可让该行扫描命中被忽略，目录级排除 fixture/第三方代码，杜绝误报；④**修复安全化**——`fix_typo` 精确到命中行替换（不再全文 re.sub 误伤自定义 wx API）、http→https 先 HEAD 探测（不可用则降级 L1 出补丁）、L1 产出 diff 附件；⑤**模块化拆分**——1647 行单体拆为 11 个模块（全部 <400 行），selftest 扩展生态回归。
>
> **v1.1.2 修复（CI 契约 + 假绿治理 + 可回滚）**：①`sense` 退出码恒为 1 的缺陷修复（lambda 元组返回被 `sys.exit` 当错误消息），所有子命令退出码契约 = 0，`sense --json` 真正输出机器可读 JSON；②占位补齐（create_missing_page/component）改标 `provisional`，**不计入确认修复、不算功能完善**，报告单列「待替换」，杜绝空壳页假绿；③`fix --auto` 语义落地——不加 `--auto` 只预演不落码；④新增 `rollback` 子命令一键回滚沙箱备份；⑤attempts key 去掉行号与 verify 多重集口径对齐；⑥开源副本内部术语净化 + `_check_docs.py` 增加可执行契约测试。

**v1.1.1 修复（假红线）**：①编码回读改为**先 utf-8-sig 再 utf-8/gbk/utf-16**——旧顺序下带 BOM 的文件用 utf-8 也能“成功”解码，BOM 留在字符串里导致 `json.loads` 报错，产出 PAV-F-001 假红线；②临时/锁/备份文件（`~$*`、`*.tmp`、`*.bak`、`*.swp`、`desktop.ini` 等）不再计入扫描，并新增 `__MACOSX` 目录忽略；③`ctx["errors"]` 字典按元组解包的错误已彻底修正，禁止再次出现。

**能力来源**：沉淀自真实项目的踩坑记录与交付质量闸门标准；扫描视野覆盖历史高频坑（如本地地址硬编码：本地测试通过≠线上可用）。

---

## 0. 六阶段闭环总览

```
代码/产品变更 → ① 感知 → ② 诊断 → ③ 评估 → ④ 规划 → ⑤ 受控修复 → ⑥ 回归验证 → 回到 ①
   sense        diagnose  evaluate   plan       fix            verify
```

| 阶段 | 命令 | 输入 | 输出 | 退出条件 |
|---|---|---|---|---|
| ① 感知 | `pav sense` | 项目目录 | 问题清单（编码/级别/权限/证据） | 全部扫描器执行完毕（扫描器自身故障降级为 PAV-X-999，不中断） |
| ② 诊断 | `pav diagnose` | sense.json | 聚类分级 + 健康判定 | 输出红/阻/提/信四档计数与判定 |
| ③ 评估 | `pav evaluate` | 诊断 + 代码结构 | 优势项（证据）/ 劣势项（证据+影响面）/ 优先级 | 每条结论可回溯到具体文件行 |
| ④ 规划 | `pav plan` | 评估结果 | 改进优化方案.md（任务=依据+动作+验证+回滚） | 每项任务有权限级别 |
| ⑤ 执行 | `pav fix` | plan | L0 自动修复（沙箱备份）/ L1 补丁 / L2 方案 | 同一问题 ≤3 次，超限出交接报告 |
| ⑥ 验证 | `pav verify` | 修复前后快照 | 修复确认/新增/可疑消失/骤减文件 | 证据匹配通过才算"修复成功" |

**一条命令跑全闭环**：`pav loop --project <路径> --rounds 2`

## 0.5 十轮深度优化模式（v1.1.0，用户主入口）

```bash
python "<技能目录>/scripts/pav.py" optimize --project <项目路径>            # 默认 10 轮、medium 级别
python "<技能目录>/scripts/pav.py" optimize --project <路径> --rounds 5 --auto-level low
```

每轮执行完整六阶段并记录**质量分**（0–100 = 100 − 红线×15 − 阻断×8 − 提醒×3 − 信息×1），落盘 `.pav/history.json`：

1. **逐轮改进**：本轮修复后的新状态直接成为下一轮扫描输入，修复引入的新问题会在下一轮被捕获再修复；
2. **功能完善**：缺失页面/组件自动补占位文件（js/wxml/wxss/json 四件套，标注 pav 占位待替换）；
3. **UI 完善层**：PAV-UI-001~006（破图/空 src/加载框卡死/无失败回调/空样式/白屏页/!important 失控）；
4. **收敛判定**：连续 2 轮质量分不变且无修复/新增 → 提前收敛，不空转；
5. **产出**：《十轮优化报告.md》＝质量分趋势表 + 按类型修复成果 + 待审批补丁清单 + 遗留问题清单（按权限分级）+ 边界声明；
6. **边界不变**：仅自动执行 low/medium 白名单修复（均沙箱备份可回滚），L2 重构只出方案、L3 断言类禁改。

---

## 1. 三层次校验覆盖（阶段①）

不是只做 UI 点击，覆盖三层：

### ① 功能正确性
| 编码 | 检测内容 | 级别 |
|---|---|---|
| PAV-F-001 | JSON 配置语法错误（页面/配置整体失效） | 红线 |
| PAV-F-002 | app.json 声明的页面缺实现文件（跳转即报错） | 红线 |
| PAV-F-003 | tabBar 图标资源缺失 | 阻断 |
| PAV-F-004 | 导航死链（navigateTo 目标未声明） | 阻断 |
| PAV-F-005 | wx API 拼写错误（运行时 undefined） | 红线/L0可自动改 |
| PAV-F-006 | bindtap 处理器缺失（点击无响应） | 阻断 |

### ② 非功能维度
| 编码 | 检测内容 |
|---|---|
| PAV-S-001 | 密钥/凭证硬编码（泄露即事故） |
| PAV-S-002 | 明文 http（小程序正式版强制 https） |
| PAV-U-001 | 本地地址硬编码（本地过≠线上可用，历史高频坑） |
| PAV-M-003/004 | 超长文件/超长高复杂度函数（改动热点） |
| PAV-M-005/006 | 宽松相等、跨文件重复代码 |

### ③ UI 完善层（v1.1.0）
| 编码 | 检测内容 |
|---|---|
| PAV-UI-001 | 图片资源不存在（破图）/ image 缺 src |
| PAV-UI-002 | wx.showLoading 无对应 hideLoading（加载框卡死） |
| PAV-UI-003 | wx.request 无 fail/complete 回调（网络异常无反馈） |
| PAV-UI-004 | 页面样式文件为空 |
| PAV-UI-005 | !important 密度失控 |
| PAV-UI-006 | 页面 wxml 为空（白屏页面） |
| PAV-F-007 | usingComponents 组件缺实现文件（渲染即报错，可自动补占位） |

### ④ 生态分包扫描（v1.2.0，`--profile`）
pav 不再只是「小程序专属」。默认 `--profile auto` 自动探测项目类型，只加载对应的专属扫描器，避免在 Python 项目里报「小程序问题」这类噪音：

| 编码 | 适用生态 | 检测内容 | 级别 |
|---|---|---|---|
| PAV-W-001 | Web 前端 | 本地资源死链（`src`/`href` 指向不存在的本地文件） | 阻断 |
| PAV-P-001 | Python 后端 | `print(...)` 调试残留 ≥3 行 | 提醒（L0 可自动清理） |
| PAV-P-002 | Python 后端 | 裸 `except:` 吞异常 | 提醒（L2 只出方案） |

`--profile` 可选值：`auto`（默认，自动探测）/ `wechat-miniprogram` / `web-frontend` / `python-backend` / `all`（全量加载）。
`--exclude <目录>` 可多次指定目录级排除（如 `tests`、`fixtures`、第三方 vendor）。

### ②.5 编码、豁免与文件过滤（v1.1.1 假红线治理 + v1.2.0 豁免）
| 项目 | 规则 |
|---|---|
| 编码回读顺序 | `utf-8-sig → utf-8 → gbk → utf-16`；**必须先 utf-8-sig**，否则 BOM 会被 utf-8 "成功"解码并残留在字符串里，导致 JSON 误报语法错误 |
| 残留 BOM | 任何解码结果若仍以 `\ufeff` 开头，一律剥除后再交给下游解析 |
| 兜底重试 | JSON 解析失败且文本以 BOM 开头 → 剥除后重试一次，仍失败才计入 PAV-F-001 |
| 临时/锁文件跳过 | `~$*`、`.~*`、`#*`、`*.tmp/.temp/.bak/.orig/.swp/.swo/.crdownload/.partial`、`desktop.ini`、`thumbs.db`、`.ds_store` |
| 目录跳过 | `.pav`、`node_modules`、`miniprogram_npm`、`.git`、`dist`、`unpackage`、`__pycache__`、`.idea`、`.vscode`、`__MACOSX` |
| 行内豁免（v1.2.0） | 某行末尾加 `// pav:ignore` 或 `# pav:ignore`（也认 `pav:disable`、`pav:skip`），该行的扫描命中被剔除——用于 fixture / 第三方内嵌代码 / 有意为之的写法 |
| 目录豁免（v1.2.0） | `--exclude <目录>` 可重复指定，整目录不进入扫描视野 |

**原则**：只有产品代码进入扫描视野。对"构建工具/编辑器/系统产生的过渡产物"报缺陷，等于给自己制造噪音——一次假红线就会让整份报告的置信度打折；对"测试夹具/第三方代码"报缺陷同样如此，所以提供行内豁免与目录排除两条逃生通道。

### ③ 稳定性与可观测
所有扫描结果落盘 `<项目>/.pav/`：sense.json / diagnose.json / evaluate.json / plan.json / fix-log.json / verify.json / backup/ / patches/ / 交接报告.md / 校验报告.md。**没有可观测性的闭环在出问题时无法定位是判断错了还是输入信号脏了。**

---

## 2. 修复权限分级表（阶段⑤，铁律）

| 级别 | 含义 | 典型动作 | 自动化策略 |
|---|---|---|---|
| **L0** | 低风险 | console.log 清理、明确近似匹配的 wx API 拼写更正 | **沙箱备份 → 自动执行 → 回归验证 → 事后人工评审** |
| **L0m**（medium） | 中风险白名单 | 补缺失页面/组件占位文件、明文 http→https | 仅 `--auto-level medium`（optimize 模式默认）时自动，同样沙箱备份可回滚 |
| **L1** | 中风险其他 | 密钥外置、本地地址提取配置、补 tabBar 图标 | 只生成 unified diff 补丁到 `.pav/patches/`，**合并前必须人工审批** |
| **L2** | 高风险 | 拆分超长文件/函数、重构、提取公共模块、UI 交互修复（hideLoading/fail 回调） | **只出方案不改码**，人工编写或逐行审批 |
| **L3** | 禁止自动 | **断言/测试期望变更、删除用例、数据模型变更、删功能** | 一律不执行；必须人工编写并附需求出处 |

**四条铁边界（不可绕过）**：
1. **断言变更永远需要人类介入**。自愈最隐蔽的失败是放松断言让测试变绿，而不是修真正的缺陷。
2. **"绿了"≠"对了"**。verify 做证据匹配：问题消失但对应文件无修复改动记录 → 标记可疑不计成功；改动文件行数骤降 >30%（原≥50行）→ 警告"靠删代码变绿"。
3. **修复有上限和交接**。同一问题最多 3 次尝试，超限输出交接报告（尝试了什么/卡在哪/建议），不无限循环不静默放弃。
4. **保留可观测性**。每条修复记录时间、来源问题、备份路径、验证结果。

**沙箱机制**：任何 L0 修改前，原文件复制到 `.pav/backup/<时间戳>/`；回归验证发现异常可一键还原——
```bash
python "<技能目录>/scripts/pav.py" rollback --project D:/项目路径 --backup <时间戳>   # 还原指定批次
python "<技能目录>/scripts/pav.py" rollback --project D:/项目路径                      # 默认最近一次
```
`rollback` 会还原原文件并移除本批次自动创建的占位文件；`verify` 在发现可疑/骤减时也会打印该回滚命令提示。

**占位补齐的 provisional 语义（P0-2）**：`create_missing_page/create_missing_component` 补出的是空壳占位，verify 将其单列为 `provisional`，**不计入 confirmed fixed、不算功能完善**，十轮报告单列「占位补齐 N 项（待替换）」。只有人工把占位替换为真实实现后，才算真正修复。这是「绿了≠对了」铁边界在自动补齐场景的落地。

---

## 3. 优劣势评估（阶段③，三源信号）

不让 AI"凭感觉写评价"，每条结论必须可回溯：

| 数据源 | 评估维度 | 方法 |
|---|---|---|
| 代码结构 | 模块粒度、热点、JSON 完整性、页面注册一致性 | 静态扫描指标（文件数/行数/密度） |
| 质量信号 | 红线/阻断/提醒分布、调试残留、重复代码 | 诊断聚类计数 |
| 改进历史 | 修复成功率、可疑修复、反复出现的问题 | .pav/ 内历史数据对比 |

输出结构：**优势项（附证据）→ 劣势项（证据+影响面）→ 优先级清单（影响×可行性排序）**。

---

## 4. 改进优化方案（阶段④）

生成可执行任务清单，每项含五要素（缺一不合格）：

```
- 任务：清理 console.log 调试残留（T005）
  依据：PAV-M-001 pages/index/index.js — 4 处残留
  动作：移除独立 console.log 行（L0）
  验证：重新扫描后该文件独立 console.log 行数 = 0，且未新增同类问题
  回滚条件：回归验证发现新增问题 → 自动还原沙箱备份
```

---

## 5. 使用手册

### 环境要求
Python 3.8+，零第三方依赖。所有命令带 `--project`（项目根目录）。

### 常用命令
```bash
# ★ 十轮深度优化（推荐入口：全自动 10 轮校验+修复+优化，产出《十轮优化报告》）
python "<技能目录>/scripts/pav.py" optimize --project D:/项目路径

# 单阶段
python "<技能目录>/scripts/pav.py" sense    --project D:/项目路径              # 退出码恒为 0，CI 可直连
python "<技能目录>/scripts/pav.py" sense    --project D:/项目路径 --json       # 机器可读 JSON（P1-7）
python "<技能目录>/scripts/pav.py" sense    --project D:/项目路径 --profile web-frontend   # 生态分包（v1.2.0/A1）
python "<技能目录>/scripts/pav.py" sense    --project D:/项目路径 --exclude tests --exclude vendor  # 目录豁免（v1.2.0/A3）
python "<技能目录>/scripts/pav.py" diagnose --project D:/项目路径
python "<技能目录>/scripts/pav.py" evaluate --project D:/项目路径
python "<技能目录>/scripts/pav.py" plan     --project D:/项目路径 --out 改进优化方案.md
python "<技能目录>/scripts/pav.py" fix      --project D:/项目路径              # 不加 --auto = 只预演，不落码（P0-3）
python "<技能目录>/scripts/pav.py" fix      --project D:/项目路径 --auto --auto-level medium  # 显式确认后 L0+中风险自动
python "<技能目录>/scripts/pav.py" fix      --project D:/项目路径 --task T003 --auto  # 指定任务并执行
python "<技能目录>/scripts/pav.py" verify   --project D:/项目路径
python "<技能目录>/scripts/pav.py" rollback --project D:/项目路径 --backup <时间戳>  # 一键回滚沙箱备份（P1-6）

# 普通闭环（N 轮，默认 low 级别，自动出总报告）
python "<技能目录>/scripts/pav.py" loop --project D:/项目路径 --rounds 2

# 总报告 / 自测
python "<技能目录>/scripts/pav.py" report --project D:/项目路径 --out 校验报告.md
python "<技能目录>/scripts/pav.py" selftest
```

### 宿主 AI 调用流程（Agent 模式标准动作）
1. 收到“校验/体检/修 bug/优化/十轮优化”诉求 → 直接跑 `pav optimize --project <路径>`（全自动十轮，medium 级别）。
2. 完成后把《十轮优化报告》呈现给用户：质量分趋势、修复成果、待审批补丁、遗留 L2 方案清单。
3. 用户确认后：L1 补丁逐个人工审批合并；L2 方案由用户决定是否让 AI 编写实现（此时属于人工驱动的 L2，逐行审查）。
4. verify 返回码 2（有可疑/骤减）→ 如实报告可疑项，**不得宣称全部修复成功**。
5. 用户报告“修复没生效”→ 重跑 optimize，检查 attempts.json 中该问题的尝试记录后再次迭代。

### 与人工质量闸门联动
- **交付质量闸门**：静态扫描筛不掉的问题（交互流程、真机表现、网络异常）用人工红队点检实际走一遍。
- **踩坑知识沉淀**：推演中预判到的坑（如代理剥头、支付回调域名）与 pav 扫描出的新型问题模式，都值得沉淀为可复用的领域规则。
- 每次发版前：改代码 → 更新 README/使用说明 → 跑校验 → 组包 → 再校验（发版铁律）。

---

## 6. 能力边界（诚实声明）

1. **静态扫描 ≠ 运行时测试**。pav 覆盖“静态可判定”问题（死链、缺失文件、拼写、密钥、热点、破图、加载框卡死）；交互流程、网络异常、真机表现必须靠人工手测/真机预览补盲区。
2. **各生态规则更新快、白名单为高频子集**（如微信基础库 API 变动），wx API 拼写检查对白名单外 API 沉默是正常降级，不是漏报；Web/Python 扫描器同样只覆盖高频可判定模式，不做完整语义分析。
3. 修复上限 3 次、断言类 L3 禁改、证据匹配守卫为硬约束，任何使用者不得要求绕过。
4. 本技能为本地文件 + Python CLI，无 HTTP 服务/云端 API；MIT 授权自用与内网复用，禁止公开 SaaS 化。
5. 所有报告附带生成时间戳；`.pav/` 目录是工具状态与备份，**不要手动删除**（除非确认要丢弃全部修复历史）。

## 7. 反模式（出现即退化）

1. 拿"扫描 0 问题"当"产品没问题"（扫描只是筛子）。
2. 跳过 verify 直接宣称修复完成。
3. 用户未确认 L2 方案就动手改码。
4. 为了变绿放宽扫描阈值/删除问题清单条目。
5. 把交接报告当"完成"——交接报告是"交给人工"，不是"修完了"。

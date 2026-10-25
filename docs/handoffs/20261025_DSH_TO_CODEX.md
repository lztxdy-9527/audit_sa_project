# DSH → Codex 交接说明（截至 2026-10-25）

用途：把 DSH 架构/验收端自 TASK-040 以来做的工作、当前项目状态、未验收变更、已知限制与建议下一步，一次性同步给 Codex 端 Agent。**以仓库文件与 review_result 为准，不从聊天推断授权。**

---

## 0. 一句话现状

- 程序已从“单批次演示”推进到：**四相符（账证 L1 + 账实交易级）+ 全量清单/筛选 + 网页审阅 + 证据链下钻 + Excel 底稿 + GL 借贷六类核对 + 数据投放指引 + 一键对账**。
- 最后**正式接受**的是 **TASK-059-R1**：基线 **211301 项 / `96672df7…`**。
- 但在那之后，仓库又提交了**未走正式验收**的改动（启动器修复、说明页、允许差异模式、差异演示包、README），当前 `master` 与已接受基线**不一致**。这是 Codex 端首先要处理的事（见 §5）。

---

## 1. 角色与工作方式（DSH 侧）

- 我是**架构/测试验收端**：出任务卡、独立复验、发布接受基线、写复核记录；**不改交付代码、不动看板 `done`**。
- 验收纪律：读身份（长度/SHA）→ 读回执 → 自己跑（不只看测试）→ 定向变异/负例 → 一次全树保护扫描 → 发布 `review_result.json` + 新基线 → 读回。
- 关键原则：**不信任聊天结论**；一切以 `data/reviews/<轮次>/review_result.json`、`source_hashes_after.json` 为准。

---

## 2. 已接受的任务链（TASK-040 → TASK-059-R1）

| 任务 | 结论 | 基线项数 | 基线 SHA（前 12） | 主要内容 |
| --- | --- | --- | --- | --- |
| 040 | NOT_ACCEPTED | — | — | 首轮验收发现 4 个阻断缺陷 |
| 040-R1 | ACCEPTED | 171449 | `26a0adf7…` | 修复后重验 |
| 041 | ACCEPTED | 173529 | `5a05a245…` | 运行时加固 |
| 042 | ACCEPTED | 173685 | `43f49d75…` | 合成演示、`--inspect` 越权修复；另有一次 smoke 173950 |
| 043 | ACCEPTED | 174820 | `c65c27cb…` | 证据链索引 / 输入契约 |
| 044 | ACCEPTED | 175375 | `849d2202…` | 账证 L1（P02 缺证暴露为 MISSING） |
| 043-R1 | ACCEPTED | 175436 | `8ceb0df0…` | 版本声明集等残差 |
| 045 | ACCEPTED | 175890 | `b99e0cdc…` | 账实（银行）核对 |
| 046 | ACCEPTED | 176350 | `3c520328…` | 四相符一条命令 + 版本集收尾 |
| 047 | ACCEPTED | 176686 | `276bb699…` | 单页静态 HTML 摘要（TASK-047） |
| 048 | ACCEPTED | 176844 | `dc980413…` | 证据链索引（线索→账务→凭证→原表行） |
| 049 | ACCEPTED | 179652 | `1e617527…` | 多页跳转 + 单页比对站点 |
| 050 | ACCEPTED | 179749 | `4f895b86…` | Excel 证据链底稿（单击定位） |
| 051 | ACCEPTED | 186238 | `faa4ff91…` | 全量清单/筛选/自动筛选/源漂移 |
| 052 | ACCEPTED | 193228 | `b2767d2a…` | 网页审阅 + 导出 + 合并 + 审阅 Excel |
| 052 更正 | — | — | — | 发现站点脚本语法错误（`\n` 写成真实换行），见 `docs/reviews/REVIEW_TASK_052_CORRECTION.md` |
| 053 | ACCEPTED | 197424 | `7f9845f7…` | 修复筛选/导出（node --check + 伪 DOM 冒烟） |
| 054 | ACCEPTED | 199571 | `21f77092…` | 口径命名/图例/指引/管理口径勾稽底稿 |
| 055 | ACCEPTED | 200574 | `65245ddf…` | GL v1 输入契约 + 合成账套 |
| 056 | NOT_ACCEPTED | — | — | 发现 B1/B2/B3 漏检（总账↔余额表、报表内部平衡、账证明细覆盖） |
| 056-R1 | ACCEPTED | 201784 | `8ea7c2ea…` | 修复三类漏检并通过变异验证 |
| 057 | ACCEPTED | 204412 | `97f8940f…` | GL 接入索引/站点/Excel |
| 058 | NOT_ACCEPTED | — | — | 结构异常 JSON 导致生成器崩溃（B1） |
| 058-R1 | ACCEPTED | 205561 | `0dbdaa6a…` | 异常兜底：坏结构→需校验、exit 0 |
| 059 | NOT_ACCEPTED | — | — | 测试固定 run-id，重跑失败（B1） |
| 059-R1 | ACCEPTED | 211301 | `96672df7…` | 唯一 run-id + 专属 out-root，连续两次 6/6 |

> 每个 ACCEPTED 的完整身份在 `data/reviews/task0xx_*/review_result.json`；复核记录在 `docs/reviews/REVIEW_TASK_0xx*.md`。

---

## 3. 当前程序能力（已验收部分）

### 3.1 四相符（合成样本）
- 账证 L1：8/8 全 MATCHED；P02 缺审批/回单时暴露 2 条 `MISSING_VOUCHER`；
- 账实（银行）：3/3 MATCHED，期间合计 OUT 1,000,000 / IN 100,000，未达两侧 0，余额 `not_provided`；
- 事实底稿 R02：净付 9,000 − 应付 5,000 = 超额 4,000（分与元并列、来源单元格可追溯）。

### 3.2 GL 借贷核对（合成账套 `gl_v1`）
- 4 张凭证、借贷各 16,000；试算 20,000=20,000；应付借方 4,000 重分类预付 4,000；银行 11,000；
- 六类 + 附件：凭证平衡/试算/账证/账账/账表/账实，全部 MATCHED；
- 负例：改总账无明细科目余额、改报表合计、改明细账发生额等均能触发（056-R1 后）。

### 3.3 呈现与操作
- 站点：39 页（四相符 + GL 六页 + 业务底稿 + 全量清单/筛选/审阅表单）；
- Excel：13 页（底稿 + GL 七页，自动筛选、超链接）；
- 数据投放：`data/inbox/` 四类目录 + `_放入说明.md` + 状态页（已提供/缺失/需校验）；
- 一键：`一键对账.cmd` → `run_all.py` 七步 → `outputs/<run_id>/index.html`；
- 差异模式（**未验收**）：`--allow-differences`、`一键对账_允许差异.cmd`、差异演示包 `demo_diff_bank_conflict`。

---

## 4. 关键文件与入口

### 输入
- `data/batches/task027r1_run_04/batch_normal/source/input.xlsx`（业务台账，固定批次）
- `data/evidence_inputs/task043_v1_1/`（凭证/流水/链接，v1.1）
- `data/evidence_inputs/gl_v1/`（GL 十个文件）
- `data/inbox/`（投放模板；`README.md` + 四类说明）
- `data/evidence_inputs/demo_from_inbox/`（当前 `config/run_all.json` 指向的测试包，19 文件）
- `data/evidence_inputs/demo_diff_bank_conflict/`（差异演示包，19 文件）

### 代码
- 契约：`scripts/input_contract_v1.py`、`scripts/gl_input_contract_v1.py`
- 四相符：`scripts/run_runtime_demo.py`、`runtime_gate1.py` 等
- 索引：`scripts/build_trace_index.py`
- 核对：`scripts/voucher_match_v1.py`、`bank_reconcile_v1.py`、`reconcile_gl_v1.py`
- 呈现：`build_drilldown_site.py`、`build_excel_workbook.py`、`apply_review_notes.py`
- 投放：`build_intake_guide.py`
- 一键：`scripts/run_all.py`、`一键对账.cmd`（+ 两个差异启动器）
- 说明页：`docs/PROJECT_EXPLAINER.html`（五层图 + 48 个悬停名词）
- 数据生成规范：`docs/TEST_DATA_AND_DETECTION_SPEC.md`（给“随机造数 Agent”）

### 验收/证据
- 最新接受：`data/reviews/task059r1_dsh_20261018_01/review_result.json`（211301 / `96672df7…`）
- 最终入口：`docs/FINAL_ACCEPTANCE_ENTRY.md`（**仍指向 TASK-046，已过时**）
- 保护规则：`source_hashes_after.json` + 全树扫描；输入只读、目录不覆盖、旧证据不删除

---

## 5. 未验收变更（Codex 必须优先处理）

`master` 当前提交 `e00038f`（tag `v0.3.0`）包含以下 **TASK-059-R1 之后**的改动，**没有正式验收基线**：

| 提交 | 内容 | 风险/说明 |
| --- | --- | --- |
| `bc83cb5` | `一键对账.cmd` 改为 CRLF+ASCII（修复 cmd 解析乱码） | 只改启动器；已在 `REVIEW_TASK_059_LAUNCHER_FIX.md` 记录，需正式重验/登记 |
| `2345616` | `docs/PROJECT_EXPLAINER.html` | 纯文档 |
| `e00038f` | `run_all.py --allow-differences`、两个差异启动器、`config/run_all_diff_demo.json`、新测试（4/4 PASS）、`demo_from_inbox`/`demo_diff_bank_conflict` 数据、README | **改变失败语义**：demo 四相符差异可被容忍并整体记 `SUCCESS_WITH_DIFFERENCES`；需要 Codex 判断是否接受该口径 |

另外 `config/run_all.json` 现指向 `demo_from_inbox`（测试包），不再指向正式 `task043_v1_1` + `gl_v1`；提交时已一并提交测试包，clone 可跑，但“默认演示数据”已变。

**结论**：已接受基线 211301 与当前 `master` 不一致；Codex 端要么对上述变更做一次正式回归并发布新基线，要么回退/拆分这些改动。

---

## 6. 已知限制 / 未做

1. **未达账项**：目前只做“识别+列示”（账有实无/实有账无、笔数、金额、方向），**没有**四类分类、正式两栏式余额调节表、“调节后相等”判定；GL 出现未达会直接判 `DIFFERENCES`/exit 1。四相符路径因流水无期初期末余额，明确 `not_provided`，不做余额调节。
2. **业务台账固定**：`run_runtime_demo.py` 的批次路径是常量 `batch_normal`；`run_all` 的 `batch_dir` 只做只读校验，**不能换业务 Excel**（要换需改造）。
3. **GL 为合成账套**：无真实科目余额表/总账/明细账/记账凭证；真实数据接入需新输入契约与授权。
4. **不做**：数据清洗、银行版式适配、影像/OCR、外部查验、函证、监盘、期后付款、截止测试、账龄分析、AI 建议、人类终判。
5. **最终入口过时**：`docs/FINAL_ACCEPTANCE_ENTRY.md` 仍指向 TASK-046，需刷新到 TASK-059-R1 或最新接受基线。
6. **git 不含证据**：`data/`（约 52 GB）被 `.gitignore` 排除；只提交代码/文档/小样本（`task043_v1_1`、`gl_v1`、`inbox`、`batch_normal/source`、两个 demo 包）。证据需另存移动硬盘。

---

## 7. Git / 展示链接

- 仓库（**Private**）：https://github.com/lztxdy-9527/audit_sa_project
- `master`：`e00038f`（tag `v0.3.0`；旧 `v0.2.0` = `b1e9b44`）
- 关键文件：
  - README：https://github.com/lztxdy-9527/audit_sa_project/blob/master/README.md
  - 技术说明页：https://github.com/lztxdy-9527/audit_sa_project/blob/master/docs/PROJECT_EXPLAINER.html
  - 一键指南：https://github.com/lztxdy-9527/audit_sa_project/blob/master/docs/RUN_ALL_GUIDE.md
- 私有仓库链接只对 Owner/被邀请协作者可见；公开或 Pages 需人类决定。

---

## 8. 建议 Codex 的下一步（按优先级）

1. **回归当前 `master`**：至少跑 `tests/test_run_all.py`、`tests/test_run_all_allow_differences.py`、三个呈现测试、GL 测试；确认 `e00038f` 可接受。
2. **决定未验收变更**：接受（发布新基线）或拆分/回退；特别是 `--allow-differences` 改变失败语义，需要明确写入口径。
3. **刷新最终入口**：把 `docs/FINAL_ACCEPTANCE_ENTRY.md` 更新到最新接受基线（当前 059-R1 或新基线）。
4. **未达账项**：如需正式处理，开 TASK-060（四类未达 + 两栏式调节表 + 调节后相等 + 页面/Excel + 负例）；这会改变 `run_all` 的失败语义，需单独立项。
5. **真实化**：真实数据输入契约/脱敏/映射（需人类授权）；AI 建议与终判另立协议，不得混入本链。
6. **证据**：52 GB `data/` 用移动硬盘备份；git 只作代码/文档版本。

---

## 9. 快速命令

```powershell
cd 'D:\harness work\audit_sa_project'

# 一键（正常）
.\一键对账.cmd

# 差异演示（允许差异）
.\一键对账_差异演示.cmd

# 只跑测试（out-dir 必须从未存在；用时间戳避免重名）
.venv\Scripts\python.exe -B tests\test_run_all.py --out-dir "data\runtime_initial_judgment_recording_tests\task060_check_$(Get-Date -Format yyyyMMdd_HHmmss)"
.venv\Scripts\python.exe -B tests\test_run_all_allow_differences.py --out-dir "data\runtime_initial_judgment_recording_tests\task060_diff_$(Get-Date -Format yyyyMMdd_HHmmss)"

# 最新结果
Get-ChildItem outputs -Directory | Sort-Object LastWriteTime -Descending | Select-Object -First 1
```

---

## 10. 边界（不变）

`real_approval=null`、真实初判未保存、开发宿主 0008、`next_step_allowed=false`、`ai_enabled=false`；全部合成数据；机器核对结果不构成审计结论；任何真实数据/AI/终判/强认证都需人类另行授权并新增协议或任务卡。

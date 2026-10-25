# Gate 1 候审材料（开发态）

> **开发态候审材料，未批准，不代表可以进入标准化**
>
> 本材料不由 AI 批准、不含风险等级或审计结论，也不构成主理人对范围或质量的确认。

## 1. 批次、来源与已知限制

| 项目 | 内容 |
| --- | --- |
| 批次 ID | `batch_normal` |
| 接收时间（UTC） | 2026-10-15T08:41:01+00:00 |
| 运行模式 | `DEVELOPMENT_ONLY` |
| 批次状态 | `DEV_GATE1_PACKET_READY` |
| 原输入 | `D:\harness work\audit_sa_project\data\batches\task027r1_run_04\inputs\normal.xlsx` |
| 文件名／大小 | normal.xlsx／7177 字节 |
| 来源描述（声明，未验证；展示已转义） | TASK-027-R1 测试样本 normal：不构成业务范围确认 |
| ERP 导出时间 | null（不可得，不得填零） |
| 原始快照 | `source/input.xlsx`，SHA-256 8f6f2a989f3f3069e52ea495ebb6ce96a88e4c2537f9205f72491736c754a341 |
| 快照已写入 | True |
| 快照与源字节一致 | True |
| 预期公司与期间 | 澄明商贸有限公司／2026-09-01 至 2026-09-30（截至日 2026-09-30，币种 CNY） |
| 合成声明 | 全部数据为合成数据，仅用于采购付款异常筛查与审计辅助的开发与验收演示。 |
| 范围依据 | 来自 docs/SPEC_V1.md 与 TASK-003_DRAFT.md 的任务设定与来源声明；不能据四表独立证明主体真实性或业务历史完整性。 |

已知限制：

- 本批次为开发态接收，仅使用项目内合成数据与既有案例，不接收真实企业材料。
- 来源描述按传入原字符串保存，是未经验证的声明，不构成主理人对范围或导出条件的确认。
- 无法获知真实 ERP 导出时间，erp_export_at_utc 记为 null，不用接收时间冒充。
- 预期公司、期间与截至日来自 docs/SPEC_V1.md 与任务卡设定，不能据四张表独立证明公司主体或全部业务历史完整性。
- 原始快照逐字节保留原单元格值、类型与行号；本任务不另做转换后的数据表。
- 本材料不构成 Gate 1 批准、不构成契约生效、不产生风险等级或任何审计结论。

失败阶段：`null（不可得，不得填零）`；现场目录：`D:\harness work\audit_sa_project\data\batches\task027r1_run_04\batch_normal`（已创建批次后不删除、不覆盖、不换目录重跑）。

## 2. 工作表、字段映射与行数

实际工作表：suppliers, payables, payments, allocations

| 工作表 | 字段映射（列号或 null） |
| --- | --- |
| suppliers | supplier_id=1, supplier_name=2 |
| payables | ap_id=1, ap_number=2, supplier_id=3, ap_date=4, payable_amount=5, currency=6 |
| payments | payment_id=1, transaction_type=2, original_payment_id=3, payee_supplier_id=4, payment_date=5, amount=6, currency=7, settlement_status=8, bank_reference=9 |
| allocations | allocation_id=1, payment_id=2, ap_id=3, allocated_amount=4, original_allocation_id=5 |

| 工作表 | 来源行数 | 接受行数 | 隔离行数 | 空白行数 |
| --- | --- | --- | --- | --- |
| suppliers | 2 | 2 | 0 | 0 |
| payables | 1 | 1 | 0 | 0 |
| payments | 3 | 3 | 0 | 0 |
| allocations | 3 | 3 | 0 | 0 |

以上数量引用本批次 `checks/quality_report.json`，未编造缺失值。

## 3. 数据质量结果

- 质量检查结果：`pass`
- 问题总数：0
- 按代码计数：{}

本批次报告未记录数据质量或范围问题。

- 完整报告：`checks/quality_report.json`（SHA-256 ee2125535b770a2de24d62e197ae4d1643467883825c31211b297da47eb4e69b）
- 核验器 stdout／stderr：`logs/checker.stdout.txt`、`logs/checker.stderr.txt`

## 4. 金额与勾稽（来自本批次报告）

| 项目 | 值 |
| --- | --- |
| 已知有效小计（payables_payable_amount，整数分） | 500000 |
| 已知有效小计（payments_amount，整数分） | 1100000 |
| 已知有效小计（allocations_allocated_amount，整数分） | 1100000 |
| 完整总额（payables_payable_amount，整数分） | 500000 |
| 完整总额（payments_amount，整数分） | 1100000 |
| 完整总额（allocations_allocated_amount，整数分） | 1100000 |
| 不可用金额单元格数 | 0 |
| 不可用原因计数 | {} |
| 勾稽状态 | `ASSESSED` |
| 已知＋缺失＝主表净额 | True |

说明：主表与分摊是两种观察粒度，金额不相加；null 表示不可得，不得按零补齐。

## 5. 下一步（本卡未执行）

- 拟进行的下一阶段是**标准化与入库**，本卡不执行，也没有为此准备数据表或数据库。
- 契约状态：`DRAFT_NOT_IN_FORCE`（正式契约尚未建立）。
- Gate 1 批准：null（不可得，不得填零）；Gate 2 批准：null（不可得，不得填零）。
- 是否允许进入下一步：`False`。
- 本材料不含风险等级、AI 审计结论或规则命中，也不含任何批准入口或自动继续命令。
- 批准动作只能由主理人在后续正式流程中执行；本材料不是批准记录。


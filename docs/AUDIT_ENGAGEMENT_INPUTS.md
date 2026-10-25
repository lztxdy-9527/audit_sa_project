# 审计业务事项、总体与期末补充材料

本层将已经计算的线索、实际台账关系、银行未达与应付结算单位放回同一业务事项。
它输出审计跟进材料，不代替证据获取、专业判断、会计处理或正式运行层独立初判。
金额均为整数分；业务 ID 保留原字符串。主表收付、付款分摊、应付借方余额和银行未达分列，不能相加称损失。

`audit_engagement.build_engagement(index, normalized, supplementary=None, reviews=None)` 是纯内存转换。
它不读写文件、不取时间、不调用模型、不改原始初判。外层负责实际文件身份、范围和 sidecar 核验。

## 总体覆盖

`population` 列示固定范围、源笔数、实际导入笔数、拒收笔数、主表与分摊控制总额。
缺少可信源计数时是 null；不是默认 0。`FULL_PROVIDED_POPULATION` 只表示对所提供并导入的数据处理，
不是统计抽样，更不是证明 ERP 全部数据完整。

可选 `supplementary/population_controls.json`：

```json
{
  "version": "population-controls-1.0",
  "scope": {"company":"澄明商贸有限公司","currency":"CNY","period_start":"2026-09-01","period_end":"2026-09-30","cutoff_date":"2026-09-30"},
  "source_refs": [{"document":"source_control_report.json","reference":"SYNTHETIC-POPULATION-CONTROL-061"}],
  "counts": {"suppliers":2,"payables":1,"payments":3,"allocations":3},
  "control_totals": {"payables_cents":500000,"payments_gross_pay_cents":1000000,"payments_refund_cents":100000,"allocations_pay_cents":1000000,"allocations_refund_cents":100000}
}
```

`source_refs` 必须指向实际提供的独立控制来源；外层登记其同缓冲长度/SHA。
没有独立来源时显示 `NOT_PROVIDED`，不以本次 normalized 的结果自比。
演示的 `source_control_report.json` 是按既有案例设计登记的合成预期，明确不是已取得的真实 ERP 控制报表，来源未认证。
`MATCHED_DECLARED_CONTROLS_ONLY` 只表示该声明控制的已提供范围数值一致。
声明的scope、counts和control_totals还必须与实际提供的source_control_report对象一致；来源未提供或两者不一致则拒绝。

顶层 `coverage` 分开列示所提供总体的机器筛查、存在发现的规则和实际程序覆盖。`actual_substantive_procedures_performed=null`、
`audit_conclusion=null`；特定项目选取不能外推剩余总体，也不自动产生重要性阈值。实际选择理由及程序仍由人类记录。

## 同一业务事项及三种金额口径

只按实际存在的 AP—分摊—付款关系、退款原付款关系合并业务事项。
银行跨域只接受 `bank_business_links.json` 的明确映射：

```json
{"version":"bank-business-links-1.0","links":[{"bank_reference":"B002","ledger_type":"PAYMENT","ledger_id":"P02","evidence_refs":["SYNTHETIC-EXPLICIT-DOMAIN-MAPPING-B002-P02"]}]}
```

映射必须命中实际台账 ID 且有来源引用；不按金额接近、相同供应商或相同日期猜配。
应付结算单位仅在 GL `business_refs.payable_ids` 明确提供时合并；未知归属单列。

同一 AP01 可同时显示台账净付 900000 分、本期实际提供银行净付 500000 分，以及付款未清算500000分、退款未到账100000分。
三者对应不同时间与资料口径，不是三个损失。R02 超额400000分与应付借方余额400000分也不能重复相加。

## 期末验收与期后付款

可选 `period_end.json` 版本为 `period-end-input-1.0`，包含：

- `goods_receipts`：receipt_id、receipt_date、amount_cents、contract_ref、supplier_id、ap_id（可为 null）、evidence_refs。
- `subsequent_payments`：payment_id、payment_date、amount_cents、contract_ref、supplier_id、ap_id（可为 null）、receipt_refs、evidence_refs。

日期必须是真实 ISO 日期；期后付款须晚于截至日。付款与验收关联的合同、供应商、AP 必须一致。
截至日前验收但在提供台账找不到 AP，只产生 `UNRECORDED_LIABILITY_CANDIDATE`，不直接认定未记录负债。
有明确 AP01 关联的控制场景显示 `RECORDED_PAYABLE_LINKED`；仍需检查负债确认时点及原件。
补充材料只覆盖所提供的记录，不证明完整的期后付款总体、截止测试或原件真实性。

## 原始初判的覆盖范围

原已登记独立初判只覆盖当时运行层事实包。后来追加的 GL、银行调节、总体覆盖与期末事项不因原初判“通过”而自动获覆盖。
`judgment_scope.not_covered` 明确列出这四域；本层不改原判断，不批准批次或开放后续业务。

## 人类复核 sidecar

独立 sidecar 的字段精确为：

```json
{"version":"audit-review-1.0","materials_fingerprint":"<外层登记的当前材料指纹>","issue_id":"<当前事项ID>","reviewer_id":null,"reviewed_at_raw":null,"procedures_performed":null,"evidence_refs":null,"explanation":null,"assessment":null,"reason":null}
```

模板不预填人类字段。保存时 reviewer_id、reviewed_at_raw、explanation、assessment、reason 必须由人类提供原文；
procedures_performed 和 evidence_refs 必须是人类提供的字符串数组（未做可明确填空数组）。
审阅时间只接受真实日期或带时区的秒精度 ISO 时间，保留原文，不补当前时间。
assessment 可为：`PENDING`、`NEEDS_EVIDENCE`、`EVIDENCE_RECEIVED_PENDING_REVIEW`、
`SUPPORTED_EXPLANATION`、`DIFFERENCE_PENDING`、`UNABLE_TO_DETERMINE`。
`SUPPORTED_EXPLANATION` 必须同时有非空已做程序及证据引用；没有资料不能自动关闭。
这些状态不是原正式初判的替代，也不是身份认证、审计意见或放行开关。

保存、只读核验公开 API：

```python
save_review(submission, record_dir, *, expected_materials_fingerprint, allowed_issue_ids)
inspect_review(record_dir_or_record_json, *, expected_materials_fingerprint, allowed_issue_ids)
```

每次只能新建 `data/audit_work_reviews/<新根>/`，两文件是 `record.json` 与 `registration.json`。
后一文件的技术登记 UTC 与 reviewed_at_raw 分列。现有叶不能覆盖，修正须另建新叶；旧记录保留。
只读核验返回 `record`（原提交对象）与 `registration`，材料指纹或事项不匹配则拒绝；不得刷新旧记录适应新材料。
纯内存build_engagement消费reviews时再次以index.engagement_materials_fingerprint核对当前外层指纹；不将record自己的指纹当作预期。

```powershell
.venv\Scripts\python.exe -B scripts\audit_review_records.py --submission '<人类填妥.json>' --record-dir data\audit_work_reviews\<全新根> --materials-fingerprint <当前指纹> --issue-id <当前事项ID>
.venv\Scripts\python.exe -B scripts\audit_review_records.py --inspect data\audit_work_reviews\<已有根> --materials-fingerprint <同一当前指纹> --issue-id <当前事项ID>
```

浏览器表单仅导出 JSON，不向原判断或材料保存人类值。材料指纹由外层已捕获的输入身份与新模块身份构成，排除复核自身以避免循环。

## 唯一的人类明确授权合成例外

用户原话：**“我批准你先自拟一条，任务结束后告知我拟定的原文字段是什么用在哪里数据源放在哪里即可”**。
据此仅新增一条 `data/evidence_inputs/audit_practice_061/supplementary/authorized_review_fixture.json`。
它标注 `agent_drafted=true`、`synthetic_only=true`、`real_procedure_performed=false`，保存授权原文及七个人字段。
assessment 为 `UNABLE_TO_DETERMINE`；用于测试保存/只读恢复，不能写成已做真实审计程序或人类原先独立撰写的业务判断。
此次例外不扩展到其他身份、时间、审计程序、结论或真实批准；任务收口应向用户逐字披露七字段。

## 拟调整清单

银行已记企业未记与期末候选可生成拟调整提示，金额只复制已知原记录；对方科目、人类意见、过账证据均 null。
未取得人类确认与过账证据时 `posted_count=0`，不能称已调整、已更正错报或完成结论。
真实批准仍 null、真实初判未保存、冻结开发宿主0008、next/AI=false。

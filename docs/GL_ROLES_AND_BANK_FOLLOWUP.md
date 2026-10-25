# 科目角色、应付结算单元与跨期银行跟进

本说明对应TASK-061的合成财务输入扩展。它不更改来源业务ID、旧账套或人类决定，不自动生成会计分录、撤销批准或审计结论。

## 科目编码与语义分离

新账套可提供同根`account_roles.json`，闭合格式为：

```json
{"version":"audit-account-roles-1.0","roles":{"inventory":"1405","bank":"1002","payables":"2202","capital":"4001"}}
```

四角色均须引用科目表中实际存在、类型正确且互不重复的原字符串编码。角色映射用于报表勾稽、采购及银行附件要求、银行科目绑定和应付分析。它不把用户的编码重写成程序自己的编码。

旧合成包缺该文件时，明确登记为`LEGACY_SYNTHETIC_COMPATIBILITY`，沿原样本使用inventory=1001、bank=1002、payables=2202、capital=3001；这是兼容历史样本，不代表通用会计科目规范。新账套示范使用库存商品1405、实收资本4001。报告`account_roles`列出版本、角色、来源、`mapping_basis`和输入文件身份；不存在显式文件时不编造文件哈希。

## 应付借贷不能跨结算单元净掉

`payables_analysis`按提供的明细`object`（缺失时按`name`）形成结算单元，列明期末借方、贷方、净额、借方候选和贷方候选，再分别汇总。例：单元A借方4,000元、单元B贷方5,000元，必须同时展示借方候选4,000及贷方候选5,000，不能只留下净应付1,000元。

候选不等于最终列报分类。借方可能是预付、应收退款、错账或其他事项，需要查合同、收货、结算、退款及可收回性。报告保持`classification_pending=true`，现有样本报表中的“预付”映射明确为`SUPPLIED_SYNTHETIC_STATEMENT_MAP_PENDING_CLASSIFICATION`，不声称所有应付借方都已认定为预付。

可选明细`business_refs`仅接受`payable_ids`和`supplier_ids`两个原ID字符串数组，未知保持空对象；不按相同金额猜测关联。新样本AP01→S001来自已有应付单元、凭证摘要及发票供应商原字段。认定审计事项时，这只是一条已提供的数据关联，仍须核对原件与合同。

## 银行：声明口径与核验进度分列

保守的当前银行调节仍只把取得本次有效支持的金额纳入`category_totals`。新增两层展示：

- `management_schedule`：提供的未达声明额、已支持额、声明中未核验额。
- `evidence_progress`：全部实际未匹配候选、其中的声明额、已支持额和未核验额；无声明的候选不编造成管理层声明。

逐项增加`claimed_cents`、`supported_cents`、`unverified_cents`。在全部候选口径中，没有声明时claimed可以为0，而unverified仍等于未核查候选金额；不能误读为所有未核验都已被管理层承认。期后尚未结清或缺证不等于项目虚假，但也不能标为已完成审计。银行已记而企业未记事项继续保留补记及期间复核建议，程序不自动入账。

## 前期未达只读跟进

新可选文件`bank_outstanding_opening.json`：

```json
{
  "version":"bank-outstanding-opening-1.0",
  "account":"基本户",
  "currency":"CNY",
  "opening_date":"2026-09-01",
  "cutoff_date":"2026-09-30",
  "opening_items":[{
    "item_id":"OPEN-001","date":"2026-08-31","side":"BOOK","direction":"OUT",
    "amount_cents":10000,"reference":"AUG-PENDING-001","description":"合成上期待清支付",
    "evidence_refs":["OPEN-E01"],"current_clearing":null,
    "cancellation_review":{"requested":false,"actor_id":null,"reason":null,"decided_at_raw":null}
  }],
  "evidence_records":[{
    "evidence_id":"OPEN-E01","kind":"PAYMENT_INSTRUCTION","date":"2026-08-31",
    "reference":"AUG-PENDING-001","direction":"OUT","amount_cents":10000,
    "description":"合成上期指令索引，跨期支持待复核"
  }]
}
```

顶层、原事项、证据记录、撤销请求与清算引用均用闭合字段。原日期必须早于本期期初；账户、币别、期初和截至日须绑定本次范围。原证据引用须命中提供记录并核对日期、方向、金额与原引用。

若本期已清，`current_clearing`为`{"side":"BANK","reference":"AUG-PENDING-001","date":"2026-09-02","direction":"OUT","amount_cents":10000}`，其侧必须与原事项相对，并一对一命中**实际提供的本期原始行**；不存在或复用同一行不能核销。

输出`opening_followup`分别展示期初、当期清算、撤销待审、期末未清金额。撤销待审金额属于期末未清的子集，不自动扣除；人工身份、原因和决定时间不由程序填写。没有前期文件时状态为`NOT_PROVIDED`且金额为null，不把未取得写成零项。

该跟进台账始终标记`CROSS_PERIOD_REVIEW_REQUIRED`及“跨期支持待复核”，不把历史事项添成本期原始分录，不自动混入当前四类有效调节，不以本台账“补齐”期初余额。本例10000分仅展示前期待清事项，未宣称已完成跨期余额调节。完成正式跨期调节还需取得上期调节表、来源余额与原账/银行记录，并由人类复核。

## 输入身份及使用边界

三个可选文件`account_roles.json`、`bank_reconciliation_support.json`、`bank_outstanding_opening.json`只要存在或在清单声明，就必须有`gl_manifest.json`对应长度/SHA；缺文件、缺登记或身份不符都不能无声忽略。核对报告及索引读取清单需保留它们的实际身份。

新账套位于`data/evidence_inputs/audit_practice_061/gl`，与旧包隔离。银行已收120000分在新样本说明为银行代收款，具体客户、科目及所属期间待核；不把2万元级银行余额上的高额单月“利息”当正常业务，更不自动确认收入。金额和原引用保留以便对照。

专业依据仍见[银行调节实务说明](BANK_RECONCILIATION_PRACTICE.md)中的ACCA、AAT及AUASB原始资料。本模块没有执行函证、完整截止测试或证据真实性认证；合成数据、机器核对、人工判断和真实批次批准严格分开。

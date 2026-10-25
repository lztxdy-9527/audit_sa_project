# 采购付款 CAAT 审计辅助原型

合成数据、本地离线。用途是把采购付款台账、凭证、银行及总账核对成可追溯的事实和审计跟进清单。机器一致不等于凭证真实、业务合规或审计结论。

## 先看成果：不用安装程序

[下载中文离线展示包](demo/audit-demo.zip)，**先解压，再打开其中的 `index.html`**。包含71页中文网页、46项术语解释、20页Excel底稿和必要合成来源。

工作台按 **了解资料 → 查看业务事项 → 按需查证 → 记录工作与复核** 分组。账簿、银行、期末核对是并行工具；原台账和口径指引可随时查询。页面中的“这些入口有什么关系？”解释具体关系。

GitHub不会直接运行仓库中的HTML文件；面试展示可使用解压后的网页。详情见[展示包说明](demo/README.md)。

## 安装与运行（Windows）

需要Python 3.11或以上版本。在项目根目录运行：

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -B -m pip install -r requirements-demo.txt
.\.venv\Scripts\python.exe -B scripts/prepare_local_demo.py
.\.venv\Scripts\python.exe -B scripts/run_all.py --config config/run_all_local_practice.json --check-only
```

然后双击 **一键审计实务.cmd** 或 **一键对账.cmd**，或者运行：

```powershell
.\.venv\Scripts\python.exe -B scripts/run_all.py --config config/run_all_local_practice.json --no-open
```

源示例配置与小型合成输入已随仓库提供。原接收清单绑定原电脑路径，所以首次使用必须运行准备步骤，在本机另建接收清单和 `config/run_all_local_practice.json`；一键入口会自动执行该步骤，旧清单不改写。

正常勾稽对照可先运行 `scripts/prepare_local_demo.py --variant normal`，再使用生成的 `config/run_all_local_normal.json`。即使勾稽一致，仍会展示R02待核查线索。

运行后查看 `outputs/latest.html`。该目录属于本机生成物，不随Git提交；未运行时可先看上面的离线展示包。

默认退出 **1** 表示报告已完整生成，但存在差异、待补记或待处理事项；**2** 表示非法输入或技术失败。`--allow-differences`只允许完整差异报告退出0，不改变差异事实。状态与人工判断分别记录，不能把程序完成当财务或审计通过。

[一键运行与数据投放说明](docs/RUN_ALL_GUIDE.md) · [业务逻辑与面试讲述](docs/AUDIT_PRACTICE_AND_INTERVIEW_GUIDE.md)

## 主要能力

- 接收与材料校验、Gate1/Gate2记录、标准化/SQLite、SQL筛查与独立复算。
- 事实包、合成人工初判保存及只读恢复；人类字段只复用已登记夹具。
- 账证L1、账实银行交易、总账六类勾稽与附件索引核对。
- 四类银行未达、两栏余额调节、期后记录核对、账龄及待补记提示；缺证或错账不能用差额调平。
- 线索到原始表行的证据链、全量清单、筛选和人工审阅；HTML和Excel底稿。
- 审计认定、所需证据与下一步程序清单；未实施的程序保持待人类复核。

本轮补充围绕八个实务环节：

1. **总体与数据可靠性**：来源/导入/拒绝笔数、各口径控制合计、独立控制及未核范围。
2. **统一业务事项**：把R02、银行未达、应付借方、缺证与待办放到同一事项，金额不重复累计为损失。
3. **执行与复核记录**：空白表单导出人手原文，独立保存与只读核验，绑定本次材料版本。
4. **期末完整性反查**：从提供的验收及期后付款清单提出未记录负债/截止候选，保留人工判断。
5. **银行未达细分**：管理层列示、本次支持、尚未核验分列，前期未达独立跟进，不混入本期调节。
6. **科目角色与拟调整**：明确科目映射、按结算对象分析应付借方，拟调整不自动定科目或过账。
7. **覆盖与选样说明**：区分机器全量筛查、特定项目选取、实际审计程序，不外推剩余总体。
8. **使用与便携演示**：配置生成、结构预检、最近报告、同一原计算上的复核呈现重建、受控便携包。

新增完整索引的目标工作簿为20页；旧历史报告仍为其原来页数。以上为当前实现范围，实际本轮验证结果以[最终回归入口](docs/FINAL_ACCEPTANCE_ENTRY.md)为准。

## 实务定位与限制

节省的是机械勾稽、来源定位和工作清单整理时间。当前只覆盖单期CNY合成数据，不能证明源系统数据完整、凭证真实、授权有效或资金可收回；不自动出审计意见、不自动补记账务。应付借方余额也不能直接定性为预付。

原合成人类初判只覆盖当时运行层事实包，不覆盖之后的GL、银行调节、总体、期末反查和新增资料。演示复核夹具只验证保存恢复，不代表实际审计程序已执行。真实批准 `null`、真实初判未保存、开发宿主0008、`next_step_allowed=false`、`ai_enabled=false`。没有接真实数据、OCR、函证、监盘、AI建议或人类终判。历史139项证据损失继续保留登记。

## 文档

- [实务与面试演示指南](docs/AUDIT_PRACTICE_AND_INTERVIEW_GUIDE.md)
- [银行余额调节及支持材料格式](docs/BANK_RECONCILIATION_PRACTICE.md)
- [一键运行与数据投放](docs/RUN_ALL_GUIDE.md)
- [最终回归入口与验证证据](docs/FINAL_ACCEPTANCE_ENTRY.md)
- [技术结构说明](docs/PROJECT_EXPLAINER.html)

此为AI辅助开发的求职作品。应诚实区分个人业务设计、架构与验证工作以及AI协助的代码实现，不把固定合成样本验证表述成生产审计系统认证。

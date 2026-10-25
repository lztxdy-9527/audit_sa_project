# 一键运行指南（2026-10-25）

> 日常使用已改为根目录 **更新审计工作台.cmd**。把资料放入 `资料投放` 的四份中文Excel及 `05_原始附件`，运行后查看根目录 **工作台.html**；首次初始化及编辑规则见[动态工作台新手指南](DYNAMIC_WORKBENCH_GUIDE.md)。下文保留的是固定样本/底层工具说明，提到的旧CMD现集中在 `examples/launchers`；不需要逐个运行。固定展示版本保留在Git标签 `fixed-demo-20261025`。动态入口每轮自动生成新资料版本，无需手工维护下文的manifest。

在项目根目录使用本项目虚拟环境，Python始终加 `-B`。全部输入是合成资料，演示会复用已登记合成人工字段，不采集真实批准、不打开AI。

## 从GitHub首次下载

先按README安装依赖。双击一键入口时，会先执行 `scripts/prepare_local_demo.py`，在本机新建合成接收清单和 `config/run_all_local_practice.json`，再运行该本地配置。原接收清单含原电脑路径，不能直接搬到另一目录使用；原件保持不变。

命令行首次使用：

```powershell
.\.venv\Scripts\python.exe -B scripts/prepare_local_demo.py
.\.venv\Scripts\python.exe -B scripts/run_all.py --config config/run_all_local_practice.json --no-open
```

准备过程不保存Gate决定、不运行筛查、不保存初判；这里只创建新的合成输入和接收记录。完整配置可重复使用，准备中断的不完整现场会保留并拒绝覆盖。正常勾稽、差异、未达演示分别用 `--variant normal`、`--variant differences`、`--variant bank` 准备，对应 `config/run_all_local_<名称>.json`。下面的原始配置说明适用于原开发目录；新下载目录优先使用生成的本地配置。

## 演示入口

- `一键对账.cmd`：默认综合实务样本；`config/run_all.json` 与 `config/run_all_audit_practice.json` 指向同一示例。勾稽差异、待补记及缺证是演示内容，不能把退出1当成脚本崩溃。
- `config/run_all_normal.json`：正常勾稽对照；即使机器一致仍有R02待核查线索。
- `一键对账_未达账项演示.cmd`：四类未达、期后证据、两栏银行余额调节、缺银行回单及企业待补记。
- `一键对账_差异演示.cmd`：保留旧影子流水冲突例，允许完整经济差异报告退出0；不能因此称财务通过。
- `一键对账_允许差异.cmd`：默认包的允许差异模式。

```powershell
.\.venv\Scripts\python.exe -B scripts/run_all.py --no-open
.\.venv\Scripts\python.exe -B scripts/run_all.py --config config/run_all_normal.json --no-open
.\.venv\Scripts\python.exe -B scripts/run_all.py --config config/run_all_audit_practice.json --check-only
```

`--run-id`可指定从未使用的名称，不指定时用微秒技术时间。`--out-root`仅指定新输出父根；已有同名输出或中间根一律拒绝覆盖。输入、配置每步后校验只读身份。

## 退出码与状态

- 0：本次程序完成且无已检测勾稽差异；或明确使用 `--allow-differences` 且完整生成了经济差异报告。必须同时读financial_status与open_machine_clues。
- 1：严格模式完整生成报告，但存在经济差异、待调节或待补记事项。页面和Excel仍可审阅。
- 2：非法输入、阶段产物不完整、程序错误或来源漂移。不可被allow开关容忍，不当成功发布。

overall是 `COMPLETED` / `COMPLETED_WITH_FINDINGS` / `FAILED`；program_status与financial_status分别记录技术完成和机器勾稽结果。audit_conclusion保持null。R01—R04另列open_machine_clues，不因线索存在直接判定错账/舞弊，也不因程序0就忽略线索。

## 实际六阶段

GL输入契约→运行层演示（其内含针对本轮新SQLite的task043输入契约与账证/账实）→GL核对及银行调节→证据索引/审计跟进→静态站点→Excel。

不再使用配置的历史ledger_db；旧配置即使保留该键也不作为计算来源。`inputs.batch_dir`贯穿演示和索引，GL manifest和task043 manifest须绑定所选批次。默认仅接受接收核验通过的开发态合成批次。

输出 `outputs/<run_id>/index.html` 是演示首页；`outputs/latest.html` 指向最近完成报告，包括有经济差异的完整报告。最新不等于财务通过。`gl-bank.html`是两栏表；`audit-followup.html`是认定/取证/程序待办。带本轮完整engagement索引时，`excel/证据链底稿.xlsx`目标为20页；旧报告页数不变。`run_summary.json`有命令、阶段退出码、只读校验与业务边界；logs保留实际stderr/stdout，不删除失败现场。

新导航按以下工作顺序组织：`engagement.html`范围→`population.html`总体与覆盖→`issues.html`统一事项及证据→`period-end.html`期末反查→`audit-adjustments.html`拟调整→`review-work.html`执行复核。科目角色映射、按结算对象分析的应付借方及银行三层金额保留在相应GL页面。

## 投放新合成批次

先按既有接收工具登记新的合成Excel：

```powershell
.\.venv\Scripts\python.exe -B scripts/receive_demo_batch.py --workbook <新合成文件.xlsx> --out-dir data/batches/<新名称> --source-description "合成测试来源说明"
```

然后为它准备按输入契约登记的task043证据包与GL包，刷新各自manifest中批次身份和逐文件长度/SHA，复制一份新配置填写batch_dir/task043_input_root/gl_root。不得把旧决定或历史运行记录改成新版本，不得把合成投放操作用于真实数据授权。

新银行支持材料格式见 `BANK_RECONCILIATION_PRACTICE.md`。没有支持包的未达保持未解释；不得仅为调平补造证据、期后流水或人类结论。

补充资料格式见 `AUDIT_ENGAGEMENT_INPUTS.md`，科目角色及前期未达见 `GL_ROLES_AND_BANK_FOLLOWUP.md`。期末反查只针对提供的收货、验收及期后付款清单；没有清单时保持未提供。期初未达独立跟进，不冒充当期交易或加进有效调节。

## 配置生成和结构预检

`configure` 写一份全新配置，不覆盖旧文件、不自行修改输入manifest。参数路径均须在项目内；`--supplementary-root`可选。路径占位符须替换为已登记的合成资料目录：

```powershell
.\.venv\Scripts\python.exe -B scripts/audit_run_tools.py configure --batch-dir data/batches/<批次> --evidence-input data/evidence_inputs/<证据包> --gl-root data/evidence_inputs/<GL包> --supplementary-root data/evidence_inputs/<补充包> --out config/<新配置>.json
.\.venv\Scripts\python.exe -B scripts/audit_run_tools.py check --config config/run_all_audit_practice.json
```

`run_all.py --check-only`同样用于结构与声明身份预检。它不新建业务链、不执行SQL或复算，也不验证本轮SQLite依赖的完整业务契约；预检通过不能叫业务通过、总体完整或原件真实。

## 人工审阅

旧case网页审阅属于本地可导出的工作记录，仍按既有独立合并工具处理。新的执行复核页导出平面`audit-review-1.0`提交文件：事项ID、人类声明身份、决定日期原文、实际程序、证据引用、解释、判断与原因均由本人填写，空模板不是有效记录。独立保存CLI的实际参数见该页，技术登记时间与本人决定时间分列。

原合成人类初判仅覆盖当时运行层事实包，不覆盖新增GL、银行、总体、期末反查。独立执行复核记录不改写原初判，不变更真实批准；经人类授权由Agent拟定的合成夹具仅验证保存/读取/绑定，不计为已实施真实审计程序。

新记录须绑定原运行的当前材料指纹。保存后仅从**同一原计算**重建索引、页面和Excel，不再跑Gate、SQL、复算，也不把旧复核移植到新业务链：

```powershell
.\.venv\Scripts\python.exe -B scripts/audit_run_tools.py render --run-dir outputs/<原运行> --review-record data/audit_work_reviews/<已保存记录> --out-dir outputs/<新呈现目录>
```

输入、相关算法或材料变化时，需要重新计算并重新取得适用判断；不能用render规避过期材料校验。

## 便携演示

只从已完整生成的合成报告导出，选择一个从未存在的目标。工具复制必要网页、Excel和指定来源，另列清单；不打包整个历史证据树，不把技术日志当面试材料：

```powershell
.\.venv\Scripts\python.exe -B scripts/audit_run_tools.py pack --run-dir outputs/<已完成运行> --out-dir outputs/<全新便携目录>
.\.venv\Scripts\python.exe -B scripts/audit_run_tools.py verify-pack --bundle-dir outputs/<便携目录>
```

生成目录和同名`.zip`。发给面试官前**先解压zip，再打开index.html**；Excel原表链接在包内相对定位。不在导出范围的外链会移除并登记，不能声称完整迁移所有历史资料。包是呈现派生物，保留“合成、无真实批准、非审计意见”标识；manifest核验是文件完整性核验，不是身份认证或原件真实性证明。`verify-pack`当前接收解压后的项目内目录。

本版本单账户、单期、CNY。前期未达为有边界的只读跟进，非完整多期滚动账。未实施完整截止、函证、监盘、影像/OCR、真实数据、AI建议或终判。上述为实现与使用说明，是否已跑通以及实际输出路径须以本轮最后集中验证记录为准。


## 本轮实测入口（2026-10-25）

36项有限检查通过；正常链退出0、综合实务链退出1且完整出页；网页链接/两种JS语法/20页Excel及便携搬迁核验通过。最近报告见`outputs/latest.html`；精确证据、时点与未执行范围见`docs/reviews/REVIEW_TASK_061.md`。最终保护数字见本轮review_result，不用旧轮统计替代。


## 面向初级会计的中文网页

打开`outputs/latest.html`进入新版中文报告。金额以元显示、数量带笔数；带虚线的专业词可悬停或键盘聚焦查看解释，手机可点击“会计与审计用语小词典”。业务编号和本人填写的原文不更改。截图中的旧英文网页保留为历史输出，使用最新入口查看新版。

维护人员若只需中文化已有完整报告，可运行：

```powershell
.venv\Scripts\python.exe -B scripts/audit_run_tools.py present --run-dir outputs/<已有完整报告> --out-dir outputs/<全新中文目录>
```

只读取原索引、保留原工作簿并生成网页/便携包；不重建业务链。呈现工具成功不改变原财务差异状态。默认一键流程后续生成的网页也使用同一中文展示层。


## 分组导航与阅读顺序

工作台顶部按“了解资料→查看业务事项→按需查证→记录工作与复核”组织，数字表示建议阅读顺序，不表示审批或执行进度。第三组账簿、银行、期末检查是并行工具；第四组拟调整按需要考虑，不是每条发现的必经步骤。查询原始资料与口径说明默认收起，随时可展开。

关系说明见新版工作台的“这些入口有什么关系？”。事项卡按明确业务关联整理，发现明细按条列示，跟进清单是尚待工作，执行与复核记录本人实际所做工作。4张卡、5条发现、9项待办是不同统计对象，不相加。

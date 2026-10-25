# TASK-060：审计实务补充与最终集中验证

本轮由用户明确授权同一端承担架构优化、实施和最后集中测试，允许子代理。角色与原先只做Architect/Reviewer不同；因此本记录为实施验证，不冒充另一评审者的独立验收。

## 问题与交付

交接后的master包含TASK-059-R1后未正式接受的启动器、项目说明页及allow-differences语义变更。最后独立接受基线为211301项/SHA `96672df7c8a36422d9c38815dc5ec4b19e52f0e824fe08db94406fc672595242`，当前master不能直接沿用其结论。

实务审查发现：原GL契约要求银行与企业明细相等，正常时间差不能进入调节；原银行模块仅列两侧未匹配；一键前置检查及证据链使用旧SQLite/normalized；应付借方自动映射预付容易被误解成性质判断；机器结果缺少后续审计程序联系。

本轮新增四类未达、正式两栏银行余额调节、依据与期后核销、缺证/错账隔离、待补记和账龄提示；新增固定、透明的认定/补证/程序清单，人工判断保持空白。网页/Excel展示，完整输入15页；修正旧来源绑定及一键运行状态。

- 银行核心：`scripts/bank_balance_reconciliation.py`。
- GL衔接：`scripts/gl_input_contract_v1.py`、`scripts/reconcile_gl_v1.py`。
- 动态批次：`scripts/run_runtime_demo.py`、`scripts/input_contract_v1.py`、`scripts/voucher_match_v1.py`、`scripts/bank_reconcile_v1.py`、`scripts/build_trace_index.py`。
- 清单和呈现：`scripts/audit_worklist.py`、站点/Excel两生成器。
- 一键：`scripts/run_all.py`、配置及四份ASCII/CRLF启动器。
- 实务包：`data/evidence_inputs/practical_bank_reconciliation_20261025/`，原包未改。

## 业务口径

账面期末1100000分，银行期末1618000分。企业侧加银行已收未记120000、减银行已付未记2000，调后1218000；银行侧加企业已收银行未收100000、减企业已付银行未付500000，调后1218000。账面未达对应提供的10月2日/3日期后银行记录；银行已记企业未记两项仍需人类审核补记，没有自动改账或填对方科目。

算术相等、全部差异有据解释、待补记分别列示。缺证、不明项目或同引用金额冲突，不能靠金额抵销称调节完成。源日记账的原始发生额及余额还需与1002总账/试算绑定。

R02的台账净付900000分/应付500000分/超额400000分不变，但本实务例本期银行对该供应商仅P01支付500000分，另两笔期后结清。台账净付并非截至日现金结算净付，超额不能称损失。GL附件索引仅为元数据勾稽，不能证明原始回单已取得；task043缺回单仍单独暴露。

## 一键状态的明确变化

六阶段使用本轮实际batch/normalized/SQLite。完整经济差异也生成可读报告，默认严格模式退出1；allow模式只把该程序退出码改0，状态仍COMPLETED_WITH_FINDINGS，audit_conclusion=null。技术错误、非法输入、产物不完整或输入漂移恒退出2。R01—R04线索单列，不因其存在直接认定经济错误，不因程序0忽略。

## 实际验证与过程中发现的问题

**功能验证结论：PASS（合成实务演示限定范围）。** 实际浏览器视觉检查未执行：本地file协议被浏览器安全策略阻止，未绕过；不能将静态检查称作真实浏览器交互验收。

执行细节和最终结果以 `data/reviews/task060_codex_20261025_142914/review_result.json` 为唯一汇总；`focused_checks_observation.json`、`pipeline_observations.json`、`final_integration_result.json` 为实际观察。

实施完成后15项有限内存定向检查通过；正常包/四类实务包GL契约通过。随后首次新接收批次完整链实际被MANIFEST_BATCH拒绝，暴露三个下游核对器仍固定旧批次身份。保留失败链与stdout/stderr，定点改为从本次SQLite元数据/normalized周边started/artifacts核验接收清单、源快照、run_binding及文件身份。金额算法、规则和17项冻结运行层核心未改。有限读回证明实际新batch身份一致，混用旧证据包在写出前拒绝。

评审探针也曾误向bank.load_ledger传两个参数，属评审脚本错误；按真实单参数和公开run入口修正复验，未据此修改生产。

不为数量重复历史矩阵；最终两条完成业务链已通过：正常主程序0、未达实务严格模式1；两套15页Excel、静态本地链接和JavaScript语法检查通过。新进程allow非法输入控制2。首次失败业务链另列保留。正常旧呈现发现16处跨域附件死链，新增独立GL附件索引详情页后，仅重建呈现并复验，没有重复业务链。允许经济差异的第三条重复完整链、物理junction、真实数据、影像、完整截止和AI均不执行并写null/原因。实际原始日志保留，无递归删除或移动。

## 保护与边界

最终仅一次全树保护扫描，按明确新根先展开确切文件路径登记；扫描后自身元数据仅有限路径登记。相对最后接受基线的变化、交接后既有未验收变化和本轮新增分别列示，不把范围核对当历史越界追认。

误删166项中27项已精确恢复，139项历史损失继续保留，与本轮新缺失分列。R5越界326、R1命名偏差19及TASK-030锁原位保持，不追认或清理。正式契约和冻结runtime适配器身份由保护结果实读核验。

真实批准null、真实初判未保存、开发宿主0008、next/AI=false。当前仅合成单账户单期CNY；前期未达自动滚动、完整截止、函证/监盘、原始影像、真实数据、AI与人类终判未实施。求职表达和演示路线见 `docs/AUDIT_PRACTICE_AND_INTERVIEW_GUIDE.md`。

## 本轮最终可演示输出

正常：`outputs/task060_normal_presented_20261025_144912_898785/index.html`。

四类未达：`outputs/task060_practical_20261025_144912_898785/index.html`，银行调节 `gl-bank.html`，审计跟进 `audit-followup.html`，Excel `excel/证据链底稿.xlsx`。

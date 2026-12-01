# 最新入口：动态工作版（2026-10-26）

根目录双击“更新审计工作台.cmd”，按“资料投放”四份中文Excel及附件登记更新资料，运行后查看“工作台.html”。首次初始化、各中文目录用途和补证操作见[动态新手指南](DYNAMIC_WORKBENCH_GUIDE.md)；本轮开发与集中验证见[动态版交付记录](reviews/REVIEW_DYNAMIC_WORKBENCH_20261026.md)。这是合成资料上的动态更新，不是实际批次批准或审计终判。

固定样本版保留在Git标签 `fixed-demo-20261025`，专项启动器收纳到 `examples/launchers`。下面保留此前固定样本各轮入口；其中本机证据未全部随Git发布。

---

# 分组导航与功能关系（TASK-063）

GitHub下载使用者：可先解压打开 [`demo/audit-demo.zip`](../demo/audit-demo.zip)，不需要本机历史运行目录。重新运行时按 [README](../README.md) 先生成新的本地接收记录与配置。公开版范围和发布验证见 [发布说明](PUBLIC_RELEASE_NOTES.md)；以下本机证据路径按原记录保留，未全部纳入公开包。

- 工作台：`outputs/task063_navigation_20261025_213415/index.html`。
- “这些入口有什么关系”：`outputs/task063_navigation_20261025_213415/workflow.html`。
- 最近报告：`outputs/latest.html`。
- 本轮核验：`docs/reviews/REVIEW_TASK_063.md`及`data/reviews/task063_navigation_20261025_213415/review_result.json`。

阅读路线与实际执行分开；账簿/银行/期末工具并行选看，查询和帮助另列。此次仅呈现补充，原计算与判断身份不变。以下保留此前完整入口。

---

# 最新中文网页入口（2026-10-25，TASK-062）

网页已改为面向会计使用者的中文业务展示；46项专业用语提供通俗解释/悬停提示。技术字段、状态码和资料字典不直接展示，必要业务编号与本人原文保留。

- 最近报告：`outputs/latest.html`。
- 中文总体页：`outputs/task062_zh_final_20261025_201203/population.html`。
- 中文词典：`outputs/task062_zh_final_20261025_201203/glossary.html`。
- 中文便携包：`outputs/task062_zh_final_20261025_201203/portable_demo.zip`。
- 本轮核验：`docs/reviews/REVIEW_TASK_062.md`；确切证据：`data/reviews/task062_ui_zh_20261025_201203/review_result.json`。

本轮仅重建呈现，原计算与决定记录保持原身份；不是新的独立业务验收。下面保留TASK061计算与测试的完整入口。

---

# 项目最终回归入口（2026-10-25，TASK-061）

当前是采购付款CAAT合成审计辅助原型，八项实务补充已完成集中技术验证。主Agent由用户授权同时承担架构/实施/测试，结论TECHNICALLY_VERIFIED，不冒称独立验收，不批准真实批次。

## 直接演示

- 最近完整报告：`outputs/latest.html`（目前指向无预填人工字段的综合示例）。
- 综合实务：`outputs/task061_practice_20261025_193917_352694/index.html`；严格退出1，保留经济差异、补记和缺证。
- 正常勾稽：`outputs/task061_normal_20261025_193917_352694/index.html`；退出0，仍有R02待核查线索。
- 含授权合成复核记录的同计算派生演示：`outputs/task061_review_final_20261025_193917/index.html`。登记1条不代表真实程序执行。
- 可外发包：`outputs/task061_practice_20261025_193917_352694/portable_demo.zip`。先解压再打开index.html；只含合成演示，不是完整审计档案。
- 历史 TASK061 的固定样本启动器 `一键审计实务.cmd` 与 `一键对账.cmd` 现位于 [examples/launchers](../examples/launchers/README.md)，仍会另建固定样本运行；不要为看历史报告而重复建链。日常动态入口见本文开头。

## 证据入口

- 本轮报告：`docs/reviews/REVIEW_TASK_061.md`。
- 唯一结果/快照/保护：`data/reviews/task061_codex_20261025_154823/`下`review_result.json`、`source_hashes_after.json`、`protection_result.json`、`final_readback.json`。
- 36有限单测、两条实际链、复核CLI与两次派生重建、网页/20页Excel与便携核验分别有实际日志；没有重跑历史矩阵。最终扫描数字与SHA仅从上述结果实读。
- 面试业务讲述：`docs/AUDIT_PRACTICE_AND_INTERVIEW_GUIDE.md`；使用命令：`docs/RUN_ALL_GUIDE.md`；输入/复核schema：`docs/AUDIT_ENGAGEMENT_INPUTS.md`；科目/前期未达：`docs/GL_ROLES_AND_BANK_FOLLOWUP.md`。

## 身份接续

最后历史正式独立接受仍是TASK-059-R1，211301项，SHA `96672df7c8a36422d9c38815dc5ec4b19e52f0e824fe08db94406fc672595242`。DSH完整链见`docs/handoffs/20261025_DSH_TO_CODEX.md`。

TASK060由同端实施验证，快照221305项，SHA `015a4dae0fee594caf42394146b4eefc055b8f27f54c9708c5962fe7749334d1`；保留其原报告和本入口旧版。TASK061对照该技术快照检查变更，未把之后master与历史独立接受混为一谈。

## 业务边界

总体与独立控制→机器规则与复算→事实和原初判→统一业务事项→银行四类未达/两栏调节与前期跟进→期末反查候选/拟调整→人类另行补证和复核记录。原初判只覆盖原运行事实包，不覆盖后加GL、银行和期末资料。

真实批准null、真实初判未保存、宿主0008、next/AI=false。原件真实性、完整截止/函证/监盘、真实数据、OCR、后置AI与终判未实施；不存在自动过账或自动审计意见。139项历史损失与其他偏差继续原样单列。浏览器视觉检查未执行，原因及静态替代范围见本轮报告。

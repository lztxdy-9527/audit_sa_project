#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""有限、确定性的审计跟进映射：复制已观察事实，列示尚待人类实施的程序。

纯内存转换，无模型、文件 I/O、时钟或业务算法；不填写人类初判，不汇总为损失。
"""
from __future__ import annotations

import json

VERSION = "TASK060-AUDIT-FOLLOWUP-1.0"
BOUNDARIES = {
    "ai_generated": False, "audit_conclusion_formed": False,
    "human_judgment_overwritten": False, "procedures_executed": False,
    "source_authenticity_proven": False, "real_approval": None,
    "next_step_allowed": False, "ai_enabled": False,
}

RULE_RECIPES = {
    "R01": ("重复足额付款的商业原因", ["发生", "准确性", "权利和义务"],
            ["合同及结算条款", "各笔付款指令、银行回单及退款证据", "预付款或分期安排说明"],
            ["逐笔核对付款分摊与退款，不把不同规则涉及金额相加。",
             "向经办及独立复核人员了解多笔足额付款原因，核验是否为预付、重复结算或其他安排。"],
            "net_total"),
    "R02": ("净付超额线索的结算依据", ["准确性", "完整性", "权利和义务"],
            ["采购合同、订单、验收入库及结算单", "完整应付台账与供应商对账单",
             "付款审批及银行回单", "退款到账证据与期后收回情况"],
            ["核对合同、应付确认及预付条款，排查应付台账遗漏或付款分摊错误。",
             "区分台账净付与截至日实际银行结算；退款已记但未到账、付款已记但未清算须与余额调节及期后流水对照。",
             "逐项检查退款是否实际到账及授权是否有效；超额为待核查线索，不能直接认定为损失。"],
            "overpayment"),
    "R03": ("缺失应付关联的完整性", ["完整性", "发生", "截止"],
            ["完整应付台账及原始导出范围", "付款申请、合同、验收及发票", "分摊及关联标识说明"],
            ["核查应付标识为空或未在所提供台账出现的原因，保留原付款与分摊关系。",
             "追查是否为预付、台账范围不全或未及时入账；不得为消除线索补造应付记录。"],
            "net_amount"),
    "R04": ("收款对象差异的授权依据", ["发生", "权利和义务", "准确性"],
            ["合同收款条款", "供应商独立确认的收款账户资料", "代收授权及付款审批", "银行回单"],
            ["核验实际收款对象与应付供应商的关系，检查代收或账户变更授权。",
             "对授权和来源实施独立核实；对象不同本身不等于错付或舞弊。"],
            "net_amount"),
}


def _text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)


def _amount(value):
    return value if type(value) is int else None


def _ref(sources, role, path, reference=None):
    result = {"document": sources.get(role, role), "path": path}
    if reference is not None:
        result["reference"] = reference
    return result


def _item(identifier, title, category, fact, assertions, refs, evidence, procedures,
          amount=None):
    return {"id": identifier, "title": title, "category": category,
            "observed_fact": fact, "assertion_focus": list(assertions),
            "source_refs": refs, "amount_cents": _amount(amount),
            "evidence_requested": list(evidence), "next_procedures": list(procedures),
            "workflow_status": "PENDING_HUMAN_REVIEW", "human_assessment": None}


def build_audit_worklist(index, fact_packet, voucher_report, reconcile_report, *, sources):
    """报告内的事实与来源决定条目；所有程序只是待办，未执行、未由人类评价。"""
    items = []
    for position, finding in enumerate(fact_packet.get("findings") or []):
        rule = finding.get("rule_id")
        if rule not in RULE_RECIPES:
            continue
        title, assertions, evidence, procedures, amount_key = RULE_RECIPES[rule]
        finding_id = finding.get("finding_id")
        amounts = finding.get("amounts_cents") or {}
        refs = [_ref(sources, "fact_packet", "/findings/%d" % position, finding_id)]
        for case_position, case in enumerate(index.get("cases") or []):
            if any(block.get("finding_id") == finding_id
                   for block in case.get("evidence_blocks") or []):
                refs.append(_ref(sources, "trace_index", "/cases/%d" % case_position,
                                 case.get("case_id")))
        fact = "%s %s；报告金额（整数分）%s；不等于差错、舞弊或损失认定。" % (
            finding_id, finding.get("rule_name"), _text(amounts))
        items.append(_item("FOLLOWUP-RULE-%s" % finding_id, title, "PROCUREMENT_PAYMENT",
                           fact, assertions, refs, evidence, procedures, amounts.get(amount_key)))

    for group, category in (("missing_vouchers", "MISSING_EVIDENCE"),
                            ("differences", "VOUCHER_DIFFERENCE")):
        for position, observed in enumerate(voucher_report.get(group) or []):
            items.append(_item("FOLLOWUP-VOUCHER-%s-%04d" % (group.upper(), position + 1),
                               "取得原始凭证并核实来源" if group == "missing_vouchers"
                               else "追查凭证与账务字段差异", category,
                               "账证报告原始事项：%s" % _text(observed),
                               ["发生", "准确性", "完整性"],
                               [_ref(sources, "voucher_report", "/%s/%d" % (group, position))],
                               ["缺失或有差异的原始凭证", "凭证取得来源、时间及与账务的关联说明"],
                               ["向保管方取得原件或可靠电子原始记录，核对金额、日期、对方及授权。",
                                "区分尚未提供、关联错误和业务差异；不得把未取得直接写成交易不存在。"] ))

    bank_groups = (("differences", reconcile_report.get("differences") or []),
                   ("ledger_unmatched", (reconcile_report.get("unmatched") or {}).get(
                       "ledger_unmatched") or []),
                   ("bank_unmatched", (reconcile_report.get("unmatched") or {}).get(
                       "bank_unmatched") or []))
    for group, observed_items in bank_groups:
        if not observed_items:
            continue
        refs = [_ref(sources, "reconcile_report",
                     ("/differences/%d" if group == "differences"
                      else "/unmatched/" + group + "/%d") % position)
                for position, _ in enumerate(observed_items)]
        evidence = ["审计人员独立取得的银行对账单", "付款指令、银行回单及银行日记账",
                    "期后清理记录和原始交易支持文件"]
        procedures = ["逐项追查来源及期后清理，不以金额接近强行配对。",
                      "先区分时点差、记录差错及尚待解释事项，再由人类决定是否需要调整。"]
        if group == "bank_unmatched":
            procedures.append("对银行已记而企业未记项目，取得拟记账凭证及审批交由人类复核；程序不自动入账。")
        items.append(_item("FOLLOWUP-BANK-%s" % group.upper(),
                           {"differences": "追查银行勾对冲突",
                            "ledger_unmatched": "核查账有银行无项目及期后清理",
                            "bank_unmatched": "核查银行有账无项目及拟记账凭证"}[group],
                           "BANK_FOLLOWUP", "交易级银行核对报告列示 %d 项 %s；金额和明细见来源，"
                           "不是已确认未达或差错。" % (len(observed_items), group),
                           ["存在", "完整性", "准确性", "截止"], refs, evidence, procedures))

    gl = index.get("gl") or {}
    gl_report = (gl.get("source") or {}).get("report") or {}
    gl_sources = dict(sources, gl_report=gl_report.get("relative", "gl_report"))
    for position, check in enumerate(gl.get("checks") or []):
        check_id = check.get("id")
        reconciliation = check.get("reconciliation") or {}
        bank_items = reconciliation.get("items") or []
        bank_exceptions = reconciliation.get("exceptions") or []
        if check.get("status") == "MATCHED" and not (
                check_id == "bank_reconcile" and (bank_items or bank_exceptions)):
            continue
        evidence = ["完整明细账、总账与试算平衡表", "记账凭证及编报映射/重分类口径"]
        procedures = ["根据报告列示的科目、凭证或报表行逐项勾稽，追查差异来源。",
                      "区分范围不一致、编报重分类和记账差错；由人类复核拟调整事项。"]
        if check_id == "bank_reconcile":
            evidence = ["独立取得的银行对账单", "银行日记账及期后清理记录", "拟记账凭证及支持材料"]
            procedures = ["查看银行余额调节及未决事项，核验分类依据、期后清理和账务处理必要性。",
                          "即使调节后相等，也不能替代真实性核实或自动确认应记账调整。"]
        title = ("银行调节项目的期后清理与账务复核" if check_id == "bank_reconcile"
                 and bank_items else "%s的差异解释与支持材料" % check.get("title"))
        fact = "既有 GL 报告：%s，状态 %s，列示 %d 条明细；"
        fact = fact % (check.get("title"), check.get("status"), len(check.get("findings") or []))
        if reconciliation:
            fact += "银行余额调节状态 %s，项目 %d 条、异常 %d 条；" % (
                reconciliation.get("status"), len(bank_items), len(bank_exceptions))
        fact += "数值与分类见原报告，不重新计算。"
        items.append(_item("FOLLOWUP-GL-%s" % check_id, title,
                           "GL_RECONCILIATION", fact,
                           ["完整性", "准确性", "列报"],
                           [_ref(gl_sources, "gl_report", "/checks/%d" % position, check_id)],
                           evidence, procedures))
    for position, check in enumerate(gl.get("checks") or []):
        prepaid = (check.get("summary") or {}).get("reclass_prepaid")
        if check.get("id") == "ledger_to_report" and type(prepaid) is int and prepaid > 0:
            items.append(_item("FOLLOWUP-AP-DEBIT", "应付借方余额/预付重分类的商业实质", "PRESENTATION",
                               "GL 账表报告列示预付重分类 %s 分；重分类计算不证明预付性质或可收回性。" % prepaid,
                               ["列报", "权利和义务", "计价和分摊"],
                               [_ref(gl_sources, "gl_report", "/checks/%d/summary/reclass_prepaid" % position)],
                               ["供应商明细及账龄", "合同预付条款、交货/退款安排", "供应商对账及期后结算资料"],
                               ["核验借方余额商业原因，区分预付、重复付款、错挂及其他情况。",
                                "由人类复核重分类、可收回性和披露，不以借贷平衡替代业务判断。"], prepaid))

    baseline_refs = [_ref(sources, "fact_packet", "/limits"),
                     _ref(sources, "reconcile_report", "/note")]
    items.append(_item("FOLLOWUP-SOURCE-AUTHENTICITY", "原始证据与外部来源的独立核实（尚未实施）",
                       "UNPERFORMED_PROCEDURE",
                       "机器核对只验证本次所提供合成记录的计算和关联；MATCHED 不证明来源真实或资料完整。",
                       ["存在", "发生", "权利和义务"], baseline_refs,
                       ["银行对账单/银行函证回函及其独立获取记录", "合同、发票、验收入库等原始资料及来源"],
                       ["由审计人员控制外部证据获取和必要的函证程序，并记录可靠性评价。",
                        "将原始资料核验结果记录到底稿；本程序未执行影像查验、函证或实地程序。"] ))
    items.append(_item("FOLLOWUP-CUTOFF-COMPLETENESS", "数据完整性、截止与期后结算（尚未实施）",
                       "UNPERFORMED_PROCEDURE",
                       "本项目仅对声明范围内已提供的数据运行核对，未证明全部交易、未记录负债或期后付款的完整性。",
                       ["完整性", "截止", "计价和分摊"], baseline_refs,
                       ["导出范围及控制总额的独立佐证", "期末前后银行明细、应付台账及期后付款资料"],
                       ["由人类核实导出范围与源系统控制总额，必要时追查未记录负债。",
                        "按审计目标选取期末前后与期后结算项目实施截止及期后付款检查；本程序未执行这些程序。"] ))
    categories = {}
    for item in items:
        categories[item["category"]] = categories.get(item["category"], 0) + 1
    return {"version": VERSION, "items": items,
            "summary": {"items_total": len(items), "categories": categories,
                        "human_review_pending": len(items), "completed_procedures": 0,
                        "note": "固定程序映射，不是 AI 建议、风险评级或审计结论；未实施的程序不标记为已完成。"
                                "金额逐项保留，不相加为损失，null 不补零；不修改既有人类初判。"},
            "boundaries": dict(BOUNDARIES)}

"""Pure engagement-level coverage and issue grouping; no human decision generation."""
from __future__ import annotations

try:
    from audit_period_end import build_period_end
    from audit_review_records import validate_review
except ModuleNotFoundError:
    from scripts.audit_period_end import build_period_end
    from scripts.audit_review_records import validate_review

VERSION = "audit-engagement-1.0"


def _rows(normalized, name):
    return [item["data"] for item in normalized["tables"][name]["records"]]


def _sum(values):
    values = list(values)
    return sum(values) if all(type(value) is int for value in values) else None


def _difference(left, right):
    return left - right if type(left) is int and type(right) is int else None


def _scope(index):
    meta = index.get("meta") or {}
    entity = meta.get("entity_identity") or meta.get("entity") or {}
    period = entity.get("period") or {}
    return {"company": entity.get("company"), "currency": entity.get("currency"),
            "period_start": period.get("period_start", entity.get("period_start")),
            "period_end": period.get("period_end", entity.get("period_end")),
            "cutoff_date": entity.get("cutoff_date")}


def _totals(payables, payments, allocations):
    by_payment = {row["payment_id"]: row for row in payments}
    selected = [row for row in payments if row.get("settlement_status") == "SETTLED"]
    pay = _sum(row.get("amount_cents") for row in selected if row.get("transaction_type") == "PAY")
    refund = _sum(row.get("amount_cents") for row in selected if row.get("transaction_type") == "REFUND")
    allocated = {kind: _sum(row.get("allocated_amount_cents") for row in allocations
                           if by_payment.get(row.get("payment_id"), {}).get("transaction_type") == kind
                           and by_payment.get(row.get("payment_id"), {}).get("settlement_status") == "SETTLED")
                 for kind in ("PAY", "REFUND")}
    return {"payables_cents": _sum(row.get("payable_amount_cents") for row in payables),
            "payments_gross_pay_cents": pay, "payments_refund_cents": refund,
            "payments_net_cents": _difference(pay, refund),
            "allocations_pay_cents": allocated["PAY"], "allocations_refund_cents": allocated["REFUND"],
            "allocations_net_cents": _difference(allocated["PAY"], allocated["REFUND"])}


def _population(index, normalized, supplementary):
    scope = _scope(index)
    counts = {}
    for name in ("suppliers", "payables", "payments", "allocations"):
        accounting = (normalized.get("row_accounting") or {}).get(name) or {}
        counts[name] = {"source_rows": accounting.get("source_rows"),
                        "imported_rows": len(_rows(normalized, name)),
                        "rejected_rows": accounting.get("quarantined_rows")}
    totals = _totals(_rows(normalized, "payables"), _rows(normalized, "payments"),
                     _rows(normalized, "allocations"))
    independent = {"status": "NOT_PROVIDED", "source_refs": [], "comparisons": [],
                   "source_authenticity_proven": False,
                   "note": "没有独立控制来源时不以本次导入结果自比证明完整性。"}
    controls = supplementary.get("population_controls")
    if controls is not None:
        if type(controls) is not dict or controls.get("version") != "population-controls-1.0":
            raise ValueError("population_controls.version is unsupported")
        refs = controls.get("source_refs")
        if refs:
            if type(refs) is not list or any(type(ref) is not dict or not ref.get("document") for ref in refs):
                raise ValueError("population control source_refs must identify actual supplied source documents")
            if controls.get("scope") != scope:
                raise ValueError("population control scope differs from this engagement")
            source = supplementary.get("source_control_report")
            if (type(source) is not dict or source.get("source_authenticity_proven") is not False
                    or source.get("independent_from_current_import_calculation") is not True):
                raise ValueError("population controls require the supplied independent source_control_report; authenticity remains unproven")
            if source.get("scope") != scope:
                raise ValueError("independent source control scope differs from this engagement")
            for ref in refs:
                if (ref.get("document") != "source_control_report.json"
                        or ref.get("reference") != source.get("source_reference")):
                    raise ValueError("population source reference differs from actual supplied source report")
            for key in ("counts", "control_totals"):
                if (type(controls.get(key)) is not dict or type(source.get(key)) is not dict
                        or controls[key] != source[key]):
                    raise ValueError("population controls differ from supplied source report: " + key)
                if any(type(value) is not int for value in source[key].values()):
                    raise ValueError("independent control values must be integer counts/cents")
            independent["source_refs"] = refs
            for name, expected in (controls.get("counts") or {}).items():
                if name not in counts or type(expected) is not int or expected < 0:
                    raise ValueError("population control count is invalid: " + name)
                observed = counts[name]["source_rows"]
                independent["comparisons"].append({"field": "counts." + name,
                                                   "expected": expected, "observed": observed,
                                                   "matched": type(observed) is int and observed == expected})
            for name, expected in (controls.get("control_totals") or {}).items():
                if name not in totals or type(expected) is not int:
                    raise ValueError("population control total is invalid: " + name)
                observed = totals[name]
                independent["comparisons"].append({"field": "control_totals." + name,
                                                   "expected": expected, "observed": observed,
                                                   "matched": type(observed) is int and observed == expected})
            comparisons = independent["comparisons"]
            independent["status"] = ("NOT_PROVIDED" if not comparisons else
                                      "MATCHED_DECLARED_CONTROLS_ONLY" if all(r["matched"] for r in comparisons)
                                      else "DIFFERENCE")
            independent["note"] = "只核对实际提供并声明独立的控制报表；合成夹具不证明ERP导出真实或总体完整。"
    payments = _rows(normalized, "payments")
    return {"scope": scope, "counts": counts, "control_totals": totals,
            "independent_controls": independent, "status": independent["status"],
            "exclusions": [{"kind": "NON_SETTLED_PAYMENTS_EXCLUDED_FROM_SETTLED_TOTALS",
                            "count": sum(row.get("settlement_status") != "SETTLED" for row in payments)}],
            "selection": {"method": "FULL_PROVIDED_POPULATION", "sample_count": None,
                          "note": "对所提供并导入的总体运行规则；不声称统计抽样或独立证明总体完整。"},
            "limits": ["拒收/源笔数未知时为null，不补零。主表收付与分摊口径分列，不相加称损失。",
                       "独立控制报表、期前后资料及外部证据仍需人类核实其来源与完整性。"]}


def build_engagement(index, normalized, supplementary=None, reviews=None):
    supplementary = supplementary or {}
    payables, payments, allocations = (_rows(normalized, name) for name in ("payables", "payments", "allocations"))
    nodes = {}
    for kind, rows, key in (("AP", payables, "ap_id"), ("PAYMENT", payments, "payment_id"),
                            ("ALLOCATION", allocations, "allocation_id")):
        for row in rows:
            actual_kind = "REFUND" if kind == "PAYMENT" and row.get("transaction_type") == "REFUND" else kind
            nodes[(actual_kind, row[key])] = row
    parents = {node: node for node in nodes}
    def leader(node):
        while parents[node] != node:
            node = parents[node]
        return node
    def join(left, right):
        if left in parents and right in parents:
            parents[leader(right)] = leader(left)
    payment_nodes = {row["payment_id"]: ("REFUND" if row.get("transaction_type") == "REFUND" else "PAYMENT", row["payment_id"])
                     for row in payments}
    for row in allocations:
        allocation = ("ALLOCATION", row["allocation_id"])
        if row.get("payment_id") in payment_nodes:
            join(allocation, payment_nodes[row["payment_id"]])
        join(allocation, ("AP", row.get("ap_id")))
    for row in payments:
        if row.get("original_payment_id") in payment_nodes:
            join(payment_nodes[row["payment_id"]], payment_nodes[row["original_payment_id"]])
    components = {}
    for node in sorted(nodes):
        components.setdefault(leader(node), []).append(node)
    issues, node_issue = [], {}
    for sequence, group in enumerate(sorted(components.values(), key=lambda group: group[0]), 1):
        ap_ids = [node[1] for node in group if node[0] == "AP"]
        totals = _totals([nodes[node] for node in group if node[0] == "AP"],
                         [nodes[node] for node in group if node[0] in ("PAYMENT", "REFUND")],
                         [nodes[node] for node in group if node[0] == "ALLOCATION"])
        amounts = dict(totals)
        amounts["payable_cents"] = amounts.pop("payables_cents")
        amounts.update(rule_overpayment_cents=None, ap_debit_balance_cents=None,
                       bank_period_pay_cents=None, bank_period_refund_cents=None,
                       bank_period_net_pay_cents=None, bank_pending_items=[])
        issue = {"issue_id": "ISSUE-%04d" % sequence,
                 "title": "应付/采购付款业务事项 " + ",".join(ap_ids) if ap_ids else "未关联应付的付款/分摊事项",
                 "ledger_refs": [{"ledger_type": node[0], "ledger_id": node[1]} for node in group],
                 "finding_refs": [], "followup_ids": [], "amounts": amounts, "timeline": [],
                 "evidence_refs": [], "pending_actions": [], "review_status": "PENDING"}
        issues.append(issue)
        for node in group:
            node_issue[node] = issue
            row = nodes[node]
            when = row.get("ap_date", row.get("payment_date"))
            if when:
                issue["timeline"].append({"date": when, "event": node[0], "reference": node[1],
                                           "amount_cents": row.get("payable_amount_cents", row.get("amount_cents")),
                                           "source_ref": "normalized.tables"})
    case_issues = {}
    for case in index.get("cases") or []:
        found = {node_issue[(ref["ledger_type"], ref["ledger_id"])]["issue_id"]
                 for ref in case.get("ledger_refs") or [] if (ref.get("ledger_type"), ref.get("ledger_id")) in node_issue}
        case_issues[case["case_id"]] = found
        for issue in issues:
            if issue["issue_id"] not in found:
                continue
            issue["finding_refs"].append({"case_id": case["case_id"], "rule_id": case.get("rule_id"), "title": case.get("title")})
            issue["evidence_refs"].extend(case.get("source_refs") or [])
            if case.get("rule_id") == "R02":
                amount = next((row.get("cents") for row in case.get("amounts") or []
                               if row.get("label") in ("净付款超额", "超额")), None)
                issue["amounts"]["rule_overpayment_cents"] = amount if type(amount) is int else None
    for followup in (index.get("audit_worklist") or {}).get("items") or []:
        targets = set()
        for ref in followup.get("source_refs") or []:
            targets.update(case_issues.get(ref.get("reference"), set()))
        for issue in issues:
            if issue["issue_id"] in targets:
                issue["followup_ids"].append(followup["id"])
                issue["pending_actions"].extend(followup.get("next_procedures") or [])
    gl = index.get("gl") or {}
    bank_check = next((check for check in gl.get("checks") or [] if check.get("id") == "bank_reconcile"), {})
    mapping = supplementary.get("bank_business_links") or {}
    if type(mapping) is not dict:
        raise ValueError("bank_business_links must be an object")
    bank_links = mapping.get("links") or []
    if type(bank_links) is not list or any(type(link) is not dict for link in bank_links):
        raise ValueError("bank business links must be an object array")
    if mapping and mapping.get("version") != "bank-business-links-1.0":
        raise ValueError("bank_business_links.version is unsupported")
    bank_targets = {}
    actual_bank_references = {row.get("reference") for row in (gl.get("bank_statement") or {}).get("entries") or []}
    actual_bank_references.update(row.get("reference") for row in (bank_check.get("reconciliation") or {}).get("items") or [])
    for link in bank_links:
        node = (link.get("ledger_type"), link.get("ledger_id"))
        if (node not in node_issue or type(link.get("bank_reference")) is not str
                or type(link.get("evidence_refs")) is not list or not link["evidence_refs"]
                or any(type(ref) is not str or not ref for ref in link["evidence_refs"])):
            raise ValueError("bank business mapping requires a known ledger target and supplied evidence references")
        if link["bank_reference"] in bank_targets:
            raise ValueError("bank business reference mapping must be unique")
        if actual_bank_references and link["bank_reference"] not in actual_bank_references:
            raise ValueError("bank business reference does not exist in supplied bank records")
        bank_targets[link["bank_reference"]] = node_issue[node]
    statement_rows = (gl.get("bank_statement") or {}).get("entries")
    if type(statement_rows) is list:
        for issue in issues:
            refs = {reference for reference, target in bank_targets.items() if target is issue}
            if refs:
                selected = [row for row in statement_rows if row.get("reference") in refs]
                pay = _sum(row.get("amount_cents") for row in selected if row.get("direction") == "OUT")
                refund = _sum(row.get("amount_cents") for row in selected if row.get("direction") == "IN")
                issue["amounts"].update(bank_period_pay_cents=pay, bank_period_refund_cents=refund,
                                       bank_period_net_pay_cents=_difference(pay, refund))
    for bank in (bank_check.get("reconciliation") or {}).get("items") or []:
        issue = bank_targets.get(bank.get("reference"))
        if issue is None:
            issue = {"issue_id": "ISSUE-BANK-" + bank["item_id"].replace(":", "-"),
                     "title": "银行未决事项 " + str(bank.get("reference")), "ledger_refs": [],
                     "finding_refs": [], "followup_ids": [], "amounts": {"bank_pending_items": []},
                     "timeline": [], "evidence_refs": [], "pending_actions": [], "review_status": "PENDING"}
            issues.append(issue)
        issue["amounts"]["bank_pending_items"].append({key: bank.get(key) for key in ("reference", "category", "amount_cents", "side")})
        issue["timeline"].append({"date": bank.get("date"), "event": "BANK_RECONCILIATION_CANDIDATE",
                                  "reference": bank.get("reference"), "amount_cents": bank.get("amount_cents"),
                                  "source_ref": bank.get("source_file")})
        if bank.get("clearing_date"):
            issue["timeline"].append({"date": bank["clearing_date"], "event": bank.get("clearing_status"),
                                      "reference": bank.get("reference"), "amount_cents": bank.get("amount_cents"),
                                      "source_ref": "bank_reconciliation_support.json"})
        issue["evidence_refs"].extend(bank.get("evidence_refs") or [])
        issue["pending_actions"].append(bank.get("action"))
    for unit in (gl.get("payables_analysis") or {}).get("settlement_units") or []:
        explicit = (unit.get("business_refs") or {}).get("payable_ids") or []
        targets = {node_issue[("AP", ap)]["issue_id"] for ap in explicit if ("AP", ap) in node_issue}
        if len(targets) == 1:
            issue = next(item for item in issues if item["issue_id"] in targets)
            issue["amounts"]["ap_debit_balance_cents"] = unit.get("debit_candidate_cents")
            issue["pending_actions"].append("核查应付借方余额性质、结算及可收回性；不得另加到R02金额称损失。")
        elif unit.get("debit_candidate_cents"):
            issues.append({"issue_id": "ISSUE-GL-%04d" % (len(issues) + 1),
                           "title": "未明确关联业务的应付借方余额 " + str(unit.get("settlement_unit")),
                           "ledger_refs": [], "finding_refs": [], "followup_ids": [],
                           "amounts": {"ap_debit_balance_cents": unit.get("debit_candidate_cents")},
                           "timeline": [], "evidence_refs": [], "pending_actions": [unit.get("action")],
                           "review_status": "PENDING"})
    for issue in issues:
        issue["timeline"].sort(key=lambda event: (event.get("date") or "", event.get("event") or "", event.get("reference") or ""))
        issue["pending_actions"] = list(dict.fromkeys(action for action in issue["pending_actions"] if action))
    source_refs = supplementary.get("source_refs") or {}
    period_end = build_period_end(normalized, supplementary.get("period_end"),
                                  cutoff_date=_scope(index).get("cutoff_date") or "2026-09-30",
                                  source_ref=source_refs.get("period_end"))
    for period_item in period_end["items"]:
        issue = node_issue.get(("AP", period_item.get("ap_id")))
        if issue is None:
            issue = {"issue_id": "ISSUE-" + period_item["item_id"], "title": "期末/期后事项归属待核实",
                     "ledger_refs": [], "finding_refs": [], "followup_ids": [],
                     "amounts": {"period_end_candidate_cents": period_item.get("amount_cents")},
                     "timeline": [], "evidence_refs": [], "pending_actions": [], "review_status": "PENDING"}
            issues.append(issue)
        period_item["issue_id"] = issue["issue_id"]
        issue["evidence_refs"].extend(period_item["evidence_refs"])
        issue["pending_actions"].extend(period_item["procedures_pending"])
    adjustments = []
    for issue in issues:
        for bank in issue["amounts"].get("bank_pending_items") or []:
            if bank.get("side") == "BANK":
                adjustments.append({"adjustment_id": "ADJ-" + str(bank.get("reference")),
                                    "issue_id": issue["issue_id"], "source_refs": ["gl.bank_reconcile.reconciliation"],
                                    "amount_cents": bank.get("amount_cents"), "counter_account": None,
                                    "human_assessment": None, "posting_evidence": None,
                                    "status": "PROPOSED_PENDING_HUMAN"})
    for period_item in period_end["items"]:
        if period_item["classification"] in ("UNRECORDED_LIABILITY_CANDIDATE", "CUTOFF_CANDIDATE"):
            adjustments.append({"adjustment_id": "ADJ-" + period_item["item_id"],
                                "issue_id": period_item["issue_id"],
                                "source_refs": [source_refs.get("period_end") or "supplementary/period_end.json"],
                                "amount_cents": period_item.get("amount_cents"), "counter_account": None,
                                "human_assessment": None, "posting_evidence": None,
                                "status": "PROPOSED_PENDING_HUMAN"})
    applied, rejected = [], []
    allowed_statuses = {"PENDING", "NEEDS_EVIDENCE", "EVIDENCE_RECEIVED_PENDING_REVIEW",
                        "SUPPORTED_EXPLANATION", "DIFFERENCE_PENDING", "UNABLE_TO_DETERMINE"}
    for record in reviews or []:
        try:
            validate_review(record, expected_materials_fingerprint=index.get("engagement_materials_fingerprint"),
                            allowed_issue_ids=[issue["issue_id"] for issue in issues])
        except (ValueError, TypeError, AttributeError) as exc:
            rejected.append({"issue_id": record.get("issue_id") if type(record) is dict else None,
                             "reason": str(exc)})
            continue
        target = next((issue for issue in issues if issue["issue_id"] == record.get("issue_id")), None)
        if target is None or record.get("assessment") not in allowed_statuses:
            rejected.append({"issue_id": record.get("issue_id"), "reason": "Unknown issue/status; review not applied"})
        else:
            target["review_status"] = record["assessment"]
            applied.append(record)
    return {"version": VERSION, "population": _population(index, normalized, supplementary),
            "coverage": {"provided_population_processed": True,
              "selection_method": "FULL_PROVIDED_POPULATION_MACHINE_SCREENING",
              "actual_substantive_procedures_performed": None, "audit_conclusion": None,
              "rules_with_findings": sorted({case.get("rule_id") for case in index.get("cases") or [] if case.get("rule_id")}),
              "specific_item_selection_is_statistical_sampling": False,
              "unexamined_population_extrapolation_allowed": False,
              "limits": ["机器筛查不等于已实施实质性程序；选定异常不能代表剩余总体。",
                         "重要性、选样理由、实际程序及复核判断由人类记录，不由程序生成。"]},
            "issues": issues, "judgment_scope": {"covered": ["RUNTIME_FACT_PACKET_ONLY"],
              "not_covered": ["GL", "BANK_RECONCILIATION", "POPULATION_COVERAGE", "PERIOD_END"],
              "original_assessment_unchanged": True,
              "note": "已登记的原独立初判只覆盖运行层原事实包；后加GL、银行、总体和截止事项不因原‘通过’而获覆盖。"},
            "period_end": period_end,
            "adjustments": {"status": "CANDIDATES_ONLY", "items": adjustments, "posted_count": 0,
                            "note": "未取得人类确认分录/过账证据，不计为已调整或已更正错报；对方科目保持null。"},
            "reviews": {"status": "APPLIED_VERIFIED_SIDECARS" if applied else "NO_HUMAN_REVIEW_SAVED",
                        "records": applied, "rejected": rejected,
                        "note": "仅消费外层已用当前材料指纹核验的独立sidecar，不改原运行层初判。"}}

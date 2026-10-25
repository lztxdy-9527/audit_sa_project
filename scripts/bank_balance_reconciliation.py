#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Pure bank balance reconciliation of supplied synthetic records.

No files, source records, journal entries, human decisions or approvals are written.
An arithmetic reconciliation is not evidence authentication or an audit opinion.
"""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import date

VERSION = "bank-balance-reconciliation-1.0"
SUPPORT_VERSION = "bank-reconciliation-support-1.0"
CATEGORIES = (
    "BANK_RECEIPT_NOT_BOOKED", "BANK_PAYMENT_NOT_BOOKED",
    "BOOK_RECEIPT_NOT_CLEARED", "BOOK_PAYMENT_NOT_CLEARED",
)
CATEGORY = {
    ("BANK", "IN"): CATEGORIES[0], ("BANK", "OUT"): CATEGORIES[1],
    ("BOOK", "IN"): CATEGORIES[2], ("BOOK", "OUT"): CATEGORIES[3],
}
EVIDENCE_KINDS = {"DEPOSIT_SLIP", "PAYMENT_INSTRUCTION", "BANK_ADVICE",
                  "POSTING_VOUCHER"}


def _text(value):
    return type(value) is str and bool(value.strip())


def _date(value):
    if type(value) is not str:
        return None
    try:
        result = date.fromisoformat(value)
    except ValueError:
        return None
    return result if result.isoformat() == value else None


def _amount(value):
    return type(value) is int and value > 0


def _problem(result, code, field, message, **details):
    result["exceptions"].append({"code": code, "field": field,
                                  "message": message, **details})


def _side_result(closing=None):
    return {"closing_balance_cents": closing, "additions_cents": 0,
            "deductions_cents": 0, "adjusted_balance_cents": closing}


def _initial():
    return {
        "version": VERSION, "status": "INCOMPLETE", "account": None,
        "currency": "CNY", "currency_basis": "固定合成项目范围：人民币（CNY）",
        "cutoff_date": None, "book_side": _side_result(),
        "bank_side": _side_result(),
        "category_totals": {name: 0 for name in CATEGORIES},
        "residual_cents": None, "arithmetic_balanced": False,
        "fully_explained": False, "book_adjustment_required": False,
        "items": [], "unresolved_items": [], "exceptions": [],
        "matched_count": 0, "matched_items": [], "source_checks": {},
        "notes": [
            "金额为整数分；正余额/IN均从企业视角表示，透支余额可为负数。",
            "企业账余额＋银收企未收－银付企未付＝银行余额＋企收银未收－企付银未付。",
            "未匹配只是候选；错账、重复、引用冲突及缺证事项不作为普通未达调节。",
            "银行已记企业未记事项保留补记/截止复核建议；程序不登记或倒签会计分录。",
            "期后核销仅核对提供记录，不等于完整截止测试、银行函证或证据真实性认证。",
            "本版核对所给本期记录；期初差异/以前期间未达未取得原清单及来源行时不推定消失，不以差额凑平。",
            "合成数据；机器核对不构成审计结论，真实批准仍null，next/AI=false。",
        ],
    }


def _parse_source(document, side, result):
    prefix = "bank_statement" if side == "BANK" else "bank_journal"
    if type(document) is not dict:
        _problem(result, "INVALID_DOCUMENT", prefix, "银行/企业日记账必须为对象", side=side)
        return [], None, True
    account = document.get("account")
    if not _text(account):
        _problem(result, "INVALID_ACCOUNT", prefix + ".account", "账户标识必须为非空原字符串", side=side)
    currency = document.get("currency", "CNY")
    if currency != "CNY" or type(currency) is not str:
        _problem(result, "CURRENCY_MISMATCH", prefix + ".currency", "本合成项目仅支持CNY", side=side,
                 expected="CNY", actual=currency)
    period = document.get("period")
    if type(period) is not dict:
        _problem(result, "INVALID_PERIOD", prefix + ".period", "必须提供明确期间与截至日", side=side)
        return [], None, True
    start = _date(period.get("period_start"))
    end = _date(period.get("period_end"))
    cutoff = _date(period.get("cutoff_date"))
    if start is None or end is None or cutoff is None or not (start <= cutoff == end):
        _problem(result, "INVALID_PERIOD", prefix + ".period", "ISO日期期间必须满足期初≤截至日=期末", side=side)
        return [], None, True
    closing = document.get("closing_balance_cents")
    opening = document.get("opening_balance_cents")
    missing = closing is None or opening is None
    for key, value in (("opening_balance_cents", opening), ("closing_balance_cents", closing)):
        if value is not None and type(value) is not int:
            _problem(result, "INVALID_BALANCE", prefix + "." + key,
                     "余额必须为整数分或明确未提供null，bool和浮点不接受", side=side)
    if type(closing) is int:
        result["bank_side" if side == "BANK" else "book_side"] = _side_result(closing)
    raw_entries = document.get("entries")
    if type(raw_entries) is not list:
        _problem(result, "INVALID_ENTRIES", prefix + ".entries", "逐笔记录必须为数组", side=side)
        return [], cutoff, missing
    entries = []
    for index, entry in enumerate(raw_entries, 1):
        field = "%s.entries[%d]" % (prefix, index - 1)
        if type(entry) is not dict:
            _problem(result, "INVALID_ENTRY", field, "逐笔记录必须为对象", side=side)
            continue
        when = _date(entry.get("date"))
        valid = (_text(entry.get("reference")) and entry.get("direction") in ("IN", "OUT")
                 and _amount(entry.get("amount_cents")) and when is not None
                 and start <= when <= cutoff)
        if not valid:
            _problem(result, "INVALID_ENTRY", field,
                     "记录须含非空reference、IN/OUT、正整数分金额及本期严格ISO日期", side=side)
            continue
        entries.append({"reference": entry["reference"], "direction": entry["direction"],
                        "amount_cents": entry["amount_cents"], "date": entry["date"],
                        "side": side, "source_file": prefix + ".json", "source_row": index})
    inflow = sum(entry["amount_cents"] for entry in entries if entry["direction"] == "IN")
    outflow = sum(entry["amount_cents"] for entry in entries if entry["direction"] == "OUT")
    computed = opening + inflow - outflow if type(opening) is int else None
    rollforward_ok = (computed == closing if type(computed) is int and type(closing) is int
                      else None)
    result["source_checks"][side] = {
        "opening_balance_cents": opening if type(opening) is int else None,
        "inflow_cents": inflow, "outflow_cents": outflow,
        "computed_closing_balance_cents": computed,
        "closing_balance_cents": closing if type(closing) is int else None,
        "rollforward_ok": rollforward_ok,
    }
    if rollforward_ok is False:
        _problem(result, "ROLLFORWARD_ERROR", prefix + ".closing_balance_cents",
                 "本侧期初＋收入－支出不等于本侧期末；不得作为时间差调节", side=side,
                 expected=computed, actual=closing)
    return entries, cutoff, missing


def _key(entry):
    return entry["reference"], entry["direction"], entry["amount_cents"]


def _bind_key(entry):
    return (entry["side"], entry["reference"], entry["direction"],
            entry["amount_cents"], entry["date"])


def _match_sources(bank, book, result):
    available = defaultdict(deque)
    for index, entry in enumerate(bank):
        available[_key(entry)].append(index)
    used_bank = set()
    unmatched = []
    for entry in book:
        queue = available[_key(entry)]
        if queue:
            index = queue.popleft()
            used_bank.add(index)
            bank_entry = bank[index]
            result["matched_items"].append({
                "reference": entry["reference"], "direction": entry["direction"],
                "amount_cents": entry["amount_cents"],
                "book_date": entry["date"], "bank_date": bank_entry["date"],
                "book_source_row": entry["source_row"],
                "bank_source_row": bank_entry["source_row"],
                "basis": "REFERENCE_DIRECTION_AMOUNT_ONE_TO_ONE",
            })
        else:
            unmatched.append(entry)
    unmatched.extend(entry for index, entry in enumerate(bank) if index not in used_bank)
    result["matched_count"] = len(result["matched_items"])
    by_reference = {"BOOK": defaultdict(list), "BANK": defaultdict(list)}
    for entry in book + bank:
        by_reference[entry["side"]][entry["reference"]].append(entry)
    conflict_refs = set()
    for side in ("BOOK", "BANK"):
        for reference, entries in by_reference[side].items():
            if len(entries) > 1:
                conflict_refs.add(reference)
                _problem(result, "DUPLICATE_REFERENCE", "entries.reference",
                         "本侧引用重复，虽逐次消耗仍需核查重复/引用粒度", side=side,
                         reference=reference, source_rows=[entry["source_row"] for entry in entries])
    for entry in unmatched:
        other = "BANK" if entry["side"] == "BOOK" else "BOOK"
        if entry["reference"] in by_reference[other]:
            reference = entry["reference"]
            if reference not in conflict_refs:
                _problem(result, "REFERENCE_CONFLICT", "entries.reference",
                         "相同引用存在金额、方向或重复数量冲突，不能当普通未达", reference=reference,
                         book_entries=by_reference["BOOK"].get(reference, []),
                         bank_entries=by_reference["BANK"].get(reference, []))
            conflict_refs.add(reference)
    return unmatched, conflict_refs


def _base_item(entry, cutoff, conflict=False):
    age = (cutoff - _date(entry["date"])).days
    item = {
        "item_id": "%s:%d" % (entry["side"], entry["source_row"]),
        "support_item_id": None,
        "category": None if conflict else CATEGORY[(entry["side"], entry["direction"])],
        "side": entry["side"], "direction": entry["direction"],
        "amount_cents": entry["amount_cents"], "reference": entry["reference"],
        "date": entry["date"], "source_file": entry["source_file"],
        "source_row": entry["source_row"], "age_days": age,
        "aging_flag": "REVIEW_30_DAYS_PLUS" if age >= 30 else None,
        "description": "未匹配记录，尚未取得有效未达归因及支持记录",
        "evidence_refs": [], "evidence_details": [], "supported": False,
        "clearing_status": "NOT_SUPPORTED", "clearing_date": None,
        "clearing_record": None,
        "action": "取得原始收付凭据、核实交易实际日期及期后入账/银行清算记录；不按差额凑平。",
    }
    if conflict:
        item["reason"] = "同引用金额、方向或重复数量冲突，需单独核查差错，不能列入普通未达"
    return item


def _validate_records(support, result, cutoff):
    documents = {}
    subsequent = {"BOOK": {}, "BANK": {}}
    for key, id_key in (("evidence_records", "evidence_id"),
                        ("subsequent_bank_entries", "record_id"),
                        ("subsequent_book_entries", "record_id")):
        records = support.get(key, [])
        if type(records) is not list:
            _problem(result, "INVALID_SUPPORT", "support." + key, "支持记录必须为数组")
            continue
        target = (documents if key == "evidence_records" else
                  subsequent["BANK" if key == "subsequent_bank_entries" else "BOOK"])
        for index, record in enumerate(records):
            field = "support.%s[%d]" % (key, index)
            if type(record) is not dict:
                _problem(result, "INVALID_SUPPORT", field, "支持记录必须为对象")
                continue
            identifier = record.get(id_key)
            when = _date(record.get("date"))
            if (not _text(identifier) or not _text(record.get("reference"))
                    or record.get("direction") not in ("IN", "OUT")
                    or not _amount(record.get("amount_cents")) or when is None):
                _problem(result, "INVALID_SUPPORT", field, "支持记录ID/日期/方向/整数分金额/引用不完整")
                continue
            if identifier in target:
                _problem(result, "DUPLICATE_SUPPORT_ID", field + "." + id_key,
                         "同类支持记录ID必须唯一", actual=identifier)
                continue
            for optional_key, expected in (("account", result["account"]), ("currency", result["currency"])):
                if optional_key in record and record[optional_key] != expected:
                    _problem(result, "SCOPE_MISMATCH", field + "." + optional_key,
                             "支持/期后记录不能串换账户/币别", expected=expected, actual=record[optional_key])
            if key == "evidence_records":
                if (not _text(record.get("kind")) or record["kind"] not in EVIDENCE_KINDS
                        or not _text(record.get("description"))):
                    _problem(result, "INVALID_SUPPORT", field, "证据须说明kind与description")
                    continue
            else:
                if when <= cutoff:
                    _problem(result, "INVALID_SUBSEQUENT_DATE", field + ".date", "期后记录日期须晚于截至日")
                    continue
                refs = record.get("evidence_refs")
                if type(refs) is not list or any(not _text(value) for value in refs) or len(refs) != len(set(refs)):
                    _problem(result, "INVALID_SUPPORT", field + ".evidence_refs", "期后记录证据引用须为唯一字符串数组")
                    continue
            target[identifier] = dict(record)
    for side, records in subsequent.items():
        for identifier, record in records.items():
            for evidence_id in record["evidence_refs"]:
                if evidence_id not in documents:
                    _problem(result, "MISSING_EVIDENCE_REFERENCE", "support.subsequent_%s.%s" % (side.lower(), identifier),
                             "期后记录引用的证据ID不存在", actual=evidence_id)
    return documents, subsequent


def _same_transaction(evidence, entry):
    return (evidence["reference"] == entry["reference"]
            and evidence["direction"] == entry["direction"]
            and evidence["amount_cents"] == entry["amount_cents"])


def _apply_support(support, unmatched, conflicts, result, cutoff):
    basis = {_bind_key(entry): entry for entry in unmatched if entry["reference"] not in conflicts}
    by_source = {(entry["side"], entry["source_row"]): entry for entry in unmatched}
    prepared = {(entry["side"], entry["source_row"]): _base_item(entry, cutoff, entry["reference"] in conflicts)
                for entry in unmatched}
    if support is None:
        return list(prepared.values())
    if type(support) is not dict:
        _problem(result, "INVALID_SUPPORT", "support", "未达支持材料必须为对象")
        return list(prepared.values())
    if support.get("version") != SUPPORT_VERSION:
        _problem(result, "INVALID_SUPPORT_VERSION", "support.version", "未达支持版本不受支持",
                 expected=SUPPORT_VERSION, actual=support.get("version"))
    for key, expected in (("account", result["account"]), ("currency", result["currency"]),
                          ("cutoff_date", result["cutoff_date"])):
        if support.get(key) != expected or type(support.get(key)) is not str:
            _problem(result, "SCOPE_MISMATCH", "support." + key,
                     "未达支持材料必须绑定本次账户、币别、截至日", expected=expected, actual=support.get(key))
    documents, subsequent = _validate_records(support, result, cutoff)
    declarations = support.get("items")
    if type(declarations) is not list:
        _problem(result, "INVALID_SUPPORT", "support.items", "未达声明必须为数组")
        return list(prepared.values())
    used_ids, used_sources, used_clearing = set(), set(), set()
    for index, declaration in enumerate(declarations):
        field = "support.items[%d]" % index
        if type(declaration) is not dict:
            _problem(result, "INVALID_SUPPORT", field, "未达声明必须为对象")
            continue
        item_id = declaration.get("item_id")
        side, direction = declaration.get("side"), declaration.get("direction")
        reference, amount = declaration.get("reference"), declaration.get("amount_cents")
        when = _date(declaration.get("date"))
        if (not _text(item_id) or side not in ("BOOK", "BANK") or direction not in ("IN", "OUT")
                or not _text(reference) or not _amount(amount) or when is None
                or not _text(declaration.get("description"))):
            _problem(result, "INVALID_SUPPORT", field, "未达声明字段不完整/类型非法")
            continue
        binding = (side, reference, direction, amount, declaration["date"])
        if item_id in used_ids or binding in used_sources:
            _problem(result, "DUPLICATE_SUPPORT_ITEM", field, "未达声明ID/来源行不能重用")
            continue
        used_ids.add(item_id)
        used_sources.add(binding)
        entry = basis.get(binding)
        if entry is None:
            _problem(result, "UNBOUND_SUPPORT_ITEM", field,
                     "声明未精确命中本次真实未匹配且无引用冲突的来源行", actual={
                         "side": side, "reference": reference, "direction": direction,
                         "amount_cents": amount, "date": declaration["date"]})
            continue
        item = prepared[(entry["side"], entry["source_row"])]
        item["support_item_id"] = item_id
        item["description"] = declaration["description"]
        if "category" in declaration and declaration["category"] != item["category"]:
            _problem(result, "CATEGORY_CONFLICT", field + ".category", "分类必须服从真实来源侧与收付方向",
                     expected=item["category"], actual=declaration["category"])
            continue
        refs = declaration.get("evidence_refs")
        if type(refs) is not list or any(not _text(value) for value in refs) or len(refs) != len(set(refs)):
            _problem(result, "INVALID_SUPPORT", field + ".evidence_refs", "证据引用须为唯一字符串数组")
            continue
        item["evidence_refs"] = list(refs)
        if any(value not in documents for value in refs):
            _problem(result, "MISSING_EVIDENCE_REFERENCE", field + ".evidence_refs", "证据ID未命中提供的真实支持记录")
            continue
        item["evidence_details"] = [documents[value] for value in refs]
        if any(not _same_transaction(record, entry) for record in item["evidence_details"]):
            _problem(result, "EVIDENCE_TRANSACTION_CONFLICT", field + ".evidence_refs",
                     "证据引用的金额、方向或交易引用与来源记录不一致")
            continue
        primary_kind = ("BANK_ADVICE" if side == "BANK" else
                        "DEPOSIT_SLIP" if direction == "IN" else "PAYMENT_INSTRUCTION")
        has_primary = any(record["kind"] == primary_kind and _date(record["date"]) <= cutoff
                          for record in item["evidence_details"])
        if not has_primary:
            item["reason"] = "缺截至日前有效%s支持记录" % primary_kind
            continue
        clearing_id = declaration.get("clearing_record_id")
        if clearing_id is not None and not _text(clearing_id):
            _problem(result, "INVALID_SUPPORT", field + ".clearing_record_id", "核销记录ID须为字符串或null")
            continue
        if clearing_id is None:
            if side == "BOOK":
                item["reason"] = "账面已记尚未取得匹配的期后银行核销记录；不能仅据月末日期认定有效未达"
                continue
            item["supported"] = True
            item["clearing_status"] = "OPEN_REQUIRES_POSTING"
            item["action"] = "银行已收/付、企业截至日未记：取得原始单据，复核所属期间与科目，提出补记建议；程序不自动入账。"
            continue
        clearing_side = "BANK" if side == "BOOK" else "BOOK"
        clearing = subsequent[clearing_side].get(clearing_id)
        if clearing is None:
            _problem(result, "MISSING_CLEARING_REFERENCE", field + ".clearing_record_id",
                     "核销记录ID未命中对应期后银行/企业记录", actual=clearing_id)
            continue
        clearing_binding = clearing_side, clearing_id
        if clearing_binding in used_clearing:
            _problem(result, "DUPLICATE_CLEARING_USE", field + ".clearing_record_id", "一条期后记录不得核销多条未达")
            continue
        used_clearing.add(clearing_binding)
        if not _same_transaction(clearing, entry):
            _problem(result, "CLEARING_TRANSACTION_CONFLICT", field + ".clearing_record_id",
                     "期后记录金额、方向或引用与本次未达不符")
            continue
        clearing_kind = "BANK_ADVICE" if clearing_side == "BANK" else "POSTING_VOUCHER"
        clearing_evidence = [documents[value] for value in clearing["evidence_refs"] if value in documents]
        if (not clearing_evidence or not any(record["kind"] == clearing_kind for record in clearing_evidence)
                or any(not _same_transaction(record, clearing) or record["date"] != clearing["date"]
                       for record in clearing_evidence)):
            item["reason"] = "期后核销记录缺少同日同交易的%s支持证据" % clearing_kind
            continue
        item["supported"] = True
        item["clearing_date"] = clearing["date"]
        item["clearing_record"] = dict(clearing)
        item["evidence_details"].extend(clearing_evidence)
        item["clearing_status"] = ("CLEARED_BY_SUPPLIED_SUBSEQUENT_RECORD" if side == "BOOK"
                                   else "POSTED_BY_SUPPLIED_SUBSEQUENT_RECORD")
        item["action"] = ("已匹配提供的期后银行记录；复核实际签发/存入日期及长期未清原因，未执行完整截止测试。"
                          if side == "BOOK" else
                          "已匹配提供的期后补记记录；仍需复核截至日应否调整及分录科目，不自动更改原账。")
    for key, item in prepared.items():
        if by_source[key]["reference"] in conflicts:
            item["reason"] = "同引用金额、方向或重复数量冲突，需单独核查差错，不能列入普通未达"
    return list(prepared.values())


def _progress(result, support):
    declared = type(support) is dict and type(support.get("items")) is list
    management = {name: {"claimed_cents": 0, "supported_cents": 0, "unverified_cents": 0} for name in CATEGORIES}
    progress = {name: {"candidate_cents": 0, "claimed_cents": 0, "supported_cents": 0,
                       "unverified_cents": 0} for name in CATEGORIES}
    for item in result["items"]:
        amount = item["amount_cents"]
        claimed = amount if item.get("support_item_id") is not None else 0
        supported = amount if item.get("supported") is True else 0
        item.update({"claimed_cents": claimed, "supported_cents": supported, "unverified_cents": amount - supported})
        category = item.get("category")
        if category in progress:
            target = progress[category]
            target["candidate_cents"] += amount
            target["claimed_cents"] += claimed
            target["supported_cents"] += supported
            target["unverified_cents"] += amount - supported
            management[category]["claimed_cents"] += claimed
            management[category]["supported_cents"] += supported
            management[category]["unverified_cents"] += max(0, claimed - supported)
    result["management_schedule"] = {
        "status": "PROVIDED" if declared else "NOT_PROVIDED", "category_totals": management,
        "items": [dict(item) for item in result["items"] if item.get("support_item_id") is not None],
        "note": "管理层提供/声明口径与本次证据支持分别列示；无声明候选不编造成管理层声明。"}
    result["evidence_progress"] = {
        "candidate_count": len(result["items"]),
        "supported_count": sum(item.get("supported") is True for item in result["items"]),
        "unverified_count": sum(item.get("supported") is not True for item in result["items"]),
        "category_totals": progress,
        "note": "未核验或尚未期后清算不等于虚假；它们仍需资料与人工跟进，不能纳入已支持调节金额。"}


def build_opening_followup(statement, journal, opening=None):
    """Follow prior items independently; never alter current-period adjustments."""
    report = {"status": "NOT_PROVIDED", "opening_cents": None, "current_cleared_cents": None,
              "cancellation_review_cents": None, "closing_outstanding_cents": None,
              "items": [], "exceptions": [],
              "note": "跨期支持待复核；本台账未计入本期有效调节金额，未添加本期原始交易或自动批准撤销。"}
    if opening is None:
        return report
    def problem(field, message):
        report["exceptions"].append({"code": "OPENING_FOLLOWUP_INVALID", "field": field, "message": message})
    if type(opening) is not dict:
        problem("bank_outstanding_opening", "前期未达文件必须为对象")
        report["status"] = "INVALID"
        return report
    if set(opening) != {"version", "account", "currency", "opening_date", "cutoff_date", "opening_items", "evidence_records"}:
        problem("bank_outstanding_opening", "前期未达顶层字段必须闭合，避免遗漏/误拼关键字段")
    if type(statement) is not dict or type(journal) is not dict:
        problem("bank_outstanding_opening", "缺本期账户/期间来源")
        report["status"] = "INVALID"
        return report
    if (statement.get("account") != journal.get("account")
            or statement.get("currency", "CNY") != journal.get("currency", "CNY")
            or statement.get("period") != journal.get("period")):
        problem("opening.current_sources", "本期银行/企业来源账户、币别或期间不同，不得跨域核销")
    period = statement.get("period") if type(statement.get("period")) is dict else {}
    start, cutoff = _date(period.get("period_start")), _date(period.get("cutoff_date"))
    if opening.get("version") != "bank-outstanding-opening-1.0":
        problem("opening.version", "前期未达版本不支持")
    for key, expected in (("account", statement.get("account")), ("currency", statement.get("currency", "CNY")),
                          ("opening_date", period.get("period_start")), ("cutoff_date", period.get("cutoff_date"))):
        if opening.get(key) != expected or type(opening.get(key)) is not str:
            problem("opening." + key, "前期未达账户、币别、期初/截至日须绑定本次范围")
    records, evidence = opening.get("opening_items"), opening.get("evidence_records")
    if start is None or cutoff is None or type(records) is not list or type(evidence) is not list:
        problem("opening", "期初/截至日、opening_items及evidence_records必须完整")
        report["status"] = "INVALID"
        return report
    evidence_by_id = {}
    for index, record in enumerate(evidence):
        if (type(record) is not dict or set(record) != {"evidence_id", "kind", "date", "reference", "direction", "amount_cents", "description"}
                or not _text(record.get("evidence_id"))
                or not _text(record.get("kind")) or record["kind"] not in EVIDENCE_KINDS
                or not _text(record.get("reference")) or record.get("direction") not in ("IN", "OUT")
                or not _amount(record.get("amount_cents")) or _date(record.get("date")) is None
                or not _text(record.get("description"))):
            problem("opening.evidence_records[%d]" % index, "前期证据记录字段不完整")
            continue
        if record["evidence_id"] in evidence_by_id:
            problem("opening.evidence_records[%d]" % index, "前期证据ID重复")
        evidence_by_id[record["evidence_id"]] = dict(record)
    used_ids, used_sources, used_clearing = set(), set(), set()
    total = cleared = pending = 0
    for index, row in enumerate(records):
        field = "opening.opening_items[%d]" % index
        if (type(row) is not dict or set(row) != {"item_id", "date", "side", "direction", "amount_cents", "reference", "description", "evidence_refs", "current_clearing", "cancellation_review"}
                or not _text(row.get("item_id")) or row.get("side") not in ("BOOK", "BANK")
                or row.get("direction") not in ("IN", "OUT") or not _amount(row.get("amount_cents"))
                or not _text(row.get("reference")) or not _text(row.get("description"))
                or _date(row.get("date")) is None or _date(row["date"]) >= start):
            problem(field, "前期未达须含原日期（早于期初）、原引用、侧、方向、正整数分金额及说明")
            continue
        binding = (row["side"], row["reference"], row["direction"], row["amount_cents"], row["date"])
        if row["item_id"] in used_ids or binding in used_sources:
            problem(field, "前期未达ID/原始事项不可重复")
            continue
        used_ids.add(row["item_id"])
        used_sources.add(binding)
        item = dict(row)
        item.update({"source_file": "bank_outstanding_opening.json", "source_row": index + 1,
                     "age_days": (cutoff - _date(row["date"])).days, "status": "OPEN",
                     "clearing_date": None, "evidence_details": [], "cross_period_review_required": True})
        total += row["amount_cents"]
        refs = row.get("evidence_refs")
        has_evidence = False
        if type(refs) is not list or any(not _text(ref) for ref in refs) or len(set(refs)) != len(refs):
            problem(field + ".evidence_refs", "前期证据引用须为唯一字符串数组")
        elif any(ref not in evidence_by_id for ref in refs):
            problem(field + ".evidence_refs", "前期证据ID不存在")
        else:
            item["evidence_details"] = [evidence_by_id[ref] for ref in refs]
            required = ("BANK_ADVICE" if row["side"] == "BANK" else
                        "DEPOSIT_SLIP" if row["direction"] == "IN" else "PAYMENT_INSTRUCTION")
            has_evidence = bool(refs) and any(record["kind"] == required for record in item["evidence_details"])
            if any(not _same_transaction(record, row) or record["date"] != row["date"]
                   for record in item["evidence_details"]):
                problem(field + ".evidence_refs", "前期证据的原日期、引用、方向、金额不符")
                has_evidence = False
        if not has_evidence:
            item["status"] = "UNVERIFIED"
        cancellation = row.get("cancellation_review")
        if (type(cancellation) is not dict or set(cancellation) != {"requested", "actor_id", "reason", "decided_at_raw"}
                or type(cancellation.get("requested")) is not bool
                or any(cancellation.get(key) is not None and not _text(cancellation[key])
                       for key in ("actor_id", "reason", "decided_at_raw"))):
            problem(field + ".cancellation_review", "撤销只登记待审请求及提供的原文字段，不生成决定")
            cancellation = {"requested": False, "actor_id": None, "reason": None, "decided_at_raw": None}
        item["cancellation_review"] = dict(cancellation)
        claim = row.get("current_clearing")
        if cancellation["requested"]:
            item["status"] = "CANCELLATION_REVIEW_PENDING"
            pending += row["amount_cents"]
            if claim is not None:
                problem(field, "同一前期事项不能同时声明已清算和请求撤销")
        elif claim is not None:
            other = "BANK" if row["side"] == "BOOK" else "BOOK"
            document = statement if other == "BANK" else journal
            valid_claim = (type(claim) is dict and set(claim) == {"side", "reference", "date", "direction", "amount_cents"}
                           and claim.get("side") == other
                           and _date(claim.get("date")) is not None
                           and start <= _date(claim["date"]) <= cutoff
                           and _text(claim.get("reference")) and claim.get("direction") in ("IN", "OUT")
                           and _amount(claim.get("amount_cents")) and _same_transaction(claim, row))
            matches = []
            if valid_claim and type(document.get("entries")) is list:
                matches = [i for i, current in enumerate(document["entries"], 1)
                           if type(current) is dict and current.get("date") == claim["date"]
                           and current.get("reference") == claim["reference"]
                           and current.get("direction") == claim["direction"]
                           and type(current.get("amount_cents")) is int
                           and current["amount_cents"] == claim["amount_cents"]]
            available = [i for i in matches if (other, i) not in used_clearing]
            if not valid_claim or len(matches) != 1 or not available:
                problem(field + ".current_clearing", "未精确命中本期相对侧唯一且未复用的原始清算记录")
                item["status"] = "UNVERIFIED"
            elif has_evidence:
                used_clearing.add((other, available[0]))
                item["status"] = "CLEARED_IN_CURRENT_RECORDS"
                item["clearing_date"] = claim["date"]
                item["current_clearing"] = {**claim, "source_file": "bank_statement.json" if other == "BANK" else "bank_journal.json",
                                            "source_row": available[0]}
                cleared += row["amount_cents"]
        report["items"].append(item)
    report.update({"status": "INVALID" if report["exceptions"] else "CROSS_PERIOD_REVIEW_REQUIRED",
                   "opening_cents": total, "current_cleared_cents": cleared,
                   "cancellation_review_cents": pending, "closing_outstanding_cents": total - cleared})
    return report


def _finish(result, statement, journal, support, opening):
    _progress(result, support)
    result["opening_followup"] = build_opening_followup(statement, journal, opening)
    return result


def reconcile_balances(statement, journal, support=None, opening=None):
    """Return a JSON-safe reconciliation; malformed supplied data is INVALID.

    Explicit supplied-record evidence supports machine matching only. Missing balance
    amounts produce INCOMPLETE; equality alone never resolves unsupported differences.
    """
    result = _initial()
    bank, cutoff, bank_missing = _parse_source(statement, "BANK", result)
    book, book_cutoff, book_missing = _parse_source(journal, "BOOK", result)
    if type(statement) is dict:
        result["account"] = statement.get("account") if _text(statement.get("account")) else None
        if "currency" in statement:
            result["currency_basis"] = "bank_statement.currency（与企业侧/支持材料核对）"
    if cutoff is not None:
        result["cutoff_date"] = cutoff.isoformat()
    if type(statement) is dict and type(journal) is dict:
        if statement.get("account") != journal.get("account"):
            _problem(result, "ACCOUNT_MISMATCH", "account", "企业账与银行对账单账户不一致")
        if statement.get("period") != journal.get("period"):
            _problem(result, "PERIOD_MISMATCH", "period", "企业账与银行对账单期间/截至日不一致")
    invalid_input = bool(result["exceptions"])
    if cutoff is None or book_cutoff is None:
        result["status"] = "INVALID"
        return _finish(result, statement, journal, support, opening)
    unmatched, conflicts = _match_sources(bank, book, result)
    # Invalid source values never become adjustments, even if other rows are parseable.
    if invalid_input:
        result["items"] = [_base_item(entry, cutoff, entry["reference"] in conflicts) for entry in unmatched]
        for item in result["items"]:
            item["reason"] = "来源结构/范围/余额算术不合格，不计算有效调节"
        result["unresolved_items"] = list(result["items"])
        result["status"] = "INVALID"
        return _finish(result, statement, journal, support, opening)
    exception_count = len(result["exceptions"])
    result["items"] = _apply_support(support, unmatched, conflicts, result, cutoff)
    support_invalid = len(result["exceptions"]) > exception_count
    for item in result["items"]:
        if item["supported"] and not support_invalid:
            result["category_totals"][item["category"]] += item["amount_cents"]
        else:
            if support_invalid:
                item["supported"] = False
                item["clearing_status"] = "NOT_SUPPORTED"
                item["reason"] = "支持材料存在结构/引用冲突，本次不采纳任何调节金额"
            item.setdefault("reason", "未取得精确绑定本次来源行的未达声明及所需证据")
            result["unresolved_items"].append(item)
    totals = result["category_totals"]
    book_side, bank_side = result["book_side"], result["bank_side"]
    book_side["additions_cents"] = totals["BANK_RECEIPT_NOT_BOOKED"]
    book_side["deductions_cents"] = totals["BANK_PAYMENT_NOT_BOOKED"]
    bank_side["additions_cents"] = totals["BOOK_RECEIPT_NOT_CLEARED"]
    bank_side["deductions_cents"] = totals["BOOK_PAYMENT_NOT_CLEARED"]
    for side in (book_side, bank_side):
        closing = side["closing_balance_cents"]
        side["adjusted_balance_cents"] = (closing + side["additions_cents"] - side["deductions_cents"]
                                           if type(closing) is int else None)
    left, right = book_side["adjusted_balance_cents"], bank_side["adjusted_balance_cents"]
    result["residual_cents"] = left - right if type(left) is int and type(right) is int else None
    result["arithmetic_balanced"] = type(result["residual_cents"]) is int and result["residual_cents"] == 0
    result["book_adjustment_required"] = bool(totals["BANK_RECEIPT_NOT_BOOKED"] or totals["BANK_PAYMENT_NOT_BOOKED"])
    result["fully_explained"] = (result["arithmetic_balanced"] and not result["unresolved_items"]
                                  and not result["exceptions"] and not bank_missing and not book_missing)
    if support_invalid:
        result["status"] = "INVALID"
    elif bank_missing or book_missing:
        result["status"] = "INCOMPLETE"
        result["notes"].append("未提供全部期初/期末余额，不能称余额调节完成。")
    elif not result["fully_explained"]:
        result["status"] = "UNRESOLVED"
    elif result["book_adjustment_required"]:
        result["status"] = "RECONCILED_WITH_BOOK_ADJUSTMENTS"
    else:
        result["status"] = "RECONCILED"
    return _finish(result, statement, journal, support, opening)

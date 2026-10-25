"""Read-only, pure period-end follow-up candidates; no accounting or audit decision."""
from __future__ import annotations

from datetime import date

VERSION = "audit-period-end-1.0"


def _date(value, field):
    if type(value) is not str:
        raise ValueError(field + " must be an original ISO date string")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(field + " is not a real ISO date") from exc
    if parsed.isoformat() != value:
        raise ValueError(field + " must use YYYY-MM-DD")
    return value


def _required(record, fields, at):
    if type(record) is not dict:
        raise ValueError(at + " must be an object")
    for key in fields:
        if type(record.get(key)) is not str or not record[key].strip():
            raise ValueError(at + "." + key + " must be a nonempty original string")
    if type(record.get("amount_cents")) is not int or record["amount_cents"] <= 0:
        raise ValueError(at + ".amount_cents must be positive integer cents")
    if record.get("ap_id") is not None and (type(record["ap_id"]) is not str or not record["ap_id"]):
        raise ValueError(at + ".ap_id must be an original string or null")
    refs = record.get("evidence_refs")
    if type(refs) is not list or any(type(ref) is not str or not ref for ref in refs):
        raise ValueError(at + ".evidence_refs must be a string array")


def build_period_end(normalized, document=None, *, cutoff_date="2026-09-30", source_ref=None):
    cutoff = _date(cutoff_date, "cutoff_date")
    result = {"version": VERSION, "status": "NOT_PROVIDED", "cutoff_date": cutoff,
              "items": [], "source_ref": source_ref, "human_assessment": None,
              "limits": ["候选并非已确认未记录负债或截止错报；须核对合同、验收、完整台账及期后结算。",
                         "只检查所提供的补充记录，不证明期后付款总体完整，不自动补记或更改初判。"]}
    if document is None:
        return result
    if type(document) is not dict or document.get("version") != "period-end-input-1.0":
        raise ValueError("period_end.version is unsupported")
    receipts, payments = document.get("goods_receipts"), document.get("subsequent_payments")
    if type(receipts) is not list or type(payments) is not list:
        raise ValueError("period_end receipts/payments must be arrays")
    payables = {entry["data"]["ap_id"]: entry["data"]
                for entry in normalized["tables"]["payables"]["records"]}
    receipt_by_id, payment_ids = {}, set()
    for position, receipt in enumerate(receipts):
        at = "goods_receipts[%d]" % position
        _required(receipt, ("receipt_id", "contract_ref", "supplier_id"), at)
        _date(receipt.get("receipt_date"), at + ".receipt_date")
        if receipt["receipt_id"] in receipt_by_id:
            raise ValueError(at + ".receipt_id is duplicate")
        receipt_by_id[receipt["receipt_id"]] = receipt
    for position, payment in enumerate(payments):
        at = "subsequent_payments[%d]" % position
        _required(payment, ("payment_id", "contract_ref", "supplier_id"), at)
        if _date(payment.get("payment_date"), at + ".payment_date") <= cutoff:
            raise ValueError(at + ".payment_date must follow cutoff")
        if payment["payment_id"] in payment_ids:
            raise ValueError(at + ".payment_id is duplicate")
        if payment["payment_id"] in receipt_by_id:
            raise ValueError(at + ".payment_id conflicts with a receipt identifier")
        payment_ids.add(payment["payment_id"])
        refs = payment.get("receipt_refs")
        if type(refs) is not list or any(type(ref) is not str or ref not in receipt_by_id for ref in refs):
            raise ValueError(at + ".receipt_refs contains an unknown receipt")
        for ref in refs:
            receipt = receipt_by_id[ref]
            if (receipt["supplier_id"] != payment["supplier_id"]
                    or receipt["contract_ref"] != payment["contract_ref"]
                    or receipt.get("ap_id") != payment.get("ap_id")):
                raise ValueError(at + ".receipt_refs supplier/contract/AP binding differs")
    for receipt in receipts:
        ap_id = receipt.get("ap_id")
        ap = payables.get(ap_id)
        after = [payment for payment in payments if receipt["receipt_id"] in payment["receipt_refs"]]
        if receipt["receipt_date"] > cutoff:
            classification = "POST_CUTOFF_RECEIPT_REVIEW"
        elif ap is None:
            classification = "UNRECORDED_LIABILITY_CANDIDATE"
        elif ap.get("supplier_id") != receipt["supplier_id"]:
            classification = "PAYABLE_RELATION_CONFLICT"
        elif ap.get("ap_date") is None or ap["ap_date"] > cutoff:
            classification = "CUTOFF_CANDIDATE"
        else:
            classification = "RECORDED_PAYABLE_LINKED"
        result["items"].append({
            "item_id": "PERIOD-END-" + receipt["receipt_id"], "classification": classification,
            "observed_fact": "验收日期 %s；提供的应付关联 %s；期后付款引用 %s。尚未作人类截止判断。" % (
                receipt["receipt_date"], ap_id, [p["payment_id"] for p in after]),
            "ap_id": ap_id, "amount_cents": receipt["amount_cents"],
            "receipt_refs": [receipt["receipt_id"]], "payment_refs": [p["payment_id"] for p in after],
            "evidence_refs": list(receipt["evidence_refs"]) + [ref for p in after for ref in p["evidence_refs"]],
            "procedures_pending": ["核验合同与验收发生期、负债确认时点及完整应付台账。",
                                   "追查期后付款的所属期间，区分预付、正常结算与未入账负债候选。"],
            "human_assessment": None})
    for payment in payments:
        if not payment["receipt_refs"]:
            result["items"].append({
                "item_id": "PERIOD-END-" + payment["payment_id"],
                "classification": "SUBSEQUENT_PAYMENT_REQUIRES_PERIOD_ATTRIBUTION",
                "observed_fact": "提供期后付款但未提供验收关联，不能仅据付款日认定负债归属。",
                "ap_id": payment.get("ap_id"), "amount_cents": payment["amount_cents"],
                "receipt_refs": [], "payment_refs": [payment["payment_id"]],
                "evidence_refs": list(payment["evidence_refs"]),
                "procedures_pending": ["取得合同、发票及验收资料，核实负债发生期及原账是否已记录。"],
                "human_assessment": None})
    result["status"] = "PENDING_HUMAN_REVIEW"
    return result

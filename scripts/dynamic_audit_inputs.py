"""Chinese, editable intake for the synthetic dynamic audit workbench.

The existing financial and runtime cores are deliberately untouched. This adapter
only converts four explicit workbooks to their existing input contracts. Excel
formulas are refused; identifiers are never coerced to numbers. No old evidence
rows are filled back into a workbook after the user removes them.
"""
from __future__ import annotations

import copy
import datetime as dt
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import re
from pathlib import Path
import stat
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/evidence_inputs/audit_practice_061"
INTAKE_FILES = {
    "batch": "01_采购付款台账/采购付款台账.xlsx",
    "bank": "02_银行流水/银行流水.xlsx",
    "gl": "03_总账账套/总账账套.xlsx",
    "evidence": "04_补充审计证据/补充审计证据.xlsx",
}
ATTACHMENT_DIR = "05_原始附件"
ATTACHMENT_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".xlsx", ".csv", ".docx", ".tif", ".tiff"}
ENTITY = {"company": "澄明商贸有限公司", "currency": "CNY",
          "period_start": "2026-09-01", "period_end": "2026-09-30", "cutoff_date": "2026-09-30"}


class IntakeError(ValueError):
    """A novice-readable intake error, before any financial algorithm runs."""


LABELS = {
    "supplier_id": "供应商编号", "supplier_name": "供应商名称", "ap_id": "应付单编号",
    "ap_number": "应付单据号", "ap_date": "应付日期", "payable_amount": "应付金额（元）",
    "currency": "币种", "payment_id": "付款或退款编号", "transaction_type": "交易类型",
    "original_payment_id": "原付款编号", "payee_supplier_id": "收付款对象编号",
    "payment_date": "付款日期", "amount": "金额（元）", "settlement_status": "账面结算状态",
    "bank_reference": "银行参考号", "allocation_id": "分摊编号", "allocated_amount": "分摊金额（元）",
    "original_allocation_id": "原分摊编号", "bank_txn_id": "银行流水编号",
    "counterparty_account": "对方账号", "counterparty_name": "对方名称", "direction": "收付方向",
    "reference": "交易参考号", "summary": "摘要", "txn_date": "交易日期", "date": "日期",
    "amount_cents": "金额（元）", "voucher_id": "凭据编号", "invoice_no": "发票号码",
    "buyer_name": "购方名称", "seller_name": "销方名称", "seller_supplier_id": "销方供应商编号",
    "issue_date": "开票日期", "tax_cents": "税额（元）", "total_cents": "价税合计（元）",
    "contract_no": "合同编号", "counterparty_supplier_id": "对方供应商编号", "sign_date": "签订日期",
    "gr_no": "收货单号", "accept_date": "验收日期", "approval_no": "审批单号",
    "approval_date": "审批日期", "status": "原单据状态", "receipt_no": "回单编号",
    "ledger_id": "业务编号", "ledger_type": "业务类别", "link_id": "关联编号", "link_type": "关联类别",
    "account": "会计科目或银行账户", "code": "科目代码", "name": "名称", "type": "科目类别",
    "debit_cents": "本期借方（元）", "credit_cents": "本期贷方（元）",
    "opening_debit": "期初借方余额（元）", "opening_credit": "期初贷方余额（元）",
    "closing_debit": "期末借方余额（元）", "closing_credit": "期末贷方余额（元）",
    "balance_debit": "逐笔借方余额（元）", "balance_credit": "逐笔贷方余额（元）",
    "total_debit_cents": "借方发生额合计（元）", "total_credit_cents": "贷方发生额合计（元）",
    "entry_id": "记账凭证号", "description": "说明", "attachments": "附件凭据编号（分号分隔）",
    "object": "核算对象", "item": "报表项目", "voucher_type": "凭据类别",
    "business_refs.payable_ids": "应付单编号（分号分隔）", "business_refs.supplier_ids": "供应商编号（分号分隔）",
    "item_id": "事项编号", "category": "未达类别", "clearing_record_id": "期后清结记录编号",
    "side": "记录来源", "evidence_refs": "支持凭据编号（分号分隔）", "evidence_id": "支持凭据编号",
    "kind": "凭据类别", "record_id": "清结记录编号", "receipt_id": "收货资料编号",
    "receipt_date": "收货日期", "contract_ref": "合同编号", "receipt_refs": "收货资料编号（分号分隔）",
    "cancellation_review.requested": "是否申请撤销", "cancellation_review.actor_id": "撤销申请人员原文",
    "cancellation_review.decided_at_raw": "撤销申请日期原文", "cancellation_review.reason": "撤销申请原因原文",
    "current_clearing.side": "本期清结记录来源", "current_clearing.reference": "本期清结参考号",
    "current_clearing.date": "本期清结日期", "current_clearing.direction": "本期清结方向",
    "current_clearing.amount_cents": "本期清结金额（元）",
    "opening_balance_cents": "期初银行余额（元）", "closing_balance_cents": "期末银行余额（元）",
    "total_assets_cents": "资产合计（元）", "total_liabilities_equity_cents": "负债和权益合计（元）",
    "counts.allocations": "分摊记录笔数", "counts.payables": "应付记录笔数",
    "counts.payments": "付款退款记录笔数", "counts.suppliers": "供应商笔数",
    "control_totals.allocations_pay_cents": "分摊付款合计（元）",
    "control_totals.allocations_refund_cents": "分摊退款合计（元）",
    "control_totals.payables_cents": "应付金额合计（元）",
    "control_totals.payments_gross_pay_cents": "付款合计（元）",
    "control_totals.payments_refund_cents": "退款合计（元）",
    "totals.closing_credit": "期末贷方合计（元）", "totals.closing_debit": "期末借方合计（元）",
    "totals.credit_cents": "本期贷方合计（元）", "totals.debit_cents": "本期借方合计（元）",
    "totals.opening_credit": "期初贷方合计（元）", "totals.opening_debit": "期初借方合计（元）",
}
ENUMS = {
    "currency": {"CNY": "人民币"},
    "transaction_type": {"PAY": "付款", "REFUND": "退款"},
    "settlement_status": {"SETTLED": "已结算", "PENDING": "待结算", "CANCELLED": "已取消", "FAILED": "失败"},
    "direction": {"IN": "收款", "OUT": "付款", "PAY": "付款回单", "REFUND": "退款回单", "DEBIT": "借方", "CREDIT": "贷方"},
    "side": {"BOOK": "企业账簿", "BANK": "银行记录"},
    "type": {"ASSET": "资产", "LIABILITY": "负债", "EQUITY": "所有者权益", "INCOME": "收入", "EXPENSE": "费用"},
    "status": {"APPROVED": "单据记载已审批", "PENDING": "单据记载待审批", "REJECTED": "单据记载未批准"},
    "ledger_type": {"AP": "应付单", "PAYMENT": "付款", "REFUND": "退款"},
    "link_type": {"AP_INVOICE": "应付单对应发票", "AP_CONTRACT": "应付单对应合同", "AP_GOODS_RECEIPT": "应付单对应收货验收单",
                  "PAYMENT_APPROVAL": "付款对应审批单", "PAYMENT_BANK_RECEIPT": "付款对应银行回单", "REFUND_BANK_RECEIPT": "退款对应银行回单"},
    "kind": {"PAYMENT_INSTRUCTION": "付款指令", "BANK_ADVICE": "银行通知或回单", "DEPOSIT_SLIP": "存入凭据", "BOOK_ENTRY": "账簿分录"},
    "voucher_type": {"INVOICE": "发票", "CONTRACT": "合同", "GOODS_RECEIPT": "收货验收单", "APPROVAL": "审批单", "BANK_RECEIPT": "银行回单"},
    "category": {"BOOK_PAYMENT_NOT_CLEARED": "企业已付银行未付", "BOOK_RECEIPT_NOT_CLEARED": "企业已收银行未收",
                 "BANK_RECEIPT_NOT_BOOKED": "银行已收企业未收", "BANK_PAYMENT_NOT_BOOKED": "银行已付企业未付"},
}
MONEY_NAMES = {"opening_debit", "opening_credit", "closing_debit", "closing_credit", "balance_debit", "balance_credit"}
LIST_NAMES = {"attachments", "evidence_refs", "receipt_refs", "payable_ids", "supplier_ids"}
MAIN = {
    "供应商名录": ("suppliers", ["supplier_id", "supplier_name"]),
    "应付账款": ("payables", ["ap_id", "ap_number", "supplier_id", "ap_date", "payable_amount", "currency"]),
    "付款与退款": ("payments", ["payment_id", "transaction_type", "original_payment_id", "payee_supplier_id", "payment_date", "amount", "currency", "settlement_status", "bank_reference"]),
    "付款分摊": ("allocations", ["allocation_id", "payment_id", "ap_id", "allocated_amount", "original_allocation_id"]),
}


def _get(obj, key, default=None):
    for part in key.split("."):
        if not isinstance(obj, dict) or part not in obj:
            return default
        obj = obj[part]
    return obj


def _set(obj, key, value):
    parts = key.split(".")
    for part in parts[:-1]:
        obj = obj.setdefault(part, {})
    obj[parts[-1]] = value


def _flatten_keys(rows, extra=()):
    result = []
    for row in rows:
        def walk(value, prefix=""):
            for key, val in value.items():
                full = prefix + key
                if isinstance(val, dict):
                    walk(val, full + ".")
                elif full not in result:
                    result.append(full)
        walk(row)
    return list(dict.fromkeys(result + list(extra)))


def _money(key):
    return key.split(".")[-1].endswith("_cents") or key.split(".")[-1] in MONEY_NAMES


def _label(key):
    if key in LABELS:
        return LABELS[key]
    raise IntakeError("模板定义缺少中文字段说明：" + key)


def _enum(key):
    return ENUMS.get(key, ENUMS.get(key.split(".")[-1], {}))


def _display(key, value):
    if value is None:
        return None
    if _money(key):
        return format(Decimal(value) / 100, ".2f")
    if type(value) is bool:
        return "是" if value else "否"
    if isinstance(value, list):
        return "；".join(value)
    return _enum(key).get(value, value)


def _parse(key, cell, where):
    value = cell.value
    if cell.data_type == "f" or (isinstance(value, str) and value.startswith("=")):
        raise IntakeError(where + "：不接受公式，请粘贴为值后重试")
    if value is None or value == "":
        if key.split(".")[-1] in LIST_NAMES:
            return []
        return None
    if isinstance(value, (dt.datetime, dt.date)):
        if not (key.endswith("date") or key in {"ap_date", "txn_date"}):
            raise IntakeError(where + "：应填写文本，不能填写日期类型")
        return value.date().isoformat() if isinstance(value, dt.datetime) else value.isoformat()
    if _money(key) or key.startswith("counts.") or key in {"amount", "allocated_amount", "payable_amount"}:
        if type(value) is bool:
            raise IntakeError(where + "：金额或笔数不能填写是或否")
        try:
            number = Decimal(str(value))
        except InvalidOperation as exc:
            raise IntakeError(where + "：请输入数值，不含元、逗号等文字") from exc
        scale = 1 if key.startswith("counts.") else 100
        if isinstance(value, str) and re.fullmatch(r"[+-]?\d+(?:\.\d+)?", value) is None:
            raise IntakeError(where + "：请填写普通十进制数值，不使用科学计数、逗号或货币符号")
        if not number.is_finite() or number * scale != (number * scale).to_integral_value():
            raise IntakeError(where + "：笔数须为整数；金额最多保留两位小数")
        if key.startswith("counts.") and number < 0:
            raise IntakeError(where + "：笔数不能为负数")
        if key in {"amount", "allocated_amount", "payable_amount"}:
            return format(number, ".2f")
        return int(number * scale)
    if not isinstance(value, str):
        raise IntakeError(where + "：编号、账号及文本必须使用文本格式，避免丢失前导零")
    if value != value.strip():
        raise IntakeError(where + "：请去除开头或结尾空格，程序不会悄悄修改编号")
    if key.split(".")[-1] == "requested":
        if value not in {"是", "否"}:
            raise IntakeError(where + "：只能填写“是”或“否”")
        return value == "是"
    if key.split(".")[-1] in LIST_NAMES:
        items = value.replace(";", "；").split("；")
        if any(not item or item != item.strip() for item in items) or len(set(items)) != len(items):
            raise IntakeError(where + "：多个编号用分号分隔，不留空项、不重复")
        return items
    choices = _enum(key)
    if choices:
        reverse = {val: original for original, val in choices.items()}
        if value not in reverse:
            raise IntakeError(where + "：请选择“" + "、".join(reverse) + "”")
        return reverse[value]
    return value


def _source_payloads(project):
    root = project / "data/evidence_inputs/audit_practice_061"
    result = {}
    for group in ("task043_input", "gl", "supplementary"):
        for path in (root / group).rglob("*.json"):
            if path.name.endswith("manifest.json") or path.name == "authorized_review_fixture.json":
                continue
            result[group + "/" + path.relative_to(root / group).as_posix()] = json.loads(path.read_bytes())
    return result


def _definitions(payloads):
    """One workbook table has one explicit source list; no amount is inferred."""
    specs = []
    def table(book, title, file, path, extra=()):
        rows = _get(payloads[file], path) if path else payloads[file]
        specs.append({"book": book, "title": title, "file": file, "path": path,
                      "keys": _flatten_keys(rows, extra), "rows": copy.deepcopy(rows)})
    table("bank", "银行流水", "task043_input/bank/transactions.json", "")
    table("bank", "银行对账单明细", "gl/bank_statement.json", "entries")
    table("gl", "科目表", "gl/chart_of_accounts.json", "accounts")
    table("gl", "总账", "gl/ledger_general.json", "accounts")
    table("gl", "科目余额表", "gl/trial_balance.json", "rows")
    table("gl", "企业银行日记账", "gl/bank_journal.json", "entries")
    for title, key in (("资产负债表资产", "assets"), ("资产负债表负债", "liabilities"), ("资产负债表权益", "equity")):
        table("gl", title, "gl/balance_sheet.json", key)
    table("gl", "账簿附件索引", "gl/attachment_index.json", "attachments")
    for title, name in (("发票", "invoices"), ("合同", "contracts"), ("收货验收单", "goods_receipts"),
                        ("付款审批单", "approvals"), ("银行回单", "bank_receipts")):
        table("evidence", title, "task043_input/vouchers/" + name + ".json", "")
    table("evidence", "业务与凭据关联", "task043_input/links/index.json", "")
    table("evidence", "银行与业务关联", "supplementary/bank_business_links.json", "links")
    table("evidence", "期末收货反查", "supplementary/period_end.json", "goods_receipts")
    table("evidence", "期后付款反查", "supplementary/period_end.json", "subsequent_payments")
    for title, path, extra in (("未达账项", "items", ()), ("未达支持凭据", "evidence_records", ()),
                               ("期后银行清结", "subsequent_bank_entries", ()),
                               ("期后企业补记", "subsequent_book_entries", ("record_id", "account", "currency", "date", "direction", "amount_cents", "reference", "evidence_refs"))):
        table("evidence", title, "gl/bank_reconciliation_support.json", path, extra)
    table("evidence", "前期未达支持凭据", "gl/bank_outstanding_opening.json", "evidence_records")
    opening = copy.deepcopy(payloads["gl/bank_outstanding_opening.json"]["opening_items"])
    for row in opening:
        row.pop("current_clearing", None)
    keys = _flatten_keys(opening, ["current_clearing.side", "current_clearing.reference", "current_clearing.date", "current_clearing.direction", "current_clearing.amount_cents"])
    specs.append({"book": "evidence", "title": "前期未达账项", "file": "gl/bank_outstanding_opening.json", "path": "opening_items", "keys": keys,
                  "rows": copy.deepcopy(payloads["gl/bank_outstanding_opening.json"]["opening_items"])})
    # The two nested ledger sources use explicit parent identifiers on child rows.
    journals = copy.deepcopy(payloads["gl/journal_entries.json"]["entries"])
    lines = []
    for entry in journals:
        lines.extend({"entry_id": entry["entry_id"], **line} for line in entry.pop("lines"))
    specs.extend([
        {"book": "gl", "title": "记账凭证", "file": "gl/journal_entries.json", "path": "entries", "keys": _flatten_keys(journals), "rows": journals},
        {"book": "gl", "title": "凭证分录", "file": "@journal_lines", "path": "", "keys": _flatten_keys(lines), "rows": lines},
    ])
    subs = copy.deepcopy(payloads["gl/ledger_subsidiary.json"]["subsidiaries"])
    details = []
    for index, sub in enumerate(subs, 1):
        sub["_parent"] = "明细账" + str(index)
        details.extend({"_parent": sub["_parent"], **line} for line in sub.pop("entries"))
    specs.extend([
        {"book": "gl", "title": "明细账汇总", "file": "gl/ledger_subsidiary.json", "path": "subsidiaries", "keys": _flatten_keys(subs), "rows": subs},
        {"book": "gl", "title": "明细账逐笔", "file": "@subsidiary_lines", "path": "", "keys": _flatten_keys(details), "rows": details},
    ])
    return specs


LABELS["_parent"] = "明细账编号"
META_FIELDS = {
    "bank": [("gl/bank_statement.json", "银行对账单", ["account", "opening_balance_cents", "closing_balance_cents"])],
    "gl": [("gl/bank_journal.json", "银行日记账", ["account", "opening_balance_cents", "closing_balance_cents"]),
           ("gl/balance_sheet.json", "资产负债表", ["total_assets_cents", "total_liabilities_equity_cents"]),
           ("gl/trial_balance.json", "科目余额表", ["totals.opening_debit", "totals.opening_credit", "totals.debit_cents", "totals.credit_cents", "totals.closing_debit", "totals.closing_credit"])],
    "evidence": [("supplementary/population_controls.json", "总体控制说明", ["counts.allocations", "counts.payables", "counts.payments", "counts.suppliers", "control_totals.allocations_pay_cents", "control_totals.allocations_refund_cents", "control_totals.payables_cents", "control_totals.payments_gross_pay_cents", "control_totals.payments_refund_cents"]),
                 ("supplementary/source_control_report.json", "独立来源对照报告", ["counts.allocations", "counts.payables", "counts.payments", "counts.suppliers", "control_totals.allocations_pay_cents", "control_totals.allocations_refund_cents", "control_totals.payables_cents", "control_totals.payments_gross_pay_cents", "control_totals.payments_refund_cents"]),
                 ("gl/bank_reconciliation_support.json", "未达支持资料", ["account"]),
                 ("gl/bank_outstanding_opening.json", "前期未达资料", ["account"])],
}


def _style_sheet(sheet, text_columns=()):
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.sheet_view.showGridLines = False
    for cell in sheet[1]:
        cell.fill = PatternFill("solid", fgColor="234D67")
        cell.font = Font(name="微软雅黑", color="FFFFFF", bold=True)
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    sheet.row_dimensions[1].height = 36
    for col in sheet.columns:
        letter = col[0].column_letter
        sheet.column_dimensions[letter].width = min(42, max(18, len(str(col[0].value)) * 1.7))
        for cell in col[1:]:
            cell.font = Font(name="微软雅黑", color="173C70", size=11)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        if letter in text_columns:
            for cell in col[1:]:
                cell.number_format = "@"


def _new_sheet(book, title, keys, rows):
    sheet = book.create_sheet(title)
    sheet.append([_label(key) for key in keys])
    for row in rows:
        sheet.append([_display(key, _get(row, key)) for key in keys])
    # Text is intentional for identifiers, exact monetary decimals, dates and lists.
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.number_format = "@"
    _style_sheet(sheet)
    for index, key in enumerate(keys, 1):
        choices = _enum(key)
        if key.split(".")[-1] == "requested":
            choices = {"yes": "是", "no": "否"}
        if choices:
            formula = '"' + ",".join(choices.values()) + '"'
            if len(formula) < 250:
                validation = DataValidation(type="list", formula1=formula, allow_blank=True)
                validation.errorTitle = "请选择中文选项"
                validation.error = "请使用下拉列表里的中文选项。"
                validation.showErrorMessage = True
                sheet.add_data_validation(validation)
                letter = openpyxl.utils.get_column_letter(index)
                validation.add(letter + "2:" + letter + "10000")
    return sheet


def _safe_chain(path):
    current = path.absolute()
    while True:
        if current.exists():
            info = current.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                raise IntakeError("资料路径不得使用快捷链接或目录联接：" + str(current))
        if current.parent == current:
            break
        current = current.parent


def _inside(project, path):
    _safe_chain(path)
    resolved = path.resolve()
    try:
        resolved.relative_to(project.resolve())
    except ValueError as exc:
        raise IntakeError("资料和本轮输出必须位于当前项目目录内") from exc
    return resolved


def initialize_intake(project_root=ROOT, intake_root=None):
    """Create a complete synthetic starter only in a nonexistent/empty directory."""
    project = Path(project_root).resolve()
    target = _inside(project, Path(intake_root) if intake_root else project / "资料投放")
    if target.exists() and any(target.iterdir()):
        missing = [relative for relative in INTAKE_FILES.values() if not (target / relative).is_file()]
        if missing:
            raise IntakeError("已有资料目录缺少模板，拒绝补入示例覆盖你的资料。请从全新目录初始化后自行取回模板：" + "、".join(missing))
        return {"intake_root": str(target), "initialized": False, "synthetic_only": True}
    target.mkdir(parents=True, exist_ok=True)
    payloads = _source_payloads(project)
    definitions = _definitions(payloads)
    for group, relative in INTAKE_FILES.items():
        book = openpyxl.Workbook()
        book.remove(book.active)
        notes = book.create_sheet("填写说明")
        instructions = [
            ["项目", "填写说明"], ["演示范围", "仅用于合成示例：澄明商贸有限公司，人民币，2026年9月，截至2026-09-30。"],
            ["资料更新", "保存后点击更新审计工作台。修改、增加或删除数据行都会用于本次重算；不会自动补回被删除资料。"],
            ["金额", "统一填写元，最多两位小数；例如5000.00；不要加入逗号、人民币符号或公式。"],
            ["编号与账号", "用文本格式填写，保留前导零。原业务编号可以保留英文和数字，它们用于精确关联。"],
            ["表格结构", "不要增删或重命名工作表和表头。数据从第2行开始；可整行新增、修改或删除。不要粘贴Excel公式。"],
            ["缺失资料", "空白就是未提供，不能当成零。多个凭据编号用中文分号隔开。"],
            ["独立对照", "总账、银行余额和独立控制合计应分别从对应资料登记；程序不会自动改平差异。"],
            ["证据范围", "结构化登记参与核对；原始附件仅留存并展示，不自动识字，也不证明真实性。"],
            ["人工复核", "本次资料更新不会自动保存人工已复核或批准；旧复核与新材料必须重新对应。"],
        ]
        for row in instructions:
            notes.append(row)
        _style_sheet(notes)
        notes.column_dimensions["A"].width = 20
        notes.column_dimensions["B"].width = 100
        if group == "batch":
            original = project / "data/batches/task027r1_run_04/batch_normal/source/input.xlsx"
            source_book = openpyxl.load_workbook(io.BytesIO(original.read_bytes()), read_only=True, data_only=False)
            try:
                for title, (internal, keys) in MAIN.items():
                    values = list(source_book[internal].values)
                    rows = [dict(zip(keys, row)) for row in values[1:] if any(value is not None for value in row)]
                    _new_sheet(book, title, keys, rows)
            finally:
                source_book.close()
        else:
            for spec in definitions:
                if spec["book"] == group:
                    _new_sheet(book, spec["title"], spec["keys"], spec["rows"])
            params = book.create_sheet("独立汇总与余额")
            params.append(["资料", "项目", "提供数值"])
            for file, caption, keys in META_FIELDS[group]:
                for key in keys:
                    params.append([caption, _label(key), _display(key, _get(payloads[file], key))])
            _style_sheet(params)
            if group == "gl":
                roles = book.create_sheet("科目用途对应")
                roles.append(["科目用途", "科目代码"])
                for role, code in payloads["gl/account_roles.json"]["roles"].items():
                    roles.append([{"bank": "银行存款", "capital": "实收资本", "inventory": "存货", "payables": "应付账款"}[role], code])
                _style_sheet(roles)
            if group == "evidence":
                attachment = book.create_sheet("原始附件登记")
                attachment.append(["凭据编号", "附件路径", "说明"])
                _style_sheet(attachment)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        book.save(destination)
        book.close()
    (target / ATTACHMENT_DIR).mkdir()
    readme = "# 资料投放入口\n\n仅限合成数据：澄明商贸有限公司、人民币、2026年9月，截至2026-09-30。\n\n"
    readme += "\n".join("- " + name for name in INTAKE_FILES.values())
    readme += "\n- 05_原始附件：放PDF、图片等原始附件；在补充审计证据的“原始附件登记”页登记相对文件路径。附件不做OCR或自动事实认定。\n\n保存表格后点击更新审计工作台；原件和历史结果不上传Git。首次文件自带合成示例，请勿误当真实证据。\n"
    (target / "README.md").write_text(readme, encoding="utf-8")
    for group, relative in INTAKE_FILES.items():
        (target / relative).parent.joinpath("README.md").write_text(
            "# " + Path(relative).stem + "进料口\n\n请编辑本目录“" + Path(relative).name + "”。\n\n"
            "仅限已声明的合成公司与期间。金额按元填写、编号按文本保留；可增删改数据行，勿改表头或工作表名。"
            "保存并关闭Excel后，双击项目根目录“更新审计工作台.cmd”。请勿修改自动生成的data历史材料。\n",
            encoding="utf-8")
    (target / ATTACHMENT_DIR / "README.md").write_text(
        "# 原始附件进料口\n\n仅限合成PDF、图片、文本、Excel、CSV及Word文件。"
        "在补充审计证据工作簿的“原始附件登记”填写凭据编号、相对此目录的路径和说明；子目录用/分隔。"
        "附件只关联和供人查阅，不做OCR，不自动确认真实性。未登记文件会提示，不会静默忽略。\n", encoding="utf-8")
    return {"intake_root": str(target), "initialized": True, "synthetic_only": True,
            "files": list(INTAKE_FILES.values())}


def _read_book(raw, relative, expected):
    try:
        book = openpyxl.load_workbook(io.BytesIO(raw), data_only=False)
    except Exception as exc:
        raise IntakeError(relative + "：无法读取电子表格，请确认保存为xlsx且已关闭写入") from exc
    if set(book.sheetnames) != set(expected):
        book.close()
        raise IntakeError(relative + "：工作表与模板不一致，请勿新增、删除或重命名工作表")
    for sheet in book:
        if sheet.max_row > 100001 or sheet.max_column > 100:
            book.close()
            raise IntakeError(relative + "：工作表超出本地示例规模（10万行、100列）")
        for row in sheet:
            for cell in row:
                if cell.data_type == "f":
                    book.close()
                    raise IntakeError(relative + " / " + sheet.title + " / " + cell.coordinate + "：不接受公式，请粘贴为值")
    return book


def _rows(book, title, keys, relative):
    sheet = book[title]
    columns = [_label(key) for key in keys]
    header = [cell.value for cell in sheet[1]]
    while header and header[-1] is None:
        header.pop()
    if header != columns:
        raise IntakeError(relative + " / " + title + "：表头或列顺序改变，请使用原中文表头")
    rows = []
    for cells in sheet.iter_rows(min_row=2):
        if not any(cell.value is not None for cell in cells):
            continue
        if any(cell.value is not None for cell in cells[len(keys):]):
            raise IntakeError(relative + " / " + title + "：存在模板列以外的数据")
        row = {}
        for index, key in enumerate(keys):
            _set(row, key, _parse(key, cells[index], relative + " / " + title + " / " + cells[index].coordinate))
        rows.append(row)
    return rows


def _json_write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8") + b"\n")


def _capture_buffers(intake_root):
    intake = _inside(ROOT.resolve(), Path(intake_root))
    if not intake.is_dir():
        raise IntakeError("资料目录不存在，请先初始化中文资料入口")
    missing = [rel for rel in INTAKE_FILES.values() if not (intake / rel).is_file()]
    if missing:
        raise IntakeError("缺少必需模板，不会自动补入旧示例：" + "、".join(missing))
    files = {}
    documentation = {"README.md"} | {Path(rel).parent.as_posix() + "/README.md" for rel in INTAKE_FILES.values()} | {ATTACHMENT_DIR + "/README.md"}
    allowed_dirs = {Path(rel).parent.as_posix() for rel in INTAKE_FILES.values()} | {ATTACHMENT_DIR}
    for path in sorted(intake.rglob("*")):
        _safe_chain(path)
        relative = path.relative_to(intake).as_posix()
        if path.is_dir():
            if relative not in allowed_dirs and not relative.startswith(ATTACHMENT_DIR + "/"):
                raise IntakeError("资料目录不是指定进料口：" + relative)
            continue
        if not path.is_file():
            raise IntakeError("资料不是普通文件：" + relative)
        if relative in documentation:
            continue
        if path.name.startswith("~$"):
            raise IntakeError("检测到Excel正在编辑，请关闭表格后再更新：" + relative)
        if relative not in INTAKE_FILES.values() and not relative.startswith(ATTACHMENT_DIR + "/"):
            raise IntakeError("资料放错位置或不是指定模板：" + relative + "；普通原件请放05_原始附件并登记")
        if relative.startswith(ATTACHMENT_DIR + "/") and path.suffix.lower() not in ATTACHMENT_SUFFIXES:
            raise IntakeError("附件格式不支持，请使用PDF、图片、文本、Excel、CSV或Word：" + relative)
        files[relative] = path.read_bytes()
    return files


def inventory(intake_root):
    """Current editable sources, including exact-byte identities, no business calls."""
    return [{"relative": name, "byte_size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
            for name, raw in _capture_buffers(intake_root).items()]


def capture_inputs(intake_root, output_root):
    """Snapshot one set of buffers and convert exactly those buffers to core inputs.

    No manifest is synthesized here; the orchestrator creates fresh receipts and
    bindings after this conversion. A partially failed output is preserved.
    """
    project = ROOT.resolve()
    intake = _inside(project, Path(intake_root))
    output = _inside(project, Path(output_root))
    if output.exists():
        raise IntakeError("本轮输出目录已存在，拒绝覆盖；请使用新的运行名称")
    if output == intake or output.is_relative_to(intake) or intake.is_relative_to(output):
        raise IntakeError("本轮输出不得与投放目录重叠")
    files = _capture_buffers(intake)
    payloads = _source_payloads(project)
    definitions = _definitions(payloads)
    # All source list contents must be supplied by the current four workbooks.
    payloads["task043_input/reports/placeholders.json"] = []
    book_handles = {}
    try:
        for group, relative in INTAKE_FILES.items():
            expected = ["填写说明"]
            if group == "batch":
                expected += list(MAIN)
            else:
                expected += [spec["title"] for spec in definitions if spec["book"] == group]
                expected.append("独立汇总与余额")
                if group == "gl":
                    expected.append("科目用途对应")
                if group == "evidence":
                    expected.append("原始附件登记")
            book_handles[group] = _read_book(files[relative], relative, expected)
        main_rows = {internal: _rows(book_handles["batch"], title, keys, INTAKE_FILES["batch"])
                     for title, (internal, keys) in MAIN.items()}
        children = {}
        for spec in definitions:
            rows = _rows(book_handles[spec["book"]], spec["title"], spec["keys"], INTAKE_FILES[spec["book"]])
            if spec["file"].startswith("@"):
                children[spec["file"]] = rows
            elif spec["path"]:
                _set(payloads[spec["file"]], spec["path"], rows)
            else:
                payloads[spec["file"]] = rows
        entries = payloads["gl/journal_entries.json"]["entries"]
        by_id = {}
        for entry in entries:
            if not entry.get("entry_id") or entry["entry_id"] in by_id:
                raise IntakeError("记账凭证号为空或重复")
            entry["lines"] = []
            by_id[entry["entry_id"]] = entry
        for line in children["@journal_lines"]:
            entry_id = line.pop("entry_id")
            if entry_id not in by_id:
                raise IntakeError("凭证分录找不到对应记账凭证号：" + str(entry_id))
            by_id[entry_id]["lines"].append(line)
        subsidiaries = payloads["gl/ledger_subsidiary.json"]["subsidiaries"]
        by_id = {}
        for sub in subsidiaries:
            parent = sub.pop("_parent")
            if not parent or parent in by_id:
                raise IntakeError("明细账编号为空或重复")
            if all(not value for value in sub.get("business_refs", {}).values()):
                sub.pop("business_refs", None)
            sub["entries"] = []
            by_id[parent] = sub
        for line in children["@subsidiary_lines"]:
            parent = line.pop("_parent")
            if parent not in by_id:
                raise IntakeError("明细账逐笔记录找不到对应明细账编号：" + str(parent))
            by_id[parent]["entries"].append(line)
        for row in payloads["gl/bank_outstanding_opening.json"]["opening_items"]:
            if not any(value is not None for value in row["current_clearing"].values()):
                row["current_clearing"] = None
        for group, records in META_FIELDS.items():
            sheet = book_handles[group]["独立汇总与余额"]
            if [cell.value for cell in sheet[1]] != ["资料", "项目", "提供数值"]:
                raise IntakeError(INTAKE_FILES[group] + "：独立汇总表表头改变")
            expected = [(file, caption, key) for file, caption, keys in records for key in keys]
            actual = [row for row in sheet.iter_rows(min_row=2) if any(cell.value is not None for cell in row)]
            if len(actual) != len(expected):
                raise IntakeError(INTAKE_FILES[group] + "：独立汇总项目增减，请保留原项目")
            for cells, (file, caption, key) in zip(actual, expected):
                if len(cells) != 3 or cells[0].value != caption or cells[1].value != _label(key):
                    raise IntakeError(INTAKE_FILES[group] + "：独立汇总项目名称或顺序改变")
                _set(payloads[file], key, _parse(key, cells[2], INTAKE_FILES[group] + " / 独立汇总与余额 / " + cells[2].coordinate))
        roles_sheet = book_handles["gl"]["科目用途对应"]
        if [cell.value for cell in roles_sheet[1]] != ["科目用途", "科目代码"]:
            raise IntakeError("科目用途对应表头改变")
        role_names = {"银行存款": "bank", "实收资本": "capital", "存货": "inventory", "应付账款": "payables"}
        roles = {}
        for cells in roles_sheet.iter_rows(min_row=2):
            if not any(cell.value is not None for cell in cells):
                continue
            if len(cells) != 2 or cells[0].value not in role_names or role_names[cells[0].value] in roles:
                raise IntakeError("科目用途须各登记一次，不得重复或增加用途")
            roles[role_names[cells[0].value]] = _parse("code", cells[1], "科目用途对应 / " + cells[1].coordinate)
        if set(roles) != set(role_names.values()):
            raise IntakeError("科目用途对应缺少必需用途")
        payloads["gl/account_roles.json"]["roles"] = roles
        attachment_sheet = book_handles["evidence"]["原始附件登记"]
        if [cell.value for cell in attachment_sheet[1]] != ["凭据编号", "附件路径", "说明"]:
            raise IntakeError("原始附件登记表头改变")
        attachments = []
        registered = set()
        known_evidence = set()
        def collect(value):
            if isinstance(value, dict):
                for key, item in value.items():
                    if key in {"voucher_id", "evidence_id", "receipt_id", "record_id"} and type(item) is str:
                        known_evidence.add(item)
                    collect(item)
            elif isinstance(value, list):
                for item in value:
                    collect(item)
        collect(payloads)
        for cells in attachment_sheet.iter_rows(min_row=2):
            if not any(cell.value is not None for cell in cells):
                continue
            if len(cells) != 3:
                raise IntakeError("原始附件登记不能增加未知列")
            values = [_parse("text", cell, "原始附件登记 / " + cell.coordinate) for cell in cells]
            evidence_id, path_text, description = values
            if not evidence_id or not path_text:
                raise IntakeError("原始附件登记须填写凭据编号和附件路径")
            if evidence_id not in known_evidence:
                raise IntakeError("附件凭据编号未在本次结构化凭据或支持资料登记中找到：" + evidence_id + "；请先登记对应凭据，再关联附件")
            relative = Path(path_text)
            if relative.is_absolute() or ".." in relative.parts or ":" in path_text or "\\" in path_text:
                raise IntakeError("附件路径请用05目录下的相对路径，子目录用/分隔，不得越界")
            name = ATTACHMENT_DIR + "/" + relative.as_posix()
            if name not in files:
                raise IntakeError("已登记附件不存在：" + name)
            if name in registered:
                raise IntakeError("同一原始附件路径重复登记：" + name)
            registered.add(name)
            attachments.append({"evidence_id": evidence_id, "relative": name, "description": description})
        unregistered = [name for name in files if name.startswith(ATTACHMENT_DIR + "/") and name not in registered]
        if unregistered:
            raise IntakeError("以下附件未登记，不能悄悄忽略：" + "、".join(unregistered))
    finally:
        for book in book_handles.values():
            book.close()
    output.mkdir(parents=True)
    snapshot = output / "input_snapshot"
    inventory = []
    for relative, raw in files.items():
        destination = snapshot / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as stream:
            stream.write(raw)
        inventory.append({"relative": relative, "byte_size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
    converted = output / "converted"
    converted.mkdir()
    batch = openpyxl.Workbook()
    batch.remove(batch.active)
    for _, (title, keys) in MAIN.items():
        sheet = batch.create_sheet(title)
        sheet.append(keys)
        for row in main_rows[title]:
            sheet.append([row.get(key) for key in keys])
    workbook_path = converted / "batch_input.xlsx"
    batch.save(workbook_path)
    batch.close()
    for file, value in payloads.items():
        _json_write(converted / file, value)
    _json_write(output / "input_inventory.json", {"synthetic_only": True, "entity": ENTITY, "files": inventory, "attachments": attachments})
    return {"batch_workbook": str(workbook_path), "task043_input_root": str(converted / "task043_input"),
            "gl_root": str(converted / "gl"), "supplementary_root": str(converted / "supplementary"),
            "snapshot_root": str(snapshot), "input_files": inventory, "attachment_files": attachments}

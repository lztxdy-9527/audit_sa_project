#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""TASK-050：证据链底稿 .xlsx（可点击定位到原始表行单元格）。

命令行：
    python -B scripts/build_excel_workbook.py --index <trace_index.json> --out-dir <新证据根>

只读 TASK-048 已接受的 `trace_index.json`，用项目既有 openpyxl 生成《证据链底稿.xlsx》：
说明 / 问题清单 / 台账明细 / 原始表行 / 凭证 / 图像占位。问题清单与台账明细的金额/凭证号/查看原行
使用 Excel 内部定位语法 `#'Sheet'!Cell` 指向《原始表行》或《台账明细》对应单元格；仅"打开原始工作簿"
一个外部链接。数值只复制不重算（元 = 分/100，分保持整数）。

边界：只读展示既有合成证据；不是批次批准、不是身份认证；`real_approval=null`、
真实独立初判未保存、`next_step_allowed=false`、`ai_enabled=false`；不证明凭证/流水真实，
不构成审计结论；核对结论由审计人员填写。
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
import time
import zipfile
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
TEST_ROOT = ROOT / "data/runtime_initial_judgment_recording_tests"
WORKBOOK_NAME = "证据链底稿.xlsx"
GENERATOR = "scripts/build_excel_workbook.py"
BANNER = "合成数据；不是批次批准；不是审计结论；资料版本以资料接收记录为准。"
USAGE = ("单击带下划线的金额或凭证号可定位到《原始表行》对应单元格；"
         "双击是进入单元格编辑，不会触发链接。")
IMAGE_TEXT = "模拟数据，当前无对应真实凭证图像"
CONFIRM_TEXT = "由审计人员填写"
SHEET_NAMES = ("说明", "问题清单", "台账明细", "原始表行", "凭证", "图像占位")
GL_SHEET_NAMES = ("科目余额表", "记账凭证", "总账", "明细账", "账表核对", "银行调节",
                  "未达账项明细", "核对结果")
ENGAGEMENT_SHEET_NAMES = ("总体", "事项汇总", "期末反查", "拟调整", "执行复核")
BANK_CATEGORY_LABEL = {
    "BANK_RECEIPT_NOT_BOOKED": "银行已收、企业未收",
    "BANK_PAYMENT_NOT_BOOKED": "银行已付、企业未付",
    "BOOK_RECEIPT_NOT_CLEARED": "企业已收、银行未收",
    "BOOK_PAYMENT_NOT_CLEARED": "企业已付、银行未付",
}
BANK_STATUS_LABEL = {
    "RECONCILED": "调节后金额相等，所列未达已解释",
    "RECONCILED_WITH_BOOK_ADJUSTMENTS": "调节后金额相等，企业仍需核实并入账",
    "UNRESOLVED": "存在未解释项目或未调平差额",
    "INCOMPLETE": "资料不完整，不能完成调节",
    "INVALID": "基础资料不一致，调节结果不可依赖",
}
BANK_CLEARING_LABEL = {
    "CLEARED_BY_SUPPLIED_SUBSEQUENT_RECORD": "期后银行流水已结清（所提供证据）",
    "POSTED_BY_SUPPLIED_SUBSEQUENT_RECORD": "期后企业已补记（所提供证据）",
    "OPEN_REQUIRES_POSTING": "企业尚未入账，需核实处理",
    "NOT_SUPPORTED": "未取得充分支持资料",
}
LEDGER_TYPE_LABEL = {"AP": "应付单", "PAYMENT": "付款", "REFUND": "退款",
                     "ALLOCATION": "分摊"}
VOUCHER_TYPE_LABEL = {"INVOICE": "发票", "CONTRACT": "合同",
                      "BANK_RECEIPT": "银行回单", "APPROVAL": "审批单",
                      "GOODS_RECEIPT": "入库单"}
FIELD_LABEL = {
    "ap_id": "应付单编号", "ap_number": "应付单号", "supplier_id": "供应商编号",
    "ap_date": "应付日期", "payable_amount_cents": "应付金额（分）", "currency": "币种",
    "payment_id": "付款编号", "transaction_type": "交易类型",
    "original_payment_id": "原付款编号", "payee_supplier_id": "收款供应商",
    "payment_date": "日期", "amount_cents": "金额（分）",
    "settlement_status": "结算状态", "bank_reference": "银行参考号",
    "allocation_id": "分摊编号", "allocated_amount_cents": "分摊金额（分）",
    "original_allocation_id": "原分摊编号",
}
VOUCHER_FIELD_LABEL = {
    "voucher_id": "凭证编号", "invoice_no": "发票号", "issue_date": "开票日期",
    "seller_supplier_id": "销售方编号", "seller_name": "销售方",
    "buyer_name": "购买方", "amount_cents": "金额（分）", "tax_cents": "税额（分）",
    "total_cents": "价税合计（分）", "currency": "币种", "contract_no": "合同号",
    "sign_date": "签订日期", "counterparty_supplier_id": "对方编号",
    "counterparty_name": "对方", "receipt_no": "回单号", "bank_txn_id": "流水号",
    "txn_date": "回单日期", "direction": "方向", "counterparty_account": "对方账号",
    "approval_no": "审批单号", "approval_date": "审批日期", "payment_id": "付款编号",
    "status": "状态", "gr_no": "入库单号", "accept_date": "验收日期",
}
TXN_LABEL = {"PAY": "付款", "REFUND": "退款", "OUT": "付款", "IN": "收款"}
STATUS_LABEL = {"SETTLED": "已结算", "APPROVED": "已批准", "PENDING": "待结算"}
SEVERITY_LABEL = {"red": "差异", "yellow": "待核查", "green": "已核对"}
KIND_LABEL = {"RULE_FINDING": "待核查线索", "VOUCHER_DIFFERENCE": "凭证差异",
              "VOUCHER_MISSING": "未取得凭证", "BANK_DIFFERENCE": "银行流水差异",
              "BANK_UNMATCHED": "账有实无", "BANK_UNMATCHED_BANK": "实有账无",
              "MULTI_SOURCE": "多来源差异"}
SEVERITY_FILL = {"red": PatternFill("solid", fgColor="FDE8E8"),
                 "yellow": PatternFill("solid", fgColor="FFF8D6"),
                 "green": PatternFill("solid", fgColor="E6FFEC")}
HEADER_FILL = PatternFill("solid", fgColor="F6F8FA")
HIGHLIGHT_FILL = PatternFill("solid", fgColor="FFF2CC")
THIN = Side(style="thin", color="D0D7DE")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
AMOUNT_FONT = Font(bold=True, underline="single", color="1F6FEB")
FORBIDDEN_WORDS = ("JSON", "hash", "SHA", "API", "script", "pipeline", "解析",
                   "字段类型", "字节", "编码", "版本号")


CORE_MODIFIED = re.compile(r"<dcterms:modified[^>]*>[^<]*</dcterms:modified>")


def normalize_workbook(path: Path) -> None:
    """以固定 zip 时间与固定核心属性重写工作簿，保证同输入字节一致。"""
    source = zipfile.ZipFile(path)
    entries = [(info.filename, source.read(info)) for info in source.infolist()]
    source.close()
    target = path.with_suffix(path.suffix + ".tmp")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries:
            if name == "docProps/core.xml":
                replacement = ('<dcterms:modified xsi:type="dcterms:W3CDTF">'
                               '2026-10-17T00:00:00Z</dcterms:modified>')
                data = CORE_MODIFIED.sub(replacement,
                                         data.decode("utf-8")).encode("utf-8")
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            archive.writestr(info, data)
    for attempt in range(20):
        try:
            if path.exists():
                path.unlink()
            target.rename(path)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.2)


class WorkbookError(Exception):
    def __init__(self, kind, message, field=None):
        super().__init__(message)
        self.kind = kind
        self.field = field


def read_json(path: Path):
    return json.loads(path.read_bytes())


def load_index(path: Path) -> dict:
    if not path.is_file():
        raise WorkbookError("usage", "索引不存在：%s" % path)
    try:
        index = read_json(path)
    except ValueError as exc:
        raise WorkbookError("content", "索引不是合法内容：%s" % exc, field="trace_index.json")
    for key in ("cases", "ledger", "vouchers", "source_rows", "meta"):
        if key not in index:
            raise WorkbookError("content", "索引缺少必需部分：%s" % key,
                                field="trace_index.%s" % key)
    return index


def validate(index):
    ledger = {(row.get("ledger_type"), row.get("ledger_id")): row for row in index["ledger"]}
    vouchers = {row.get("voucher_id"): row for row in index["vouchers"]}
    sources = {(row.get("sheet"), row.get("excel_row")): row for row in index["source_rows"]}
    for case in index["cases"]:
        case_id = case.get("case_id")
        for ref in case.get("ledger_refs") or []:
            if (ref.get("ledger_type"), ref.get("ledger_id")) not in ledger:
                raise WorkbookError("content", "事项的账务引用无法展开：%s %s=%s"
                                    % (case_id, ref.get("ledger_type"), ref.get("ledger_id")),
                                    field="%s.ledger_refs.ledger_id=%s"
                                          % (case_id, ref.get("ledger_id")))
        for ref in case.get("voucher_refs") or []:
            if ref.get("voucher_id") and ref["voucher_id"] not in vouchers:
                raise WorkbookError("content", "事项的凭证引用无法展开：%s %s"
                                    % (case_id, ref["voucher_id"]),
                                    field="%s.voucher_refs.voucher_id=%s"
                                          % (case_id, ref["voucher_id"]))
        for ref in case.get("source_refs") or []:
            if (ref.get("sheet"), ref.get("excel_row")) not in sources:
                raise WorkbookError("content", "事项的原始表行无法展开：%s %s!%s"
                                    % (case_id, ref.get("sheet"), ref.get("excel_row")),
                                    field="%s.source_refs.sheet=%s"
                                          % (case_id, ref.get("sheet")))
    return ledger, vouchers, sources


def find_source_row(row, sources):
    sheet = (row.get("source") or {}).get("sheet")
    ledger_type = row.get("ledger_type")
    target = row.get("ledger_id")
    id_column = {"AP": "A", "PAYMENT": "A", "REFUND": "A", "ALLOCATION": "A"}.get(ledger_type)
    primary, fallback = [], []
    for key in sorted(sources):
        if key[0] != sheet or key[1] is None:
            continue
        cells = sources[key].get("cells") or {}
        if id_column and id_column in cells:
            value = cells[id_column].get("standard_value")
            if value is None:
                value = cells[id_column].get("raw_value")
            if str(value) == str(target):
                primary.append(sources[key])
                continue
        for cell in cells.values():
            if str(cell.get("standard_value")) == str(target) \
                    or str(cell.get("raw_value")) == str(target):
                fallback.append(sources[key])
                break
    if len(primary) == 1:
        return primary[0]
    if not primary and len(fallback) == 1:
        return fallback[0]
    return None


def style_header(ws, row=1):
    for cell in ws[row]:
        cell.font = Font(bold=True)
        cell.fill = HEADER_FILL
        cell.border = BORDER
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"


def style_body(ws, width=None):
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.border = BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    if width:
        for index, value in enumerate(width, start=1):
            ws.column_dimensions[get_column_letter(index)].width = value


def value_text(field, value):
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if field.endswith("_cents") and type(value) is int:
        return "%d 分（%.2f 元）" % (value, value / 100.0)
    if field in ("direction", "transaction_type"):
        return TXN_LABEL.get(str(value), str(value))
    if field in ("settlement_status", "status"):
        return STATUS_LABEL.get(str(value), str(value))
    return str(value)


def set_hyperlink(cell, target):
    cell.hyperlink = target
    cell.font = AMOUNT_FONT


def build_original_sheet(wb, sources, involved):
    ws = wb.create_sheet("原始表行")
    max_index = 1
    for row in sources.values():
        for column in (row.get("cells") or {}):
            if len(column) == 1:
                max_index = max(max_index, ord(column) - ord("A") + 1)
    letters = [get_column_letter(index) for index in range(1, max_index + 1)]
    header = ["工作表", "行号"] + letters + ["状态"]
    ws.append(header)
    style_header(ws)
    involved_rows = {(sheet, excel_row) for (sheet, excel_row, _column) in involved}
    row_map = {}
    for position, key in enumerate(sorted(sources), start=2):
        row = sources[key]
        values = [row.get("sheet"), row.get("excel_row")]
        cells = row.get("cells") or {}
        for index, letter in enumerate(letters, start=3):
            cell = cells.get(letter) or {}
            values.append(cell.get("raw_value"))
        values.append("已涉及" if (row.get("sheet"), row.get("excel_row")) in involved_rows
                     else "未涉及")
        ws.append(values)
        row_map[(row.get("sheet"), row.get("excel_row"))] = position
    for (sheet, excel_row, column) in involved:
        position = row_map.get((sheet, excel_row))
        if position is None or column not in letters:
            continue
        ws.cell(row=position, column=letters.index(column) + 3).fill = HIGHLIGHT_FILL
    style_body(ws, [14, 7] + [12] * len(letters) + [10])
    ws.auto_filter.ref = ("A1:%s%d" % (get_column_letter(ws.max_column), ws.max_row))
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    return ws, row_map, letters


def target_address(sheet, excel_row, column, row_map, letters):
    position = row_map.get((sheet, excel_row))
    if position is None or column not in letters:
        return None
    column_index = letters.index(column) + 3
    return "'原始表行'!%s%d" % (get_column_letter(column_index), position)




def gl_accounts(gl):
    return {item.get("code"): item for item in
            (gl.get("chart_of_accounts") or {}).get("accounts") or []}


def gl_amount(ws, row, cents_columns, yuan_columns):
    for column in cents_columns:
        ws.cell(row=row, column=column).number_format = '#,##0'
    for column in yuan_columns:
        ws.cell(row=row, column=column).number_format = '#,##0.00'


def bank_text_append(ws, values):
    """复制呈现文本；外部资料的等号开头文本不能成为工作簿公式。"""
    ws.append(values)
    for cell in ws[ws.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"


def fit_bank_text_rows(ws, widths, first_row=2, minimum=24):
    """为新的长文本清单保留可读行高，不压缩字号。"""
    for row in ws.iter_rows(min_row=first_row):
        lines = 1
        for position, cell in enumerate(row):
            if not isinstance(cell.value, str):
                continue
            width = max(8, int(widths[position] - 2)) if position < len(widths) else 16
            count = 0
            for paragraph in cell.value.splitlines() or [""]:
                units = sum(2 if ord(character) > 255 else 1 for character in paragraph)
                count += max(1, (units + width - 1) // width)
            lines = max(lines, count)
        ws.row_dimensions[row[0].row].height = min(409, max(minimum, lines * 16 + 6))


def bank_evidence_text(item):
    parts = []
    if item.get("source_file"):
        parts.append("%s，交易清单第 %s 条" % (item.get("source_file"),
                                             item.get("source_row", "—")))
    if item.get("support_item_id"):
        parts.append("解释记录：%s" % item["support_item_id"])
    if item.get("evidence_refs"):
        parts.append("凭据：%s" % "、".join(str(value) for value in item["evidence_refs"]))
    for evidence in item.get("evidence_details") or []:
        parts.append("期后记录：%s / %s / %s / %s" % (
            evidence.get("date") or "—", evidence.get("reference") or "—",
            TXN_LABEL.get(evidence.get("direction"), evidence.get("direction") or "—"),
            value_text("amount_cents", evidence.get("amount_cents"))))
    return "；".join(parts) or "未提供支持资料"


def build_bank_sheets(wb, gl):
    bank = wb.create_sheet("银行调节")
    detail = wb.create_sheet("未达账项明细")
    bank_check = next((item for item in gl.get("checks") or []
                       if item.get("id") == "bank_reconcile"), {})
    report = bank_check.get("reconciliation")
    bank_text_append(bank, ["银行余额调节表"])
    bank.merge_cells("A1:F1")
    bank["A1"].font = Font(size=16, bold=True)
    bank_text_append(bank, [BANNER])
    bank.merge_cells("A2:F2")
    bank["A2"].font = Font(color="B71C1C")
    bank.row_dimensions[2].height = 32
    detail_headers = ["事项编号", "候选分类", "金额（分）", "金额（元）", "原始日期",
                      "原始参考号", "纳入调节", "期后结清状态", "期后日期", "账龄（天）",
                      "长期未清提示", "来源及支持资料", "需核实处理", "未解释原因"]
    bank_text_append(detail, detail_headers)
    style_header(detail)
    if type(report) is not dict:
        bank_text_append(bank, ["未执行", "没有四类未达与正式两栏调节结果，不能按零未达列示。"])
        bank.merge_cells("B3:F3")
        bank.row_dimensions[3].height = 34
        bank_text_append(bank, ["企业日记账期末余额",
                               (gl.get("bank_journal") or {}).get("closing_balance_cents")])
        bank_text_append(bank, ["银行对账单期末余额",
                               (gl.get("bank_statement") or {}).get("closing_balance_cents")])
        bank_text_append(bank, ["上述金额单位", "分；未完成调节，需取得同账户、同币种、同截至日资料。"])
        bank.merge_cells("B6:F6")
        bank_text_append(detail, ["未执行", "此报告没有逐项未达账项支持资料"])
    else:
        book = report.get("book_side") or {}
        statement = report.get("bank_side") or {}
        bank_text_append(bank, ["账户", report.get("account"), "截至日", report.get("cutoff_date"),
                               "币种", report.get("currency")])
        bank_text_append(bank, ["结果", BANK_STATUS_LABEL.get(report.get("status"), "未取得有效调节状态")])
        bank.merge_cells("B4:F4")
        bank.row_dimensions[4].height = 30
        bank_text_append(bank, ["编制口径", "仅有来源和支持资料的项目纳入调节；未解释差异不能用平衡数填补。"])
        bank.merge_cells("B5:F5")
        bank.row_dimensions[5].height = 30
        bank_text_append(bank, ["企业银行日记账调节项目", "金额（分）", "金额（元）",
                               "银行对账单调节项目", "金额（分）", "金额（元）"])
        style_header(bank, 6)
        rows = [
            ("企业日记账期末余额", book.get("closing_balance_cents"),
             "银行对账单期末余额", statement.get("closing_balance_cents")),
            ("加：银行已收、企业未收", book.get("additions_cents"),
             "加：企业已收、银行未收", statement.get("additions_cents")),
            ("减：银行已付、企业未付", book.get("deductions_cents"),
             "减：企业已付、银行未付", statement.get("deductions_cents")),
            ("企业侧调节后余额", book.get("adjusted_balance_cents"),
             "银行侧调节后余额", statement.get("adjusted_balance_cents")),
        ]
        for left, left_cents, right, right_cents in rows:
            bank_text_append(bank, [left, left_cents,
                                   round(left_cents / 100.0, 2) if type(left_cents) is int else None,
                                   right, right_cents,
                                   round(right_cents / 100.0, 2) if type(right_cents) is int else None])
            gl_amount(bank, bank.max_row, [2, 5], [3, 6])
        for cell in bank[10]:
            cell.font = Font(bold=True)
            cell.fill = HEADER_FILL
        raw_difference = (book["closing_balance_cents"] - statement["closing_balance_cents"]
                          if type(book.get("closing_balance_cents")) is int
                          and type(statement.get("closing_balance_cents")) is int else None)
        for label, amount in (("原始期末差额（企业 − 银行）", raw_difference),
                              ("调节后差额（企业 − 银行）", report.get("residual_cents"))):
            bank_text_append(bank, [label, amount,
                                   round(amount / 100.0, 2) if type(amount) is int else None])
            gl_amount(bank, bank.max_row, [2], [3])
        yes_no = lambda value: "是" if value is True else "否" if value is False else "未判定"
        bank_text_append(bank, ["金额是否调平", yes_no(report.get("arithmetic_balanced")), None,
                               "差异是否完整解释", yes_no(report.get("fully_explained"))])
        bank_text_append(bank, ["企业是否仍需核实入账", yes_no(report.get("book_adjustment_required"))])
        bank_text_append(bank, ["人工结论", CONFIRM_TEXT])
        bank_text_append(bank, ["明细及待办", "查看未达账项明细"])
        set_hyperlink(bank["B16"], "#'未达账项明细'!A1")
        bank_text_append(bank, ["后续程序", "调节表不修改账簿。银行侧未入账应核实性质、期间并追查补记；企业侧时间差应追查期后流水和长期未清。"])
        bank.merge_cells("B17:F17")
        bank.row_dimensions[17].height = 54
        bank_text_append(bank, ["审计限制", "调后相等不等于审计通过。仍需按项目情况核实对账单来源、函证、受限资金和截止等事项。"])
        bank.merge_cells("B18:F18")
        bank.row_dimensions[18].height = 42
        for note in report.get("notes") or []:
            bank_text_append(bank, ["编制说明", str(note)])
            bank.merge_cells(start_row=bank.max_row, start_column=2,
                             end_row=bank.max_row, end_column=6)
            bank.row_dimensions[bank.max_row].height = 38
        unresolved = {item.get("item_id"): item.get("reason")
                      for item in report.get("unresolved_items") or []}
        for item in report.get("items") or []:
            category = BANK_CATEGORY_LABEL.get(item.get("category"), "未分类")
            bank_text_append(detail, [
                item.get("item_id"), category, item.get("amount_cents"),
                round(item["amount_cents"] / 100.0, 2) if type(item.get("amount_cents")) is int else None,
                item.get("date"), item.get("reference"), yes_no(item.get("supported")),
                BANK_CLEARING_LABEL.get(item.get("clearing_status"), item.get("clearing_status") or "未说明"),
                item.get("clearing_date"), item.get("age_days"),
                "长期未清，需追查" if item.get("aging_flag") else None,
                bank_evidence_text(item), item.get("action") or "取得资料后人工核实",
                unresolved.get(item.get("item_id"))])
            gl_amount(detail, detail.max_row, [3], [4])
            detail.row_dimensions[detail.max_row].height = 70
            if item.get("supported") is not True or item.get("aging_flag"):
                for cell in detail[detail.max_row]:
                    cell.fill = PatternFill("solid", fgColor="FFF8D6")
        for exception in report.get("exceptions") or []:
            if type(exception) is dict:
                description = exception.get("message") or exception.get("code") or "基础资料异常"
                if "expected" in exception:
                    description += "；应为：%s" % exception["expected"]
                if "actual" in exception:
                    description += "；实为：%s" % exception["actual"]
                bank_text_append(detail, ["基础资料异常", None, None, None, None,
                                         exception.get("reference"), "否", None, None, None,
                                         None, None, "核实基础资料后重新编制", description])
            else:
                bank_text_append(detail, ["基础资料异常", None, None, None, None, None,
                                         "否", None, None, None, None, None, None, str(exception)])
        if not report.get("items") and not report.get("exceptions"):
            bank_text_append(detail, ["本次未列示未达候选事项", None, None, None, None,
                                     None, None, None, None, None, None, None,
                                     "仍需完成取证与人工审阅"])
        schedule = report.get("management_schedule") or {}
        progress = report.get("evidence_progress") or {}
        bank_text_append(bank, ["三层金额口径", "管理层列示状态：%s；未核验不等于虚假。" %
                               (schedule.get("status") or "未提供")])
        bank_text_append(bank, ["未达分类", "列示金额（分）", "本次支持（分）", "尚未核验（分）", "候选金额（分）"])
        style_header(bank, bank.max_row)
        for code, label in BANK_CATEGORY_LABEL.items():
            claimed = ((schedule.get("category_totals") or {}).get(code) or {}).get("claimed_cents")
            values = (progress.get("category_totals") or {}).get(code) or {}
            bank_text_append(bank, [label, claimed, values.get("supported_cents"),
                                   values.get("unverified_cents"), values.get("candidate_cents")])
            gl_amount(bank, bank.max_row, [2, 3, 4, 5], [])
        bank_text_append(bank, ["三层说明", progress.get("note") or "上方有效调节只用本次支持金额；无声明不冒称已列示。"])
        opening = report.get("opening_followup") or {}
        bank_text_append(bank, ["前期未达只读台账", opening.get("status") or "NOT_PROVIDED"])
        for label, field in (("期初未达（分）", "opening_cents"), ("本期记录中清算（分）", "current_cleared_cents"),
                             ("撤销待复核（分，期末未清子集）", "cancellation_review_cents"),
                             ("期末未清（分）", "closing_outstanding_cents")):
            bank_text_append(bank, [label, opening.get(field)])
            gl_amount(bank, bank.max_row, [2], [])
        bank_text_append(bank, ["前期台账边界", opening.get("note") or
            "前期台账未并入本期原始记录或有效调节；未提供时不能称为零。撤销待复核不自动扣除。"])
        for item in opening.get("items") or []:
            amount = item.get("amount_cents")
            bank_text_append(detail, ["前期：%s" % item.get("item_id"), "独立跟进，不计入本期有效调节", amount,
                round(amount / 100.0, 2) if type(amount) is int else None,
                item.get("date"), item.get("reference"), "否（前期独立台账）", item.get("status"),
                item.get("clearing_date"), item.get("age_days"), None, bank_evidence_text(item),
                "撤销待复核为未清子集，不自动扣除或关闭",
                json.dumps({"current_clearing": item.get("current_clearing"),
                            "cancellation_review": item.get("cancellation_review")}, ensure_ascii=False)])
            gl_amount(detail, detail.max_row, [3], [4])
        for exception in opening.get("exceptions") or []:
            bank_text_append(detail, ["前期台账异常", None, None, None, None, None, "否", None, None,
                                     None, None, None, "独立核实前期资料", json.dumps(exception, ensure_ascii=False)])
    style_body(bank, [30, 18, 18, 30, 18, 18])
    for row in range(6, min(bank.max_row, 10) + 1):
        bank.row_dimensions[row].height = max(bank.row_dimensions[row].height or 0, 32)
    bank.freeze_panes = "B7"
    bank.sheet_view.showGridLines = False
    bank.page_setup.orientation = "landscape"
    bank.page_setup.paperSize = bank.PAPERSIZE_A4
    bank.page_setup.fitToWidth = 1
    bank.sheet_properties.pageSetUpPr.fitToPage = True
    bank.print_area = "A1:F%d" % bank.max_row
    detail_widths = [22, 24, 16, 16, 14, 22, 12, 30, 14, 12, 22, 64, 56, 52]
    style_body(detail, detail_widths)
    fit_bank_text_rows(detail, detail_widths, minimum=64)
    detail.freeze_panes = "C2"
    detail.auto_filter.ref = "A1:N%d" % detail.max_row
    detail.sheet_view.showGridLines = False
    detail.print_title_rows = "1:1"
    detail.page_setup.orientation = "landscape"
    detail.page_setup.paperSize = detail.PAPERSIZE_A3
    detail.page_setup.fitToWidth = 1
    detail.sheet_properties.pageSetUpPr.fitToPage = True


def build_audit_worklist_sheet(wb, worklist):
    sheet = wb.create_sheet("审计跟进")
    headers = ["待办编号", "事项", "已观察事实", "关注认定", "涉及金额（分）",
               "涉及金额（元）", "金额说明", "应取得资料", "下一步程序（尚未执行）",
               "来源定位", "状态", "人工判断"]
    bank_text_append(sheet, headers)
    style_header(sheet)
    for item in worklist.get("items") or []:
        amount = item.get("amount_cents")
        sources = []
        for source in item.get("source_refs") or []:
            sources.append("%s / %s%s" % (
                source.get("document") or "本次报告", source.get("path") or "—",
                (" / " + str(source["reference"])) if source.get("reference") else ""))
        bank_text_append(sheet, [
            item.get("id"), item.get("title"), item.get("observed_fact"),
            "、".join(str(value) for value in item.get("assertion_focus") or []),
            amount if type(amount) is int else None,
            round(amount / 100.0, 2) if type(amount) is int else None,
            "金额未确定，不能视为零" if type(amount) is not int else "待核查事项金额，不是损失认定",
            "；".join(str(value) for value in item.get("evidence_requested") or []),
            "；".join(str(value) for value in item.get("next_procedures") or []),
            "；".join(sources), "待人工审阅", CONFIRM_TEXT])
        gl_amount(sheet, sheet.max_row, [5], [6])
        sheet.row_dimensions[sheet.max_row].height = 96
    widths = [18, 28, 56, 26, 16, 16, 28, 60, 70, 56, 18, 26]
    style_body(sheet, widths)
    fit_bank_text_rows(sheet, widths, minimum=80)
    sheet.freeze_panes = "C2"
    sheet.auto_filter.ref = "A1:L%d" % sheet.max_row
    sheet.sheet_view.showGridLines = False
    sheet.print_title_rows = "1:1"
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A3
    sheet.page_setup.fitToWidth = 1
    sheet.sheet_properties.pageSetUpPr.fitToPage = True


def engagement_cell(value):
    if type(value) in (dict, list):
        return json.dumps(value, ensure_ascii=False)
    return value


def engagement_sheet(wb, name, headers, rows, widths):
    ws = wb.create_sheet(name)
    bank_text_append(ws, headers)
    style_header(ws)
    for row in rows:
        bank_text_append(ws, [engagement_cell(value) for value in row])
    style_body(ws, widths)
    fit_bank_text_rows(ws, widths, minimum=48)
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = "A1:%s%d" % (get_column_letter(ws.max_column), ws.max_row)
    ws.sheet_view.showGridLines = False
    ws.print_title_rows = "1:1"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A3
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    return ws


def build_engagement_sheets(wb, engagement):
    population = engagement.get("population") or {}
    coverage = engagement.get("coverage") or {}
    controls = population.get("independent_controls") or {}
    scope = engagement.get("judgment_scope") or {}
    rows = [["本次范围", population.get("scope"), None, None, None, population.get("status")]]
    for name, counts in (population.get("counts") or {}).items():
        rows.append(["总体笔数", name, counts.get("source_rows"), counts.get("imported_rows"),
                     counts.get("rejected_rows"), "覆盖仅限已提供资料"])
    for field, amount in (population.get("control_totals") or {}).items():
        rows.append(["金额控制（分）", field, amount, None, None, "各口径分别列示，不相加"])
    rows.append(["独立总体控制", controls.get("source_refs"), None, None, None, controls.get("status")])
    for comparison in controls.get("comparisons") or []:
        rows.append(["独立控制比较", comparison.get("field"), None, comparison.get("expected"),
                     comparison.get("observed"), comparison.get("matched")])
    rows += [["选择口径", population.get("selection"), None, None, None, None],
             ["排除项", population.get("exclusions"), None, None, None, None],
             ["限制", population.get("limits"), None, None, None, "无独立控制不表示总体已核完整"],
             ["原初判覆盖", scope.get("covered"), None, None, None, "只覆盖当时事实包"],
             ["原初判不覆盖", scope.get("not_covered"), None, None, None, scope.get("note")],
             ["复核记录边界", "演示复核记录仅验证保存恢复，不能记为已执行真实审计程序。", None, None, None,
              "真实批次批准、真实初判及AI状态不变"]]
    rows += [["机器处理覆盖", coverage.get("provided_population_processed"), None, None, None,
              coverage.get("selection_method")],
             ["实际实质性程序", coverage.get("actual_substantive_procedures_performed"), None, None, None,
              "未知保持空白；机器全量处理不代表已逐笔实施审计程序。"],
             ["审计结论", coverage.get("audit_conclusion"), None, None, None, coverage.get("limits")]]
    engagement_sheet(wb, "总体", ["分类", "范围／项目", "来源行数／金额分", "导入行数／独立预期",
                     "拒绝行数／本次观察", "状态／说明"], rows, [24, 58, 24, 30, 30, 62])
    rows = []
    for issue in engagement.get("issues") or []:
        amounts = issue.get("amounts") or {}
        rows.append([issue.get("issue_id"), issue.get("title"), issue.get("ledger_refs"),
            issue.get("finding_refs"), issue.get("followup_ids"), amounts.get("payable_cents"),
            amounts.get("payments_net_cents"), amounts.get("allocations_net_cents"),
            amounts.get("bank_period_pay_cents"), amounts.get("bank_period_refund_cents"),
            amounts.get("bank_period_net_pay_cents"), amounts.get("bank_pending_items"),
            amounts.get("rule_overpayment_cents"), amounts.get("ap_debit_balance_cents"),
            issue.get("review_status"), issue.get("evidence_refs"), issue.get("pending_actions"),
            "同业务多发现；金额按列口径解释，不相加称损失。未知金额保持空白。"])
    issues = engagement_sheet(wb, "事项汇总", ["事项编号", "业务事项", "业务引用", "发现引用", "跟进编号",
        "应付（分）", "主表净付（分）", "分摊净付（分）", "本期银行付款（分）", "本期银行收回（分）",
        "本期银行净付（分）", "逐笔待清算（不与其他列相加）", "规则超额线索（分）", "应付借方待核（分）",
        "复核状态", "证据引用", "待执行程序", "金额口径限制"], rows,
        [24, 40, 40, 34, 34, 18, 18, 18, 20, 20, 20, 60, 22, 22, 24, 60, 62, 60])
    for row in range(2, issues.max_row + 1):
        gl_amount(issues, row, [6, 7, 8, 9, 10, 11, 13, 14], [])
    period = engagement.get("period_end") or {}
    rows = [[item.get("item_id"), item.get("classification"), item.get("observed_fact"),
             item.get("ap_id"), item.get("amount_cents"), item.get("receipt_refs"), item.get("payment_refs"),
             item.get("evidence_refs"), item.get("procedures_pending"), item.get("human_assessment"),
             "候选反查，不是已证明漏记；期末完整性和截止由人类判断。"]
            for item in period.get("items") or []]
    rows.append(["范围与限制", period.get("status"), period.get("limits"), None, None,
                 None, None, None, None, None, "截至日：%s" % period.get("cutoff_date")])
    engagement_sheet(wb, "期末反查", ["候选编号", "分类", "观察事实", "应付编号", "金额（分）", "收货引用",
        "付款引用", "证据引用", "待执行程序", "人类判断", "边界"], rows,
        [24, 28, 64, 20, 18, 42, 42, 58, 64, 34, 64])
    adjustments = engagement.get("adjustments") or {}
    rows = [[item.get("adjustment_id"), item.get("issue_id"), item.get("source_refs"), item.get("amount_cents"),
             item.get("counter_account"), item.get("human_assessment"), item.get("posting_evidence"),
             item.get("status"), "候选，不自动决定科目、分类或入账；未知保持空白。"]
            for item in adjustments.get("items") or []]
    rows.append(["整体状态", None, None, None, None, None, None, adjustments.get("status"),
                 "已入账数量：%s；程序未自动修改账簿。" % adjustments.get("posted_count")])
    engagement_sheet(wb, "拟调整", ["候选编号", "事项编号", "来源", "金额（分）", "对方科目（人工待定）",
        "人类判断", "入账证据", "状态", "限制"], rows, [24, 24, 64, 20, 34, 44, 54, 34, 66])
    reviews = engagement.get("reviews") or {}
    rows = [["登记状态", None, engagement.get("materials_fingerprint"), None, None, None, None,
             reviews.get("status"), None, reviews.get("note")],
            ["已登记复核记录数", len(reviews.get("records") or []), None, None, None, None, None,
             "演示复核记录仅验证保存恢复，不能记为已执行真实审计程序。", None,
             "procedures_performed非空不自动成为已执行真实审计程序；原初判与真实批准不变。"]]
    for record in reviews.get("records") or []:
        submission = record.get("submission") or record.get("record") or record
        if type(submission) is not dict:
            submission = {}
        rows.append(["已登记记录", submission.get("issue_id"), submission.get("materials_fingerprint"),
            submission.get("reviewer_id"), submission.get("reviewed_at_raw"),
            submission.get("procedures_performed"), submission.get("evidence_refs"),
            submission.get("assessment"), record.get("registered_at") or record.get("registered_at_utc"), record])
    for rejected in reviews.get("rejected") or []:
        rows.append(["拒绝登记", None, None, None, None, None, None, "未成为有效复核", None, rejected])
    rows.append(["原初判范围", None, None, None, None, None, None,
                 "原初判只覆盖当时事实包；不覆盖后续GL、银行调节、期末反查或新增材料。", None, scope])
    engagement_sheet(wb, "执行复核", ["记录类别", "事项编号／数量", "材料指纹", "本人声明身份", "本人决定日期原文",
        "本人声明的实际程序", "本人证据引用", "本人判断／状态", "技术登记时间（另列）", "来源及完整原文"], rows,
        [26, 28, 70, 32, 36, 66, 60, 70, 36, 90])
    return list(ENGAGEMENT_SHEET_NAMES)


def build_gl_sheets(wb, gl):
    accounts = gl_accounts(gl)
    role_document = gl.get("account_roles") or {}
    roles = role_document.get("roles") or {}
    payables = gl.get("payables_analysis") or {}
    trial = gl.get("trial_balance") or {}
    trial_rows = []
    trial_sheet = wb.create_sheet("科目余额表")
    trial_sheet.append(["科目编码", "科目名称", "类型", "期初借（分）", "期初贷（分）",
                        "本期借（分）", "本期贷（分）", "期末借（分）", "期末贷（分）",
                        "期末方向"])
    style_header(trial_sheet)
    for row in trial.get("rows") or []:
        code = row.get("account")
        info = accounts.get(code) or {}
        direction = "借" if row.get("closing_debit") else "贷"
        trial_sheet.append([code, info.get("name"), info.get("type"),
                            row.get("opening_debit"), row.get("opening_credit"),
                            row.get("debit_cents"), row.get("credit_cents"),
                            row.get("closing_debit"), row.get("closing_credit"),
                            direction])
        gl_amount(trial_sheet, trial_sheet.max_row, [4, 5, 6, 7, 8, 9], [])
        if code == roles.get("payables") and row.get("closing_debit"):
            for cell in trial_sheet[trial_sheet.max_row]:
                cell.fill = PatternFill("solid", fgColor="FFF8D6")
    totals = trial.get("totals") or {}
    trial_sheet.append(["合计", None, None, totals.get("opening_debit"),
                        totals.get("opening_credit"), totals.get("debit_cents"),
                        totals.get("credit_cents"), totals.get("closing_debit"),
                        totals.get("closing_credit"), None])
    gl_amount(trial_sheet, trial_sheet.max_row, [4, 5, 6, 7, 8, 9], [])
    style_body(trial_sheet, [10, 16, 10, 12, 12, 12, 12, 12, 12, 8])
    trial_sheet.freeze_panes = "A2"
    trial_sheet.auto_filter.ref = ("A1:%s%d" % (get_column_letter(trial_sheet.max_column),
                                               trial_sheet.max_row))
    trial_sheet.sheet_view.showGridLines = False
    trial_rows = {row.get("account"): row for row in trial.get("rows") or []}

    journal = wb.create_sheet("记账凭证")
    journal.append(["凭证号", "日期", "摘要", "行", "科目编码", "科目名称", "借方（分）",
                    "借方（元）", "贷方（分）", "贷方（元）", "附件", "关联账务"])
    style_header(journal)
    for entry in gl.get("journal_entries") or []:
        for index, line in enumerate(entry.get("lines") or [], start=1):
            code = line.get("account")
            info = accounts.get(code) or {}
            journal.append([entry.get("entry_id"), entry.get("date"),
                            entry.get("summary"), index, code, info.get("name"),
                            line.get("debit_cents"),
                            round(line.get("debit_cents", 0) / 100.0, 2),
                            line.get("credit_cents"),
                            round(line.get("credit_cents", 0) / 100.0, 2),
                            "、".join(entry.get("attachments") or []),
                            "、".join(ref.get("ledger_id") for ref in
                                     entry.get("ledger_refs") or [])])
            gl_amount(journal, journal.max_row, [7, 9], [8, 10])
    style_body(journal, [10, 11, 24, 5, 9, 14, 12, 12, 12, 12, 26, 12])
    journal.freeze_panes = "A2"
    journal.auto_filter.ref = ("A1:%s%d" % (get_column_letter(journal.max_column),
                                            journal.max_row))
    journal.sheet_view.showGridLines = False

    general = wb.create_sheet("总账")
    general.append(["科目编码", "科目名称", "本期借（分）", "本期贷（分）", "期末借（分）",
                    "期末贷（分）", "期末方向"])
    style_header(general)
    for row in (gl.get("ledger_general") or {}).get("accounts") or []:
        code = row.get("account")
        general.append([code, (accounts.get(code) or {}).get("name"),
                        row.get("debit_cents"), row.get("credit_cents"),
                        row.get("closing_debit"), row.get("closing_credit"),
                        "借" if row.get("closing_debit") else "贷"])
        gl_amount(general, general.max_row, [3, 4, 5, 6], [])
    style_body(general, [10, 16, 12, 12, 12, 12, 8])
    general.freeze_panes = "A2"
    general.auto_filter.ref = ("A1:%s%d" % (get_column_letter(general.max_column),
                                            general.max_row))
    general.sheet_view.showGridLines = False

    subsidiary = wb.create_sheet("明细账")
    subsidiary.append(["明细名称", "科目", "对象", "日期", "凭证号", "借方（分）",
                       "贷方（分）", "余额方向", "余额（分）"])
    style_header(subsidiary)
    for item in (gl.get("ledger_subsidiary") or {}).get("subsidiaries") or []:
        for row in item.get("entries") or []:
            direction = "借" if row.get("balance_debit") else "贷"
            amount = row.get("balance_debit") or row.get("balance_credit")
            subsidiary.append([item.get("name"), item.get("account"),
                               item.get("object"), row.get("date"),
                               row.get("entry_id"), row.get("debit_cents"),
                               row.get("credit_cents"), direction, amount])
            gl_amount(subsidiary, subsidiary.max_row, [6, 7, 9], [])
    style_body(subsidiary, [22, 9, 10, 11, 10, 12, 12, 8, 12])
    subsidiary.freeze_panes = "A2"
    subsidiary.auto_filter.ref = ("A1:%s%d" % (get_column_letter(subsidiary.max_column),
                                               subsidiary.max_row))
    subsidiary.sheet_view.showGridLines = False

    report_sheet = wb.create_sheet("账表核对")
    report_sheet.append(["报表项目", "科目余额表（分）", "报表金额（分）", "差异（分）", "说明"])
    style_header(report_sheet)
    sheet = gl.get("balance_sheet") or {}
    def signed(code):
        row = trial_rows.get(code)
        if type(row) is not dict or type(row.get("closing_debit")) is not int \
                or type(row.get("closing_credit")) is not int:
            return None
        return row["closing_debit"] - row["closing_credit"]
    capital = signed(roles.get("capital"))
    mapping = [("货币资金", roles.get("bank"), signed(roles.get("bank"))),
               ("存货", roles.get("inventory"), signed(roles.get("inventory"))),
               ("预付账款", roles.get("payables"), payables.get("debit_candidate_cents")),
               ("应付账款", roles.get("payables"), payables.get("credit_candidate_cents")),
               ("实收资本", roles.get("capital"), max(0, -capital) if type(capital) is int else None)]
    actual = {}
    for group in ("assets", "liabilities", "equity"):
        for item in sheet.get(group) or []:
            actual[item.get("item")] = item.get("amount_cents")
    for item, source, value in mapping:
        reported = actual.get(item)
        diff = value - reported if type(reported) is int and type(value) is int else None
        report_sheet.append([item, value, reported, diff,
                             "应付借方候选，分类待人类核实，未自动重分类" if item == "预付账款"
                             else "科目角色映射：%s；来源：%s" % (source or "未提供", role_document.get("source") or "未提供")])
        gl_amount(report_sheet, report_sheet.max_row, [2, 3, 4], [])
    assets = sum(item.get("amount_cents", 0) for item in sheet.get("assets") or [])
    other = sum(item.get("amount_cents", 0) for item in sheet.get("liabilities") or []) + \
        sum(item.get("amount_cents", 0) for item in sheet.get("equity") or [])
    report_sheet.append(["资产合计", sheet.get("total_assets_cents"), assets,
                         (sheet.get("total_assets_cents") or 0) - assets, None])
    report_sheet.append(["负债 + 权益合计", sheet.get("total_liabilities_equity_cents"),
                         other, (sheet.get("total_liabilities_equity_cents") or 0) - other,
                         "金额平衡，仍需审阅列报" if assets == other else "资产与负债权益不平衡"])
    gl_amount(report_sheet, report_sheet.max_row - 1, [2, 3, 4], [])
    gl_amount(report_sheet, report_sheet.max_row, [2, 3, 4], [])
    bank_text_append(report_sheet, ["映射依据", None, None, None, role_document.get("mapping_basis")])
    bank_text_append(report_sheet, ["结算对象余额（不互抵）", None, None, None,
                                    "借方不直接认定预付或损失；先查业务性质与对方明细。"])
    for item in payables.get("settlement_units") or []:
        bank_text_append(report_sheet, [item.get("settlement_unit"), item.get("closing_debit_cents"),
            item.get("closing_credit_cents"), None,
            "来源：%s；分类待核：%s；%s" % (item.get("source_name"), item.get("classification_pending"), item.get("action"))])
        gl_amount(report_sheet, report_sheet.max_row, [2, 3], [])
    style_body(report_sheet, [16, 16, 14, 10, 26])
    report_sheet.freeze_panes = "A2"
    report_sheet.auto_filter.ref = ("A1:%s%d" % (get_column_letter(report_sheet.max_column),
                                                 report_sheet.max_row))
    report_sheet.sheet_view.showGridLines = False

    build_bank_sheets(wb, gl)

    checks = wb.create_sheet("核对结果")
    checks.append(["检查项", "状态", "差异数", "备注"])
    style_header(checks)
    for check in gl.get("checks") or []:
        checks.append([check.get("title"), check.get("status"),
                       len(check.get("findings") or []), None])
    for note in (gl.get("summary") or {}).get("notes") or []:
        checks.append(["备注", None, None, note])
    for item in gl.get("unperformed") or []:
        checks.append(["未执行", None, None, item])
    style_body(checks, [20, 12, 8, 60])
    checks.freeze_panes = "A2"
    checks.auto_filter.ref = ("A1:%s%d" % (get_column_letter(checks.max_column),
                                           checks.max_row))
    checks.sheet_view.showGridLines = False
    return list(GL_SHEET_NAMES)

def main(argv=None):
    parser = argparse.ArgumentParser(description="TASK-050 证据链底稿 .xlsx")
    parser.add_argument("--index", required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)
    index_path = Path(args.index)
    out_dir = Path(args.out_dir)
    try:
        if not index_path.is_file():
            raise WorkbookError("usage", "索引不存在：%s" % index_path)
        try:
            out_dir.resolve().relative_to(TEST_ROOT.resolve())
        except ValueError:
            raise WorkbookError("usage", "--out-dir 必须位于 %s 之下" % TEST_ROOT)
        if out_dir.exists():
            raise WorkbookError("usage", "--out-dir 必须从未存在：%s" % out_dir)
        if not out_dir.name.startswith(("task050_", "task051_", "task052_",
                                        "task057_")):
            raise WorkbookError("usage", "--out-dir 目录名必须以 task050_、task051_ 或 task052_ 开头")
        index = load_index(index_path)
        ledger, vouchers, sources = validate(index)
        involved = {(ref.get("sheet"), ref.get("excel_row"), ref.get("column_letter"))
                    for case in index["cases"] for ref in case.get("source_refs") or []}
        wb = Workbook()
        wb.properties.created = datetime.datetime(2026, 10, 17)
        wb.properties.modified = datetime.datetime(2026, 10, 17)
        wb.remove(wb.active)
        info = wb.create_sheet("说明")
        info["A1"] = BANNER
        info["A1"].font = Font(bold=True, color="B71C1C")
        info["A1"].fill = PatternFill("solid", fgColor="FFF3CD")
        info["A2"] = "使用说明"
        info["A2"].font = Font(bold=True)
        info["A3"] = USAGE
        info["A4"] = "打开原始工作簿"
        source_relative = ((index.get("meta") or {}).get("source_identity") or {}).get("relative")
        if type(source_relative) is not str or Path(source_relative).is_absolute() or ".." in Path(source_relative).parts:
            raise WorkbookError("content", "索引缺少本轮原始工作簿相对路径")
        original_workbook = (ROOT / source_relative).resolve()
        if not original_workbook.is_relative_to(ROOT) or not original_workbook.is_file():
            raise WorkbookError("content", "本轮原始工作簿不存在或越界")
        set_hyperlink(info["A4"], original_workbook.as_posix())
        info["A5"] = "资料接收记录"
        info["A5"].font = Font(bold=True)
        info["A6"] = "接收日期"
        info["B6"] = "以资料接收记录为准"
        info["A7"] = "资料名称"
        info["B7"] = "合成采购付款数据（应付、付款/退款、分摊及凭证）"
        info["A8"] = "份数"
        info["B8"] = "账务四类、凭证五类（发票、合同、银行回单、审批单、入库单）"
        info["A9"] = "核对结论"
        info["B9"] = CONFIRM_TEXT
        info["A10"] = "备份纪律"
        info["B10"] = ("源文件只在接收时留存一份，生成不复制源；每次生成只新增小文件；"
                       "项目内不删除旧证据。")
        for row in info.iter_rows(min_row=2, max_row=9):
            for cell in row:
                cell.border = BORDER
                cell.alignment = Alignment(vertical="top", wrap_text=True)
        info.column_dimensions["A"].width = 18
        info.column_dimensions["B"].width = 80
        info.sheet_view.showGridLines = False

        original, row_map, letters = build_original_sheet(wb, sources, involved)

        issues = wb.create_sheet("问题清单")
        headers = ["编号", "事项", "类别", "严重程度", "金额（元）", "金额（分）",
                   "应为", "实为", "差额", "涉及账务", "凭证", "状态", "定位链接"]
        issues.append(headers)
        style_header(issues)
        issue_row_map = {}
        for position, case in enumerate(index["cases"], start=2):
            amounts = case.get("amounts") or []
            primary = amounts[-1] if amounts else {}
            cents = primary.get("cents")
            expected = actual = None
            for block in case.get("evidence_blocks") or []:
                if type(block.get("expected")) is int:
                    expected = block["expected"]
                if type(block.get("actual")) is int:
                    actual = block["actual"]
            expected_display = value_text("x_cents", expected) if expected is not None else ""
            actual_display = value_text("x_cents", actual) if actual is not None else ""
            difference = expected - actual if expected is not None and actual is not None else None
            ledger_text = "、".join("%s %s" % (LEDGER_TYPE_LABEL.get(ref.get("ledger_type"), "账务"),
                                              ref.get("ledger_id"))
                                    for ref in case.get("ledger_refs") or [])
            voucher_text = "、".join(
                "%s %s" % (VOUCHER_TYPE_LABEL.get(ref.get("voucher_type"), "凭证"),
                           ref.get("voucher_id") or "（未取得）")
                for ref in case.get("voucher_refs") or [])
            source = (case.get("source_refs") or [None])[0]
            target = None
            if source:
                target = target_address(source.get("sheet"), source.get("excel_row"),
                                        source.get("column_letter"), row_map, letters)
            if target is None and (case.get("ledger_refs") or []):
                ref = case["ledger_refs"][0]
                ledger_row = ledger.get((ref.get("ledger_type"), ref.get("ledger_id")))
                if ledger_row is not None:
                    target = "'台账明细'!A%d" % 2
            issues.append([case.get("case_id"), case.get("title"),
                           KIND_LABEL.get(case.get("kind"), "待核查"),
                           SEVERITY_LABEL.get(case.get("severity"), "差异"),
                           round(cents / 100.0, 2) if type(cents) is int else None,
                           cents, expected_display, actual_display,
                           round(difference / 100.0, 2) if type(difference) is int else None,
                           ledger_text, voucher_text,
                           SEVERITY_LABEL.get(case.get("severity"), "差异"),
                           "定位"])
            row_cells = issues[issues.max_row]
            row_cells[3].fill = SEVERITY_FILL.get(case.get("severity"), SEVERITY_FILL["yellow"])
            for column in (4, 5):
                row_cells[column].font = AMOUNT_FONT
            row_cells[4].number_format = '#,##0.00'
            row_cells[5].number_format = '#,##0'
            row_cells[8].number_format = '#,##0.00'
            if target:
                set_hyperlink(row_cells[12], "#" + target)
                set_hyperlink(row_cells[4], "#" + target)
                set_hyperlink(row_cells[5], "#" + target)
            issue_row_map[case.get("case_id")] = issue_row_map.get(case.get("case_id"), position)
        style_body(issues, [10, 46, 16, 9, 12, 12, 12, 12, 10, 22, 26, 9, 9])
        issues.sheet_view.showGridLines = False
        issues.page_setup.orientation = "landscape"
        issues.page_setup.paperSize = issues.PAPERSIZE_A4
        issues.page_setup.fitToWidth = 1
        issues.sheet_properties.pageSetUpPr.fitToPage = True

        detail = wb.create_sheet("台账明细")
        detail.append(["账务类型", "编号", "状态", "字段", "值", "金额（分）",
                       "金额（元）", "来源工作表", "来源行", "来源列", "原值", "查看原行"])
        style_header(detail)
        ledger_row_map = {}
        for key in sorted(ledger, key=lambda item: (item[0] or "", item[1] or "")):
            row = ledger[key]
            source_row = find_source_row(row, sources)
            id_column = "A"
            ledger_row_map.setdefault(key, detail.max_row + 1)
            for field, value in (row.get("fields") or {}).items():
                detail.append([LEDGER_TYPE_LABEL.get(row.get("ledger_type"), "账务"),
                               row.get("ledger_id"), row.get("status", "未涉及"),
                               FIELD_LABEL.get(field, "补充信息"),
                               value_text(field, value),
                               value if field.endswith("_cents") and type(value) is int else None,
                               round(value / 100.0, 2)
                               if field.endswith("_cents") and type(value) is int else None,
                               source_row.get("sheet") if source_row else None,
                               source_row.get("excel_row") if source_row else None,
                               id_column if source_row else None,
                               (source_row.get("cells") or {}).get(id_column, {})
                               .get("raw_value") if source_row else None,
                               "查看" if source_row else None])
                row_cells = detail[detail.max_row]
                row_cells[5].number_format = '#,##0'
                row_cells[6].number_format = '#,##0.00'
                if source_row:
                    target = target_address(source_row.get("sheet"),
                                            source_row.get("excel_row"),
                                            id_column, row_map, letters)
                    if target:
                        set_hyperlink(row_cells[11], "#" + target)
        style_body(detail, [10, 14, 10, 20, 28, 12, 12, 12, 8, 8, 14, 9])
        detail.auto_filter.ref = ("A1:%s%d" % (get_column_letter(detail.max_column),
                                               detail.max_row))
        detail.sheet_view.showGridLines = False
        detail.page_setup.orientation = "landscape"
        detail.page_setup.paperSize = detail.PAPERSIZE_A4
        detail.page_setup.fitToWidth = 1
        detail.sheet_properties.pageSetUpPr.fitToPage = True
        voucher_row_map = {}
        row_cursor = 2
        for voucher_id in sorted(vouchers):
            voucher_row_map[voucher_id] = row_cursor
            row_cursor += len((vouchers[voucher_id].get("fields") or {}))
        for position, case in enumerate(index["cases"], start=2):
            row_cells = issues[position]
            for ref in case.get("ledger_refs") or []:
                target_row = ledger_row_map.get((ref.get("ledger_type"), ref.get("ledger_id")))
                if target_row:
                    set_hyperlink(row_cells[9], "#'台账明细'!A%d" % target_row)
                    break
            for ref in case.get("voucher_refs") or []:
                target_row = voucher_row_map.get(ref.get("voucher_id"))
                if target_row:
                    set_hyperlink(row_cells[10], "#'凭证'!A%d" % target_row)
                    break

        voucher_sheet = wb.create_sheet("凭证")
        voucher_sheet.append(["凭证类型", "凭证编号", "状态", "字段", "值",
                              "来源记录", "图像占位"])
        style_header(voucher_sheet)
        for voucher_id in sorted(vouchers):
            entry = vouchers[voucher_id]
            first = True
            for field, value in (entry.get("fields") or {}).items():
                voucher_sheet.append([VOUCHER_TYPE_LABEL.get(entry.get("voucher_type"), "凭证"),
                                      voucher_id, entry.get("status", "已取得"),
                                      VOUCHER_FIELD_LABEL.get(field, "补充信息"),
                                      value_text(field, value), "见资料接收记录",
                                      IMAGE_TEXT if first
                                      and entry.get("voucher_type") in ("INVOICE", "BANK_RECEIPT")
                                      else None])
                first = False
        missing_vouchers = sorted({(ref.get("voucher_type"))
                                   for case in index["cases"]
                                   for ref in case.get("voucher_refs") or []
                                   if not ref.get("voucher_id")})
        for voucher_type in missing_vouchers:
            voucher_sheet.append([VOUCHER_TYPE_LABEL.get(voucher_type, "凭证"),
                                  "（未取得）", "未取得", "—", "—", "—", "未取得"])
        style_body(voucher_sheet, [10, 16, 9, 18, 30, 16, 34])
        voucher_sheet.auto_filter.ref = ("A1:%s%d"
                                         % (get_column_letter(voucher_sheet.max_column),
                                            voucher_sheet.max_row))
        voucher_sheet.sheet_view.showGridLines = False
        voucher_sheet.page_setup.orientation = "landscape"
        voucher_sheet.page_setup.paperSize = voucher_sheet.PAPERSIZE_A4
        voucher_sheet.page_setup.fitToWidth = 1
        voucher_sheet.sheet_properties.pageSetUpPr.fitToPage = True

        image_sheet = wb.create_sheet("图像占位")
        image_sheet.append(["凭证类型", "凭证编号", "单号", "日期", "金额（分）",
                            "金额（元）", "占位说明", "预留放置位置"])
        style_header(image_sheet)
        for voucher_id in sorted(vouchers):
            entry = vouchers[voucher_id]
            if entry.get("voucher_type") not in ("INVOICE", "BANK_RECEIPT"):
                continue
            fields = entry.get("fields") or {}
            number = fields.get("invoice_no") or fields.get("receipt_no")
            date_value = fields.get("issue_date") or fields.get("txn_date")
            cents = fields.get("total_cents") or fields.get("amount_cents")
            image_sheet.append([VOUCHER_TYPE_LABEL.get(entry.get("voucher_type"), "凭证"),
                                voucher_id, number, date_value, cents,
                                round(cents / 100.0, 2) if type(cents) is int else None,
                                IMAGE_TEXT, None])
            row_cells = image_sheet[image_sheet.max_row]
            row_cells[4].number_format = '#,##0'
            row_cells[5].number_format = '#,##0.00'
        for voucher_type in missing_vouchers:
            if voucher_type in ("INVOICE", "BANK_RECEIPT"):
                image_sheet.append([VOUCHER_TYPE_LABEL.get(voucher_type, "凭证"),
                                    "（未取得）", None, None, None, None,
                                    IMAGE_TEXT + "（未取得）", None])
        style_body(image_sheet, [10, 16, 16, 12, 12, 12, 34, 40])
        image_sheet.sheet_view.showGridLines = False
        image_sheet.page_setup.orientation = "landscape"
        image_sheet.page_setup.paperSize = image_sheet.PAPERSIZE_A4
        image_sheet.page_setup.fitToWidth = 1
        image_sheet.sheet_properties.pageSetUpPr.fitToPage = True

        if type(index.get("audit_worklist")) is dict:
            build_audit_worklist_sheet(wb, index["audit_worklist"])
            info["A12"] = "审计跟进清单"
            info["B12"] = "程序未执行待办中的审计程序；涉及金额未确定时保持空白，人工判断待填写。"
            set_hyperlink(info["A12"], "#'审计跟进'!A1")
        gl = index.get("gl")
        if gl:
            build_gl_sheets(wb, gl)
            info["A11"] = "借贷核对"
            info["B11"] = "借贷核对为合成账套演示；核对结果只展示证据与差异，不构成审计结论。"
            for row in info.iter_rows(min_row=10, max_row=11):
                for cell in row:
                    cell.border = BORDER
                    cell.alignment = Alignment(vertical="top", wrap_text=True)
            sheet_order = list(SHEET_NAMES + GL_SHEET_NAMES)
        else:
            sheet_order = list(SHEET_NAMES)
        if type(index.get("audit_worklist")) is dict:
            sheet_order.insert(2, "审计跟进")
        if type(index.get("engagement")) is dict:
            build_engagement_sheets(wb, index["engagement"])
            sheet_order[1:1] = list(ENGAGEMENT_SHEET_NAMES)
            info["A13"] = "总体与统一事项"
            info["B13"] = "同业务多发现，不跨口径累计损失；未知金额保持空白。"
            set_hyperlink(info["A13"], "#'总体'!A1")
            info["A14"] = "事项与执行复核"
            info["B14"] = "演示复核记录仅验证保存恢复，不能记为已执行真实审计程序。"
            set_hyperlink(info["A14"], "#'执行复核'!A1")
            info["A15"] = "原初判范围"
            info["B15"] = "原初判只覆盖当时事实包，不覆盖后续GL、银行调节、期末反查或新增资料。"
        wb._sheets = [wb[name] for name in sheet_order]
        # 所有来源及人类字符串原样作为文本，不允许以等号等前缀触发工作簿公式。
        # 显式hyperlink关系不变，供便携导出层将源外链重定位。
        for worksheet in wb.worksheets:
            for row in worksheet.iter_rows():
                for cell in row:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
        out_dir.mkdir(parents=True, exist_ok=False)
        target_path = out_dir / WORKBOOK_NAME
        wb.save(target_path)
        normalize_workbook(target_path)
        if not target_path.is_file():
            raise WorkbookError("usage", "工作簿未生成：%s" % target_path)
        print(json.dumps({"status": "PASS", "workbook": str(target_path),
                          "bytes": target_path.stat().st_size,
                          "cases": len(index["cases"]),
                          "ledger_rows": len(ledger), "vouchers": len(vouchers),
                          "gl": "gl" in index, "sheets": len(sheet_order)},
                         ensure_ascii=False))
        return 0
    except WorkbookError as exc:
        print(json.dumps({"status": "ERROR", "kind": exc.kind, "error": str(exc),
                          "field": exc.field}, ensure_ascii=False))
        return 1 if exc.kind == "content" else 2


if __name__ == "__main__":
    raise SystemExit(main())

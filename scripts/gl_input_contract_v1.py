#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""TASK-055：GL v1 输入契约校验（只读，仅标准库）。

用法：
    python -B scripts/gl_input_contract_v1.py --gl-root data/evidence_inputs/gl_v1

退出码：0 通过；1 内容不合法（输出 {code, field, expected, actual}）；2 参数/路径错误。
校验：文件齐全与哈希、版本/期间/批次绑定、科目引用、金额整数分、借贷恰一非零、
逐张与期间借贷相等、余额表两两相等与逐科目等式、总账/明细账与凭证一致、报表平衡与
样本应付借方列报映射、银行两侧各自余额算术与账户期间一致、附件索引类型匹配。
两侧时间差不在契约层拒绝，交由银行余额调节解释；索引相符不证明实际取得原件。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

try:
    from .gl_account_roles import AccountRoleError, LEGACY_ROLES, analyze_payables, resolve_account_roles
    from .bank_balance_reconciliation import build_opening_followup
except ImportError:
    from gl_account_roles import AccountRoleError, LEGACY_ROLES, analyze_payables, resolve_account_roles
    from bank_balance_reconciliation import build_opening_followup

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BATCH = ROOT / "data/batches/task027r1_run_04/batch_normal/batch_manifest.json"
FILES = ("chart_of_accounts.json", "journal_entries.json", "trial_balance.json",
         "ledger_general.json", "ledger_subsidiary.json", "balance_sheet.json",
         "bank_statement.json", "bank_journal.json", "attachment_index.json")
OPTIONAL_FILES = ("bank_reconciliation_support.json", "account_roles.json", "bank_outstanding_opening.json")
ACCOUNT_TYPES = ("ASSET", "LIABILITY", "EQUITY", "REVENUE", "EXPENSE")
DIRECTIONS = ("DEBIT", "CREDIT")
ATTACHMENT_TYPES = ("INVOICE", "CONTRACT", "GOODS_RECEIPT", "APPROVAL", "BANK_RECEIPT")


class ContractError(Exception):
    def __init__(self, code, field, message, expected=None, actual=None):
        super().__init__(message)
        self.code = code
        self.field = field
        self.message = message
        self.expected = expected
        self.actual = actual


def is_int(value):
    return type(value) is int


def load_json(path: Path, field):
    try:
        value = json.loads(path.read_bytes())
        if type(value) is not dict:
            raise ContractError("GL-STRUCTURE", field, "顶层必须是JSON对象", "object", type(value).__name__)
        return value
    except (ValueError, OSError) as exc:
        raise ContractError("GL-JSON", field, "JSON 不可解析：%s" % exc,
                            "合法 JSON", str(exc))


def check_manifest(gl_root, manifest, batch_path):
    if manifest.get("version") != "gl-1.0":
        raise ContractError("GL-VERSION", "gl_manifest.version",
                            "版本不受支持", "gl-1.0", manifest.get("version"))
    period = manifest.get("period")
    if type(period) is not dict:
        raise ContractError("GL-PERIOD", "gl_manifest.period", "期间必须为对象")
    for key in ("period_start", "period_end", "cutoff_date"):
        if type(period.get(key)) is not str:
            raise ContractError("GL-PERIOD", "gl_manifest.period.%s" % key, "期间字段缺失",
                                "ISO 日期", period.get(key))
    try:
        if any(date.fromisoformat(period[k]).isoformat() != period[k] for k in period):
            raise ValueError("date")
    except (ValueError, TypeError):
        raise ContractError("GL-PERIOD", "gl_manifest.period", "日期必须为真实ISO日期")
    if not (period["period_start"] <= period["cutoff_date"] == period["period_end"]):
        raise ContractError("GL-PERIOD", "gl_manifest.period", "截止日不在期间内",
                            "period_start ≤ cutoff ≤ period_end", period)
    batch = manifest.get("batch") or {}
    try:
        batch_raw = batch_path.read_bytes()
        actual_batch = json.loads(batch_raw)
    except (OSError, ValueError) as exc:
        raise ContractError("GL-JSON", "batch_manifest", "批次清单不可解析：%s" % exc)
    if type(actual_batch) is not dict:
        raise ContractError("GL-STRUCTURE", "batch_manifest", "批次清单顶层必须为对象")
    actual_batch_id = actual_batch.get("batch_id")
    if type(actual_batch_id) is not str or not actual_batch_id.strip():
        raise ContractError("GL-BATCH", "batch_manifest.batch_id", "批次ID须为非空原字符串")
    actual_batch_sha = hashlib.sha256(batch_raw).hexdigest()
    accepted_ids = {actual_batch_id}
    # Explicit legacy label, only for the exact original synthetic batch bytes.
    if actual_batch_sha == "a1215a822254a414075ed13bea59d2922e27bce81cf05e2de3c164c933d8e5f1":
        accepted_ids.add("task027r1_run_04")
    if batch.get("batch_id") not in accepted_ids:
        raise ContractError("GL-BATCH", "gl_manifest.batch.batch_id", "批次不一致",
                            actual_batch_id, batch.get("batch_id"))
    if batch.get("batch_manifest_sha256") != actual_batch_sha:
        raise ContractError("GL-BATCH", "gl_manifest.batch.batch_manifest_sha256",
                            "批次清单哈希不一致", actual_batch_sha,
                            batch.get("batch_manifest_sha256"))
    files = manifest.get("files") or {}
    if type(files) is not dict:
        raise ContractError("GL-STRUCTURE", "gl_manifest.files", "文件清单必须为对象")
    for name in FILES + tuple(n for n in OPTIONAL_FILES if (gl_root / n).exists() or n in files):
        path = gl_root / name
        if not path.is_file():
            raise ContractError("GL-FILE-MISSING", "files.%s" % name, "文件缺失", "存在", "缺失")
        entry = files.get(name)
        if not isinstance(entry, dict):
            raise ContractError("GL-MANIFEST-SIZE", "gl_manifest.files.%s" % name,
                                "清单条目缺失", "长度/SHA", entry)
        raw = path.read_bytes()
        if entry.get("byte_size") != len(raw):
            raise ContractError("GL-MANIFEST-SIZE", "gl_manifest.files.%s.byte_size" % name,
                                "清单长度不符", len(raw), entry.get("byte_size"))
        if entry.get("sha256") != hashlib.sha256(raw).hexdigest():
            raise ContractError("GL-MANIFEST-SHA", "gl_manifest.files.%s.sha256" % name,
                                "清单哈希不符", hashlib.sha256(raw).hexdigest(),
                                entry.get("sha256"))


def check_accounts(chart):
    accounts = chart.get("accounts")
    if type(accounts) is not list or not accounts:
        raise ContractError("GL-ACCOUNT-UNKNOWN", "chart_of_accounts.accounts",
                            "科目表为空", "非空数组", accounts)
    by_code = {}
    for account in accounts:
        code = account.get("code")
        if not isinstance(code, str) or not code:
            raise ContractError("GL-ACCOUNT-UNKNOWN", "chart_of_accounts.accounts.code",
                                "科目编码非法", "非空字符串", code)
        if account.get("type") not in ACCOUNT_TYPES:
            raise ContractError("GL-ACCOUNT-UNKNOWN", "chart_of_accounts.accounts.%s.type" % code,
                                "科目类型非法", ACCOUNT_TYPES, account.get("type"))
        if account.get("direction") not in DIRECTIONS:
            raise ContractError("GL-ACCOUNT-UNKNOWN",
                                "chart_of_accounts.accounts.%s.direction" % code,
                                "科目方向非法", DIRECTIONS, account.get("direction"))
        if code in by_code:
            raise ContractError("GL-ACCOUNT-UNKNOWN", "chart_of_accounts.accounts.%s" % code,
                                "科目重复", "唯一编码", code)
        by_code[code] = account
    return by_code


def check_journal(journal, accounts):
    entries = journal.get("entries")
    if type(entries) is not list or not entries:
        raise ContractError("GL-ENTRY-UNBALANCED", "journal_entries.entries",
                            "凭证为空", "非空数组", entries)
    totals = {}
    for entry in entries:
        entry_id = entry.get("entry_id")
        lines = entry.get("lines")
        if type(lines) is not list or not lines:
            raise ContractError("GL-ENTRY-UNBALANCED", "journal_entries.%s.lines" % entry_id,
                                "分录为空", "非空数组", lines)
        entry_debit = entry_credit = 0
        for index, row in enumerate(lines):
            field = "journal_entries.%s.lines[%d]" % (entry_id, index)
            account = row.get("account")
            if account not in accounts:
                raise ContractError("GL-ACCOUNT-UNKNOWN", field + ".account",
                                    "未知科目", sorted(accounts), account)
            debit = row.get("debit_cents")
            credit = row.get("credit_cents")
            if not is_int(debit) or not is_int(credit):
                raise ContractError("GL-AMOUNT-TYPE", field, "金额必须是整数分",
                                    "int", [type(debit).__name__, type(credit).__name__])
            if debit < 0 or credit < 0:
                raise ContractError("GL-AMOUNT-TYPE", field, "金额不得为负", "≥0",
                                    [debit, credit])
            if (debit > 0) == (credit > 0):
                raise ContractError("GL-DEBIT-CREDIT", field,
                                    "借方/贷方必须恰一个大于零",
                                    "恰一非零", {"debit": debit, "credit": credit})
            entry_debit += debit
            entry_credit += credit
            bucket = totals.setdefault(account, {"debit": 0, "credit": 0})
            bucket["debit"] += debit
            bucket["credit"] += credit
        if entry_debit != entry_credit:
            raise ContractError("GL-ENTRY-UNBALANCED", "journal_entries.%s" % entry_id,
                                "凭证借贷不平", entry_debit, entry_credit)
    period_debit = sum(value["debit"] for value in totals.values())
    period_credit = sum(value["credit"] for value in totals.values())
    if period_debit != period_credit:
        raise ContractError("GL-PERIOD-UNBALANCED", "journal_entries",
                            "期间借贷合计不等", period_debit, period_credit)
    return totals


def signed(row, debit_key, credit_key):
    return row.get(debit_key) - row.get(credit_key)


def check_trial_balance(tb, accounts):
    rows = tb.get("rows")
    if type(rows) is not list:
        raise ContractError("GL-TB-EQUATION", "trial_balance.rows", "余额表行缺失",
                            "数组", rows)
    seen = set()
    total = {"opening_debit": 0, "opening_credit": 0, "debit_cents": 0,
             "credit_cents": 0, "closing_debit": 0, "closing_credit": 0}
    for row in rows:
        account = row.get("account")
        if account not in accounts:
            raise ContractError("GL-ACCOUNT-UNKNOWN", "trial_balance.rows.account",
                                "未知科目", sorted(accounts), account)
        seen.add(account)
        for key in total:
            if not is_int(row.get(key)):
                raise ContractError("GL-AMOUNT-TYPE", "trial_balance.rows.%s.%s" % (account, key),
                                    "金额必须是整数分", "int", row.get(key))
            total[key] += row[key]
        opening = signed(row, "opening_debit", "opening_credit")
        closing = signed(row, "closing_debit", "closing_credit")
        if opening + row["debit_cents"] - row["credit_cents"] != closing:
            raise ContractError("GL-TB-EQUATION", "trial_balance.rows.%s" % account,
                                "期初+借−贷≠期末", opening + row["debit_cents"] - row["credit_cents"],
                                closing)
        if row["closing_debit"] > 0 and row["closing_credit"] > 0:
            raise ContractError("GL-TB-CLOSING", "trial_balance.rows.%s" % account,
                                "期末不能同时有借/贷", "恰一方", row)
    if seen != set(accounts):
        raise ContractError("GL-TB-CLOSING", "trial_balance.rows",
                            "科目不全", sorted(accounts), sorted(seen))
    if total["opening_debit"] != total["opening_credit"]:
        raise ContractError("GL-TB-TOTALS", "trial_balance.totals.opening",
                            "期初借贷不等", total["opening_debit"], total["opening_credit"])
    if total["debit_cents"] != total["credit_cents"]:
        raise ContractError("GL-TB-TOTALS", "trial_balance.totals.period",
                            "本期借贷不等", total["debit_cents"], total["credit_cents"])
    if total["closing_debit"] != total["closing_credit"]:
        raise ContractError("GL-TB-TOTALS", "trial_balance.totals.closing",
                            "期末借贷不等", total["closing_debit"], total["closing_credit"])
    declared = tb.get("totals") or {}
    for key, value in total.items():
        if declared.get(key) != value:
            raise ContractError("GL-TB-TOTALS", "trial_balance.totals.%s" % key,
                                "合计与明细不符", value, declared.get(key))
    return {row["account"]: row for row in rows}


def check_general(general, accounts, vouchers, trial):
    rows = general.get("accounts")
    if type(rows) is not list:
        raise ContractError("GL-GL-AMOUNT", "ledger_general.accounts", "总账行缺失",
                            "数组", rows)
    by_account = {}
    for row in rows:
        account = row.get("account")
        if account not in accounts:
            raise ContractError("GL-ACCOUNT-UNKNOWN", "ledger_general.accounts.account",
                                "未知科目", sorted(accounts), account)
        by_account[account] = row
        expected = vouchers.get(account, {"debit": 0, "credit": 0})
        if row.get("debit_cents") != expected["debit"]:
            raise ContractError("GL-GL-AMOUNT", "ledger_general.accounts.%s.debit_cents" % account,
                                "总账借方发生额与凭证不符", expected["debit"], row.get("debit_cents"))
        if row.get("credit_cents") != expected["credit"]:
            raise ContractError("GL-GL-AMOUNT", "ledger_general.accounts.%s.credit_cents" % account,
                                "总账贷方发生额与凭证不符", expected["credit"], row.get("credit_cents"))
        trial_row = trial[account]
        if (row.get("closing_debit"), row.get("closing_credit")) != (
                trial_row.get("closing_debit"), trial_row.get("closing_credit")):
            raise ContractError("GL-GL-CLOSING", "ledger_general.accounts.%s" % account,
                                "总账期末与余额表不符",
                                [trial_row.get("closing_debit"), trial_row.get("closing_credit")],
                                [row.get("closing_debit"), row.get("closing_credit")])
    if set(by_account) != set(accounts):
        raise ContractError("GL-GL-CLOSING", "ledger_general.accounts",
                            "科目不全", sorted(accounts), sorted(by_account))
    return by_account


def check_subsidiary(subsidiary, accounts, general):
    subsidiaries = subsidiary.get("subsidiaries")
    if type(subsidiaries) is not list:
        raise ContractError("GL-SUB-TOTAL", "ledger_subsidiary.subsidiaries", "明细账缺失",
                            "数组", subsidiaries)
    totals = {}
    for item in subsidiaries:
        name = item.get("name")
        account = item.get("account")
        if account not in accounts:
            raise ContractError("GL-ACCOUNT-UNKNOWN", "ledger_subsidiary.%s.account" % name,
                                "未知科目", sorted(accounts), account)
        entries = item.get("entries") or []
        debit = sum(entry.get("debit_cents", 0) for entry in entries)
        credit = sum(entry.get("credit_cents", 0) for entry in entries)
        if debit != item.get("total_debit_cents") or credit != item.get("total_credit_cents"):
            raise ContractError("GL-SUB-TOTAL", "ledger_subsidiary.%s.totals" % name,
                                "明细合计与逐笔不符", [debit, credit],
                                [item.get("total_debit_cents"), item.get("total_credit_cents")])
        opening = item.get("opening_debit", 0) - item.get("opening_credit", 0)
        closing = opening + debit - credit
        declared = item.get("closing_debit", 0) - item.get("closing_credit", 0)
        if closing != declared:
            raise ContractError("GL-SUB-CLOSING", "ledger_subsidiary.%s.closing" % name,
                                "明细期末不等于期初+发生额", closing, declared)
        bucket = totals.setdefault(account, {"debit": 0, "credit": 0,
                                             "closing": 0})
        bucket["debit"] += debit
        bucket["credit"] += credit
        bucket["closing"] += declared
    for account, bucket in totals.items():
        row = general[account]
        if bucket["debit"] != row.get("debit_cents") or bucket["credit"] != row.get("credit_cents"):
            raise ContractError("GL-SUB-TOTAL", "ledger_subsidiary.%s.totals" % account,
                                "明细合计≠总账发生额",
                                [row.get("debit_cents"), row.get("credit_cents")],
                                [bucket["debit"], bucket["credit"]])
        declared = row.get("closing_debit", 0) - row.get("closing_credit", 0)
        if bucket["closing"] != declared:
            raise ContractError("GL-SUB-GL", "ledger_subsidiary.%s.closing" % account,
                                "明细期末≠总账期末", declared, bucket["closing"])


def check_balance_sheet(sheet, accounts, trial, roles=None, subsidiary=None):
    roles = roles or LEGACY_ROLES
    assets = sheet.get("assets") or []
    liabilities = sheet.get("liabilities") or []
    equity = sheet.get("equity") or []
    total_assets = sum(item.get("amount_cents", 0) for item in assets)
    total_other = sum(item.get("amount_cents", 0) for item in liabilities) + \
        sum(item.get("amount_cents", 0) for item in equity)
    if total_assets != sheet.get("total_assets_cents"):
        raise ContractError("GL-BS-EQUATION", "balance_sheet.total_assets_cents",
                            "资产合计与明细不符", total_assets,
                            sheet.get("total_assets_cents"))
    if total_other != sheet.get("total_liabilities_equity_cents"):
        raise ContractError("GL-BS-EQUATION", "balance_sheet.total_liabilities_equity_cents",
                            "负债+权益与明细不符", total_other,
                            sheet.get("total_liabilities_equity_cents"))
    if total_assets != total_other:
        raise ContractError("GL-BS-EQUATION", "balance_sheet",
                            "资产≠负债+权益", total_assets, total_other)
    ap = trial.get(roles["payables"]) or {}
    ap_signed = ap.get("closing_debit", 0) - ap.get("closing_credit", 0)
    analysis = analyze_payables(subsidiary, roles) if subsidiary is not None else None
    expected_ap = analysis["credit_candidate_cents"] if analysis is not None else max(0, -ap_signed)
    expected_prepaid = analysis["debit_candidate_cents"] if analysis is not None else max(0, ap_signed)
    actual_ap = next((item.get("amount_cents") for item in liabilities
                      if item.get("item") == "应付账款"), None)
    actual_prepaid = next((item.get("amount_cents") for item in assets
                           if item.get("item") == "预付账款"), None)
    if actual_ap != expected_ap or actual_prepaid != expected_prepaid:
        raise ContractError("GL-BS-RECLASS", "balance_sheet",
                            "合成样本列报映射与结算单元候选不一致；借方性质仍待人工复核",
                            {"应付": expected_ap, "预付": expected_prepaid},
                            {"应付": actual_ap, "预付": actual_prepaid})
    by_item = {row.get("item"): row.get("amount_cents") for row in assets + liabilities + equity}
    for item, role in (("货币资金", "bank"), ("存货", "inventory"), ("实收资本", "capital")):
        row = trial[roles[role]]
        value = row["closing_debit"] - row["closing_credit"]
        expected = -value if role == "capital" else value
        if by_item.get(item) != expected:
            raise ContractError("GL-BS-ROLE-MAP", "balance_sheet." + item,
                                "报表项目与已登记科目角色不一致", expected, by_item.get(item))


def check_bank(statement, journal, attachments, journal_entries, roles=None):
    roles = roles or LEGACY_ROLES
    # Valid structure and each side's own roll-forward are input requirements.
    # Equality across the two sources is an economic reconciliation result, not
    # a prerequisite: normal timing differences must reach the reconciliation.
    for label, document in (("bank_statement", statement), ("bank_journal", journal)):
        if type(document.get("account")) is not str or not document["account"].strip():
            raise ContractError("GL-BANK-ACCOUNT", label + ".account", "账户标识缺失")
        if document.get("currency", "CNY") != "CNY":
            raise ContractError("GL-BANK-CURRENCY", label + ".currency", "本版仅支持CNY")
        for key in ("opening_balance_cents", "closing_balance_cents"):
            if type(document.get(key)) is not int:
                raise ContractError("GL-AMOUNT-TYPE", label + "." + key, "余额必须为整数分")
        entries = document.get("entries")
        if type(entries) is not list:
            raise ContractError("GL-STRUCTURE", label + ".entries", "交易明细必须是数组")
        for i, row in enumerate(entries):
            field = label + ".entries[%d]" % i
            if type(row) is not dict:
                raise ContractError("GL-STRUCTURE", field, "交易必须是对象")
            if type(row.get("amount_cents")) is not int or row["amount_cents"] <= 0:
                raise ContractError("GL-AMOUNT-TYPE", field + ".amount_cents", "交易金额必须为正整数分")
            if row.get("direction") not in ("IN", "OUT"):
                raise ContractError("GL-BANK-DIRECTION", field + ".direction", "方向必须为IN或OUT")
            if type(row.get("reference")) is not str or not row["reference"].strip():
                raise ContractError("GL-BANK-REFERENCE", field + ".reference", "需原始流水标识")
            raw_date = row.get("date")
            try:
                if type(raw_date) is not str or date.fromisoformat(raw_date).isoformat() != raw_date:
                    raise ValueError("date")
            except ValueError:
                raise ContractError("GL-BANK-DATE", field + ".date", "日期必须为真实ISO日期")
            period = document.get("period")
            if type(period) is not dict:
                raise ContractError("GL-PERIOD", label + ".period", "期间必须为对象")
            if not (period.get("period_start", "") <= raw_date <= period.get("cutoff_date", "")):
                raise ContractError("GL-BANK-DATE", field + ".date", "本期交易日期不在声明范围")
        computed = document["opening_balance_cents"] + sum(
            row["amount_cents"] * (1 if row["direction"] == "IN" else -1) for row in entries)
        if computed != document["closing_balance_cents"]:
            raise ContractError("GL-BANK-END", label + ".closing_balance_cents",
                                "本侧期末≠期初+收入−支出", computed, document["closing_balance_cents"])
    if statement["account"] != journal["account"] or statement.get("period") != journal.get("period"):
        raise ContractError("GL-BANK-SCOPE", "bank_journal", "两侧账户及期间必须一致")
    index = {item.get("voucher_id"): item for item in attachments.get("attachments") or []}
    for entry in journal_entries:
        entry_id = entry.get("entry_id")
        debit_accounts = {row.get("account") for row in entry.get("lines", []) if row.get("debit_cents", 0) > 0}
        credit_accounts = {row.get("account") for row in entry.get("lines", []) if row.get("credit_cents", 0) > 0}
        types = set()
        if roles["inventory"] in debit_accounts:
            types.update(("INVOICE", "CONTRACT", "GOODS_RECEIPT"))
        if roles["bank"] in credit_accounts:
            types.update(("APPROVAL", "BANK_RECEIPT"))
        if roles["bank"] in debit_accounts:
            types.add("BANK_RECEIPT")
        amount = sum(line.get("debit_cents", 0) for line in entry.get("lines") or [])
        seen = set()
        for voucher_id in entry.get("attachments") or []:
            item = index.get(voucher_id)
            if item is None:
                raise ContractError("GL-ATTACH-MISSING", "journal_entries.%s.attachments" % entry_id,
                                    "附件不存在", voucher_id, "缺失")
            if item.get("voucher_type") not in ATTACHMENT_TYPES:
                raise ContractError("GL-ATTACH-TYPE", "attachment_index.%s.voucher_type" % voucher_id,
                                    "附件类型非法", ATTACHMENT_TYPES, item.get("voucher_type"))
            if item.get("amount_cents") != amount:
                raise ContractError("GL-ATTACH-AMOUNT", "attachment_index.%s.amount_cents" % voucher_id,
                                    "附件金额与凭证金额不符", amount, item.get("amount_cents"))
            seen.add(item.get("voucher_type"))
        if not types <= seen:
            raise ContractError("GL-ATTACH-TYPE", "journal_entries.%s.attachments" % entry_id,
                                "附件类型不匹配", sorted(types), sorted(seen))


def main(argv=None):
    parser = argparse.ArgumentParser(description="TASK-055 GL v1 契约校验")
    parser.add_argument("--gl-root", dest="gl_root", required=True)
    parser.add_argument("--batch", default=str(DEFAULT_BATCH))
    args = parser.parse_args(argv)
    gl_root = Path(args.gl_root)
    if not gl_root.is_absolute():
        gl_root = (Path.cwd() / gl_root).resolve()
    batch_path = Path(args.batch)
    try:
        if not gl_root.is_dir():
            raise ContractError("GL-PATH", "gl_root", "输入根不存在", "目录", str(gl_root))
        if not batch_path.is_file():
            raise ContractError("GL-PATH", "batch", "批次清单不存在", "文件", str(batch_path))
        manifest = load_json(gl_root / "gl_manifest.json", "gl_manifest")
        check_manifest(gl_root, manifest, batch_path)
        documents = {name: load_json(gl_root / name, "files.%s" % name) for name in FILES}
        for name, document in documents.items():
            if document.get("version") != "gl-1.0":
                raise ContractError("GL-VERSION", "files.%s.version" % name,
                                    "文件版本不受支持", "gl-1.0", document.get("version"))
            if name not in ("chart_of_accounts.json", "attachment_index.json") and document.get("period") != manifest.get("period"):
                raise ContractError("GL-PERIOD", "files.%s.period" % name, "文件期间与清单不一致")
        accounts = check_accounts(documents["chart_of_accounts.json"])
        roles_document = load_json(gl_root / "account_roles.json", "account_roles") if (gl_root / "account_roles.json").is_file() else None
        role_info = resolve_account_roles(documents["chart_of_accounts.json"], roles_document)
        roles = role_info["roles"]
        vouchers = check_journal(documents["journal_entries.json"], accounts)
        trial = check_trial_balance(documents["trial_balance.json"], accounts)
        general = check_general(documents["ledger_general.json"], accounts, vouchers, trial)
        check_subsidiary(documents["ledger_subsidiary.json"], accounts, general)
        check_balance_sheet(documents["balance_sheet.json"], accounts, trial, roles, documents["ledger_subsidiary.json"])
        check_bank(documents["bank_statement.json"], documents["bank_journal.json"],
                   documents["attachment_index.json"],
                   documents["journal_entries.json"].get("entries") or [], roles)
        opening = load_json(gl_root / "bank_outstanding_opening.json", "bank_outstanding_opening") if (gl_root / "bank_outstanding_opening.json").is_file() else None
        opening_followup = build_opening_followup(documents["bank_statement.json"], documents["bank_journal.json"], opening)
        if opening_followup["status"] == "INVALID":
            raise ContractError("GL-OPENING-FOLLOWUP", "bank_outstanding_opening", "前期未达台账结构/绑定无效", "有效跨期跟进声明", opening_followup["exceptions"])
        print(json.dumps({"status": "PASS", "gl_root": str(gl_root),
                          "version": manifest.get("version"), "account_roles": role_info,
                          "checks": ["files", "manifest_hashes", "accounts", "journal",
                                     "trial_balance", "ledger_general", "ledger_subsidiary",
                                     "balance_sheet", "bank", "attachments"]},
                         ensure_ascii=False))
        return 0
    except AccountRoleError as exc:
        print(json.dumps({"status": "ERROR", "code": "GL-ACCOUNT-ROLES", "field": exc.field,
                          "error": str(exc)}, ensure_ascii=False))
        return 1
    except ContractError as exc:
        payload = {"status": "ERROR", "code": exc.code, "field": exc.field,
                   "error": exc.message, "expected": exc.expected, "actual": exc.actual}
        print(json.dumps(payload, ensure_ascii=False, default=str))
        return 1 if exc.code != "GL-PATH" else 2
    except (OSError, AttributeError, TypeError, KeyError, ValueError) as exc:
        print(json.dumps({"status": "ERROR", "code": "GL-STRUCTURE",
                          "field": "gl_input", "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

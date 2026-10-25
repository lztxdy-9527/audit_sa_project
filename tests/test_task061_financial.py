#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Focused final financial checks; authored now, executed only at final integration."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from bank_balance_reconciliation import build_opening_followup, reconcile_balances
from gl_account_roles import AccountRoleError, analyze_payables, resolve_account_roles
from gl_input_contract_v1 import DEFAULT_BATCH, check_manifest
from reconcile_gl_v1 import build_report, check_attachments, load_gl

GL = ROOT / "data/evidence_inputs/audit_practice_061/gl"
LEGACY = ROOT / "data/evidence_inputs/gl_v1"


def document(name, root=GL):
    return json.loads((root / name).read_bytes())


class FinancialPracticeTests(unittest.TestCase):
    def test_explicit_roles_drive_complete_gl_and_attachment_checks(self):
        docs, inputs = load_gl(GL)
        report = build_report(GL, docs, inputs, [])
        self.assertEqual(report["account_roles"]["roles"], {
            "inventory": "1405", "bank": "1002", "payables": "2202", "capital": "4001"})
        self.assertEqual(report["account_roles"]["source"], "account_roles.json")
        self.assertEqual(report["account_roles"]["file_identity"]["name"], "account_roles.json")
        statuses = {row["id"]: row["status"] for row in report["checks"]}
        self.assertEqual(statuses["ledger_to_report"], "MATCHED")
        self.assertEqual(statuses["attachments"], "MATCHED")
        self.assertEqual(statuses["bank_reconcile"], "REQUIRES_ADJUSTMENT")
        self.assertEqual(report["payables_analysis"]["debit_candidate_cents"], 400000)
        self.assertTrue(report["payables_analysis"]["classification_pending"])
        self.assertEqual(report["payables_analysis"]["settlement_units"][0]["business_refs"],
                         {"payable_ids": ["AP01"], "supplier_ids": ["S001"]})

    def test_explicit_roles_are_not_inferred_or_coerced(self):
        chart, roles = document("chart_of_accounts.json"), document("account_roles.json")
        bad = copy.deepcopy(roles)
        bad["roles"]["inventory"] = "1001"
        with self.assertRaises(AccountRoleError):
            resolve_account_roles(chart, bad)
        bad["roles"]["inventory"] = 1405
        with self.assertRaises(AccountRoleError):
            resolve_account_roles(chart, bad)

    def test_legacy_roles_are_explicitly_labelled_compatibility(self):
        info = resolve_account_roles(document("chart_of_accounts.json", LEGACY))
        self.assertEqual(info["source"], "LEGACY_SYNTHETIC_COMPATIBILITY")
        self.assertEqual(info["roles"]["inventory"], "1001")
        self.assertEqual(info["roles"]["capital"], "3001")
        self.assertTrue(info["classification_pending"])

    def test_inventory_attachment_requirement_uses_role(self):
        entries = document("journal_entries.json")["entries"]
        attachments = document("attachment_index.json")
        attachments["attachments"] = [row for row in attachments["attachments"] if row["voucher_type"] != "GOODS_RECEIPT"]
        result = check_attachments(entries, attachments, document("account_roles.json")["roles"])
        self.assertEqual(result["status"], "DIFFERENCES")
        self.assertTrue(any(row.get("voucher_id") == "V-GR-0001" for row in result["findings"]))

    def test_payables_do_not_net_different_settlement_units(self):
        data = {"subsidiaries": [
            {"account": "2202", "object": "AP-A", "name": "往来A", "closing_debit": 400000, "closing_credit": 0},
            {"account": "2202", "object": "AP-B", "name": "往来B", "closing_debit": 0, "closing_credit": 500000}]}
        result = analyze_payables(data, document("account_roles.json")["roles"])
        self.assertEqual(result["debit_candidate_cents"], 400000)
        self.assertEqual(result["credit_candidate_cents"], 500000)
        self.assertTrue(all(row["classification_pending"] for row in result["settlement_units"]))
        self.assertTrue(all(row["business_refs"] == {} for row in result["settlement_units"]))

    def test_new_optional_files_are_in_manifest(self):
        check_manifest(GL, document("gl_manifest.json"), DEFAULT_BATCH)
        _, inputs = load_gl(GL)
        observed = {row["name"] for row in inputs}
        self.assertTrue({"account_roles.json", "bank_outstanding_opening.json", "bank_reconciliation_support.json"} <= observed)

    def test_invalid_explicit_settlement_id_does_not_fall_back_to_name(self):
        for identifier in (None, 1, False, ""):
            with self.subTest(identifier=identifier):
                data = {"subsidiaries": [{"account": "2202", "object": identifier,
                         "name": "不可替代原ID", "closing_debit": 100, "closing_credit": 0}]}
                with self.assertRaises(AccountRoleError):
                    analyze_payables(data, document("account_roles.json")["roles"])

    def test_management_claims_and_unverified_evidence_are_separate(self):
        support = document("bank_reconciliation_support.json")
        for item in support["items"]:
            if item["reference"] == "B002":
                item["clearing_record_id"] = None
        result = reconcile_balances(document("bank_statement.json"), document("bank_journal.json"), support)
        self.assertEqual(result["status"], "UNRESOLVED")
        self.assertFalse(result["fully_explained"])
        amount = result["management_schedule"]["category_totals"]["BOOK_PAYMENT_NOT_CLEARED"]
        self.assertEqual(amount, {"claimed_cents": 500000, "supported_cents": 0, "unverified_cents": 500000})
        self.assertEqual(result["evidence_progress"]["unverified_count"], 1)
        self.assertFalse(any("虚假" in item.get("reason", "") for item in result["unresolved_items"]))

    def test_supported_two_columns_and_opening_followup_do_not_mix(self):
        bank, book, support = (document(name) for name in ("bank_statement.json", "bank_journal.json", "bank_reconciliation_support.json"))
        plain = reconcile_balances(bank, book, support)
        opening = document("bank_outstanding_opening.json")
        before = copy.deepcopy((bank, book, support, opening))
        actual = reconcile_balances(bank, book, support, opening)
        self.assertEqual(actual["book_side"]["adjusted_balance_cents"], 1218000)
        self.assertEqual(actual["bank_side"]["adjusted_balance_cents"], 1218000)
        self.assertEqual(actual["residual_cents"], 0)
        for key in ("status", "book_side", "bank_side", "category_totals", "residual_cents"):
            self.assertEqual(actual[key], plain[key])
        track = actual["opening_followup"]
        self.assertEqual((track["opening_cents"], track["current_cleared_cents"], track["closing_outstanding_cents"]), (10000, 0, 10000))
        self.assertEqual(track["status"], "CROSS_PERIOD_REVIEW_REQUIRED")
        self.assertEqual((bank, book, support, opening), before)
        self.assertEqual(plain["opening_followup"]["status"], "NOT_PROVIDED")

    def test_opening_clearing_consumes_actual_current_row(self):
        opening = document("bank_outstanding_opening.json")
        row = opening["opening_items"][0]
        claim = {"side": "BANK", "date": "2026-09-02", "reference": row["reference"], "direction": "OUT", "amount_cents": 10000}
        row["current_clearing"] = claim
        bank = {"account": "基本户", "period": document("bank_statement.json")["period"], "entries": [{k: v for k, v in claim.items() if k != "side"}]}
        book = {"account": "基本户", "period": bank["period"], "entries": []}
        result = build_opening_followup(bank, book, opening)
        self.assertEqual(result["current_cleared_cents"], 10000)
        self.assertEqual(result["closing_outstanding_cents"], 0)
        self.assertEqual(result["items"][0]["status"], "CLEARED_IN_CURRENT_RECORDS")
        bank["entries"][0]["amount_cents"] = 10001
        result = build_opening_followup(bank, book, opening)
        self.assertEqual(result["status"], "INVALID")
        self.assertEqual(result["current_cleared_cents"], 0)

    def test_cancellation_is_pending_and_never_reduces_outstanding(self):
        opening = document("bank_outstanding_opening.json")
        opening["opening_items"][0]["cancellation_review"]["requested"] = True
        result = build_opening_followup(document("bank_statement.json"), document("bank_journal.json"), opening)
        self.assertEqual(result["cancellation_review_cents"], 10000)
        self.assertEqual(result["closing_outstanding_cents"], 10000)
        self.assertEqual(result["items"][0]["status"], "CANCELLATION_REVIEW_PENDING")
        self.assertIsNone(result["items"][0]["cancellation_review"]["actor_id"])

    def test_missing_balances_are_not_zero_filled(self):
        bank, book = document("bank_statement.json"), document("bank_journal.json")
        bank["closing_balance_cents"] = None
        result = reconcile_balances(bank, book, document("bank_reconciliation_support.json"))
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertIsNone(result["bank_side"]["adjusted_balance_cents"])
        self.assertIsNone(result["residual_cents"])


if __name__ == "__main__":
    unittest.main()

"""Focused final checks for practical reconciliation; no historical test matrix.

Run with python -B -m unittest discover -s tests -p test_audit_practice_final.py.
Pure memory checks; the two actual pipelines are recorded separately in the review root.
"""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from bank_balance_reconciliation import reconcile_balances
from reconcile_gl_v1 import check_bank
from audit_worklist import build_audit_worklist


def load(name, practical=True):
    base = "practical_bank_reconciliation_20261025/gl" if practical else "gl_v1"
    return json.loads((ROOT / "data/evidence_inputs" / base / name).read_bytes())


class PracticalAuditTests(unittest.TestCase):
    def setUp(self):
        self.bank = load("bank_statement.json")
        self.book = load("bank_journal.json")
        self.support = load("bank_reconciliation_support.json")

    def result(self):
        return reconcile_balances(self.bank, self.book, self.support)

    def test_four_categories_and_independent_amounts(self):
        result = self.result()
        self.assertEqual(result["category_totals"], {
            "BANK_RECEIPT_NOT_BOOKED": 120000, "BANK_PAYMENT_NOT_BOOKED": 2000,
            "BOOK_RECEIPT_NOT_CLEARED": 100000, "BOOK_PAYMENT_NOT_CLEARED": 500000})
        self.assertEqual(result["book_side"]["closing_balance_cents"], 1100000)
        self.assertEqual(result["bank_side"]["closing_balance_cents"], 1618000)
        self.assertEqual(result["book_side"]["adjusted_balance_cents"], 1218000)
        self.assertEqual(result["bank_side"]["adjusted_balance_cents"], 1218000)
        self.assertEqual(result["residual_cents"], 0)
        self.assertTrue(result["fully_explained"])
        self.assertEqual(result["status"], "RECONCILED_WITH_BOOK_ADJUSTMENTS")
        self.assertTrue(result["book_adjustment_required"])

    def test_no_mutation(self):
        before = copy.deepcopy((self.bank, self.book, self.support))
        self.result()
        self.assertEqual(before, (self.bank, self.book, self.support))

    def test_missing_evidence_is_not_plugged(self):
        result = reconcile_balances(self.bank, self.book)
        self.assertEqual(result["status"], "UNRESOLVED")
        self.assertEqual(len(result["unresolved_items"]), 4)
        self.assertFalse(result["fully_explained"])
        self.assertEqual(result["residual_cents"], -518000)

    def test_offsetting_unexplained_rows_do_not_pass(self):
        self.bank = load("bank_statement.json", False)
        self.book = load("bank_journal.json", False)
        for direction in ("IN", "OUT"):
            self.bank["entries"].append({"date": "2026-09-30", "direction": direction,
                                         "reference": "UNEXPLAINED_" + direction,
                                         "amount_cents": 100})
        result = reconcile_balances(self.bank, self.book)
        self.assertEqual(result["residual_cents"], 0)
        self.assertFalse(result["fully_explained"])
        self.assertEqual(result["status"], "UNRESOLVED")

    def test_missing_balance_stays_unknown(self):
        self.bank["closing_balance_cents"] = None
        result = self.result()
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertIsNone(result["residual_cents"])
        self.assertIsNone(result["bank_side"]["adjusted_balance_cents"])

    def test_bool_and_float_are_not_cents(self):
        for value in (False, 1100000.0):
            self.book["closing_balance_cents"] = value
            self.assertEqual(self.result()["status"], "INVALID")

    def test_rollforward_error_is_not_timing(self):
        self.bank["closing_balance_cents"] += 1
        result = self.result()
        self.assertEqual(result["status"], "INVALID")
        self.assertTrue(any(e["code"] == "ROLLFORWARD_ERROR" for e in result["exceptions"]))

    def test_duplicate_occurrences_not_lost(self):
        self.bank = load("bank_statement.json", False)
        self.book = load("bank_journal.json", False)
        self.bank["entries"].append(copy.deepcopy(self.bank["entries"][0]))
        self.bank["closing_balance_cents"] -= 500000
        result = reconcile_balances(self.bank, self.book)
        self.assertEqual(result["matched_count"], 3)
        self.assertEqual(len(result["unresolved_items"]), 1)
        self.assertFalse(result["fully_explained"])

    def test_reference_conflict_is_not_timing(self):
        self.bank["entries"][0]["amount_cents"] += 1
        self.bank["closing_balance_cents"] -= 1
        result = self.result()
        self.assertFalse(result["fully_explained"])
        self.assertTrue(any(e["code"] == "REFERENCE_CONFLICT" for e in result["exceptions"]))

    def test_subsequent_record_not_evidence_by_id_alone(self):
        self.support["subsequent_bank_entries"][0]["amount_cents"] += 1
        result = self.result()
        self.assertFalse(result["fully_explained"])
        self.assertFalse(result["status"].startswith("RECONCILED"))

    def test_clearing_must_be_after_cutoff(self):
        self.support["subsequent_bank_entries"][0]["date"] = "2026-09-30"
        result = self.result()
        self.assertEqual(result["status"], "INVALID")

    def test_same_scope_required(self):
        self.support["account"] = "另一户"
        self.assertEqual(self.result()["status"], "INVALID")

    def test_unchanged_baseline_is_matched(self):
        result = reconcile_balances(load("bank_statement.json", False), load("bank_journal.json", False))
        self.assertEqual(result["status"], "RECONCILED")
        self.assertEqual(result["matched_count"], 3)
        self.assertEqual(result["items"], [])

    def test_bank_journal_really_ties_to_gl(self):
        general = load("ledger_general.json")
        trial = load("trial_balance.json")
        valid = check_bank(self.bank, self.book, self.support, general, trial)
        self.assertEqual(valid["status"], "REQUIRES_ADJUSTMENT")
        row = next(r for r in general["accounts"] if r["account"] == "1002")
        row["closing_debit"] += 1
        invalid = check_bank(self.bank, self.book, self.support, general, trial)
        self.assertEqual(invalid["status"], "DIFFERENCES")
        self.assertFalse(invalid["reconciliation"]["fully_explained"])

    def test_worklist_is_pending_human_not_decision(self):
        packet = {"findings": [{"finding_id": "synthetic-test", "rule_id": "R02",
                                "amounts_cents": {"overpayment": 400000}}]}
        result = build_audit_worklist({"cases": []}, packet, {}, {}, sources={})
        self.assertTrue(result["items"])
        self.assertTrue(all(i["human_assessment"] is None and
                            i["workflow_status"] == "PENDING_HUMAN_REVIEW"
                            for i in result["items"]))
        self.assertTrue(any("损失" in str(i) for i in result["items"]))


if __name__ == "__main__":
    unittest.main()

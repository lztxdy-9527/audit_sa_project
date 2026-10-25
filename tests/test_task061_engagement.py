"""Finite engagement checks, authored before the single final verification round."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_engagement import build_engagement
from audit_period_end import build_period_end
from audit_review_records import REVIEW_ROOT, inspect_review, review_template, save_review, validate_review

SUPPLEMENTARY = ROOT / "data/evidence_inputs/audit_practice_061/supplementary"
FINGERPRINT = "a" * 64


def document(name):
    return json.loads((SUPPLEMENTARY / name).read_bytes())


def fixture():
    rows = {
        "suppliers": [{"supplier_id": "S001"}, {"supplier_id": "S002"}],
        "payables": [{"ap_id": "AP01", "supplier_id": "S001", "ap_date": "2026-09-09", "payable_amount_cents": 500000}],
        "payments": [
            {"payment_id": "P01", "transaction_type": "PAY", "settlement_status": "SETTLED", "amount_cents": 500000},
            {"payment_id": "P02", "transaction_type": "PAY", "settlement_status": "SETTLED", "amount_cents": 500000},
            {"payment_id": "R01", "transaction_type": "REFUND", "original_payment_id": "P02", "settlement_status": "SETTLED", "amount_cents": 100000}],
        "allocations": [{"allocation_id": "A1", "payment_id": "P01", "ap_id": "AP01", "allocated_amount_cents": 500000},
                        {"allocation_id": "A2", "payment_id": "P02", "ap_id": "AP01", "allocated_amount_cents": 500000},
                        {"allocation_id": "A3", "payment_id": "R01", "ap_id": "AP01", "allocated_amount_cents": 100000}]}
    normalized = {"tables": {name: {"records": [{"data": row} for row in values]} for name, values in rows.items()},
                  "row_accounting": {name: {"source_rows": len(values), "quarantined_rows": 0} for name, values in rows.items()}}
    index = {"meta": {"entity": document("population_controls.json")["scope"]},
             "cases": [{"case_id": "R02-1", "rule_id": "R02", "title": "合成线索",
                        "ledger_refs": [{"ledger_type": "AP", "ledger_id": "AP01"}],
                        "amounts": [{"label": "净付款超额", "cents": 400000}]}],
             "engagement_materials_fingerprint": FINGERPRINT}
    supplementary = {name: document(name + ".json") for name in
                     ("population_controls", "source_control_report", "period_end", "bank_business_links")}
    return index, normalized, supplementary


def submission():
    result = review_template(FINGERPRINT, "ISSUE-0001")
    result.update(document("authorized_review_fixture.json")["fields"])
    return result


class EngagementPracticeTests(unittest.TestCase):
    def test_population_independent_control_and_separate_amounts(self):
        index, normalized, supplementary = fixture()
        result = build_engagement(index, normalized, supplementary)
        self.assertEqual(result["population"]["status"], "MATCHED_DECLARED_CONTROLS_ONLY")
        self.assertFalse(result["population"]["independent_controls"]["source_authenticity_proven"])
        issue = result["issues"][0]
        self.assertEqual(issue["amounts"]["payments_net_cents"], 900000)
        self.assertEqual(issue["amounts"]["allocations_net_cents"], 900000)
        self.assertEqual(issue["amounts"]["rule_overpayment_cents"], 400000)
        self.assertIsNone(result["coverage"]["actual_substantive_procedures_performed"])
        self.assertFalse(result["coverage"]["unexamined_population_extrapolation_allowed"])

    def test_unknown_source_count_is_null_not_zero(self):
        index, normalized, _ = fixture()
        normalized.pop("row_accounting")
        result = build_engagement(index, normalized)
        self.assertIsNone(result["population"]["counts"]["payments"]["source_rows"])
        self.assertIsNone(result["population"]["counts"]["payments"]["rejected_rows"])
        self.assertEqual(result["population"]["status"], "NOT_PROVIDED")

    def test_control_without_actual_source_or_with_changed_control_is_rejected(self):
        index, normalized, supplementary = fixture()
        del supplementary["source_control_report"]
        with self.assertRaises(ValueError):
            build_engagement(index, normalized, supplementary)
        supplementary["source_control_report"] = document("source_control_report.json")
        supplementary["source_control_report"]["counts"]["payments"] = 99
        with self.assertRaises(ValueError):
            build_engagement(index, normalized, supplementary)

    def test_similar_amounts_do_not_merge_unrelated_ledger_nodes(self):
        index, normalized, _ = fixture()
        normalized["tables"]["payments"]["records"].append({"data": {
            "payment_id": "UNRELATED", "transaction_type": "PAY", "settlement_status": "SETTLED", "amount_cents": 500000}})
        result = build_engagement(index, normalized)
        self.assertEqual(len(result["issues"]), 2)
        self.assertTrue(any(issue["ledger_refs"] == [{"ledger_type": "PAYMENT", "ledger_id": "UNRELATED"}] for issue in result["issues"]))

    def test_period_end_candidates_do_not_become_accounting_adjustments(self):
        index, normalized, supplementary = fixture()
        result = build_engagement(index, normalized, supplementary)
        classifications = {item["classification"] for item in result["period_end"]["items"]}
        self.assertEqual(classifications, {"RECORDED_PAYABLE_LINKED", "UNRECORDED_LIABILITY_CANDIDATE"})
        self.assertEqual(result["adjustments"]["posted_count"], 0)
        self.assertEqual(len(result["adjustments"]["items"]), 1)
        self.assertIsNone(result["adjustments"]["items"][0]["counter_account"])
        self.assertTrue(result["judgment_scope"]["original_assessment_unchanged"])

    def test_period_end_invalid_date_and_conflicting_link_are_blocked(self):
        _, normalized, supplementary = fixture()
        bad = copy.deepcopy(supplementary["period_end"])
        bad["goods_receipts"][0]["receipt_date"] = "2026-02-30"
        with self.assertRaises(ValueError):
            build_period_end(normalized, bad)
        bad = copy.deepcopy(supplementary["period_end"])
        bad["subsequent_payments"][0]["supplier_id"] = "S002"
        with self.assertRaises(ValueError):
            build_period_end(normalized, bad)

    def test_reviews_bind_external_current_fingerprint_not_themselves(self):
        index, normalized, supplementary = fixture()
        bad = submission()
        bad["materials_fingerprint"] = "b" * 64
        result = build_engagement(index, normalized, supplementary, [bad])
        self.assertEqual(result["reviews"]["records"], [])
        self.assertEqual(len(result["reviews"]["rejected"]), 1)

    def test_review_template_is_blank_and_types_are_strict(self):
        template = review_template(FINGERPRINT, "ISSUE-0001")
        self.assertIsNone(template["reviewer_id"])
        for field, invalid in (("reviewer_id", 1), ("reviewed_at_raw", "2026-02-30"), ("evidence_refs", "not-an-array")):
            bad = submission()
            bad[field] = invalid
            with self.assertRaises(ValueError):
                validate_review(bad, expected_materials_fingerprint=FINGERPRINT, allowed_issue_ids=["ISSUE-0001"])

    def test_one_authorized_fixture_save_inspect_and_no_overwrite(self):
        # One successful sidecar only: all seven human fields come from the single authorized agent-drafted fixture.
        target = REVIEW_ROOT / ("task061_unit_" + uuid.uuid4().hex)
        saved = save_review(submission(), target, expected_materials_fingerprint=FINGERPRINT,
                            allowed_issue_ids=["ISSUE-0001"])
        before = {path.name: path.read_bytes() for path in target.iterdir()}
        inspected = inspect_review(target / "record.json", expected_materials_fingerprint=FINGERPRINT,
                                   allowed_issue_ids=["ISSUE-0001"])
        self.assertEqual(saved["record"], inspected["record"])
        self.assertEqual(before, {path.name: path.read_bytes() for path in target.iterdir()})
        with self.assertRaises(FileExistsError):
            save_review(submission(), target, expected_materials_fingerprint=FINGERPRINT,
                        allowed_issue_ids=["ISSUE-0001"])
        with self.assertRaises(ValueError):
            inspect_review(target, expected_materials_fingerprint="b" * 64, allowed_issue_ids=["ISSUE-0001"])
        self.assertFalse(inspected["boundaries"]["identity_authenticated"])
        self.assertIsNone(inspected["boundaries"]["real_approval"])


if __name__ == "__main__":
    unittest.main()

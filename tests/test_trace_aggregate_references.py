"""Regression for actual invoice-total differences with multiple source IDs."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from build_trace_index import build_cases, difference_voucher_refs, ReportError


class AggregateReferenceTests(unittest.TestCase):
    def setUp(self):
        self.ids = ['INV, A', 'INV-B']  # A comma can be part of a genuine business ID.
        self.vouchers = {key: {'voucher_type': 'INVOICE', 'record': {'voucher_id': key}}
                         for key in self.ids}
        self.links = [{'ledger_type': 'AP', 'ledger_id': 'AP01', 'link_type': 'AP_INVOICE', 'voucher_id': key}
                      for key in self.ids]
        self.difference = {'classification': 'SUM_MISMATCH', 'voucher_type': 'INVOICE',
            'ledger_type': 'AP', 'ledger_id': 'AP01', 'field': 'total_cents_sum',
            'voucher_id': ', '.join(self.ids), 'actual': 500000, 'expected': 600000}

    def test_full_case_retains_two_exact_source_ids(self):
        cases = build_cases({'fact_packet': {}, 'voucher_report': {'differences': [self.difference]},
                             'reconcile_report': {}}, self.vouchers, self.links, {})
        self.assertEqual([r['voucher_id'] for r in cases[0]['voucher_refs']], self.ids)
        self.assertEqual(cases[0]['evidence_blocks'][0]['actual'], 500000)
        self.assertEqual(cases[0]['evidence_blocks'][0]['expected'], 600000)

    def test_unknown_aggregate_remains_rejected(self):
        bad = copy.deepcopy(self.difference)
        bad['voucher_id'] += ', UNKNOWN'
        with self.assertRaises(ReportError):
            difference_voucher_refs(bad, self.vouchers, self.links)

    def test_single_id_with_comma_not_split(self):
        single = copy.deepcopy(self.difference)
        single['classification'] = 'AMOUNT_MISMATCH'
        single['voucher_id'] = self.ids[0]
        refs = difference_voucher_refs(single, self.vouchers, self.links)
        self.assertEqual([r['voucher_id'] for r in refs], [self.ids[0]])

    def test_goods_receipts_aggregate_uses_exact_link_group(self):
        difference = copy.deepcopy(self.difference)
        difference.update(voucher_type='GOODS_RECEIPT', field='amount_cents_sum')
        vouchers = {key: {'voucher_type': 'GOODS_RECEIPT', 'record': {'voucher_id': key}} for key in self.ids}
        links = [{**row, 'link_type': 'AP_GOODS_RECEIPT'} for row in self.links]
        self.assertEqual([r['voucher_id'] for r in difference_voucher_refs(difference, vouchers, links)], self.ids)

    def test_aggregate_titles_have_chinese_explanations(self):
        from audit_ui_zh import localize_html
        rendered = localize_html('<p>total_cents_sum / amount_cents_sum</p>')
        self.assertNotIn('total_cents_sum', rendered)
        self.assertNotIn('amount_cents_sum', rendered)
        self.assertIn('价税合计', rendered)
        self.assertIn('验收单', rendered)

    def test_gl_alias_links_shift_without_changing_external_or_fragment(self):
        from run_all import rebase_gl_alias_links
        rendered = rebase_gl_alias_links('<a href="index.html#findings">首页</a>'
                                        '<a href="gl-bank.html">银行</a>'
                                        '<a href="#section">本页</a>'
                                        '<a href="https://example.org">外链</a>')
        self.assertIn('href="../index.html#findings"', rendered)
        self.assertIn('href="../gl-bank.html"', rendered)
        self.assertIn('href="#section"', rendered)
        self.assertIn('href="https://example.org"', rendered)


if __name__ == '__main__':
    unittest.main(verbosity=2)

"""Focused checks for the editable intake layer; no historic matrix rerun."""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import dynamic_audit_inputs as inputs
import update_audit_workbench as workbench

EVIDENCE = ROOT / 'data/reviews/dynamic_workbench_20261025_01' / (
    'unit_checks_' + datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f'))


class DynamicIntakeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        EVIDENCE.mkdir(parents=True)
        cls.starter = EVIDENCE / 'starter'
        inputs.initialize_intake(ROOT, cls.starter)

    def setUp(self):
        self.case = EVIDENCE / self._testMethodName
        self.intake = self.case / 'intake'
        shutil.copytree(self.starter, self.intake)

    def edit(self, group, sheet, operation):
        path = self.intake / inputs.INTAKE_FILES[group]
        book = openpyxl.load_workbook(path)
        operation(book[sheet])
        book.save(path)
        book.close()

    def capture(self):
        return inputs.capture_inputs(self.intake, self.case / 'capture')

    def test_template_roundtrip_and_exact_snapshot(self):
        before = inputs.inventory(self.intake)
        result = self.capture()
        self.assertEqual(before, result['input_files'])
        for row in before:
            self.assertEqual((self.intake / row['relative']).read_bytes(),
                             (Path(result['snapshot_root']) / row['relative']).read_bytes())
        gl = json.loads((Path(result['gl_root']) / 'trial_balance.json').read_bytes())
        original = json.loads((inputs.SOURCE / 'gl/trial_balance.json').read_bytes())
        self.assertEqual(gl, original)
        support = json.loads((Path(result['gl_root']) / 'bank_reconciliation_support.json').read_bytes())
        self.assertEqual(support, json.loads((inputs.SOURCE / 'gl/bank_reconciliation_support.json').read_bytes()))

    def test_formula_blocked_before_materialization(self):
        self.edit('batch', '应付账款', lambda sheet: setattr(sheet['E2'], 'value', '=5000+1'))
        with self.assertRaisesRegex(inputs.IntakeError, '公式'):
            self.capture()
        self.assertFalse((self.case / 'capture').exists())

    def test_numeric_id_refused(self):
        self.edit('batch', '应付账款', lambda sheet: setattr(sheet['A2'], 'value', 1))
        with self.assertRaisesRegex(inputs.IntakeError, '文本格式'):
            self.capture()

    def test_amount_precision_refused(self):
        self.edit('batch', '应付账款', lambda sheet: setattr(sheet['E2'], 'value', '5000.001'))
        with self.assertRaisesRegex(inputs.IntakeError, '两位小数'):
            self.capture()

    def test_removed_evidence_not_restored(self):
        self.edit('evidence', '银行回单', lambda sheet: sheet.delete_rows(2, sheet.max_row))
        result = self.capture()
        self.assertEqual(json.loads((Path(result['task043_input_root']) / 'vouchers/bank_receipts.json').read_bytes()), [])

    def test_unknown_sheet_refused(self):
        path = self.intake / inputs.INTAKE_FILES['bank']
        book = openpyxl.load_workbook(path)
        book.create_sheet('放错位置的补充流水')
        book.save(path)
        book.close()
        with self.assertRaisesRegex(inputs.IntakeError, '工作表'):
            self.capture()

    def test_unknown_file_refused(self):
        (self.intake / '新增流水.csv').write_text('不应静默漏读', encoding='utf-8')
        with self.assertRaisesRegex(inputs.IntakeError, '放错位置'):
            self.capture()

    def test_unregistered_attachment_refused(self):
        (self.intake / inputs.ATTACHMENT_DIR / '合成回单.txt').write_text('合成附件', encoding='utf-8')
        with self.assertRaisesRegex(inputs.IntakeError, '未登记'):
            self.capture()

    def test_attachment_unknown_evidence_refused(self):
        (self.intake / inputs.ATTACHMENT_DIR / '合成回单.txt').write_text('合成附件', encoding='utf-8')
        self.edit('evidence', '原始附件登记', lambda sheet: sheet.append(['UNKNOWN', '合成回单.txt', '合成正例以外的未知编号']))
        with self.assertRaisesRegex(inputs.IntakeError, '凭据编号未'):
            self.capture()

    def test_attachment_known_evidence_snapshot(self):
        source = json.loads((inputs.SOURCE / 'task043_input/vouchers/invoices.json').read_bytes())
        voucher_id = source[0]['voucher_id']
        name = '合成发票附件.txt'
        raw = '仅用于附件保存和定位的合成材料，不是真实发票。'.encode('utf-8')
        (self.intake / inputs.ATTACHMENT_DIR / name).write_bytes(raw)
        self.edit('evidence', '原始附件登记', lambda sheet: sheet.append([voucher_id, name, '仅用于测试附件定位']))
        result = self.capture()
        self.assertEqual(result['attachment_files'][0]['evidence_id'], voucher_id)
        self.assertEqual((Path(result['snapshot_root']) / inputs.ATTACHMENT_DIR / name).read_bytes(), raw)

    def test_existing_missing_template_no_auto_fill(self):
        path = self.intake / inputs.INTAKE_FILES['batch']
        path.rename(self.case / 'preserved_removed_workbook.xlsx')
        with self.assertRaisesRegex(inputs.IntakeError, '拒绝补入'):
            inputs.initialize_intake(ROOT, self.intake)
        self.assertFalse(path.exists())

    def test_input_changes_and_types(self):
        previous = [{'relative': 'A', 'byte_size': 1, 'sha256': 'a'},
                    {'relative': 'B', 'byte_size': 1, 'sha256': 'b'}]
        current = [{'relative': 'A', 'byte_size': 1, 'sha256': 'c'},
                   {'relative': 'C', 'byte_size': 1, 'sha256': 'c'}]
        self.assertEqual(workbench.input_changes(previous, current),
                         {'added': ['C'], 'removed': ['B'], 'modified': ['A']})
        self.assertEqual(workbench.issue_changes({'A': 0}, {'A': False})['changed'], ['A'])

    def test_issue_identity_stable_across_number_shift(self):
        first = {'engagement': {'issues': [{'issue_id': 'ISSUE-0001', 'title': '应付AP01',
                  'ledger_refs': [{'ledger_type': 'AP', 'ledger_id': 'AP01'}], 'amounts': {'cents': 5}}]}}
        shifted = copy.deepcopy(first)
        shifted['engagement']['issues'][0]['issue_id'] = 'ISSUE-0002'
        self.assertEqual(workbench.issue_changes(workbench.issue_observations(first), workbench.issue_observations(shifted)),
                         {'added': [], 'not_repeated': [], 'changed': []})

    def _failure_state(self):
        project = self.case / 'project'
        intake = project / '投放'
        intake.mkdir(parents=True)
        state_path = project / 'data/dynamic_workbench/state.json'
        previous = {'index_relative': 'outputs/previous/index.html', 'completed_at_utc': '2026-10-26T00:00:00Z'}
        workbench.create_json(state_path, {'version': workbench.MANAGED, 'intake_relative': '投放',
                                         'last_success': previous, 'last_attempt': None})
        return project, intake, state_path, previous

    def test_failed_update_preserves_last_success(self):
        project, intake, state_path, previous = self._failure_state()
        with patch.object(workbench, 'ROOT', project), patch.object(inputs, 'inventory', return_value=[]), \
                patch.object(inputs, 'capture_inputs', side_effect=inputs.IntakeError('本次模板有误')):
            with self.assertRaisesRegex(inputs.IntakeError, '模板有误'):
                workbench.update(intake)
        state = json.loads(state_path.read_bytes())
        self.assertEqual(state['last_success'], previous)
        self.assertEqual(state['last_attempt']['status'], 'FAILED')
        self.assertIn('本次更新未完成', (project / '工作台.html').read_text(encoding='utf-8'))

    def test_removed_intake_root_not_reinitialized(self):
        project, intake, state_path, previous = self._failure_state()
        intake.rename(self.case / 'preserved_removed_intake')
        with patch.object(workbench, 'ROOT', project):
            with self.assertRaisesRegex(ValueError, '拒绝自动补入'):
                workbench.update(intake)
        self.assertFalse(intake.exists())
        self.assertEqual(json.loads(state_path.read_bytes())['last_success'], previous)


if __name__ == '__main__':
    unittest.main(verbosity=2)

"""A report-only continuation reuses actual bindings instead of generating content."""
import copy
import json
from pathlib import Path
import unittest

import test_audit_delivery as fixtures

runtime = fixtures.runtime


class MetadataContinuationTests(unittest.TestCase):
    setUp = fixtures.AuditRuntimeTests.setUp
    tearDown = fixtures.AuditRuntimeTests.tearDown
    cli = fixtures.AuditRuntimeTests.cli
    start_audit = fixtures.AuditRuntimeTests.start_audit
    complete_audit = fixtures.AuditRuntimeTests.complete_audit

    def test_explicit_same_plan_reopens_finished_run_without_new_worker_or_budget_reset(self):
        root, packet, brief, review, originals = self.start_audit()
        self.complete_audit(root, packet, review)
        first = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'quality_review',
                         '--decision', 'best_effort_not_ready')
        before = copy.deepcopy(runtime.load_state(root))
        raw = Path(packet['expected_output']).read_bytes()
        rejected = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'quality_review',
                            '--decision', 'requested_deliverable_ready', expected=2)
        self.assertIn('continuation plan', rejected['error'])
        self.cli('plan-custom', '--run-root', str(root), '--plan', before['current_plan']['path'],
                 '--reason', 'Re-evaluate report metadata with the corrected runtime; preserve all worker results')
        after = runtime.load_state(root)
        self.assertEqual(after['status'], 'active')
        for key in ('nodes', 'invocations', 'artifacts', 'budgets'):
            self.assertEqual(after[key], before[key])
        self.assertEqual(len(after['plan_history']), len(before['plan_history']) + 1)
        self.assertEqual(Path(packet['expected_output']).read_bytes(), raw)
        self.cli('checkpoint', '--run-root', str(root), '--node', 'audit', '--director-decision', 'accept',
                 '--reason', 'The existing independent report and evidence remain current')
        second = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'quality_review',
                          '--decision', 'requested_deliverable_ready')
        self.assertEqual(first['decision'], 'best_effort_not_ready')
        self.assertEqual(second['decision'], 'requested_deliverable_ready')
        self.assertEqual(second['final_artifact']['sha256'], first['final_artifact']['sha256'])
        self.assertEqual(len(runtime.load_state(root)['invocations']), 1)
        for path, sha in originals.items(): self.assertEqual(runtime.sha256_path(path), sha)

    def test_continuation_cannot_change_started_task_or_bypass_stale_review(self):
        root, packet, brief, review, originals = self.start_audit()
        review['reviewed_content_sha256'] = '0' * 64
        self.complete_audit(root, packet, review)
        self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'quality_review',
                 '--decision', 'best_effort_not_ready')
        before = runtime.load_state(root)
        changed = runtime.read_json(Path(before['current_plan']['path']))
        changed['nodes'][0]['objective'] = 'Different work cannot reuse the old receipt.'
        path = self.workspace/'invalid-continuation.json'; path.write_text(json.dumps(changed))
        rejected = self.cli('plan-custom', '--run-root', str(root), '--plan', str(path),
                            '--reason', 'Invalid changed scope', expected=2)
        self.assertIn('cannot change the execution contract', rejected['error'])
        self.assertEqual(runtime.load_state(root), before)
        self.cli('plan-custom', '--run-root', str(root), '--plan', before['current_plan']['path'],
                 '--reason', 'Recheck the same saved report without generating content')
        rejected = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'quality_review',
                            '--decision', 'requested_deliverable_ready', expected=2)
        self.assertEqual(rejected['status'], 'error')
        self.assertEqual(len(runtime.load_state(root)['invocations']), 1)


if __name__ == '__main__':
    unittest.main()

"""A failed independent review can be repaired without regenerating its material."""
import json
from pathlib import Path
import unittest

import test_director_runtime as fixtures


class ReviewOwnerRepairTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli
    init_run = fixtures.DirectorRuntimeTests.init_run
    complete_json_node = fixtures.DirectorRuntimeTests.complete_json_node
    complete_partial_semantic_and_architecture = fixtures.DirectorRuntimeTests.complete_partial_semantic_and_architecture

    def completed_review(self):
        root = self.init_run()
        self.cli('plan-template', '--run-root', str(root), '--route', 'partial-architecture')
        self.complete_partial_semantic_and_architecture(root)
        review = {
            'artifact_type': 'architecture_review', 'schema_version': 1,
            'summary': 'The two reader jobs differ.', 'verdict': 'pass',
            'h2_pair_review': {'pairs': [{'block_a': 'intro', 'block_b': 'body',
                                        'decision': 'distinct', 'reason': 'Goal versus method.'}],
                               'conflicting_pairs': []},
            'issues': [],
        }
        self.complete_json_node(root, 'architecture-review', review)
        return root, review

    def test_explicit_review_owner_preserves_producers_and_repair_budget(self):
        root, review = self.completed_review()
        before = fixtures.runtime.load_state(root)
        producer_refs = {n: before['nodes'][n]['artifact_ref'] for n in ('semantic', 'architecture')}
        producer_bytes = {n: Path(r['path']).read_bytes() for n, r in producer_refs.items()}
        result = self.cli('checkpoint', '--run-root', str(root), '--node', 'architecture-review',
                          '--director-decision', 'repair', '--repair-owner', 'architecture-review',
                          '--reason', 'External host trace shows that the parent supplied substantive review judgments.')
        options = result['repair_options']
        self.assertEqual(len(options), 1)
        self.assertEqual(options[0]['owner_node'], 'architecture-review')
        issues = options[0]['issue_ids']
        self.assertTrue(issues)
        prepared = self.cli('prepare', '--run-root', str(root), '--node', 'architecture-review',
                            *[arg for issue in issues for arg in ('--repair-issue', issue)])
        state = fixtures.runtime.load_state(root)
        self.assertEqual(len(state['invocations']), 4)
        self.assertEqual(state['budgets'], before['budgets'])
        self.assertEqual(state['invocations'][-1]['module_id'], 'blueprint-reviewer')
        self.assertEqual(state['invocations'][-1]['repair_issue_ids'], sorted(issues))
        for n, ref in producer_refs.items():
            self.assertEqual(state['nodes'][n]['artifact_ref'], ref)
            self.assertEqual(Path(ref['path']).read_bytes(), producer_bytes[n])
            self.assertEqual(len(state['nodes'][n]['attempts']), 1)
        for issue in issues:
            saved = state['issues'][issue]
            self.assertEqual(saved['repair_authorization']['owner_node'], 'architecture-review')
            self.assertEqual(saved['repair_owner_decisions'][-1]['selected'], 'architecture-review')
        self.cli('mark-spawned', '--run-root', str(root), '--node', 'architecture-review',
                 '--agent-id', '/root/' + prepared['spawn_agent_call']['arguments']['task_name'])
        Path(prepared['expected_output']).write_text(json.dumps(review), encoding='utf-8')
        self.cli('complete', '--run-root', str(root), '--node', 'architecture-review',
                 *[arg for issue in issues for arg in ('--resolved-issue', issue)])
        after = fixtures.runtime.load_state(root)
        self.assertEqual(len(after['invocations']), 4)
        self.assertTrue(all(after['issues'][i]['status'] == 'resolved' for i in issues))
        again = self.cli('checkpoint', '--run-root', str(root), '--node', 'architecture-review',
                         '--director-decision', 'repair', '--repair-owner', 'architecture-review',
                         '--reason', 'A further request must not exceed the existing two-call cap.')
        rejected = self.cli('prepare', '--run-root', str(root), '--node', 'architecture-review',
                            *[arg for issue in again['repair_options'][0]['issue_ids']
                              for arg in ('--repair-issue', issue)], expected=2)
        self.assertIn('node call budget exhausted', rejected['error'])
        self.assertEqual(len(fixtures.runtime.load_state(root)['invocations']), 4)

    def test_owner_override_requires_repair_and_a_related_plan_node(self):
        root, _ = self.completed_review()
        unchanged = (root / 'state.json').read_bytes()
        for decision, owner in [('accept', 'architecture-review'), ('repair', 'unrelated-node')]:
            with self.subTest(decision=decision, owner=owner):
                self.cli('checkpoint', '--run-root', str(root), '--node', 'architecture-review',
                         '--director-decision', decision, '--repair-owner', owner,
                         '--reason', 'Invalid owner choice must not mutate the run.', expected=2)
                self.assertEqual((root / 'state.json').read_bytes(), unchanged)


if __name__ == '__main__':
    unittest.main()

"""Synthetic public CLI boundaries, not evidence that a real Agent executed."""
from __future__ import annotations

import json
from pathlib import Path
import shlex
import subprocess
import sys
import unittest

import test_director_runtime as fixtures


class ClaudeHostLifecycleTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown

    def cli(self, *arguments, expected=0):
        result = subprocess.run([sys.executable, str(fixtures.RUNTIME_PATH), '--host', 'claude_code',
                                 *map(str, arguments)], capture_output=True, text=True)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def prepare(self):
        baseline = self.workspace / 'baseline.md'
        baseline.write_text('# Проверка\nСохранённый текст для локальной правки.', encoding='utf-8')
        packet = self.cli('init', '--workspace', self.workspace, '--request', self.request,
                          '--run-id', 'claude-lifecycle', '--operation', 'edit', '--baseline', baseline,
                          '--route', 'local-edit', '--prepare-first')
        return Path(packet['run_root']), packet

    def bind(self, root, identifier='opaque-synthetic-host-id', status='completed', expected=0):
        return self.cli('mark-spawned', '--run-root', root, '--node', 'edit', '--agent-id', identifier,
                        '--host-status', status, expected=expected)

    def test_async_completion_blocks_early_persistence_then_reuses_one_actual_binding(self):
        root, packet = self.prepare()
        self.assertNotIn('spawn_agent_call', packet)
        self.assertNotIn('mark_spawned_commands', packet)
        self.assertNotIn('fork_turns', packet)
        original_budgets = fixtures.runtime.load_state(root)['budgets']
        bound = self.bind(root, status='running')
        self.assertEqual(bound['action'], 'wait_for_host_completion')
        self.assertNotIn('wait_agent_call', bound)
        output = Path(packet['expected_output'])
        output.write_text('# Проверка\nСохранённый текст для локальной правки.', encoding='utf-8')
        rejected = self.cli('complete', '--run-root', root, '--node', 'edit', expected=2)
        self.assertIn('completion has not been observed', rejected['error'])
        self.assertFalse(fixtures.runtime.load_state(root)['nodes']['edit']['artifact_ref'])
        recovered = self.cli('prepare', '--run-root', root, '--node', 'edit')
        self.assertEqual((recovered['agent_id'], recovered['host_status']), ('opaque-synthetic-host-id', 'running'))
        self.assertNotIn('wait_agent_call', recovered)
        self.assertNotIn('claude_agent_call', recovered)
        finished = self.bind(root)
        self.assertEqual(finished['action'], 'complete_saved_result')
        stable = (root / 'state.json').read_bytes()
        self.assertIn('different agent', self.bind(root, identifier='another-synthetic-id', expected=2)['error'])
        self.assertIn('cannot be demoted', self.bind(root, status='running', expected=2)['error'])
        self.assertEqual((root / 'state.json').read_bytes(), stable)
        completed = self.cli('complete', '--run-root', root, '--node', 'edit')
        self.cli('checkpoint', '--run-root', root, '--node', 'edit', '--director-decision', 'accept', '--reason', 'Synthetic preserved local edit.')
        report = self.cli('finish', '--run-root', root, '--final-artifact-type', completed['completed']['artifact_type'],
                          '--decision', 'requested_deliverable_ready')
        self.assertEqual(report['decision'], 'requested_deliverable_ready')
        current = fixtures.runtime.load_state(root)
        self.assertEqual((len(current['invocations']), current['budgets']), (1, original_budgets))
        self.assertEqual(current['invocations'][0]['agent_id'], 'opaque-synthetic-host-id')
        self.assertEqual(fixtures.runtime.sha256_path(Path(current['final_artifact'])), fixtures.runtime.sha256_path(output))
        self.assertTrue(self.cli('complete', '--run-root', root, '--node', 'edit')['replayed'])

    def test_foreground_bind_requires_observed_status_and_rejects_generated_label(self):
        root, _ = self.prepare()
        before = (root / 'state.json').read_bytes()
        rejected = self.cli('mark-spawned', '--run-root', root, '--node', 'edit', '--agent-id', 'opaque-synthetic-host-id', expected=2)
        self.assertIn('requires observed', rejected['error'])
        for identifier in ('claude/edit_a1', '', 'has whitespace'):
            with self.subTest(identifier=identifier):
                self.bind(root, identifier=identifier, expected=2)
                self.assertEqual((root / 'state.json').read_bytes(), before)
        result = self.bind(root)
        self.assertEqual((result['action'], result['host_status']), ('complete_saved_result', 'completed'))
        self.assertNotIn('wait_agent_call', result)
        after = (root / 'state.json').read_bytes()
        self.assertTrue(self.bind(root)['replayed'])
        self.assertEqual((root / 'state.json').read_bytes(), after)

    def test_prepared_replay_does_not_claim_that_ambiguous_host_creation_never_happened(self):
        root, packet = self.prepare()
        replay = self.cli('prepare', '--run-root', root, '--node', 'edit')
        self.assertTrue(replay['replayed'])
        self.assertIn('creation is ambiguous', replay['recovery_rule'])
        self.assertEqual(replay['expected_output'], packet['expected_output'])
        state = fixtures.runtime.load_state(root)
        self.assertEqual(len(state['invocations']), 1)
        self.assertNotIn('agent_id', state['invocations'][0])

    def stop(self, root, outcome='partial', reason='Synthetic host notification: stopped at maxTurns.', identifier='opaque-synthetic-host-id', expected=0):
        return self.cli('record-stop', '--run-root', root, '--node', 'edit', '--agent-id', identifier,
                        '--outcome', outcome, '--reason', reason, expected=expected)

    def resume(self, root, expected=0):
        return self.cli('resume-attempt', '--run-root', root, '--node', 'edit',
                        '--agent-id', 'opaque-synthetic-host-id', '--reason', 'Finish saved work.', expected=expected)

    def test_partial_without_artifact_resumes_same_worker_once_and_preserves_budgets(self):
        root, packet = self.prepare()
        self.bind(root)  # Host says completed, but its payload says partial.
        original = fixtures.runtime.load_state(root)
        self.assertIn('not found', self.cli('complete', '--run-root', root, '--node', 'edit', expected=2)['error'])
        stopped = self.stop(root)
        self.assertEqual(stopped['action'], 'resolve_stopped_attempt')
        stable = (root/'state.json').read_bytes()
        self.assertTrue(self.stop(root)['replayed'])
        self.assertEqual((root/'state.json').read_bytes(), stable)
        recovered = self.cli('prepare', '--run-root', root, '--node', 'edit')
        self.assertEqual(recovered['resume_command'], stopped['resume_command'])
        self.assertNotIn('claude_agent_call', recovered)
        continued = self.resume(root)
        self.assertEqual(continued['host_resume_call']['arguments']['to'], 'opaque-synthetic-host-id')
        self.assertEqual(continued['expected_output'], packet['expected_output'])
        stable = (root/'state.json').read_bytes()
        self.assertEqual(self.resume(root)['action'], 'recover_resume_dispatch')
        self.assertEqual((root/'state.json').read_bytes(), stable)
        self.bind(root, status='running')
        Path(packet['expected_output']).write_text('# Проверка\nСохранённый текст для локальной правки.')
        self.bind(root)
        self.cli('complete', '--run-root', root, '--node', 'edit')
        current = fixtures.runtime.load_state(root)
        self.assertEqual(current['budgets'], original['budgets'])
        self.assertEqual(len(current['invocations']), 1)
        self.assertEqual(fixtures.runtime.execution_call_count(current['invocations']), 2)

    def test_second_partial_is_not_accepted_or_resumed_and_snapshots_partial_work(self):
        root, packet = self.prepare()
        state = fixtures.runtime.load_state(root)
        state['budgets']['max_total_calls'] = 2
        fixtures.runtime.save_state(root, state)
        self.bind(root)
        output = Path(packet['expected_output']); output.write_text('First incomplete section.')
        self.stop(root)
        first = fixtures.runtime.load_state(root)['nodes']['edit']['attempts'][0]['stops'][0]
        self.assertEqual(Path(first['partial_output']['path']).read_text(), 'First incomplete section.')
        self.resume(root)
        output.write_text('More incomplete work.')
        self.stop(root, reason='Second observed maxTurns stop.')
        self.assertIn('budget', self.resume(root, expected=2)['error'])
        self.assertIn('budget', self.cli('prepare', '--run-root', root, '--node', 'edit',
                                        '--retry-reason', 'Cannot bypass continuation budget.', expected=2)['error'])
        self.cli('complete', '--run-root', root, '--node', 'edit', expected=2)
        state = fixtures.runtime.load_state(root)
        self.assertIsNone(state['nodes']['edit']['artifact_ref'])
        self.assertEqual(state['nodes']['edit']['checkpoint_status'], 'pending')
        self.assertEqual(Path(first['partial_output']['path']).read_text(), 'First incomplete section.')

    def test_failed_worker_allows_source_add_and_explicit_fresh_retry_without_reset(self):
        root, packet = self.prepare()
        self.bind(root, status='running')
        before = (root/'state.json').read_bytes()
        self.stop(root, identifier='wrong-worker', expected=2)
        self.assertEqual((root/'state.json').read_bytes(), before)
        self.stop(root, outcome='failed', reason='Observed host execution error.')
        source = self.workspace/'additional-evidence.md'; source.write_text('A supplied missing fact.')
        self.cli('add-source', '--run-root', root, '--source', source, '--role', 'research', '--reason', 'Reuse supplied evidence.')
        self.resume(root, expected=2)
        fresh = self.cli('prepare', '--run-root', root, '--node', 'edit', '--retry-reason', 'Added missing evidence after observed host failure.')
        self.assertNotEqual(fresh['expected_output'], packet['expected_output'])
        state = fixtures.runtime.load_state(root)
        self.assertEqual(len(state['invocations']), 2)
        self.assertEqual(state['invocations'][0]['status'], 'interrupted')
        self.assertNotIn('agent_id', state['invocations'][1])

    def test_changed_sources_require_fresh_context_instead_of_resuming_old_worker(self):
        root, _ = self.prepare()
        self.bind(root)
        self.stop(root)
        source = self.workspace/'context.md'; source.write_text('Additional explicit task requirement.')
        self.cli('add-source', '--run-root', root, '--source', source, '--role', 'context', '--reason', 'New user input.')
        self.assertIn('bindings changed', self.resume(root, expected=2)['error'])

    def test_legacy_replan_hidden_worker_is_visible_and_can_be_settled(self):
        root, _ = self.prepare()
        self.bind(root, status='running')
        state = fixtures.runtime.load_state(root)
        plan = fixtures.runtime.current_plan(state)
        replacement = json.loads(json.dumps(plan))
        replacement['nodes'][0]['id'] = 'new-edit'
        path = self.workspace/'replacement.json'; path.write_text(json.dumps(replacement))
        refused = self.cli('plan-custom', '--run-root', root, '--plan', path, '--reason', 'Cannot hide an active worker.', expected=2)
        self.assertIn('record-stop', refused['error'])
        # Model a historical 1.5.39 plan that had already removed a running node.
        legacy = root/'plan/legacy-hidden-worker.json'; legacy.write_text(json.dumps(replacement))
        state['current_plan']['path'] = str(legacy)
        state['nodes']['new-edit'] = {'module': 'editor', 'status': 'pending', 'checkpoint_status': 'pending',
                                      'attempts': [], 'artifact_ref': None, 'last_input_signature': None}
        fixtures.runtime.save_state(root, state)
        status = self.cli('status', '--run-root', root)
        self.assertEqual(status['workers_outside_current_plan'][0]['node_id'], 'edit')
        self.bind(root)  # Actual completion can still be bound after an old replan.
        self.stop(root)
        source = self.workspace/'saved-source.md'; source.write_text('Previously downloaded source body.')
        self.cli('add-source', '--run-root', root, '--source', source, '--role', 'research', '--reason', 'Reuse saved evidence after observed stop.')
        self.assertEqual(self.cli('status', '--run-root', root)['workers_outside_current_plan'], [])

    def test_returned_initial_binding_command_handles_workspace_spaces(self):
        self.workspace = self.workspace / "workspace with spaces"
        self.workspace.mkdir()
        self.request = self.workspace / 'request.md'
        self.request.write_text('Локальная правка.', encoding='utf-8')
        root, packet = self.prepare()
        command = packet['mark_spawned_command'].replace('<ACTUAL_RETURNED_AGENT_ID>', 'synthetic-id-for-space-path')
        command = command.replace('<running|completed>', 'completed')
        arguments = shlex.split(command)
        self.assertEqual(arguments[arguments.index('--run-root') + 1], str(root.resolve()))
        result = subprocess.run(arguments, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        binding = json.loads(result.stdout)
        self.assertEqual((binding['agent_id'], binding['host_status']), ('synthetic-id-for-space-path', 'completed'))

    def test_claude_brief_uses_available_reading_tools_without_changing_bindings(self):
        from context_views import build_worker_brief
        root, packet = self.prepare()
        directory = Path(packet['prompt_path']).parent
        brief_path = directory / 'worker-brief.json'
        claude = json.loads(brief_path.read_text())
        invocation = json.loads((directory / 'invocation.json').read_text())
        build_worker_brief(invocation, directory, 'edit', host='codex')
        codex = json.loads(brief_path.read_text())
        claude_rule = claude.pop('reading_rule')
        codex_rule = codex.pop('reading_rule')
        self.assertIn('--byte-limit 24000', claude.pop('read_input_command'))
        self.assertIn('--byte-limit 8000', codex.pop('read_input_command'))
        self.assertEqual(claude.pop('reading_estimate')['byte_limit'], 24000)
        self.assertEqual(codex.pop('reading_estimate')['byte_limit'], 8000)
        self.assertEqual(claude, codex)
        self.assertIn('Read for small files and Bash', claude_rule)
        for token in ('functions.exec', 'exec_command', 'Promise.all', 'max_output_tokens'):
            self.assertNotIn(token, claude_rule)
            self.assertIn(token, codex_rule)
        for rule in (claude_rule, codex_rule):
            for marker in ('next_offset until eof', 'Unicode characters', 'UTF-8 bytes',
                           'END INPUT', 'same offset', '--sha256', 'not canonical_sha256'):
                self.assertIn(marker, rule)

        planned = self.cli('init', '--workspace', self.workspace, '--request', self.request,
                           '--run-id', 'claude-next', '--route', 'note')
        next_root = Path(planned['run_root'])
        draft = self.cli('prepare', '--run-root', next_root, '--node', 'draft')
        self.cli('mark-spawned', '--run-root', next_root, '--node', 'draft',
                 '--agent-id', 'synthetic-draft-id', '--host-status', 'completed')
        Path(draft['expected_output']).write_text(fixtures.DirectorRuntimeTests.natural_text(self))
        self.cli('complete', '--run-root', next_root, '--node', 'draft')
        checkpoint = self.cli('checkpoint', '--run-root', next_root, '--node', 'draft',
                              '--director-decision', 'accept', '--reason', 'Synthetic note.', '--prepare-next')
        review_dir = Path(checkpoint['next_invocation']['prompt_path']).parent
        reviewer = json.loads((review_dir / 'worker-brief.json').read_text())
        self.assertIn('Read for small files and Bash', reviewer['reading_rule'])
        self.assertNotIn('functions.exec', reviewer['reading_rule'])


if __name__ == '__main__':
    unittest.main()

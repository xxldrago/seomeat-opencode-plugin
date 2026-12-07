"""Fault injection in disposable Run Packs; synthetic IDs are not live host proof."""
import errno
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_director_runtime as fixtures

r = fixtures.runtime


class ReliabilityRecoveryTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown

    def cli(self, *args, expected=0):
        child = subprocess.run([sys.executable, str(fixtures.RUNTIME_PATH), '--host', 'claude_code',
                                '--response-view', 'full', *map(str, args)], capture_output=True, text=True, timeout=15)
        self.assertEqual(child.returncode, expected, child.stdout + child.stderr)
        self.assertFalse(child.stderr, child.stderr)
        return json.loads(child.stdout)

    def init(self):
        return Path(self.cli('init', '--workspace', self.workspace, '--request', self.request,
                             '--run-id', 'recovery', '--route', 'research-only')['run_root'])

    def prepare(self, root, **kwargs):
        return self.cli('prepare', '--run-root', root, '--node', 'research', **kwargs)

    def bind(self, root, identifier='synthetic-worker-01'):
        return self.cli('mark-spawned', '--run-root', root, '--node', 'research',
                        '--agent-id', identifier, '--host-status', 'completed')

    def stop(self, root, reason='Observed partial stop', **kwargs):
        return self.cli('record-stop', '--run-root', root, '--node', 'research', '--agent-id', 'synthetic-worker-01',
                        '--outcome', 'partial', '--reason', reason, **kwargs)

    def args(self, root, command, *extra):
        return r.build_parser().parse_args(['--host', 'claude_code', command, '--run-root', str(root), *map(str, extra)])

    def body(self, text='Saved finding'):
        return json.dumps({'artifact_type': 'evidence_pack', 'schema_version': 1, 'summary': text,
                           'claims': [], 'sources': [], 'unresolved_needs': ['Synthetic fixture; factual work remains.']})

    def test_not_started_releases_sources_and_reservation_without_invented_id(self):
        root = self.init(); self.prepare(root)
        args = ('record-stop', '--run-root', root, '--node', 'research', '--outcome', 'not_started',
                '--reason', 'Host rejected before creation; no worker exists')
        self.cli(*args)
        before = (root/'state.json').read_bytes()
        self.assertTrue(self.cli(*args)['replayed'])
        self.assertEqual((root/'state.json').read_bytes(), before)
        self.assertEqual(r.execution_call_count(r.load_state(root)['invocations']), 0)
        source = self.workspace/'new.md'; source.write_text('New supplied input')
        self.cli('add-source', '--run-root', root, '--source', source, '--role', 'research', '--reason', 'User supplied source')
        new = self.cli('prepare', '--run-root', root, '--node', 'research', '--retry-reason', 'Corrected source and available host')
        state = r.load_state(root)
        self.assertEqual(len(state['invocations']), 2)
        self.assertEqual(r.execution_call_count(state['invocations']), 1)
        self.assertIn('attempt-02', new['expected_output'])
        self.assertFalse(any(a.get('agent_id') for a in state['invocations']))

    def test_not_started_cannot_erase_a_bound_worker(self):
        root = self.init(); self.prepare(root); self.bind(root)
        stable = (root/'state.json').read_bytes()
        self.cli('record-stop', '--run-root', root, '--node', 'research', '--outcome', 'not_started',
                 '--reason', 'Cannot mislabel an existing worker', expected=2)
        self.assertEqual((root/'state.json').read_bytes(), stable)

    def test_exhausted_partial_delivery_then_user_continuation_preserves_history(self):
        root = self.init(); packet = self.prepare(root); self.bind(root)
        output = Path(packet['expected_output']); output.write_text(self.body('First partial'))
        self.stop(root)
        self.cli('resume-attempt', '--run-root', root, '--node', 'research', '--agent-id', 'synthetic-worker-01', '--reason', 'Finish saved work')
        self.bind(root); output.write_text(self.body('Second partial'))
        self.stop(root, 'Second observed partial stop')
        self.cli('prepare', '--run-root', root, '--node', 'research', '--retry-reason', 'No budget yet', expected=2)
        finish_args = ('finish', '--run-root', root, '--decision', 'best_effort_not_ready', '--reason', 'Research incomplete after bounded attempts')
        report = self.cli(*finish_args)
        self.assertEqual(report['task_status'], 'limited_or_blocked')
        self.assertEqual(report['publication_status'], 'not_assessed')
        self.assertEqual(report['final_artifact']['recovery_status'], 'partial_unreviewed')
        self.assertIn('Second partial', Path(report['final_artifact']['path']).read_text())
        self.assertEqual(len(report['companion_artifacts']), 2)
        self.assertIn('research', report['director_notice']['stages_requiring_disclosure'])
        self.assertTrue(self.cli(*finish_args)['replayed'])
        state = r.load_state(root)
        self.assertIsNone(state['nodes']['research']['artifact_ref'])
        self.assertEqual(r.execution_call_count(state['invocations']), 2)
        grant = ('extend-budget', '--run-root', root, '--node', 'research', '--grant-id', 'user-request-01',
                 '--calls', '1', '--reason', 'User explicitly asked to continue the saved research')
        self.cli(*grant, expected=2)
        self.cli(*grant, '--user-authorized')
        stable = (root/'state.json').read_bytes()
        self.assertTrue(self.cli(*grant, '--user-authorized')['replayed'])
        self.assertEqual((root/'state.json').read_bytes(), stable)
        fresh = self.cli('prepare', '--run-root', root, '--node', 'research', '--retry-reason', 'Explicit user continuation')
        brief = json.loads((Path(fresh['expected_output']).parent/'worker-brief.json').read_text())
        self.assertEqual(brief['recovery_context']['status'], 'unreviewed_partial')
        self.assertIn('Second partial', Path(brief['recovery_context']['partial_file']['path']).read_text())
        self.bind(root, 'synthetic-worker-02'); Path(fresh['expected_output']).write_text(self.body('Recovered output'))
        self.cli('complete', '--run-root', root, '--node', 'research')
        state = r.load_state(root)
        self.assertEqual(r.execution_call_count(state['invocations']), 3)
        self.assertTrue(state['finalization_history'])
        self.assertEqual(state['status'], 'active')
        self.assertTrue(Path(report['final_artifact']['path']).is_file())
        latest = self.cli('finish', '--run-root', root, '--decision', 'best_effort_not_ready')
        self.assertEqual(latest['final_artifact']['recovery_status'], 'registered_candidate')
        self.assertIn('Recovered output', Path(latest['final_artifact']['path']).read_text())

    def test_report_without_output_and_ready_cannot_be_fabricated(self):
        root = self.init(); self.prepare(root)
        self.cli('finish', '--run-root', root, '--decision', 'requested_deliverable_ready', expected=2)
        report = self.cli('finish', '--run-root', root, '--decision', 'blocked_by_missing_input', '--reason', 'Host unavailable')
        self.assertEqual(report['final_artifact']['artifact_type'], 'recovery_report')
        self.assertEqual(report['active_workers'], ['research'])
        self.assertIn('Выходных материалов ещё нет', Path(report['final_artifact']['path']).read_text())
        self.assertEqual(r.load_state(root)['nodes']['research']['status'], 'prepared')

    def test_later_prose_is_delivered_ahead_of_an_earlier_research_partial(self):
        root = self.init(); packet = self.prepare(root); self.bind(root)
        Path(packet['expected_output']).write_text(self.body()); self.stop(root)
        plan = r.current_plan(r.load_state(root)); plan['operation'] = 'create'
        plan['nodes'].append({'id': 'draft', 'module': 'writer', 'depends_on': [], 'objective': 'Independent synthetic prose'})
        path = self.workspace/'continued-plan.json'; r.write_json(path, plan)
        self.cli('plan-custom', '--run-root', root, '--plan', path, '--reason', 'Use saved work with independent drafting')
        packet = self.cli('prepare', '--run-root', root, '--node', 'draft')
        self.cli('mark-spawned', '--run-root', root, '--node', 'draft', '--agent-id', 'synthetic-writer', '--host-status', 'completed')
        Path(packet['expected_output']).write_text('# Сохранённая статья\n\nТестовый текст, который должен получить пользователь.')
        self.cli('complete', '--run-root', root, '--node', 'draft')
        report = self.cli('finish', '--run-root', root, '--decision', 'best_effort_not_ready')
        self.assertEqual(report['final_artifact']['artifact_type'], 'draft_content')
        self.assertEqual(len(report['companion_artifacts']), 2)
        self.assertIn('research', report['director_notice']['stages_requiring_disclosure'])

    def test_unreadable_preparation_journal_does_not_block_nonready_report(self):
        root = self.init(); (root/'transactions').mkdir()
        journal = root/'transactions/prepare-research.json'; journal.write_text('{broken journal')
        report = self.cli('finish', '--run-root', root, '--decision', 'best_effort_not_ready', '--reason', 'Interrupted preparation')
        self.assertEqual(report['final_artifact']['artifact_type'], 'recovery_report')
        self.assertIn('Uncommitted', report['delivery_limitations'][0]['reason'])
        self.assertEqual(journal.read_text(), '{broken journal')
        self.prepare(root)
        state = r.load_state(root)
        self.assertEqual(state['status'], 'active')
        saved = Path(state['preparation_recovery'][0]['preserved_journal'])
        self.assertEqual(saved.read_text(), '{broken journal')
        self.assertTrue(Path(report['presentation_artifact']['path']).is_file())

    def test_failed_prepare_before_commit_preserves_orphan_and_replays(self):
        root = self.init()
        with patch.object(r, 'build_worker_brief', side_effect=OSError(errno.ENOSPC, 'Injected brief write failure')):
            with self.assertRaises(OSError):
                r.command_prepare(self.args(root, 'prepare', '--node', 'research'))
        packet = self.prepare(root)
        state = r.load_state(root)
        self.assertEqual(len(state['invocations']), 1)
        self.assertEqual(state['nodes']['research']['status'], 'prepared')
        orphan = Path(state['preparation_recovery'][0]['preserved_directory'])
        self.assertTrue((orphan/'invocation.json').is_file())
        self.assertTrue(Path(packet['prompt_path']).is_file())

    def test_packet_write_precedes_state_and_old_missing_packet_is_rebuilt(self):
        root = self.init(); original = r.write_json
        def fail_packet(path, value):
            if path.name == 'prepare-packet.json': raise OSError(errno.ENOSPC, 'Injected packet write failure')
            return original(path, value)
        with patch.object(r, 'write_json', side_effect=fail_packet):
            with self.assertRaises(OSError): r.command_prepare(self.args(root, 'prepare', '--node', 'research'))
        self.assertEqual(r.load_state(root)['nodes']['research']['status'], 'pending')
        packet = self.prepare(root)
        path = Path(packet['expected_output']).parent/'prepare-packet.json'
        path.unlink()  # Historical 1.5.40 interrupted commit fixture.
        rebuilt = self.prepare(root)
        self.assertTrue(rebuilt['replayed'])
        self.assertEqual(rebuilt['claude_agent_call'], packet['claude_agent_call'])
        self.assertEqual(len(r.load_state(root)['invocations']), 1)

    def test_prepare_state_write_failure_commits_journal_before_next_mutation(self):
        root = self.init()
        with patch.object(r, 'save_state', side_effect=OSError(errno.ENOSPC, 'Injected state commit failure')):
            with self.assertRaises(OSError): r.command_prepare(self.args(root, 'prepare', '--node', 'research'))
        self.assertEqual(r.load_state(root)['nodes']['research']['status'], 'pending')
        self.assertTrue(list((root/'transactions').glob('*.json')))
        self.cli('record-stop', '--run-root', root, '--node', 'research', '--outcome', 'not_started', '--reason', 'Host was never called')
        state = r.load_state(root)
        self.assertEqual(len(state['invocations']), 1)
        self.assertEqual(state['nodes']['research']['status'], 'interrupted')
        self.assertEqual(list((root/'transactions').glob('*.json')), [])

    def test_stop_state_failure_reuses_snapshot_and_preserves_legacy_orphan(self):
        root = self.init(); packet = self.prepare(root); self.bind(root)
        output = Path(packet['expected_output']); output.write_text(self.body())
        legacy = output.with_name('partial-output-01.json'); legacy.write_bytes(output.read_bytes())
        args = self.args(root, 'record-stop', '--node', 'research', '--agent-id', 'synthetic-worker-01', '--outcome', 'partial', '--reason', 'Observed partial stop')
        with patch.object(r, 'save_state', side_effect=OSError(errno.ENOSPC, 'Injected stop commit failure')):
            with self.assertRaises(OSError): r.command_record_stop(args)
        self.stop(root)
        state = r.load_state(root); snapshot = state['invocations'][0]['stops'][0]['partial_output']
        self.assertEqual(snapshot['path'], str(legacy))
        self.assertEqual(len(list(output.parent.glob('partial-output-*.json'))), 1)
        self.assertEqual(snapshot['sha256'], r.sha256_path(output))

    def test_source_state_failure_preserves_orphan_and_allows_same_source_retry(self):
        root = self.init(); source = self.workspace/'added.md'; source.write_text('Supplied source')
        args = self.args(root, 'add-source', '--source', source, '--role', 'research', '--reason', 'User supplied input')
        with patch.object(r, 'save_state', side_effect=OSError(errno.ENOSPC, 'Injected source commit failure')):
            with self.assertRaises(OSError): r.command_add_source(args)
        self.cli('add-source', '--run-root', root, '--source', source, '--role', 'research', '--reason', 'User supplied input')
        state = r.load_state(root)
        self.assertTrue(Path(state['source_recovery'][0]['preserved_directory']).is_dir())
        bundle = r.read_json(Path(r.latest_artifacts(state)['source_bundle']['path']))
        self.assertEqual(len(bundle['sources']), 1)
        self.assertEqual(r.sha256_path(Path(bundle['sources'][0]['path'])), r.sha256_path(source))

    def test_recovery_finish_commit_failure_is_idempotent(self):
        root = self.init(); packet = self.prepare(root); self.bind(root)
        Path(packet['expected_output']).write_text(self.body()); self.stop(root)
        args = self.args(root, 'finish', '--decision', 'best_effort_not_ready', '--reason', 'Incomplete work')
        with patch.object(r, 'save_state', side_effect=OSError(errno.ENOSPC, 'Injected finish state failure')):
            with self.assertRaises(OSError): r.command_finish(args)
        destinations = list((root/'outputs').glob('recovery-*')); self.assertEqual(len(destinations), 1)
        before = (destinations[0]/'material-report.json').read_bytes()
        self.cli('finish', '--run-root', root, '--decision', 'best_effort_not_ready', '--reason', 'Incomplete work')
        self.assertEqual((destinations[0]/'material-report.json').read_bytes(), before)
        self.assertEqual(len(list((root/'outputs').glob('recovery-*'))), 1)

    def test_corrupted_partial_is_reported_not_delivered_or_accepted(self):
        root = self.init(); packet = self.prepare(root); self.bind(root)
        Path(packet['expected_output']).write_text(self.body()); self.stop(root)
        ref = r.load_state(root)['invocations'][0]['stops'][0]['partial_output']
        Path(ref['path']).write_text('Injected external corruption')
        report = self.cli('finish', '--run-root', root, '--decision', 'best_effort_not_ready')
        self.assertEqual(report['companion_artifacts'], [])
        self.assertIn('SHA changed', report['delivery_limitations'][0]['reason'])
        self.assertEqual(report['final_artifact']['artifact_type'], 'recovery_report')

    def test_wrong_nested_types_are_controlled_errors_before_persistence(self):
        root = self.init(); packet = self.prepare(root); self.bind(root)
        output = Path(packet['expected_output']); output.write_text(json.dumps({
            'artifact_type': 'evidence_pack', 'schema_version': 1, 'summary': 'Malformed model output', 'claims': None}))
        count = len(list((root/'artifacts').rglob('*')))
        result = self.cli('complete', '--run-root', root, '--node', 'research', expected=2)
        self.assertIn('evidence_pack.claims must be array', result['error'])
        self.assertEqual(len(list((root/'artifacts').rglob('*'))), count)
        self.assertIsNone(r.load_state(root)['nodes']['research']['artifact_ref'])
        for module, kind, field in [('content-architect', 'content_blueprint', 'blocks'),
                                    ('semantic-interpreter', 'semantic_brief', 'concepts')]:
            output.write_text(json.dumps({'artifact_type': kind, 'schema_version': 1, 'summary': 'Wrong type', field: None}))
            with self.assertRaisesRegex(r.RuntimeErrorWithCode, field + ' must be array'):
                r.validate_module_output(output, r.load_modules()[module])
        output.write_text(self.body('Format corrected without another worker'))
        self.cli('complete', '--run-root', root, '--node', 'research')
        self.assertEqual(len(r.load_state(root)['invocations']), 1)

    def test_quality_failure_is_disclosed_in_compact_final_result(self):
        root = self.init(); packet = self.prepare(root); self.bind(root)
        Path(packet['expected_output']).write_text(self.body())
        self.cli('complete', '--run-root', root, '--node', 'research')
        self.cli('checkpoint', '--run-root', root, '--node', 'research', '--director-decision', 'block',
                 '--reason', 'Required facts could not be verified')
        report = self.cli('finish', '--run-root', root, '--decision', 'best_effort_not_ready')
        compact = r.model_response(report, 'claude_code')
        self.assertEqual(compact['stage_outcomes'][0]['quality_status'], 'not_accepted')
        self.assertIn('could not be verified', compact['stage_outcomes'][0]['reason'])
        self.assertTrue(compact['director_notice']['must_disclose'])
        self.assertIn('не принят', Path(report['presentation_artifact']['path']).read_text())


if __name__ == '__main__': unittest.main()

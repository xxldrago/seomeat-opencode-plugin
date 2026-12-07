from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RUNTIME_ROOT))
os.environ.setdefault('SUPER_UK_SYSTEM_ROOT', str(SKILL_ROOT / 'references/system'))

from super_uk_content.learning import (
    _training_review_orchestration,
    _validate_project_learning_intake_for_apply,
    import_training_reference,
    submit_project_learning_review,
    verify_training_review_hashes,
)
from super_uk_content.project_pack import init_project
from super_uk_content.utils import read_data, runtime_cli_entrypoint, sha256_file, stable_hash


class TrainingReviewRootPathsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / 'Проект с пробелами'
        self.worker = self.base / 'fresh worker cwd'
        self.worker.mkdir()
        init_project(self.root, 'Training root binding test')
        self.manifest = self.root / 'project-pack/manifest.json'
        self.profile = self.root / 'project-pack/profiles/humanization/default.yaml'
        self.profile_before = self.profile.read_bytes()
        source = self.base / 'feedback reference.md'
        source.write_text('Lead with the useful answer, then explain the details.', encoding='utf-8')
        imported = import_training_reference(
            self.root, 'humanization', source,
            expected_manifest_sha256=sha256_file(self.manifest),
        )
        self.imported_path = self.root / 'project-pack' / imported['source_ref']
        imported_receipt = self.base / 'imported.json'
        imported_receipt.write_text(json.dumps(imported), encoding='utf-8')
        value_path = self.base / 'new-value.json'
        value_path.write_text(json.dumps(['empty framing before the useful answer']), encoding='utf-8')
        preview = self.base / 'preview.json'
        preview.write_text(json.dumps({'subjective_change': True, 'example': 'Begin with the useful answer.'}), encoding='utf-8')
        self.cli = runtime_cli_entrypoint(RUNTIME_ROOT / 'super_uk_content/learning.py')
        prepared = subprocess.run([
            sys.executable, str(self.cli), 'project-learning-prepare',
            '--root', str(self.root), '--target-file', 'profiles/humanization/default.yaml',
            '--field', 'watchlist', '--new-value', str(value_path), '--behavior-preview', str(preview),
            '--feedback-kind', 'user_correction', '--feedback-text', 'Start with the answer.',
            '--producer-id', 'producer:path-regression',
            '--expected-manifest-sha256', sha256_file(self.manifest),
            '--training-reference', str(imported_receipt),
        ], cwd=self.worker, capture_output=True, text=True)
        self.assertEqual(prepared.returncode, 0, prepared.stdout + prepared.stderr)
        self.prepared = json.loads(prepared.stdout)
        self.orchestration = self.prepared['review_orchestration']
        self.intake_path = self.root / 'project-pack' / self.prepared['intake_ref']
        self.intake = read_data(self.intake_path)

    def record_synthetic_receipt(self, cwd):
        message = self.orchestration['spawn_agent_call']['message']
        command = message.split('the following exact command surface: ', 1)[1].split('. Return the verdict', 1)[0]
        command = command.replace('<timezone-aware-ISO-8601>', '2026-09-06T12:00:00+00:00')
        command = command.replace('<honest-verdict>', 'fail')
        command = command.replace('[--finding <finding>] [--blocker <blocker>]',
                                  "--blocker 'Synthetic path regression only; no actual review performed.'")
        arguments = shlex.split(command)
        self.assertEqual(arguments[0], 'python3')
        self.assertEqual(Path(arguments[1]), self.cli)
        arguments[0] = sys.executable
        before_manifest = self.manifest.read_bytes()
        completed = subprocess.run(arguments, cwd=cwd, capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        receipt = read_data(self.orchestration['review_receipt_ref'])
        for key, value in self.prepared['review_bindings'].items():
            self.assertEqual(receipt[key], value, key)
        self.assertEqual(receipt['verdict'], 'fail')
        self.assertEqual(self.manifest.read_bytes(), before_manifest)
        self.assertEqual(self.profile.read_bytes(), self.profile_before)

    def run_hash_check(self, packet=None):
        packet = packet or self.orchestration
        command = packet['hash_check_command']
        self.assertLess(len(command), 2000)
        self.assertIn('PYTHONDONTWRITEBYTECODE=1', command)
        self.assertIn('training-review-hash-check', command)
        self.assertIn(shlex.quote(str(self.cli)), command)
        self.assertNotIn('python3 -c', command)
        self.assertNotIn('def verify_training_review_hashes', command)

        def snapshot():
            return {str(path.relative_to(self.base)):
                    (sha256_file(path), path.stat().st_mtime_ns)
                    if path.is_file() else None
                    for path in self.base.rglob('*')}

        before = snapshot()
        environment = dict(os.environ)
        environment['PYTHONPYCACHEPREFIX'] = str(self.base / 'must-not-create-pycache')
        completed = subprocess.run(command, shell=True, executable='/bin/sh',
            cwd=self.worker, env=environment, capture_output=True, text=True)
        self.assertEqual(snapshot(), before, 'read-only check changed workspace files or mtimes')
        self.assertNotIn('Traceback', completed.stderr)
        self.assertLess(len(completed.stdout), 6000)
        result = json.loads(completed.stdout)
        self.assertFalse(result['writes_performed'])
        self.assertEqual(result['scope'], 'hash_integrity_only')
        return completed, result

    def test_emitted_hash_check_uses_parsed_yaml_and_actual_source_bytes_without_writes(self):
        profile_hash = stable_hash(read_data(self.profile))
        self.assertNotEqual(sha256_file(self.profile), profile_hash)
        self.assertEqual(self.intake['target_profile_sha256'], profile_hash)
        completed, result = self.run_hash_check()
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(result['status'], 'pass')
        checks = {row['name']: row for row in result['checks']}
        self.assertEqual(checks['baseline.review']['actual'], profile_hash)
        self.assertEqual(checks['baseline.review']['domain'], 'canonical-object')
        self.assertEqual(checks['candidate.review']['actual'], self.intake['candidate_sha256'])
        self.assertEqual(checks['source.1']['actual'], sha256_file(self.imported_path))
        self.assertEqual(checks['source.1']['domain'], 'raw-file')
        self.assertEqual(checks['source.0']['domain'], 'utf8-text')
        self.assertFalse(Path(self.orchestration['review_receipt_ref']).exists())
        message = self.orchestration['spawn_agent_call']['message']
        self.assertIn('A YAML file SHA is not its profile binding', message)
        self.assertIn('A hash pass is not a quality verdict or activation permission', message)
        self.assertIn(self.orchestration['hash_check_command'], message)

    def test_emitted_hash_check_rejects_changed_profile_without_writes(self):
        self.profile.write_bytes(self.profile_before + b'\nexternal_change: true\n')
        completed, result = self.run_hash_check()
        self.assertEqual(completed.returncode, 1)
        self.assertEqual(result['status'], 'fail')
        self.assertTrue(any(row['name'] == 'baseline.review' and row['status'] == 'fail'
                            for row in result['checks']))

    def test_emitted_hash_check_rejects_changed_source_without_writes(self):
        self.imported_path.write_text('Externally changed source.', encoding='utf-8')
        completed, result = self.run_hash_check()
        self.assertEqual(completed.returncode, 1)
        self.assertEqual(result['status'], 'fail')
        self.assertEqual(result['failed_check'], 'source.1')

    def test_current_failed_review_intake_can_be_inspected_but_old_packet_and_apply_fail(self):
        # Unit-only failing reviewer receipt: no independent model review is claimed.
        self.record_synthetic_receipt(self.worker)
        receipt = read_data(self.orchestration['review_receipt_ref'])
        submit_project_learning_review(self.root, intake_ref=self.prepared['intake_ref'],
            receipt=receipt, expected_manifest_sha256=sha256_file(self.manifest))
        failed_intake = read_data(self.intake_path)
        self.assertEqual(failed_intake['status'], 'review_failed')
        self.assertNotEqual(failed_intake['intake_sha256'], self.intake['intake_sha256'])
        old_completed, old_result = self.run_hash_check()
        self.assertEqual(old_completed.returncode, 1)
        self.assertEqual(old_result['checks'][0]['name'], 'intake.packet')
        self.assertEqual(old_result['checks'][0]['status'], 'fail')
        current_packet = _training_review_orchestration(project_root=self.root,
            intake_ref=self.prepared['intake_ref'], intake_id=failed_intake['intake_id'])
        completed, result = self.run_hash_check(current_packet)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(read_data(self.intake_path)['status'], 'review_failed')
        with self.assertRaisesRegex(ValueError, 'intake contract is invalid'):
            _validate_project_learning_intake_for_apply(self.root / 'project-pack',
                self.prepared['intake_ref'], failed_intake['proposal'], read_data(self.profile))
        self.assertEqual(self.profile.read_bytes(), self.profile_before)

    def test_emitted_hash_check_returns_compact_failure_for_nonobject_intake(self):
        for invalid in ('[]', 'null'):
            with self.subTest(invalid=invalid):
                self.intake_path.write_text(invalid, encoding='utf-8')
                completed, result = self.run_hash_check()
                self.assertEqual(completed.returncode, 1)
                self.assertEqual(result['error'], 'declared_input_validation_failed:TypeError')
                self.assertEqual(result['failed_check'], 'intake.packet')

    def test_changed_intake_is_rejected_before_following_declared_references(self):
        changed = deepcopy(self.intake)
        changed['target_file'] = 'profiles/humanization/unknown.yaml'
        changed['intake_sha256'] = stable_hash({key: value for key, value in changed.items()
                                               if key != 'intake_sha256'})
        with patch('super_uk_content.learning.read_data', return_value=changed) as reader:
            result = verify_training_review_hashes(self.root, self.prepared['intake_ref'],
                                                  self.intake['intake_sha256'])
        self.assertEqual(result['status'], 'fail')
        self.assertEqual(result['checks'][0]['status'], 'fail')
        reader.assert_called_once_with(self.intake_path)

    def test_external_root_packet_is_closed_absolute_and_ignores_foreign_cwd_intake(self):
        scope = self.orchestration['subagent_scope_contract']
        self.assertEqual(set(scope['read_paths']), {
            str(self.intake_path), str(self.profile), str(self.imported_path),
        })
        self.assertTrue(all(Path(path).is_absolute() and Path(path).is_file() for path in scope['read_paths']))
        receipt_path = Path(self.orchestration['review_receipt_ref'])
        self.assertTrue(receipt_path.is_absolute())
        self.assertEqual(receipt_path.parent, self.root)
        self.assertEqual(scope['write_paths'], [str(receipt_path)])
        self.assertEqual(scope['project_pack_root'], str(self.root / 'project-pack'))
        message = self.orchestration['spawn_agent_call']['message']
        for path in scope['read_paths']:
            self.assertIn(shlex.quote(path), message)
        self.assertIn('do not read its Python source', message)
        self.assertEqual(self.orchestration['spawn_agent_call']['fork_turns'], 'none')
        self.assertIn('run_training_review_record', self.orchestration['parent_forbidden_actions'])

        foreign_intake = self.worker / 'project-pack' / self.prepared['intake_ref']
        foreign_intake.parent.mkdir(parents=True)
        decoy = deepcopy(self.intake)
        decoy['review_bindings']['candidate_sha256'] = 'f' * 64
        foreign_intake.write_text(json.dumps(decoy), encoding='utf-8')
        foreign_before = foreign_intake.read_bytes()
        self.record_synthetic_receipt(self.worker)
        self.assertEqual(foreign_intake.read_bytes(), foreign_before)
        self.assertFalse((self.worker / receipt_path.name).exists())

    def test_same_cwd_still_writes_receipt_to_project_without_activation(self):
        self.record_synthetic_receipt(self.root)
        self.assertFalse(self.prepared['activation_performed'])
        self.assertEqual(self.prepared['proposal']['status'], 'awaiting_consent')
        self.assertEqual(self.intake['activation_policy'], {
            'automatic_activation': False, 'independent_pass_required': True,
            'explicit_consent_required': True, 'apply_surface': 'apply_project_correction',
        })
        self.assertFalse(Path(self.prepared['intake_ref']).is_absolute())
        self.assertNotIn(str(self.root), json.dumps(self.intake))
        self.assertTrue(all(not Path(binding['source_ref'].split('#', 1)[0]).is_absolute()
                            for binding in self.intake['source_bindings']))

    def test_claude_packet_uses_native_agent_and_preserves_source_bindings(self):
        plugin = self.base / 'native-claude-plugin'
        (plugin / '.claude-plugin').mkdir(parents=True)
        (plugin / '.claude-plugin/plugin.json').write_text('{"name":"seomeat-copywriter-killer"}')
        cli = plugin / 'scripts/super_uk_content_cli.py'
        before_intake = self.intake_path.read_bytes()
        with patch('super_uk_content.learning.runtime_cli_entrypoint', return_value=cli):
            packet = _training_review_orchestration(project_root=self.root,
                intake_ref=self.prepared['intake_ref'], intake_id=self.intake['intake_id'])
        self.assertEqual(packet['required_host_recipient'], 'Agent')
        self.assertNotIn('spawn_agent_call', packet)
        self.assertNotIn('functions.collaboration', json.dumps(packet))
        call = packet['claude_agent_call']
        self.assertEqual(call['tool'], 'Agent')
        self.assertEqual(call['arguments']['subagent_type'], 'general-purpose')
        self.assertNotIn('fork_turns', call['arguments'])
        self.assertNotIn('run_in_background', call['arguments'])
        self.assertNotIn('model', call['arguments'])
        self.assertEqual(packet['accepted_spawn_receipt_fields'], ['agentId', 'agent_id'])
        self.assertEqual(packet['review_receipt_ref'], self.orchestration['review_receipt_ref'])
        self.assertEqual(packet['subagent_scope_contract']['read_paths'],
                         self.orchestration['subagent_scope_contract']['read_paths'])
        self.assertEqual(packet['subagent_scope_contract']['runtime_entrypoint'], str(cli))
        self.assertIn('training-review-record', call['arguments']['prompt'])
        self.assertIn('run_training_review_record', packet['parent_forbidden_actions'])
        recovery = packet['reviewer_recovery_contract']
        self.assertEqual(recovery['max_followup_attempts_per_terminal_event'], 1)
        self.assertEqual(recovery['required_host_recipient'], 'SendMessage')
        self.assertEqual(recovery['target'], '<ACTUAL_RETURNED_AGENT_ID>')
        self.assertEqual(self.intake_path.read_bytes(), before_intake)
        self.assertEqual(self.profile.read_bytes(), self.profile_before)
        self.assertFalse(Path(packet['review_receipt_ref']).exists())

    def test_foreign_root_and_mismatched_intake_id_cannot_create_a_packet(self):
        with self.assertRaises(FileNotFoundError):
            _training_review_orchestration(project_root=self.worker,
                intake_ref=self.prepared['intake_ref'], intake_id=self.intake['intake_id'])
        with self.assertRaisesRegex(ValueError, 'path escapes project root'):
            _training_review_orchestration(project_root=self.worker,
                intake_ref=str(self.intake_path), intake_id=self.intake['intake_id'])
        with self.assertRaisesRegex(ValueError, 'training_review_intake_id_mismatch'):
            _training_review_orchestration(project_root=self.root,
                intake_ref=self.prepared['intake_ref'], intake_id='learning-intake-foreign')


if __name__ == '__main__':
    unittest.main()

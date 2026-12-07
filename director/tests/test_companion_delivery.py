"""Real file/CLI boundary fixtures; synthetic worker results are not live receipts."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest

import test_director_runtime as fixtures

runtime = fixtures.runtime


class CompanionDeliveryTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli
    scorecard_path = fixtures.DirectorRuntimeTests.scorecard_path

    def note(self):
        return '# Бюджет команды\n\n' + ('Команда проверяет исходные условия перед расчётом бюджета. ' * 32)

    def start(self, *, editor=False, semantic=False):
        self.request.write_text('Напиши записку 220–320 слов. Отдельно приложи sources.md. При правке сохрани записку и её приложения.')
        root = Path(self.cli('init', '--workspace', str(self.workspace), '--request', str(self.request),
                             '--run-id', 'companions', '--operation', 'create')['run_root'])
        if semantic:
            path = self.workspace/'accepted.json'
            path.write_text(json.dumps({'artifact_type': 'semantic_brief', 'schema_version': 1,
                                        'summary': 'Fixture only.', 'concepts': []}))
            self.cli('import-artifact', '--run-root', str(root), '--artifact-type', 'semantic_brief',
                     '--path', str(path), '--reason', 'Deterministic collision fixture')
        nodes = [{'id': 'write', 'module': 'writer', 'depends_on': [], 'objective': 'Note and separate source report.'}]
        if editor:
            nodes.append({'id': 'edit', 'module': 'editor', 'depends_on': ['write'], 'objective': 'Preserve note and companions.'})
        nodes.append({'id': 'review', 'module': 'publication-reviewer', 'depends_on': ['edit' if editor else 'write'],
                      'objective': 'Review exact note and declared supporting files.'})
        plan = self.workspace/'plan.json'
        plan.write_text(json.dumps({'schema_version': 1, 'route_id': 'companion-fixture', 'operation': 'create',
                                    'goal': 'Deterministic companion delivery boundaries', 'nodes': nodes}))
        self.cli('plan-custom', '--run-root', str(root), '--plan', str(plan), '--reason', 'Code test, no live model')
        return root

    def prepare(self, root, node, issue=None):
        args = ['prepare', '--run-root', str(root), '--node', node]
        if issue: args += ['--repair-issue', issue]
        packet = self.cli(*args)
        # Test fixture handle, never reported as actual host/model evidence.
        self.cli('mark-spawned', '--run-root', str(root), '--node', node,
                 '--agent-id', '/root/'+packet['spawn_agent_call']['arguments']['task_name'])
        return packet, json.loads((Path(packet['expected_output']).parent/'worker-brief.json').read_text())

    def write_output(self, packet, body, companion=None, name='sources.md'):
        output = Path(packet['expected_output']); output.write_text(body)
        if companion is not None:
            path = output.parent/name; path.parent.mkdir(parents=True, exist_ok=True); path.write_text(companion)
            (output.parent/'delivery-files.json').write_text(json.dumps({'schema_version': 1, 'files': [name]}))
        return output

    def complete(self, root, node, *, decision='accept', resolved=None):
        args = ['complete', '--run-root', str(root), '--node', node]
        if resolved: args += ['--resolved-issue', resolved]
        result = self.cli(*args)
        checkpoint = self.cli('checkpoint', '--run-root', str(root), '--node', node,
                              '--director-decision', decision, '--reason', 'Deterministic file/contract evidence')
        return result, checkpoint

    def review_value(self, brief, *, hashes=None, issue=None):
        content = brief['selected_content']
        return {'artifact_type': 'quality_review', 'schema_version': 1, 'summary': 'Synthetic boundary judgment.',
                'verdict': 'repair' if issue else 'pass', 'reviewed_content_sha256': content['sha256'],
                'reviewed_asset_sha256s': hashes if hashes is not None else [row['sha256'] for row in content.get('assets', [])],
                'semantic_coverage': {'residual_reviews': []}, 'issues': [issue] if issue else []}

    def test_normalized_declarations_reject_metadata_aliases_and_duplicates(self):
        primary = self.workspace/'draft.md'; primary.write_text(self.note())
        manifest = self.workspace/'delivery-files.json'
        self.assertIsNone(runtime.declared_delivery_files(primary))
        for name in ('./delivery-files.json', './draft.md', './worker-brief.json', 'folder/../sources.md'):
            with self.subTest(name=name):
                manifest.write_text(json.dumps({'schema_version': 1, 'files': [name]}))
                with self.assertRaises(runtime.RuntimeErrorWithCode): runtime.declared_delivery_files(primary)
        (self.workspace/'sources.md').write_text('A real companion.')
        manifest.write_text(json.dumps({'schema_version': 1, 'files': ['sources.md', './sources.md']}))
        with self.assertRaisesRegex(runtime.RuntimeErrorWithCode, 'Duplicate'): runtime.declared_delivery_files(primary)
        manifest.write_text(json.dumps({'schema_version': 1, 'files': []}))
        self.assertEqual(runtime.declared_delivery_files(primary), [])
        self.assertEqual(primary.read_text(), self.note())

    def test_generated_companion_collision_rejects_before_any_finish_writes(self):
        root = self.start(semantic=True)
        packet, _ = self.prepare(root, 'write')
        self.write_output(packet, self.note(), 'User-authored report must not be overwritten.', name='seo-report.md')
        self.complete(root, 'write')
        stored = runtime.latest_artifacts(runtime.load_state(root))['draft_content']
        before = {ref['path']: Path(ref['path']).read_bytes() for ref in [stored, *stored['assets']]}
        # A limited finish still must not overwrite an accepted source artifact.
        before_outputs = {str(p): p.read_bytes() for p in (root/'outputs').rglob('*') if p.is_file()}
        failed = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'draft_content',
                          '--decision', 'best_effort_not_ready', expected=2)
        self.assertIn('collides with another final destination', failed['error'])
        self.assertEqual(before_outputs, {str(p): p.read_bytes() for p in (root/'outputs').rglob('*') if p.is_file()})
        self.assertFalse((root/'reports/material-report.json').exists())
        self.assertEqual(before, {path: Path(path).read_bytes() for path in before})

    def test_note_volume_companion_review_and_final_bytes_are_separate(self):
        root = self.start()
        packet, _ = self.prepare(root, 'write')
        output = self.write_output(packet, self.note(), '# Sources\n' + ('Supporting passage with a precise scope. ' * 200))
        raw = output.read_bytes(); result, _ = self.complete(root, 'write')
        self.assertGreaterEqual(result['checkpoint_observation']['metrics']['word_count'], 220)
        self.assertLessEqual(result['checkpoint_observation']['metrics']['word_count'], 320)
        stored = runtime.latest_artifacts(runtime.load_state(root))['draft_content']
        self.assertEqual(Path(stored['path']).read_bytes(), raw)
        self.assertEqual(stored['assets'][0]['delivery_role'], 'companion')
        packet, brief = self.prepare(root, 'review')
        self.write_output(packet, json.dumps(self.review_value(brief, hashes=[])))
        result, _ = self.complete(root, 'review', decision='repair')
        finding = next(row for row in result['checkpoint_observation']['findings'] if row['id'].endswith('unreviewed-assets'))
        self.assertEqual(finding['severity'], 'major')
        packet, brief = self.prepare(root, 'review', issue=finding['id'])
        self.write_output(packet, json.dumps(self.review_value(brief)))
        self.complete(root, 'review')
        report = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'draft_content',
                          '--decision', 'publication_ready', '--scorecard', str(self.scorecard_path('publication_ready')))
        final = Path(report['final_artifact']['path'])
        self.assertEqual(final.read_bytes(), raw)
        manifest = json.loads((final.parent/'delivery-manifest.json').read_text())
        self.assertEqual(manifest['final_sha256'], runtime.sha256_path(final))
        for ref in manifest['assets']:
            self.assertEqual(ref['sha256'], runtime.sha256_path(Path(ref['path'])))
        self.assertEqual((final.parent/'sources.md').read_bytes(), Path(stored['assets'][0]['path']).read_bytes())

    def test_editor_preserves_bound_companions_and_asset_only_repair_needs_new_review(self):
        root = self.start(editor=True)
        packet, _ = self.prepare(root, 'write')
        output = self.write_output(packet, self.note(), '# Sources\nOld passage.\n![Scope](support/scope.svg)')
        svg = output.parent/'support/scope.svg'; svg.parent.mkdir(); svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"><rect width="20" height="20"/></svg>')
        (output.parent/'unrelated.txt').write_text('Do not inherit arbitrary files.')
        self.complete(root, 'write')
        first = runtime.latest_artifacts(runtime.load_state(root))['draft_content']
        original = {row['path']: Path(row['path']).read_bytes() for row in [first, *first['assets']]}
        packet, _ = self.prepare(root, 'edit')
        raw = self.write_output(packet, self.note())
        self.complete(root, 'edit')
        preserved = runtime.latest_artifacts(runtime.load_state(root))['edited_content']
        self.assertEqual({row['relative_path']: row['sha256'] for row in preserved['assets']},
                         {row['relative_path']: row['sha256'] for row in first['assets']})
        self.assertEqual(raw.read_text(), self.note())
        self.assertFalse((raw.parent/'sources.md').exists())
        self.assertEqual({row['relative_path'] for row in preserved['assets']}, {'sources.md', 'support/scope.svg'})
        packet, brief = self.prepare(root, 'review')
        first_signature = runtime.load_state(root)['nodes']['review']['attempts'][-1]['input_signature']
        issue = {'id': 'source-passage', 'severity': 'major', 'repair_owner_node': 'edit',
                 'repair_scope': 'Replace only the source passage.', 'acceptance_criterion': 'Companion gives the correct supporting passage.'}
        self.write_output(packet, json.dumps(self.review_value(brief, issue=issue)))
        self.complete(root, 'review', decision='repair')
        old_review = copy.deepcopy(runtime.load_state(root)['nodes']['review']['artifact_ref'])
        packet, _ = self.prepare(root, 'edit', issue='source-passage')
        self.write_output(packet, self.note(), '# Sources\nCorrected supporting passage.')
        self.complete(root, 'edit', resolved='source-passage')
        state = runtime.load_state(root); current = runtime.latest_artifacts(state)['edited_content']
        self.assertEqual(current['sha256'], first['sha256'])
        self.assertNotEqual(current['assets'][0]['sha256'], preserved['assets'][0]['sha256'])
        self.assertEqual({row['relative_path'] for row in current['assets']}, {'sources.md'})
        packet, brief = self.prepare(root, 'review')
        prior = brief['input_artifacts']['previous_review']
        prior_value = json.loads(Path(prior['path']).read_text())
        self.assertEqual(prior_value['previous_review_sha256'], old_review['sha256'])
        self.assertEqual(prior_value['issues'][0]['id'], 'source-passage')
        self.assertEqual(prior_value['issues'][0]['repair_scope'], issue['repair_scope'])
        self.assertEqual(runtime.sha256_path(Path(old_review['path'])), old_review['sha256'])
        new_signature = runtime.load_state(root)['nodes']['review']['attempts'][-1]['input_signature']
        self.assertNotEqual(new_signature, first_signature)
        # Evaluate the old real fixture review against current registered bytes;
        # this in-memory probe never changes state or forges a new review.
        stale_state = copy.deepcopy(runtime.load_state(root)); stale_state['nodes']['review']['artifact_ref'] = old_review
        findings, _ = runtime._checkpoint_findings(root, stale_state, 'review', runtime.load_modules()['publication-reviewer'])
        self.assertTrue(any(row['id'].endswith('unreviewed-assets') for row in findings))
        self.write_output(packet, json.dumps(self.review_value(brief)))
        self.complete(root, 'review')
        companion = Path(current['assets'][0]['path']); checked_bytes = companion.read_bytes()
        companion.write_bytes(checked_bytes + b' changed after review')
        failed = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'edited_content',
                          '--decision', 'publication_ready', '--scorecard', str(self.scorecard_path('publication_ready')), expected=2)
        self.assertIn('integrity mismatch', failed['error'])
        self.assertFalse((root/'outputs/final.md').exists())
        companion.write_bytes(checked_bytes)
        report = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'edited_content',
                          '--decision', 'publication_ready', '--scorecard', str(self.scorecard_path('publication_ready')))
        self.assertEqual(Path(report['final_artifact']['path']).read_text(), self.note())
        self.assertEqual(original, {path: Path(path).read_bytes() for path in original})


if __name__ == '__main__': unittest.main()

from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from audit_delivery import render_audit_markdown
import test_director_runtime as fixtures
runtime = fixtures.runtime


class AuditDeliveryTests(unittest.TestCase):
    def test_audit_route_binds_baseline_directly_without_generation(self):
        routes = runtime.load_routes(); modules = runtime.load_modules()
        route = routes['audit-existing']; runtime.validate_plan(route, modules)
        self.assertEqual(route['operation'], 'audit')
        self.assertEqual(len(route['nodes']), 1)
        self.assertEqual(route['nodes'][0]['module'], 'publication-reviewer')
        self.assertIn('baseline_content', route['nodes'][0]['input_types'])
        self.assertIn('baseline_content', modules['publication-reviewer']['requires_any'][0])
        self.assertNotIn('writer', {node['module'] for node in route['nodes']})
        self.assertNotIn('editor', {node['module'] for node in route['nodes']})

    def test_renderer_preserves_all_substantive_issues_locations_sources_and_recommendations(self):
        review = {'artifact_type': 'quality_review', 'schema_version': 1, 'summary': 'One major and one minor defect.',
                  'verdict': 'repair', 'reviewed_content_sha256': 'a'*64,
                  'issues': [
                      {'id': 'major-fact', 'severity': 'major', 'location': {'heading': 'Result', 'line': 17},
                       'evidence_excerpt': 'Observed unsupported assertion.', 'evidence': {'counterexample': 'Specific evidence.'},
                       'source_refs': [{'url': 'https://example.test/primary', 'section': '15.3', 'excerpt': 'Primary passage.'}],
                       'recommendation': 'Remove the unsupported inference.', 'repair_scope': 'Only the cited sentence.',
                       'acceptance_criterion': 'The factual conflict is resolved.', 'custom_detail': {'keep': 'Do not drop this detail.'}},
                      {'id': 'minor-form', 'severity': 'minor', 'place': 'Paragraph 8', 'evidence': 'A duplicate word.',
                       'source_ref': 'provided-brief.md#style', 'suggestion': 'Delete only the second occurrence.'}],
                  'factual_checks': [{'claim': 'Claim A', 'result': 'Contradicted', 'source': 'https://example.test/primary'}],
                  'limitations': ['No wider product audit.'], 'warnings': [], 'custom_top_level': {'keep': 'Additional scope evidence.'}}
        original = copy.deepcopy(review); output = render_audit_markdown(review)
        for expected in ['major-fact', 'minor-form', 'major', 'minor', 'Result', '17', 'Paragraph 8', 'Observed unsupported assertion.',
                         'Specific evidence.', 'https://example.test/primary', 'Primary passage.', 'Remove the unsupported inference.',
                         'Only the cited sentence.', 'The factual conflict is resolved.', 'Do not drop this detail.',
                         'Delete only the second occurrence.', 'provided-brief.md#style', 'No wider product audit.', 'Additional scope evidence.']:
            self.assertIn(expected, output)
        self.assertIn('**Вердикт рецензента о материале:** repair', output)
        self.assertNotIn('publication_ready', output)
        self.assertEqual(review, original)

    def test_missing_fields_or_empty_issues_do_not_invent_pass(self):
        for review in [{}, {'verdict': 'blocked', 'issues': []}, {'issues': [{'id': 'incomplete', 'severity': 'major'}]}]:
            output = render_audit_markdown(review)
            self.assertNotIn('publication_ready', output)
            self.assertNotIn('PASS', output)
            self.assertNotIn('Материал готов', output)
        output = render_audit_markdown({'issues': [{'id': 'incomplete', 'severity': 'major'}]})
        self.assertIn('Место:** Не указано', output)
        self.assertIn('Наблюдение и доказательство:** Не указано', output)
        self.assertIn('Рекомендация:** Не указано', output)

    def test_many_issues_are_not_truncated(self):
        issues = [{'id': f'issue-{index}', 'severity': 'major', 'location': f'Paragraph {index}',
                   'evidence': f'Evidence {index}', 'repair_scope': f'Recommendation {index}'} for index in range(80)]
        output = render_audit_markdown({'summary': 'Actual findings.', 'verdict': 'repair', 'issues': issues})
        self.assertEqual(output.count('### '), 80)
        self.assertIn('Recommendation 79', output)

    def test_renderer_preserves_unrecognized_issue_and_top_level_fields(self):
        output = render_audit_markdown({'verdict': 'repair', 'issues': ['Unstructured original finding'],
                                       'future_contract': {'flag': False, 'count': 0}})
        self.assertIn('Unstructured original finding', output)
        self.assertIn('false', output)
        self.assertIn('"count": 0', output)
        with self.assertRaises(ValueError): render_audit_markdown([])




class AuditRuntimeTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli

    def start_audit(self):
        folder = Path(__file__).parent/'fixtures/audit_existing'
        baseline = folder/'http-save.md'; source = folder/'rfc9110-source.md'
        hashes = {path: runtime.sha256_path(path) for path in folder.iterdir() if path.is_file()}
        self.request.write_text('Проверь существующий материал. Нужен только audit.md с местами, основаниями и рекомендациями. Не изменяй исходник и SVG.')
        packet = self.cli('init', '--workspace', str(self.workspace), '--request', str(self.request),
                         '--run-id', 'audit-case', '--operation', 'audit', '--baseline', str(baseline),
                         '--source', str(source), '--source-role', 'context='+str(source), '--route', 'audit-existing', '--prepare-first')
        root = Path(packet['run_root']); brief = runtime.read_json(Path(packet['expected_output']).parent/'worker-brief.json')
        baseline_ref = runtime.latest_artifacts(runtime.load_state(root))['baseline_content']
        self.cli('mark-spawned', '--run-root', str(root), '--node', 'audit',
                 '--agent-id', '/root/'+packet['spawn_agent_call']['arguments']['task_name'])
        review = {'artifact_type': 'quality_review', 'schema_version': 1,
                  'summary': 'Аудит выполнен; в исходном материале обнаружено существенное замечание.',
                  'verdict': 'repair', 'reviewed_content_sha256': baseline_ref['sha256'],
                  'reviewed_asset_sha256s': [row['sha256'] for row in baseline_ref['assets']],
                  'semantic_coverage': {'residual_reviews': [], 'assessment': 'not_assessed'},
                  'factual_checks': [{'claim': 'Пример из проверяемого раздела', 'source': 'rfc9110-source.md#15.3.5', 'result': 'contradicted'}],
                  'issues': [{'id': 'material-fact', 'severity': 'major', 'location': 'Раздел «Короткий ответ сервера»',
                              'evidence_excerpt': 'В исходном разделе утверждается возможность JSON в ответе 204.',
                              'source_ref': 'rfc9110-source.md#15.3.5',
                              'repair_scope': 'Рекомендовать статус с содержимым либо ответ 204 без тела; исходник не менять.',
                              'acceptance_criterion': 'Рекомендация разрешает указанное противоречие стандарту.'}],
                  'limitations': ['SEO не входило в запрос.']}
        return root, packet, brief, review, hashes

    def complete_audit(self, root, packet, review):
        Path(packet['expected_output']).write_text(json.dumps(review, ensure_ascii=False))
        self.cli('complete', '--run-root', str(root), '--node', 'audit')
        return self.cli('checkpoint', '--run-root', str(root), '--node', 'audit', '--director-decision', 'accept',
                        '--reason', 'The requested report identifies source defects without modifying source content')

    def test_major_material_finding_does_not_block_completed_audit_or_reduce_severity(self):
        root, packet, brief, review, hashes = self.start_audit()
        self.assertEqual(brief['selected_content']['sha256'], review['reviewed_content_sha256'])
        self.assertIn('baseline_content', brief['input_artifacts'])
        self.assertEqual(len(brief['input_artifacts']['baseline_content']['assets']), 1)
        self.assertIn('language_scan', brief['input_artifacts'])
        self.assertNotIn('draft_content', brief['input_artifacts'])
        self.assertNotIn('edited_content', brief['input_artifacts'])
        self.complete_audit(root, packet, review)
        report = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'quality_review', '--decision', 'requested_deliverable_ready')
        self.assertEqual(report['publication_status'], 'not_assessed')
        self.assertEqual(report['task_status'], 'completed')
        self.assertIsNone(report['quality_scorecard'])
        state = runtime.load_state(root); issue = state['issues']['material-fact']
        self.assertEqual(issue['severity'], 'major')
        self.assertEqual(issue['status'], 'open')
        self.assertEqual(issue['scope'], 'audited_content')
        self.assertEqual(state.get('issue_decisions', []), [])
        self.assertEqual(len(state['invocations']), 1)
        self.assertEqual({n['module'] for n in state['nodes'].values()}, {'publication-reviewer'})
        presentation = Path(report['presentation_artifact']['path'])
        self.assertEqual(presentation.name, 'audit.md')
        self.assertIn(review['issues'][0]['evidence_excerpt'], presentation.read_text())
        self.assertIn('rfc9110-source.md#15.3.5', presentation.read_text())
        self.assertIn('repair', presentation.read_text())
        manifest = runtime.read_json(root/'outputs/delivery-manifest.json')
        declared = {row['path']: row for row in manifest['companion_artifacts']}
        self.assertIn(str(presentation), declared)
        self.assertEqual(declared[str(presentation)]['sha256'], runtime.sha256_path(presentation))
        self.assertEqual(declared[str(presentation)]['size_bytes'], presentation.stat().st_size)
        for path, sha in hashes.items(): self.assertEqual(runtime.sha256_path(path), sha)

    def test_stale_review_hash_blocks_audit_delivery(self):
        root, packet, brief, review, hashes = self.start_audit()
        review['reviewed_content_sha256'] = '0'*64
        self.complete_audit(root, packet, review)
        state = runtime.load_state(root)
        finding = state['issues']['checkpoint-audit-stale-final-review']
        self.assertEqual(finding['severity'], 'critical')
        self.assertNotEqual(finding.get('scope'), 'audited_content')
        rejected = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'quality_review', '--decision', 'requested_deliverable_ready', expected=2)
        self.assertIn('critical and major', rejected['error'])
        self.assertFalse((root/'outputs/audit.md').exists())
        self.assertEqual(runtime.load_state(root)['status'], 'active')

    def test_missing_report_evidence_remains_an_audit_delivery_gap(self):
        root, packet, brief, review, hashes = self.start_audit()
        review['issues'][0].pop('evidence_excerpt')
        review['issues'][0].pop('source_ref')
        self.complete_audit(root, packet, review)
        state = runtime.load_state(root)
        report_gaps = [issue for issue in state['issues'].values() if issue.get('scope') != 'audited_content'
                       and issue.get('status') == 'open' and issue.get('severity') in {'critical', 'major'}]
        self.assertTrue(report_gaps, 'Missing concrete issue evidence must remain a report-contract gap, not an accepted content finding.')
        rejected = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'quality_review', '--decision', 'requested_deliverable_ready', expected=2)
        self.assertIn('critical and major', rejected['error'])
        self.assertFalse((root/'outputs/audit.md').exists())


if __name__ == '__main__': unittest.main()

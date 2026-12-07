"""Exercise role delivery boundaries with synthetic outputs, never model judgments.

The full current role instructions and exact user request must reach each fresh
brief. Actual model compliance/factual accuracy remains a separate replay check.
"""
from __future__ import annotations

import json
from pathlib import Path
import unittest

import test_director_runtime as fixtures

runtime = fixtures.runtime


class DeliveryRoleContractTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli
    init_run = fixtures.DirectorRuntimeTests.init_run
    scorecard_path = fixtures.DirectorRuntimeTests.scorecard_path
    natural_text = fixtures.DirectorRuntimeTests.natural_text

    def plan(self, root, nodes, operation):
        path = self.workspace / 'delivery-plan.json'
        path.write_text(json.dumps({'schema_version': 1, 'route_id': 'delivery-boundary',
            'goal': 'Synthetic delivery contract', 'operation': operation, 'nodes': nodes}))
        self.cli('plan-custom', '--run-root', str(root), '--plan', str(path), '--reason', 'Contract regression')

    def prepare(self, root, node, role):
        packet = self.cli('prepare', '--run-root', str(root), '--node', node)
        brief = runtime.read_json(Path(packet['expected_output']).parent / 'worker-brief.json')
        expected = fixtures.PLUGIN_ROOT / 'references/modules' / (role + '.md')
        self.assertEqual(brief['instructions'], expected.read_text(encoding='utf-8'))
        request = brief['input_artifacts']['user_request']
        self.assertEqual(Path(request['path']).read_bytes(), self.request.read_bytes())
        self.assertEqual(request['sha256'], runtime.sha256_path(Path(request['path'])))
        self.assertEqual(packet['spawn_agent_call']['arguments']['fork_turns'], 'none')
        self.assertFalse((root / 'outputs/seo-report.md').exists())
        self.assertFalse((root / 'outputs/seo-coverage.json').exists())
        return packet, brief

    def complete(self, root, node, packet, output):
        # Fixture handle only: this verifies runtime boundaries, not real host execution.
        self.cli('mark-spawned', '--run-root', str(root), '--node', node,
                 '--agent-id', '/root/' + packet['spawn_agent_call']['arguments']['task_name'])
        path = Path(packet['expected_output'])
        path.write_text(json.dumps(output, ensure_ascii=False) if isinstance(output, dict) else output,
                        encoding='utf-8')
        self.cli('complete', '--run-root', str(root), '--node', node)
        self.cli('checkpoint', '--run-root', str(root), '--node', node,
                 '--director-decision', 'accept', '--reason', 'Synthetic boundary evidence')

    def test_one_report_is_generated_after_independent_review_without_changing_the_article(self):
        self.request.write_text('Напиши статью и приложи отдельный читаемый SEO-отчёт и машинную таблицу.', encoding='utf-8')
        root = self.init_run()
        semantic = self.workspace / 'semantic.json'
        semantic.write_text(json.dumps({'artifact_type': 'semantic_brief', 'schema_version': 1,
            'summary': 'Synthetic accepted meanings', 'concepts': [{'id': 'task', 'phrases': [
                {'item_id': 'literal', 'text': 'сервис', 'zone': 'TXT'},
                {'item_id': 'meaning', 'text': 'электронный помощник', 'zone': 'TXT'}]}]}, ensure_ascii=False))
        self.cli('import-artifact', '--run-root', str(root), '--artifact-type', 'semantic_brief',
                 '--path', str(semantic), '--reason', 'User supplied accepted meaning fixture')
        self.plan(root, [
            {'id': 'write', 'module': 'writer', 'depends_on': [], 'objective': 'Write article body'},
            {'id': 'review', 'module': 'publication-reviewer', 'depends_on': ['write'],
             'objective': 'Independently judge current prose and semantic residuals'}], 'create')
        packet, _ = self.prepare(root, 'write', 'writer')
        body = self.natural_text('\n\nСервис принимает запросы. Программа помогает сотруднику выполнить задачу.')
        self.complete(root, 'write', packet, body)
        latest = runtime.latest_artifacts(runtime.load_state(root))
        self.cli('lock-terms', '--run-root', str(root), '--text', latest['draft_content']['path'],
                 '--brief', latest['semantic_brief']['path'])
        self.cli('semantic-scan', '--run-root', str(root), '--text', latest['draft_content']['path'],
                 '--brief', latest['semantic_brief']['path'])
        packet, brief = self.prepare(root, 'review', 'publication-reviewer')
        state = runtime.load_state(root)
        scan = runtime.read_json(Path(runtime.latest_artifacts(state)['lexical_scan']['path']))
        self.assertEqual(next(row['count'] for row in scan['rows'] if row['item_id'] == 'meaning'), 0)
        review = {'artifact_type': 'quality_review', 'schema_version': 1,
            'summary': 'Synthetic independent semantic judgment', 'verdict': 'pass',
            'reviewed_content_sha256': brief['selected_content']['sha256'],
            'semantic_coverage': {'residual_reviews': [{'item_id': 'meaning',
                'verdict': 'covered_by_meaning', 'evidence': 'Программа помогает сотруднику выполнить задачу.'}]},
            'issues': [], 'factual_checks': []}
        self.complete(root, 'review', packet, review)
        self.assertFalse((root / 'outputs/seo-report.md').exists())
        report = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'draft_content',
                         '--decision', 'publication_ready', '--scorecard', str(self.scorecard_path()))
        final = Path(report['final_artifact']['path'])
        self.assertEqual(final.read_text(encoding='utf-8'), body)
        self.assertEqual({Path(row['path']).name for row in report['companion_artifacts']},
                         {'seo-report.md', 'seo-coverage.json'})
        coverage = runtime.read_json(final.parent / 'seo-coverage.json')
        self.assertTrue(coverage['current_independent_review'])
        self.assertEqual(coverage['text_sha256'], runtime.sha256_path(final))
        rows = {row['item_id']: row for row in coverage['rows']}
        self.assertEqual(rows['meaning']['count'], 0)
        self.assertEqual(rows['meaning']['semantic_review_status'], 'covered_by_meaning')
        self.assertGreater(rows['literal']['count'], 0)
        self.assertEqual(rows['literal']['semantic_review_status'], 'machine_matched_requires_context')
        self.assertIn('covered_by_meaning', (final.parent / 'seo-report.md').read_text(encoding='utf-8'))

    def test_local_edit_preserves_out_of_scope_report_without_new_review_or_report(self):
        self.request.write_text('Замени только первое предложение. Всё остальное, включая существующий отчёт, сохрани.', encoding='utf-8')
        baseline = self.workspace / 'baseline.md'
        old_report = '\n\n## Отчёт о выполнении SEO-ТЗ\nСтарое заявление о покрытии.'
        baseline.write_text('Старое предложение.' + old_report, encoding='utf-8')
        root = self.init_run(baseline=baseline)
        self.plan(root, [{'id': 'edit', 'module': 'editor', 'depends_on': [],
                          'objective': 'Replace first sentence only; preserve report outside scope'}], 'edit')
        packet, brief = self.prepare(root, 'edit', 'editor')
        self.assertEqual(brief['operation'], 'edit')
        self.complete(root, 'edit', packet, 'Новое предложение.' + old_report)
        report = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'edited_content',
                         '--decision', 'requested_deliverable_ready')
        self.assertEqual(Path(report['final_artifact']['path']).read_text(encoding='utf-8'),
                         'Новое предложение.' + old_report)
        self.assertEqual(report['companion_artifacts'], [])
        self.assertEqual(report['publication_status'], 'not_assessed')
        self.assertNotIn('quality_review', runtime.latest_artifacts(runtime.load_state(root)))

    def test_reviewer_can_persist_scoped_factual_checks_without_turning_uncertainty_into_a_fact(self):
        self.request.write_text('Проверь данное утверждение и укажи границы проверки, не переписывая статью.', encoding='utf-8')
        baseline = self.workspace / 'baseline.html'
        original = '<html><body><p>Провайдер описывает несколько категорий сервиса.</p></body></html>'
        baseline.write_text(original, encoding='utf-8')
        root = self.init_run(baseline=baseline)
        self.plan(root, [
            {'id': 'candidate', 'module': 'editor', 'depends_on': [],
             'objective': 'Fixture setup only: preserve exact existing candidate'},
            {'id': 'review', 'module': 'publication-reviewer', 'depends_on': ['candidate'],
             'objective': 'Audit declared factual claim; no new article'}], 'audit')
        packet, _ = self.prepare(root, 'candidate', 'editor')
        self.complete(root, 'candidate', packet, original)
        packet, brief = self.prepare(root, 'review', 'publication-reviewer')
        factual_checks = [{'claim': 'Other categories have no supported procedure.',
            'source': 'https://example.invalid/official/category-a',
            'result': 'unverified', 'scope': 'Synthetic fixture: only category A was inspected; no inference about other categories.'}]
        review = {'artifact_type': 'quality_review', 'schema_version': 1, 'summary': 'Synthetic scoped limitation',
            'reviewed_content_sha256': brief['selected_content']['sha256'], 'verdict': 'pass_with_warnings',
            'issues': [], 'semantic_coverage': {'residual_reviews': []}, 'factual_checks': factual_checks,
            'limitations': ['Other categories were not verified in this fixture.']}
        self.complete(root, 'review', packet, review)
        stored = runtime.latest_artifacts(runtime.load_state(root))['quality_review']
        self.assertEqual(runtime.read_json(Path(stored['path']))['factual_checks'], factual_checks)
        self.assertEqual(baseline.read_text(encoding='utf-8'), original)

    def test_requested_scoped_report_keeps_unverified_meanings_without_adding_a_reviewer(self):
        self.request.write_text('Замени первое предложение и приложи SEO-отчёт. Полная редактура не нужна.', encoding='utf-8')
        baseline = self.workspace / 'baseline.md'
        baseline.write_text('Старое предложение. Программа помогает сотруднику выполнить задачу.', encoding='utf-8')
        root = self.init_run(baseline=baseline)
        semantic = self.workspace / 'semantic.json'
        semantic.write_text(json.dumps({'artifact_type': 'semantic_brief', 'schema_version': 1,
            'summary': 'Synthetic accepted meaning', 'concepts': [{'id': 'task', 'phrases': [
                {'item_id': 'meaning', 'text': 'электронный помощник', 'zone': 'TXT'}]}]}, ensure_ascii=False))
        self.cli('import-artifact', '--run-root', str(root), '--artifact-type', 'semantic_brief',
                 '--path', str(semantic), '--reason', 'Existing accepted meaning fixture')
        self.plan(root, [{'id': 'edit', 'module': 'editor', 'depends_on': [],
                          'objective': 'Replace first sentence; deliver measured report without full review'}], 'edit')
        packet, _ = self.prepare(root, 'edit', 'editor')
        body = baseline.read_text(encoding='utf-8').replace('Старое', 'Новое')
        self.complete(root, 'edit', packet, body)
        report = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'edited_content',
                         '--decision', 'requested_deliverable_ready')
        coverage = runtime.read_json(Path(report['final_artifact']['path']).parent / 'seo-coverage.json')
        self.assertFalse(coverage['current_independent_review'])
        self.assertEqual(coverage['rows'][0]['semantic_review_status'], 'not_verified')
        self.assertEqual(coverage['rows'][0]['count'], 0)
        self.assertEqual(Path(report['final_artifact']['path']).read_text(encoding='utf-8'), body)
        self.assertEqual(report['publication_status'], 'not_assessed')
        self.assertEqual(len(runtime.load_state(root)['invocations']), 1)


if __name__ == '__main__':
    unittest.main()

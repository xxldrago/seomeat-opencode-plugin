from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest
import zipfile

import test_director_runtime as fixtures
from context_views import expand_residual_reviews, residual_groups
from source_adapters import local_content_asset_paths

runtime = fixtures.runtime


class DirectorContractBoundaryTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli
    init_run = fixtures.DirectorRuntimeTests.init_run
    complete_json_node = fixtures.DirectorRuntimeTests.complete_json_node
    scorecard_path = fixtures.DirectorRuntimeTests.scorecard_path
    natural_text = fixtures.DirectorRuntimeTests.natural_text

    def install(self, root, nodes, operation='create'):
        plan = {'schema_version': 1, 'route_id': 'boundary-test', 'goal': 'Synthetic scope',
                'operation': operation, 'nodes': nodes}
        path = self.workspace/'plan.json'
        path.write_text(json.dumps(plan), encoding='utf-8')
        self.cli('plan-custom', '--run-root', str(root), '--plan', str(path), '--reason', 'Contract regression')
        return plan

    def researcher(self, node_id='research'):
        return {'id': node_id, 'module': 'researcher', 'depends_on': [],
                'input_types': ['user_request'], 'objective': 'Collect focused evidence'}

    def complete_research(self, root):
        return self.complete_json_node(root, 'research', {'artifact_type': 'evidence_pack',
            'schema_version': 1, 'summary': 'Synthetic evidence', 'sources': [], 'claims': []})

    def prepare_text(self, root, node, text, assets):
        packet = self.cli('prepare', '--run-root', str(root), '--node', node)
        self.cli('mark-spawned', '--run-root', str(root), '--node', node,
                 '--agent-id', '/root/'+packet['spawn_agent_call']['arguments']['task_name'])
        path = Path(packet['expected_output'])
        path.write_text(text, encoding='utf-8')
        for relative, body in assets.items():
            asset = path.parent/relative; asset.parent.mkdir(parents=True, exist_ok=True)
            asset.write_text(body, encoding='utf-8')
        return path

    def accept_text(self, root, node):
        self.cli('complete', '--run-root', str(root), '--node', node)
        self.cli('checkpoint', '--run-root', str(root), '--node', node,
                 '--director-decision', 'accept', '--reason', 'Synthetic requested text is present')
        return runtime.load_state(root)['nodes'][node]['artifact_ref']

    def test_non_prose_cannot_claim_publication_but_scoped_research_and_best_effort_work(self):
        root = self.init_run(); nodes = [self.researcher()]
        self.install(root, nodes); self.complete_research(root)
        for decision in ('publication_ready', 'publication_ready_with_limits'):
            result = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'evidence_pack',
                '--decision', decision, '--scorecard', str(self.scorecard_path(decision)), expected=2)
            self.assertIn('Publication readiness requires native prose', result['error'])
        self.assertFalse((root/'reports/quality-scorecard.json').exists())
        self.assertEqual(runtime.load_state(root)['status'], 'active')
        self.install(root, nodes, 'research')
        report = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'evidence_pack',
                          '--decision', 'requested_deliverable_ready')
        self.assertEqual(report['publication_status'], 'not_assessed')
        self.assertIsNone(report['quality_scorecard'])

    def test_create_and_optimize_cannot_use_scoped_ready_to_skip_final_review(self):
        root = self.init_run()
        nodes = [{'id': 'write', 'module': 'writer', 'depends_on': [], 'input_types': ['user_request'], 'objective': 'Write requested article'}]
        self.install(root, nodes)
        self.prepare_text(root, 'write', self.natural_text(), {})
        self.accept_text(root, 'write')
        for operation in ('create', 'optimize'):
            self.install(root, nodes, operation)
            for decision in ('requested_deliverable_ready', 'requested_deliverable_ready_with_limits'):
                result = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'draft_content',
                    '--decision', decision, '--scorecard', str(self.scorecard_path(decision)), expected=2)
                self.assertIn('requires a scoped operation', result['error'])
        self.assertNotIn('quality_review', runtime.latest_artifacts(runtime.load_state(root)))
        report = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'draft_content',
                          '--decision', 'best_effort_not_ready')
        self.assertEqual(report['decision'], 'best_effort_not_ready')
        self.assertEqual(report['publication_status'], 'not_assessed')
        self.assertTrue(Path(report['final_artifact']['path']).is_file())

    def test_markdown_scoped_edit_delivers_registered_assets(self):
        baseline = self.workspace/'baseline.md'; baseline.write_text('Исправленная фраза.\n')
        root = self.init_run(baseline=baseline)
        self.install(root, [{'id': 'edit', 'module': 'editor', 'depends_on': [], 'objective': 'Deliver requested diagram'}], 'edit')
        text = 'Исправленная фраза.\n\n![Схема](assets/chart.svg)\n'
        svg = '<svg xmlns="http://www.w3.org/2000/svg"/>'
        self.prepare_text(root, 'edit', text, {'assets/chart.svg': svg})
        artifact = self.accept_text(root, 'edit')
        self.assertEqual(len(artifact['assets']), 1)
        self.assertEqual(artifact['assets'][0]['sha256'], runtime.sha256_path(Path(artifact['path']).parent/'assets/chart.svg'))
        report = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'edited_content', '--decision', 'requested_deliverable_ready')
        final = Path(report['final_artifact']['path'])
        self.assertEqual(final.read_text(), text)
        self.assertEqual((final.parent/'assets/chart.svg').read_text(), svg)
        manifest = runtime.read_json(final.parent/'delivery-manifest.json')
        self.assertEqual(manifest['assets'][0]['relative_path'], 'assets/chart.svg')
        self.assertEqual(report['publication_status'], 'not_assessed')

    def test_markdown_create_assets_require_final_review_and_all_hashes_stay_bound(self):
        root = self.init_run()
        nodes = [{'id': 'write', 'module': 'writer', 'depends_on': [], 'input_types': ['user_request'], 'objective': 'Write requested article'}]
        self.install(root, nodes)
        self.prepare_text(root, 'write', self.natural_text('\n\n![One](one.svg)\n![Two][second]\n\n[second]: two.svg\n'),
                          {'one.svg': '<svg>one</svg>', 'two.svg': '<svg>two</svg>'})
        artifact = self.accept_text(root, 'write')
        self.assertEqual(len(artifact['assets']), 2)
        first_asset = Path(artifact['assets'][0]['path']); original = first_asset.read_text()
        first_asset.write_text('Changed')
        self.assertTrue(runtime.artifact_integrity_mismatches(runtime.load_state(root)))
        first_asset.write_text(original)
        self.install(root, [*nodes, {'id': 'review', 'module': 'publication-reviewer', 'depends_on': ['write'], 'objective': 'Review exact publication and assets'}])
        packet = self.cli('prepare', '--run-root', str(root), '--node', 'review')
        brief = runtime.read_json(Path(packet['expected_output']).parent/'worker-brief.json')
        self.assertEqual(len(brief['input_artifacts']['draft_content']['assets']), 2)
        self.cli('mark-spawned', '--run-root', str(root), '--node', 'review', '--agent-id', '/root/'+packet['spawn_agent_call']['arguments']['task_name'])
        review = {'artifact_type': 'quality_review', 'schema_version': 1, 'summary': 'Synthetic review', 'verdict': 'pass',
                  'reviewed_content_sha256': artifact['sha256'], 'semantic_coverage': {'residual_reviews': []}, 'issues': []}
        Path(packet['expected_output']).write_text(json.dumps(review))
        self.cli('complete', '--run-root', str(root), '--node', 'review')
        self.cli('checkpoint', '--run-root', str(root), '--node', 'review', '--director-decision', 'accept', '--reason', 'Synthetic review accepted')
        result = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'draft_content', '--decision', 'publication_ready',
                          '--scorecard', str(self.scorecard_path()), expected=2)
        self.assertIn('critical and major issues', result['error'])
        open_findings = runtime.load_state(root)['issues']
        self.assertEqual(set(open_findings['checkpoint-review-unreviewed-assets']['evidence']),
                         {asset['sha256'] for asset in artifact['assets']})
        self.assertFalse((root/'outputs/final.md').exists())

    def test_unsafe_markdown_asset_rejects_but_missing_asset_can_be_preserved(self):
        root = self.init_run()
        self.install(root, [{'id': 'write', 'module': 'writer', 'depends_on': [], 'objective': 'Write requested article'}])
        path = self.prepare_text(root, 'write', '# Article\n\n![Unsafe](../outside.svg)', {})
        result = self.cli('complete', '--run-root', str(root), '--node', 'write', expected=2)
        self.assertIn('safe relative path', result['error'])
        self.assertEqual(runtime.load_state(root)['nodes']['write']['status'], 'running')
        self.assertIsNone(runtime.load_state(root)['nodes']['write']['artifact_ref'])
        path.write_text('# Article\n\n![Missing](missing.svg)')
        self.cli('complete', '--run-root', str(root), '--node', 'write')
        state = runtime.load_state(root)
        self.assertEqual(state['nodes']['write']['status'], 'pass')
        self.assertEqual(state['nodes']['write']['artifact_ref']['asset_dependencies']['missing_local_paths'], ['missing.svg'])
        finding = next(row for row in state['nodes']['write']['checkpoint_preview']['findings']
                       if row['id'] == 'checkpoint-write-native-dependencies')
        self.assertEqual(finding['severity'], 'major')

    def test_asset_inventory_handles_native_references_and_ignores_examples_or_remote(self):
        markdown = '''![inline](assets/chart(2).svg "Chart")
![wide](<assets/wide chart.svg>)
![again][alias]
![alias][]
![alias]
[alias]: assets/chart(2).svg
![web](https://example.test/chart.svg)
![data](data:image/svg+xml;base64,test)
`![example](missing.svg)`
```markdown
![example](missing-fenced.svg)
```
<img src="assets/native.svg">
'''
        self.assertEqual(local_content_asset_paths(markdown, 'markdown'),
                         [Path('assets/native.svg'), Path('assets/chart(2).svg'), Path('assets/wide chart.svg')])
        self.assertEqual(local_content_asset_paths('<base href="https://example.test/"><img src="remote.svg">', 'html'), [])
        for path in ('../outside.svg', '%2e%2e/outside.svg', '/absolute.svg'):
            with self.assertRaises(ValueError): local_content_asset_paths('![x]('+path+')', 'markdown')

    def test_positive_semantic_judgments_require_evidence_for_every_encoding(self):
        scan = {'rows': [{'item_id': 'p1', 'concept_id': 'c', 'text': 'Reader meaning', 'covered': False}]}
        group = residual_groups(scan)[0]['group_id']
        for selector in ({'item_id': 'p1'}, {'item_ids': ['p1']}, {'group_id': group}):
            for empty in (None, '', '   ', []):
                review = {**selector, 'verdict': 'covered_by_meaning', 'evidence': empty}
                self.assertTrue(expand_residual_reviews([review], scan)[1])
            review['evidence'] = 'The second paragraph explicitly gives this reader meaning.'
            rows, errors = expand_residual_reviews([review], scan)
            self.assertEqual(errors, []); self.assertEqual(rows[0]['item_id'], 'p1')
        scan['rows'][0]['numeric_required'] = True
        self.assertTrue(expand_residual_reviews([{'item_id': 'p1', 'verdict': 'covered_by_meaning', 'evidence': 'Semantic paraphrase'}], scan)[1])

    def test_checkpoint_rejects_individual_semantic_pass_without_evidence(self):
        content = self.workspace/'content.md'; content.write_text('Reader meaning appears here.')
        scan = self.workspace/'scan.json'; scan.write_text(json.dumps({'rows': [{'item_id': 'p1', 'concept_id': 'c', 'text': 'Reader meaning', 'covered': False}]}))
        review_path = self.workspace/'review.json'
        review = {'artifact_type': 'quality_review', 'schema_version': 1, 'summary': 'Review', 'verdict': 'pass',
                  'reviewed_content_sha256': runtime.sha256_path(content), 'semantic_coverage': {'residual_reviews': [{'item_id': 'p1', 'verdict': 'covered_by_meaning'}]}, 'issues': []}
        review_path.write_text(json.dumps(review))
        ref = runtime.artifact_record('quality_review', review_path, producer='review', summary='Review')
        state = {'nodes': {'review': {'artifact_ref': ref}}, 'artifacts': {'quality_review': [ref],
                 'draft_content': [runtime.artifact_record('draft_content', content, producer='write', summary='Text')],
                 'lexical_scan': [runtime.artifact_record('lexical_scan', scan, producer='runtime', summary='Scan')]}}
        findings, _ = runtime._checkpoint_findings(self.workspace, state, 'review', runtime.load_modules()['publication-reviewer'])
        self.assertIn('checkpoint-review-semantic-residual-review-contract', {f['id'] for f in findings})

    def test_replan_freezes_started_objective_dependencies_inputs_and_bindings(self):
        root = self.init_run(); nodes = [self.researcher(), self.researcher('future')]
        plan = self.install(root, nodes); self.complete_research(root)
        before = (root/'state.json').read_bytes(); revisions = sorted((root/'plan').glob('plan-v*.json'))
        changes = [{'objective': 'Different research question'}, {'depends_on': ['future']},
                   {'input_types': ['user_request', 'quality_checklist']}, {'input_bindings': {'user_request': 'another-source'}}]
        for change in changes:
            changed = copy.deepcopy(plan); changed['nodes'][0].update(change)
            path = self.workspace/'changed.json'; path.write_text(json.dumps(changed))
            result = self.cli('plan-custom', '--run-root', str(root), '--plan', str(path), '--reason', 'Changed scope', expected=2)
            self.assertIn('execution contract of started node', result['error'])
            self.assertEqual((root/'state.json').read_bytes(), before)
            self.assertEqual(sorted((root/'plan').glob('plan-v*.json')), revisions)
        changed = copy.deepcopy(nodes); changed[1]['objective'] = 'Changed future work'
        self.install(root, changed)
        state = runtime.load_state(root)
        self.assertEqual(state['nodes']['research']['checkpoint_status'], 'accepted')
        self.assertEqual(state['nodes']['future']['status'], 'pending')

    def test_replan_cannot_relabel_prepared_or_historical_completed_work(self):
        root = self.init_run(); original = self.researcher()
        self.install(root, [original]); self.cli('prepare', '--run-root', str(root), '--node', 'research')
        for field in ('objective', 'input_bindings'):
            changed = {**original, field: 'Different' if field == 'objective' else {'user_request': 'other'}}
            path = self.workspace/'changed.json'; path.write_text(json.dumps({'schema_version': 1, 'route_id': 'changed', 'goal': 'Changed', 'nodes': [changed]}))
            self.assertIn('execution contract', self.cli('plan-custom', '--run-root', str(root), '--plan', str(path), '--reason', 'Different', expected=2)['error'])
        self.complete_research(root)
        self.install(root, [self.researcher('future')])
        path = self.workspace/'historical.json'; path.write_text(json.dumps({'schema_version': 1, 'route_id': 'historical', 'goal': 'Reuse old ID', 'nodes': [{**original, 'objective': 'Different'}]}))
        self.assertIn('execution contract', self.cli('plan-custom', '--run-root', str(root), '--plan', str(path), '--reason', 'Changed old node', expected=2)['error'])
        self.install(root, [{**original, 'id': 'new-research', 'objective': 'Different'}])
        self.assertEqual(runtime.load_state(root)['nodes']['new-research']['status'], 'pending')

    def test_optional_unstarted_node_does_not_crash_finalization_packet(self):
        root = self.init_run()
        self.install(root, [self.researcher(), {**self.researcher('optional-research'), 'optional': True}])
        self.complete_research(root)
        state = runtime.load_state(root)
        self.assertTrue(runtime.plan_is_finalizable(state, runtime.current_plan(state)))
        self.assertIsNone(state['nodes']['optional-research']['artifact_ref'])
        self.assertEqual(runtime.recommended_final_artifact_type(state, runtime.current_plan(state)), 'evidence_pack')
        self.assertTrue(runtime.finalization_packet(root, state, runtime.current_plan(state)))

    def test_nonready_collection_preserves_members_without_fabricating_review(self):
        fixture = runtime.read_json(Path(__file__).parent/'fixtures/collection.json')['plan']
        plan_path = self.workspace/'collection-plan.json'; runtime.write_json(plan_path, fixture)
        members = {}
        for key in ('clinic', 'store'):
            folder = self.workspace/key; folder.mkdir()
            text = folder/'final.md'; text.write_text('# '+key+'\n\n![Chart](chart.svg)\n')
            asset = folder/'chart.svg'; asset.write_text('<svg>'+key+'</svg>')
            record = runtime.artifact_record('edited_content', text, producer=key, summary='Synthetic accepted member')
            record['assets'] = [{**runtime.artifact_record('delivery_asset', asset, producer=key, summary='Chart'), 'relative_path': 'chart.svg'}]
            report = folder/'report.json'; runtime.write_json(report, {'decision': 'requested_deliverable_ready', 'final_artifact': record})
            runtime.write_json(folder/'state.json', {'status': 'done', 'final_report': str(report)})
            members[key] = folder
        for index, decision in enumerate(('best_effort_not_ready', 'blocked_by_missing_input')):
            root = Path(self.cli('init', '--workspace', str(self.workspace), '--request', str(self.request),
                                 '--run-id', 'collection-stop-'+str(index), '--operation', 'collection')['run_root'])
            self.install(root, [{'id': 'portfolio', 'module': 'portfolio-reviewer', 'depends_on': [], 'objective': 'Review accepted members'}], 'collection')
            self.cli('collection-plan', '--run-root', str(root), '--path', str(plan_path))
            registration = self.cli('collection-members', '--run-root', str(root), *[value for key, path in members.items() for value in ('--member', key+'='+str(path))])
            actual_matrix = runtime.read_json(Path(registration['artifact']['path']))['pair_matrix']
            rejected = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'collection_candidate',
                                '--decision', 'publication_ready', '--scorecard', str(self.scorecard_path()), expected=2)
            self.assertIn('incomplete nodes', rejected['error'])
            result = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'collection_candidate', '--decision', decision)
            self.assertEqual(result['decision'], decision)
            self.assertEqual(result['publication_status'], 'not_assessed')
            self.assertEqual(result['execution_status'], 'incomplete')
            self.assertEqual(result['incomplete_nodes'], ['portfolio'])
            self.assertIsNone(result['quality_scorecard'])
            self.assertIsNotNone(result['recovery_evidence'])
            state = runtime.load_state(root)
            self.assertEqual(state['status'], 'blocked' if decision == 'blocked_by_missing_input' else 'done')
            self.assertNotIn('collection_review', runtime.latest_artifacts(state))
            self.assertTrue(Path(state['final_report']).is_file())
            delivery = runtime.read_json(root/'outputs/delivery-manifest.json')
            bundled = next(row for row in delivery['companion_artifacts'] if row['path'] == result['delivery_bundle'])
            self.assertEqual(bundled['sha256'], runtime.sha256_path(Path(result['delivery_bundle'])))
            self.assertEqual(bundled['size_bytes'], Path(result['delivery_bundle']).stat().st_size)
            with zipfile.ZipFile(result['delivery_bundle']) as archive:
                self.assertNotIn('collection-review.json', archive.namelist())
                manifest = json.loads(archive.read('collection-manifest.json'))
                self.assertEqual(manifest['pair_matrix'], actual_matrix)
                self.assertNotEqual(manifest['pair_matrix']['status'], 'pass')
                self.assertNotIn('review_input_binding', manifest)
                index_data = json.loads(archive.read('delivery-index.json'))
                for key in members:
                    native = Path(index_data[key])
                    self.assertIn(b'![Chart](chart.svg)', archive.read(str(native)))
                    self.assertEqual(archive.read(str(native.parent/'chart.svg')), ('<svg>'+key+'</svg>').encode())


if __name__ == '__main__': unittest.main()

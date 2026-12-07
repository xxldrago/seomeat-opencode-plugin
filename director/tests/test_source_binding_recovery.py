"""Release regressions: preserve work while recovering source and evidence bindings."""
from pathlib import Path
import json
import unittest
import test_director_runtime as fixtures

runtime = fixtures.runtime


class SourceBindingRecoveryTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli
    init_run = fixtures.DirectorRuntimeTests.init_run
    complete_json_node = fixtures.DirectorRuntimeTests.complete_json_node

    def research(self, source=None, refs=None, issues=None):
        root = self.init_run(source=source)
        self.cli('plan-template', '--run-root', str(root), '--route', 'research-only')
        node = runtime.current_plan(runtime.load_state(root))['nodes'][0]['id']
        request = runtime.latest_artifacts(runtime.load_state(root))['user_request']['path']
        value = {'artifact_type': 'evidence_pack', 'schema_version': 1, 'summary': 'Bounded supplied facts',
                 'sources': [], 'claims': [{'id': 'C1', 'claim_type': 'project_fact',
                 'claim': 'The supplied brief allocates two editorial hours per week.',
                 'evidence_excerpt': 'The team allocates two editorial hours per week.',
                 'source_ids': [request] if refs is None else refs}], 'issues': issues or []}
        self.complete_json_node(root, node, value)
        return root, node

    def test_add_missing_source_preserves_run_history_and_requires_reassessment(self):
        root, node = self.research()
        before = runtime.load_state(root)
        old_files = {row['path']: Path(row['path']).read_bytes() for rows in before['artifacts'].values() for row in rows}
        source = self.workspace/'brief.md'; source.write_text('The team allocates two editorial hours per week.')
        result = self.cli('add-source', '--run-root', str(root), '--source', str(source),
                          '--role', 'project', '--reason', 'Explicit user input was omitted at init.')
        after = runtime.load_state(root)
        self.assertEqual(after['run_id'], before['run_id'])
        self.assertEqual(after['invocations'], before['invocations'])
        self.assertEqual(after['nodes'][node]['artifact_ref'], before['nodes'][node]['artifact_ref'])
        self.assertEqual(after['nodes'][node]['checkpoint_status'], 'pending')
        self.assertIn(node, result['binding']['reassess_nodes'])
        bundle = runtime.read_json(Path(runtime.latest_artifacts(after)['source_bundle']['path']))
        self.assertEqual(len(bundle['sources']), 1)
        self.assertEqual(Path(bundle['sources'][0]['path']).read_bytes(), source.read_bytes())
        self.assertEqual(runtime.latest_artifacts(before)['semantic_source_bundle'], runtime.latest_artifacts(after)['semantic_source_bundle'])
        for path, data in old_files.items(): self.assertEqual(Path(path).read_bytes(), data)
        unchanged = (root/'state.json').read_bytes()
        self.cli('add-source', '--run-root', str(root), '--source', str(source), '--reason', 'Duplicate', expected=2)
        self.assertEqual((root/'state.json').read_bytes(), unchanged)
        issue = 'source-binding-1-'+node
        self.cli('issue-decision', '--run-root', str(root), '--issue', issue, '--decision', 'resolve',
                 '--reason', 'C1 and the supplied brief both allocate two editorial hours per week; no text change.')
        self.cli('checkpoint', '--run-root', str(root), '--node', node, '--director-decision', 'accept',
                 '--reason', 'Compared saved C1 with newly captured brief; exact same fact.')
        self.assertEqual(len(runtime.load_state(root)['invocations']), 1)

    def test_add_source_uses_same_xlsx_projection_and_blocks_during_worker(self):
        root = self.init_run()
        source = self.workspace/'task.xlsx'; fixtures.make_minimal_xlsx(source)
        self.cli('add-source', '--run-root', str(root), '--source', str(source), '--reason', 'Missing XLSX')
        item = runtime.read_json(Path(runtime.latest_artifacts(runtime.load_state(root))['source_bundle']['path']))['sources'][0]
        self.assertTrue(Path(item['semantic_projection_path']).is_file())
        self.assertNotIn('extraction_error', item)
        self.cli('plan-template', '--run-root', str(root), '--route', 'research-only')
        node = runtime.current_plan(runtime.load_state(root))['nodes'][0]['id']
        self.cli('prepare', '--run-root', str(root), '--node', node)
        missing = self.workspace/'another.md'; missing.write_text('Another supplied fact.')
        before = (root/'state.json').read_bytes()
        result = self.cli('add-source', '--run-root', str(root), '--source', str(missing), '--reason', 'Active', expected=2)
        self.assertIn('Finish active', result['error'])
        self.assertEqual((root/'state.json').read_bytes(), before)

    def test_binding_only_repair_preserves_claims_history_and_detects_forged_refs(self):
        root, node = self.research(refs=[])
        before = runtime.load_state(root)
        old_ref = before['nodes'][node]['artifact_ref']
        old_value = runtime.read_json(Path(old_ref['path']))
        request = runtime.latest_artifacts(before)['user_request']['path']
        patch = self.workspace/'patch.json'
        data = {'baseline_sha256': old_ref['sha256'], 'claims': [{'id': 'C1', 'source_refs': [request]}]}
        for bad in (
            {**data, 'baseline_sha256': '0'*64},
            {**data, 'claims': [{'id': 'C1', 'source_refs': ['/tmp/undeclared.txt']}]},
            {**data, 'claims': [{'id': 'C1', 'source_refs': [request], 'claim': 'Rewrite the fact'}]},
            {**data, 'claims': [{'id': 'missing', 'source_refs': [request]}]},
        ):
            patch.write_text(json.dumps(bad))
            self.cli('repair-evidence-bindings', '--run-root', str(root), '--node', node, '--patch', str(patch), '--reason', 'Bad patch', expected=2)
            self.assertEqual(runtime.load_state(root), before)
        patch.write_text(json.dumps(data))
        self.cli('repair-evidence-bindings', '--run-root', str(root), '--node', node, '--patch', str(patch),
                 '--reason', 'The saved excerpt is the supplied request fact; bind its immutable snapshot.')
        after = runtime.load_state(root)
        current = runtime.read_json(Path(after['nodes'][node]['artifact_ref']['path']))
        expected = json.loads(json.dumps(old_value)); expected['claims'][0]['source_ids'] = [request]
        self.assertEqual(current, expected)
        self.assertEqual(runtime.read_json(Path(old_ref['path'])), old_value)
        self.assertEqual(after['invocations'], before['invocations'])
        result = self.cli('checkpoint', '--run-root', str(root), '--node', node, '--director-decision', 'accept', '--reason', 'Existing evidence is correctly bound.')
        self.assertEqual(result['checkpoint']['metrics']['supported_claim_count'], 1)
        self.assertFalse(result['checkpoint']['finding_ids'])
        self.assertFalse([i for i in runtime.load_state(root)['issues'].values() if i['status']=='open'])

    def test_minor_repair_keeps_existing_issue_id_severity_and_owner(self):
        root, node = self.research(issues=[{'id': 'wording', 'severity': 'minor',
            'evidence': 'Optional phrase shortening', 'repair_scope': 'One phrase', 'acceptance_criterion': 'Same meaning'}])
        result = self.cli('checkpoint', '--run-root', str(root), '--node', node,
                          '--director-decision', 'repair', '--reason', 'User specifically requested this small phrasing change.')
        state = runtime.load_state(root)
        self.assertEqual(result['checkpoint']['artifact_issue_ids'], ['wording'])
        self.assertEqual(result['repair_options'][0]['issue_ids'], ['wording'])
        self.assertEqual(state['issues']['wording']['severity'], 'minor')
        self.assertEqual(set(state['issues']), {'wording'})
        self.cli('prepare', '--run-root', str(root), '--node', node, '--repair-issue', 'wording')
        self.assertEqual(runtime.load_state(root)['invocations'][-1]['repair_issue_ids'], ['wording'])

    def test_new_director_finding_uses_declared_severity(self):
        root, node = self.research()
        result = self.cli('checkpoint', '--run-root', str(root), '--node', node, '--director-decision', 'repair',
                          '--repair-severity', 'major', '--reason', 'C1 contradicts the source; this changes the instructions.')
        issue = result['repair_options'][0]['issue_ids'][0]
        self.assertEqual(runtime.load_state(root)['issues'][issue]['severity'], 'major')

    def test_research_brief_exposes_deduplicated_bound_snapshot_catalog(self):
        source = self.workspace/'brief.md'; source.write_text('The team has two editorial hours weekly.')
        root = self.init_run(source=source)
        self.cli('plan-template', '--run-root', str(root), '--route', 'research-only')
        node = runtime.current_plan(runtime.load_state(root))['nodes'][0]['id']
        prepared = self.cli('prepare', '--run-root', str(root), '--node', node)
        brief = runtime.read_json(Path(prepared['expected_output']).parent/'worker-brief.json')
        catalog = brief['local_evidence_bindings']['sources']
        self.assertEqual(len(catalog), 2)
        self.assertEqual(len({r['source_ref'] for r in catalog}), 2)
        for row in catalog:
            self.assertEqual(runtime.sha256_path(Path(row['source_ref'])), row['sha256'])
            self.assertTrue(Path(row['source_ref']).is_relative_to(root/'inputs'))

    def test_split_project_evidence_ids_are_explicit_bindings_not_missing_sources(self):
        root, node = self.research(refs=[])
        state = runtime.load_state(root)
        path = Path(state['nodes'][node]['artifact_ref']['path'])
        value = runtime.read_json(path)
        request = runtime.latest_artifacts(state)['user_request']['path']
        value['project_evidence'] = [{'id': 'P1', 'source_ref': request}]
        value['claims'][0]['project_evidence_ids'] = ['P1']
        runtime.write_json(path, value)
        # In-memory saved-artifact checker probe; not a new host execution.
        findings, metrics = runtime._checkpoint_findings(root, state, node, runtime.load_modules()['researcher'])
        self.assertEqual(metrics['supported_claim_count'], 1)
        self.assertEqual(findings, [])
        for invalid in (['unknown'], 'P1', [None]):
            value['claims'][0]['project_evidence_ids'] = invalid
            runtime.write_json(path, value)
            findings, metrics = runtime._checkpoint_findings(root, state, node, runtime.load_modules()['researcher'])
            self.assertEqual(metrics['supported_claim_count'], 0)
            self.assertTrue(findings)
        value['claims'][0]['project_evidence_ids'] = ['P1']
        value['claims'][0]['evidence_excerpt'] = ''
        runtime.write_json(path, value)
        findings, metrics = runtime._checkpoint_findings(root, state, node, runtime.load_modules()['researcher'])
        self.assertEqual(metrics['supported_claim_count'], 0)
        self.assertTrue(findings)

    def test_declared_source_evidence_does_not_depend_on_its_routing_role(self):
        from source_adapters import project_reference_paths, valid_project_reference
        source = self.workspace/'notes.md'; source.write_text('The team has two editorial hours weekly.')
        root = self.init_run(source=source)
        bundle = runtime.latest_artifacts(runtime.load_state(root))['source_bundle']
        saved = runtime.read_json(Path(bundle['path']))
        item = saved['sources'][0]
        for role in ('semantic', 'research', 'context', 'project'):
            item['roles'] = [role]
            path = self.workspace/(role+'-bundle.json'); runtime.write_json(path, saved)
            bound = {role+'_source_bundle': runtime.artifact_record(role+'_source_bundle', path, producer='fixture', summary='Role-specific immutable source')}
            aliases = project_reference_paths(bound)
            self.assertTrue(valid_project_reference(item['path'], aliases), role)
            self.assertFalse(valid_project_reference(str(self.workspace/'undeclared.md'), aliases))
        Path(item['path']).write_text('Mutated after source capture')
        self.assertFalse(project_reference_paths(bound))


if __name__ == '__main__':
    unittest.main()

"""Deterministic L regressions: real source files and public prepare, no workers."""
from __future__ import annotations

import hashlib
import json
import shlex
import subprocess
import sys
from pathlib import Path
import unittest

import test_director_runtime as fixtures
from context_views import build_worker_brief
from read_input import read_page


class SourceContextFallbackTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli

    def artifact(self, kind, value):
        path = self.workspace/(kind + ('.json' if isinstance(value, dict) else '.md'))
        path.write_text(json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else value)
        return {'artifact_type': kind, 'path': str(path),
                'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'size_bytes': path.stat().st_size}

    def source(self, name, body):
        path = self.workspace/name; path.write_text(body)
        return {'id': name, 'kind': 'md', 'path': str(path),
                'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'size_bytes': path.stat().st_size,
                'roles': ['research', 'semantic']}

    def bundle(self, kind, rows):
        return self.artifact(kind, {'artifact_type': kind, 'schema_version': 1, 'sources': rows})

    def brief(self, inputs, module='writer', **extra):
        instructions = self.workspace/'instructions.md'; instructions.write_text('Use the bound request and evidence.')
        refs = {'user_request': self.artifact('user_request', 'Check the two specific claims in the supplied memo.'), **inputs}
        invocation = {'node_id': 'work', 'module': {'id': module, 'instructions_path': str(instructions)},
                      'objective': 'Check the requested claims.', 'input_artifacts': refs,
                      'language_policy': {}, 'output': {'path': str(self.workspace/'result.md')}, **extra}
        original = {kind: Path(ref['path']).read_bytes() for kind, ref in refs.items()}
        result = json.loads(build_worker_brief(invocation, self.workspace, 'create').read_text())
        self.assertEqual(original, {kind: Path(ref['path']).read_bytes() for kind, ref in refs.items()})
        return result

    def read_sources(self, brief):
        found = []
        for kind, ref in brief['input_artifacts'].items():
            if 'source_bundle' not in kind: continue
            page = read_page(Path(ref['path']), expected_sha256=ref['sha256'])
            self.assertTrue(page['eof'])
            for source in json.loads(page['text'])['sources']:
                found.append(read_page(Path(source['path']), expected_sha256=source['sha256'])['text'])
        return found

    def test_reviewer_bound_counter_measures_primary_body_without_companion(self):
        content = self.artifact('draft_content', '# Article\n\n' + 'word ' * 230)
        companion = self.artifact('sources', '# Sources\n\n' + 'reference ' * 200)
        content['assets'] = [{'relative_path': 'sources.md', 'path': companion['path'],
                             'sha256': companion['sha256'], 'delivery_role': 'companion'}]
        brief = self.brief({'draft_content': content}, module='publication-reviewer')
        checked = subprocess.run(shlex.split(brief['body_check_command']), text=True, capture_output=True, check=True)
        result = json.loads(checked.stdout)
        self.assertEqual(result['text_sha256'], content['sha256'])
        self.assertEqual(result['body_metrics']['word_count'], 230)
        command = shlex.split(brief['primary_source_acquisition']['command_template'])
        self.assertEqual(command[:3], [sys.executable, '-X', 'utf8'])
        self.assertTrue(Path(command[3]).is_file())
        self.assertEqual(command[4:6], ['--url', 'PRIMARY_URL'])
        self.assertEqual(Path(command[-1]).parent, self.workspace.resolve())

    def test_empty_specialized_bundle_preserves_real_arbitrary_sources_for_writer(self):
        rows = [self.source('odd-17.md', 'COST-01: disputed seat price.'),
                self.source('x9.md', 'USAGE-02: disputed unlimited usage.')]
        raw = self.bundle('source_bundle', rows)
        brief = self.brief({'source_bundle': raw, 'context_source_bundle': self.bundle('context_source_bundle', [])})
        self.assertEqual(brief['input_artifacts']['source_bundle']['sha256'], raw['sha256'])
        self.assertEqual(self.read_sources(brief), ['COST-01: disputed seat price.', 'USAGE-02: disputed unlimited usage.'])
        self.assertEqual(brief['source_reading']['covered_by_selected_raw_count'], 0)
        self.assertEqual(brief['source_reading']['mode'], 'selected_sources')

    def test_partial_projection_preserves_uncovered_record_and_its_extraction_refs(self):
        first = self.source('one.md', 'One supplied claim.')
        second = {**self.source('two.md', 'Distinct second claim.'), 'semantic_projection_path': '/declared/projection.json'}
        raw = self.bundle('source_bundle', [first, second])
        brief = self.brief({'source_bundle': raw, 'context_source_bundle': self.bundle('context_source_bundle', [first])})
        view = brief['input_artifacts']['source_bundle']
        self.assertEqual(view['canonical_sha256'], raw['sha256'])
        self.assertNotEqual(view['sha256'], raw['sha256'])
        self.assertEqual(json.loads(Path(view['path']).read_text())['sources'], [second])
        self.assertCountEqual(self.read_sources(brief), ['One supplied claim.', 'Distinct second claim.'])
        self.assertEqual(brief['source_reading']['uncovered_sources'][0]['semantic_projection_path'], '/declared/projection.json')

    def test_same_source_id_and_path_with_different_hash_is_not_coverage(self):
        row = self.source('one.md', 'Current original claim.')
        raw = self.bundle('source_bundle', [row])
        brief = self.brief({'source_bundle': raw,
                            'context_source_bundle': self.bundle('context_source_bundle', [{**row, 'sha256': '0'*64}])})
        self.assertEqual(brief['input_artifacts']['source_bundle']['sha256'], raw['sha256'])
        self.assertEqual(brief['source_reading']['covered_by_selected_raw_count'], 0)

    def test_complete_projection_deduplicates_raw_bundle_without_losing_sources(self):
        row = self.source('one.md', 'Exact supplied claim.')
        raw = self.bundle('source_bundle', [row])
        brief = self.brief({'source_bundle': raw, 'context_source_bundle': self.bundle('context_source_bundle', [row])})
        self.assertNotIn('source_bundle', brief['input_artifacts'])
        self.assertEqual(brief['reference_artifacts']['source_bundle']['sha256'], raw['sha256'])
        self.assertEqual(self.read_sources(brief), ['Exact supplied claim.'])

    def test_editor_repair_retains_exact_source_and_question_without_read_all(self):
        row = self.source('one.md', 'Specific passage needed only for one URL repair.')
        issue = {'id': 'URL-01', 'repair_scope': 'Replace the one legacy link.',
                 'acceptance_criterion': 'That link supports the existing claim.', 'source_refs': [row['path']]}
        raw = self.bundle('source_bundle', [row])
        brief = self.brief({'source_bundle': raw, 'repair_baseline': self.artifact('repair_baseline', 'Preserve this article.')},
                           module='editor', repair_issue_ids=['URL-01'], repair_issues=[issue])
        self.assertEqual(set(brief['input_artifacts']), {'user_request', 'repair_baseline'})
        self.assertEqual(brief['source_reading']['mode'], 'targeted_reference')
        self.assertEqual(brief['source_reading']['uncovered_sources'][0]['sha256'], row['sha256'])
        self.assertEqual(brief['source_reading']['repair_questions'][0]['repair_scope'], issue['repair_scope'])
        self.assertEqual(brief['repair_issues'][0]['source_refs'], issue['source_refs'])

    def test_compiled_facts_never_hide_required_editorial_context(self):
        editorial = self.source('editorial.md', 'Deliver one usable worked instruction, with the stated team capacity.')
        editorial['roles'] = ['context']
        research = self.source('facts.md', 'The owner invites the recipient. The recipient may have no account.')
        research['roles'] = ['research']
        context = self.bundle('context_source_bundle', [editorial])
        inputs = {'source_bundle': self.bundle('source_bundle', [editorial, research]),
                  'context_source_bundle': context,
                  'research_source_bundle': self.bundle('research_source_bundle', [research]),
                  'project_context': self.artifact('project_context', {'project_facts': [{'fact': 'There is an owner.'}]}),
                  'evidence_pack': self.artifact('evidence_pack', {'claims': [{'claim': 'The owner sends invitations.'}]})}
        for module in ('content-architect', 'writer', 'editor', 'publication-reviewer'):
            with self.subTest(module=module):
                brief = self.brief(inputs, module=module)
                self.assertEqual(brief['input_artifacts']['context_source_bundle']['sha256'], context['sha256'])
                self.assertIn('Deliver one usable worked instruction, with the stated team capacity.', self.read_sources(brief))
                self.assertNotIn('context_source_bundle', brief['reference_artifacts'])
                if module == 'publication-reviewer':
                    self.assertEqual(self.read_sources(brief), ['Deliver one usable worked instruction, with the stated team capacity.'])
                    self.assertIn('research_source_bundle', brief['reference_artifacts'])
                    self.assertIn('evidence_pack', brief['reference_artifacts'])
                    self.assertNotIn('evidence_pack', brief['input_artifacts'])
                    self.assertEqual(brief['source_reading']['covered_by_selected_raw_count'], 1)

    def start_audit(self, compiled=None):
        source = self.workspace/'opaque-17.md'; source.write_text('CLAIM-A: a 204 response may contain JSON. Verify this claim.')
        baseline = self.workspace/'article.md'; baseline.write_text('# Response body\nA 204 response contains a JSON body.')
        self.request.write_text('Audit this exact supplied claim. Keep the baseline unchanged. Produce a findings report.')
        args = ['init', '--workspace', str(self.workspace), '--request', str(self.request), '--run-id', 'source-fallback',
                '--operation', 'audit', '--baseline', str(baseline), '--source', str(source), '--route', 'audit-existing']
        if compiled:
            kind, value = compiled
            ref = self.artifact(kind, {'artifact_type': kind, 'schema_version': 1, **value})
            args += ['--import-artifact', kind+'='+ref['path']]
        packet = self.cli(*args, '--prepare-first')
        directory = Path(packet['expected_output']).parent
        invocation = json.loads((directory/'invocation.json').read_text())
        brief = json.loads((directory/'worker-brief.json').read_text())
        return source, invocation, brief

    def test_public_init_prepare_audit_binds_originals_despite_old_route_input_list(self):
        source, invocation, brief = self.start_audit()
        self.assertIn('source_bundle', invocation['input_artifacts'])
        self.assertIn('research_source_bundle', invocation['input_artifacts'])
        self.assertEqual(self.read_sources(brief), [source.read_text()])
        self.assertEqual(brief['source_reading']['mode'], 'selected_sources')
        state = fixtures.runtime.load_state(self.workspace/'.seomeat-director/runs/source-fallback')
        self.assertEqual(len(state['invocations']), 1)
        self.assertEqual({node['module'] for node in state['nodes'].values()}, {'publication-reviewer'})

    def test_public_prepare_with_evidence_keeps_raw_sources_targeted_not_research_replay(self):
        source, invocation, brief = self.start_audit(('evidence_pack', {
            'summary': 'Focused previous verification.',
            'sources': [{'id': 'rfc', 'url': 'https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.5'}],
            'claims': [{'id': 'claim-a', 'claim': 'A 204 response cannot contain content.', 'source_refs': ['rfc']}],
        }))
        self.assertIn('source_bundle', invocation['input_artifacts'])
        self.assertNotIn('evidence_pack', brief['input_artifacts'])
        self.assertIn('evidence_pack', brief['reference_artifacts'])
        self.assertEqual(self.read_sources(brief), [])
        self.assertIn('source_bundle', brief['reference_artifacts'])
        self.assertIn('research_source_bundle', brief['reference_artifacts'])
        self.assertEqual(brief['source_reading']['mode'], 'targeted_reference')
        original_sha = hashlib.sha256(source.read_bytes()).hexdigest()
        self.assertEqual(brief['source_reading']['uncovered_sources'][0]['sha256'], original_sha)

    def test_empty_imported_evidence_is_not_a_replacement_for_the_original_claim(self):
        source, _, brief = self.start_audit(('evidence_pack', {'summary': 'No result.', 'sources': [], 'claims': []}))
        self.assertEqual(self.read_sources(brief), [source.read_text()])
        self.assertEqual(brief['source_reading']['compiled_context_types'], [])

    def test_public_prepare_project_context_keeps_fallback_catalogue(self):
        source, _, brief = self.start_audit(('project_context', {
            'summary': 'Approved task facts.', 'project_facts': [{'fact': 'Keep exact HTTP terminology.', 'source_ref': 'approved brief'}]}))
        self.assertIn('project_context', brief['input_artifacts'])
        self.assertEqual(self.read_sources(brief), [])
        self.assertEqual(brief['source_reading']['uncovered_sources'][0]['sha256'], hashlib.sha256(source.read_bytes()).hexdigest())

    def test_citation_default_is_instructional_and_extra_delivery_does_not_rewrite_output_contract(self):
        for module in ('writer', 'editor', 'publication-reviewer'):
            with self.subTest(module=module):
                brief = self.brief({}, module=module)
                policy = brief['public_citation_policy']
                self.assertEqual(policy['policy_kind'], 'instructional_default_not_resolved_user_choice')
                self.assertEqual(policy['default_mode'], 'internal_evidence_only')
                self.assertEqual(policy['enable_only'], 'explicit_user_request_or_explicit_approved_project_choice')
                self.assertNotIn('resolved_mode', policy)
                self.assertIn('requested audit or sources report', policy['rule'])
                self.assertEqual(brief['output']['path'], str(self.workspace/'result.md'))
                if module in ('writer', 'editor'):
                    delivery = brief['additional_delivery_manifest']
                    self.assertEqual(delivery['schema_example'], {'schema_version': 1, 'files': ['sources.md']})
                    self.assertEqual(Path(delivery['path']).parent, self.workspace.resolve())
                    self.assertFalse(Path(delivery['path']).exists())
                else:
                    self.assertNotIn('additional_delivery_manifest', brief)


if __name__ == '__main__':
    unittest.main()

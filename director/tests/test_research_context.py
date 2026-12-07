"""Research scope reduction preserves questions, instruction authority and provenance."""
import hashlib
import json
from pathlib import Path
import unittest

import test_director_runtime as fixtures
from context_views import build_worker_brief
from read_input import read_page
from research_context import research_outline


class ResearchContextTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli
    init_run = fixtures.DirectorRuntimeTests.init_run

    def blueprint(self):
        return {'artifact_type': 'content_blueprint', 'schema_version': 1,
                'title': 'Two supported decisions', 'h1': 'Two supported decisions',
                'summary': 'Compare roles without inventing permissions.', 'content_kind': 'article',
                'opening_job': 'Explain the reader problem.',
                'blocks': [{'id': 'roles', 'heading_level': 2, 'heading': 'Who sends the invitation',
                            'reader_job': 'Distinguish the owner from the recipient.',
                            'required_points': ['Check the actor before writing.'],
                            'evidence_needs': ['Read current official role definitions; preserve account exceptions.'],
                            'semantic_concept_ids': ['large-semantic-id'], 'expected_scale': {'words_min': 20, 'words_max': 50}},
                           {'id': 'limits', 'heading_level': 2, 'heading': 'Limits', 'reader_job': 'Know the current limit.',
                            'required_points': ['The old limit may have changed.'], 'evidence_needs': ['Verify the limit as of the requested date.']}],
                'concept_coverage': [{'concept_id': 'large-semantic-id', 'primary_block_ids': ['roles']}],
                'volume_plan': {'editorial_accounting': 'not a research question'},
                'preserve_rules': ['Do not expose private customer names.'],
                'delivery_requirements': {'citations': 'Official sources inline.'},
                'warnings': ['A requirement is not proof.'], 'limitations': ['The private account is inaccessible.']}

    def ref(self, kind, value):
        p = self.workspace/(kind + ('.json' if isinstance(value, dict) else '.md'))
        p.write_text(json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else value)
        return {'artifact_type': kind, 'path': str(p), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest(),
                'size_bytes': p.stat().st_size}

    def brief(self, values, host='claude_code', operation='create', **extra):
        refs = {kind: self.ref(kind, value) for kind, value in values.items()}
        instructions = self.workspace/'instructions.md'; instructions.write_text('Research only the current questions.')
        directory = self.workspace/('inv-' + host); directory.mkdir(exist_ok=True)
        invocation = {'node_id': 'research', 'module': {'id': 'researcher', 'instructions_path': str(instructions)},
                      'objective': 'Check roles and limits.', 'input_artifacts': refs,
                      'language_policy': {}, 'output': {'path': str(directory/'result.json')}, **extra}
        before = {kind: Path(ref['path']).read_bytes() for kind, ref in refs.items()}
        brief = json.loads(build_worker_brief(invocation, directory, operation, host=host).read_text())
        self.assertEqual(before, {kind: Path(ref['path']).read_bytes() for kind, ref in refs.items()})
        return brief, refs

    def test_questions_and_global_constraints_survive_without_semantic_or_editorial_ledgers(self):
        blueprint = self.blueprint()
        for host, cap in [('claude_code', 24000), ('codex', 8000)]:
            with self.subTest(host=host):
                brief, refs = self.brief({'content_blueprint': blueprint,
                    'user_request': 'Check exactly these two roles.',
                    'semantic_brief': {'concepts': [{'meaning': 'SEO-only payload'}]},
                    'project_context': {'project_facts': [{'fact': 'Look this up only if needed.'}]},
                    'architecture_review': {'verdict': 'pass'}, 'quality_checklist': {'required_criteria': []},
                    'research_source_bundle': {'sources': []}}, host=host)
                self.assertEqual(set(brief['input_artifacts']), {'content_blueprint', 'user_request'})
                reading = brief['input_artifacts']['content_blueprint']
                text = Path(reading['path']).read_text()
                self.assertEqual(Path(reading['path']).suffix, '.md')
                self.assertEqual(read_page(reading['path'], expected_sha256=reading['sha256'])['text'], text)
                self.assertEqual(reading['canonical_sha256'], refs['content_blueprint']['sha256'])
                for block in blueprint['blocks']:
                    for value in [block['id'], block['heading'], block['reader_job'], *block['evidence_needs']]:
                        self.assertIn(value, text)
                for value in [*blueprint['preserve_rules'], *blueprint['warnings'], *blueprint['limitations'],
                              blueprint['delivery_requirements']['citations']]:
                    self.assertIn(value, text)
                self.assertNotIn('large-semantic-id', text)
                self.assertNotIn('editorial_accounting', text)
                self.assertNotIn('SEO-only payload', text)
                for kind in ('semantic_brief', 'project_context', 'content_blueprint'):
                    self.assertEqual(brief['reference_artifacts'][kind]['sha256'], refs[kind]['sha256'])
                self.assertEqual(brief['reading_estimate']['byte_limit'], cap)

    def test_empty_or_absent_needs_preserve_all_required_points_and_do_not_imply_no_research(self):
        for needs in (None, [], ['']):
            blueprint = self.blueprint()
            if needs is None: blueprint['blocks'][0].pop('evidence_needs')
            else: blueprint['blocks'][0]['evidence_needs'] = needs
            result = research_outline(blueprint)
            self.assertEqual(result['blocks_without_explicit_evidence_needs'], ['roles'])
            self.assertIn('Check the actor before writing.', result['text'])
            self.assertIn('do not infer no_research', result['text'])
        blueprint = self.blueprint()
        blueprint['blocks'][1]['heading_level'] = 3
        blueprint['blocks'][1]['evidence_needs'] = ['  ', 'A real question after a blank entry.']
        result = research_outline(blueprint)
        self.assertIn('A real question after a blank entry.', result['text'])
        self.assertIn('\n### Limits\n', result['text'])
        self.assertEqual(result['blocks_without_explicit_evidence_needs'], [])

    def test_unfamiliar_or_incomplete_outline_retains_normal_inputs(self):
        variants = [{}, {'blocks': []}, self.blueprint(), self.blueprint(), self.blueprint()]
        variants[2]['blocks'][1]['id'] = 'roles'
        variants[3]['blocks'][0].pop('reader_job')
        variants[4]['blocks'][0]['evidence_needs'] = {'custom': 'Needs a different reader.'}
        for blueprint in variants:
            with self.subTest(blueprint=blueprint):
                brief, _ = self.brief({'content_blueprint': blueprint, 'semantic_brief': {'concepts': []},
                                      'project_context': {'project_facts': []}})
                self.assertNotIn('research_context', brief)
                self.assertIn('semantic_brief', brief['input_artifacts'])
                self.assertIn('project_context', brief['input_artifacts'])

    def test_request_context_instructions_and_supplied_source_bindings_are_preserved(self):
        source = self.ref('private-instructions', 'Customer names are confidential; current roles are in section 2.')
        row = {'id': 'memo', 'kind': 'md', 'roles': ['context', 'research'], **source}
        context = {'sources': [row]}
        brief, refs = self.brief({'user_request': 'Only inspect section 2. Cite publicly only when approved.',
            'content_blueprint': self.blueprint(), 'context_source_bundle': context,
            'source_bundle': context, 'research_source_bundle': context})
        self.assertEqual(brief['input_artifacts']['user_request']['sha256'], refs['user_request']['sha256'])
        for kind in ('context_source_bundle', 'research_source_bundle'):
            self.assertEqual(json.loads(Path(brief['input_artifacts'][kind]['path']).read_text())['sources'], [row])
        self.assertEqual(brief['source_reading']['mode'], 'targeted_reference')
        self.assertIn(str(Path(source['path']).resolve()), [x['source_ref'] for x in brief['local_evidence_bindings']['sources']])

    def test_existing_content_prior_evidence_and_repair_scope_remain_required(self):
        prior = {'claims': [{'id': 'c1', 'claim': 'Verified old fact', 'source_ids': ['s1']}],
                 'sources': [{'id': 's1', 'url': 'https://example.test/official'}], 'unresolved_needs': ['Current role']}
        issue = {'id': 'actor', 'repair_scope': 'Owner/recipient reversal only.', 'acceptance_criterion': 'Correct current actor.'}
        brief, _ = self.brief({'content_blueprint': self.blueprint(), 'evidence_pack': prior,
                               'baseline_content': 'The existing comparison contains a volatile price.'},
                              operation='optimize', repair_issue_ids=['actor'], repair_issues=[issue])
        self.assertEqual(json.loads(Path(brief['input_artifacts']['evidence_pack']['path']).read_text()), prior)
        self.assertIn('volatile price', Path(brief['input_artifacts']['baseline_content']['path']).read_text())
        self.assertEqual(brief['repair_issues'][0]['repair_scope'], issue['repair_scope'])

    def test_pre_architecture_discovery_keeps_semantic_and_project_inputs(self):
        brief, _ = self.brief({'user_request': 'Discover candidates for a rating.',
                              'semantic_brief': {'concepts': [{'meaning': 'Candidate selection intent'}]},
                              'project_context': {'project_facts': ['Required scope']}})
        self.assertNotIn('research_context', brief)
        self.assertEqual(set(brief['input_artifacts']), {'user_request', 'semantic_brief', 'project_context'})

    def test_public_prepare_binds_research_markdown_and_detects_tampering(self):
        root = self.init_run()
        blueprint = self.ref('content_blueprint', self.blueprint())
        self.cli('import-artifact', '--run-root', root, '--artifact-type', 'content_blueprint',
                 '--path', blueprint['path'], '--reason', 'Saved approved outline.')
        plan = self.ref('plan', {'schema_version': 1, 'route_id': 'research-test', 'goal': 'Check source roles.',
                              'operation': 'research', 'nodes': [{'id': 'research', 'module': 'researcher',
                              'objective': 'Check two roles.', 'depends_on': []}]})
        self.cli('plan-custom', '--run-root', root, '--plan', plan['path'], '--reason', 'Affected stage only.')
        packet = self.cli('prepare', '--run-root', root, '--node', 'research')
        directory = Path(packet['expected_output']).parent
        brief = json.loads((directory/'worker-brief.json').read_text())
        view = Path(brief['input_artifacts']['content_blueprint']['path'])
        state = fixtures.runtime.load_state(root)
        bound = {row['path']: row['sha256'] for row in state['invocations'][-1]['worker_context_files']}
        self.assertEqual(bound[str(view)], hashlib.sha256(view.read_bytes()).hexdigest())
        view.write_text('Replace roles after prepare.')
        status = self.cli('status', '--run-root', root)
        self.assertEqual(status['artifact_integrity']['status'], 'mismatch')
        failed = self.cli('prepare', '--run-root', root, '--node', 'research', expected=2)
        self.assertIn('integrity mismatch', failed['error'])


if __name__ == '__main__':
    unittest.main()

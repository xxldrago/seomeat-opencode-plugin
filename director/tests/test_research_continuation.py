"""Saved typed research can feed a second scoped researcher without losing lineage."""
import json
from pathlib import Path
import unittest

import test_director_runtime as fixtures


class ResearchContinuationTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli
    init_run = fixtures.DirectorRuntimeTests.init_run
    complete_json_node = fixtures.DirectorRuntimeTests.complete_json_node

    def test_second_researcher_receives_exact_saved_pack_from_dependency(self):
        root = self.init_run()
        plan = {'schema_version': 1, 'route_id': 'split-research', 'goal': 'Research two distinct questions.',
                'operation': 'research', 'content_kind': 'article', 'nodes': [
                    {'id': 'research-a', 'module': 'researcher', 'objective': 'First question.',
                     'depends_on': [], 'input_types': ['user_request'], 'optional': False},
                    {'id': 'research-b', 'module': 'researcher', 'objective': 'Second question; continue saved evidence.',
                     'depends_on': ['research-a'], 'input_types': ['user_request', 'evidence_pack'],
                     'input_bindings': {'evidence_pack': 'research-a'}, 'optional': False}]}
        path = self.workspace/'plan.json'; path.write_text(json.dumps(plan))
        self.cli('plan-custom', '--run-root', root, '--plan', path, '--reason', 'Synthetic split research.')
        first = {'artifact_type': 'evidence_pack', 'schema_version': 1, 'summary': 'First scoped question checked.',
                 'research_units': [], 'block_coverage': [], 'sources': [], 'claims': [], 'project_evidence': [],
                 'unresolved_needs': ['Second question belongs to research-b.'], 'warnings': [], 'limitations': []}
        self.complete_json_node(root, 'research-a', first, checkpoint_decision='accept_with_limits')
        saved = fixtures.runtime.load_state(root)['nodes']['research-a']['artifact_ref']
        saved_bytes = Path(saved['path']).read_bytes()
        packet = self.cli('prepare', '--run-root', root, '--node', 'research-b')
        invocation = json.loads(Path(packet['prompt_path']).with_name('invocation.json').read_text())
        selected = invocation['input_artifacts']['evidence_pack']
        self.assertEqual((selected['producer'], selected['sha256']), ('research-a', saved['sha256']))
        brief = json.loads(Path(packet['prompt_path']).with_name('worker-brief.json').read_text())
        reading = json.loads(Path(brief['input_artifacts']['evidence_pack']['path']).read_text())
        self.assertEqual(reading['unresolved_needs'], first['unresolved_needs'])
        self.assertEqual(Path(saved['path']).read_bytes(), saved_bytes)


if __name__ == '__main__':
    unittest.main()

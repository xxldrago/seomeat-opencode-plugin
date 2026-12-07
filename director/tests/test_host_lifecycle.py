"""Host guidance is capability-aware; these fixtures do not release real agents."""
from __future__ import annotations

import json
from pathlib import Path
import unittest

import test_director_runtime as fixtures


class HostLifecycleTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli
    init_run = fixtures.DirectorRuntimeTests.init_run

    def prepare(self):
        root = self.init_run()
        self.cli('plan-template', '--run-root', str(root), '--route', 'partial-architecture')
        packet = self.cli('prepare', '--run-root', str(root), '--node', 'semantic')
        return root, packet

    def test_packet_guides_both_host_capabilities_without_fabricating_cleanup_calls(self):
        _, packet = self.prepare()
        for name in ('cleanup_rule', 'capacity_rule', 'wait_rule'):
            self.assertIsInstance(packet[name], str)
            self.assertTrue(packet[name].strip())
        self.assertIn('current host exposes', packet['cleanup_rule'])
        self.assertIn('failed format validation', packet['cleanup_rule'])
        self.assertIn('without creating a worker', packet['capacity_rule'])
        self.assertIn('message or timeout', packet['wait_rule'])
        self.assertNotIn('returns the next completed child', packet['wait_rule'])
        # A capability is host-owned. Neither a native close-capable host nor a
        # collaboration host without close is given an invented executable call.
        for advertised in ({'spawn_agent', 'wait_agent', 'close_agent'},
                           {'spawn_agent', 'wait_agent', 'list_agents', 'interrupt_agent'}):
            with self.subTest(advertised=advertised):
                codex_calls = [packet['spawn_agent_call'], packet['host_calls']['codex']]
                self.assertTrue(all(call['tool'] in advertised for call in codex_calls))
                self.assertFalse(any(key.endswith('_call') and isinstance(value, dict)
                                     and value.get('tool') in {'close_agent', 'interrupt_agent', 'release_agent'}
                                     for key, value in packet.items()))

    def test_unstarted_replay_and_failed_format_keep_one_real_binding_until_persistence(self):
        root, packet = self.prepare()
        # A host rejection with no created ID leaves the saved prepared slot.
        # Re-reading it must not create a second invocation or claim execution.
        replay = self.cli('prepare', '--run-root', str(root), '--node', 'semantic')
        self.assertEqual(replay['spawn_agent_call'], packet['spawn_agent_call'])
        self.assertEqual(replay['cleanup_rule'], packet['cleanup_rule'])
        state = fixtures.runtime.load_state(root)
        self.assertEqual(len(state['invocations']), 1)
        self.assertEqual(state['nodes']['semantic']['status'], 'prepared')
        self.assertNotIn('agent_id', state['nodes']['semantic']['attempts'][0])
        fixture_id = '7b146efe-c665-44cc-bf75-ac0817477d82'
        self.cli('mark-spawned', '--run-root', str(root), '--node', 'semantic', '--agent-id', fixture_id)
        output = Path(packet['expected_output']); output.write_text('{invalid-json')
        failed = self.cli('complete', '--run-root', str(root), '--node', 'semantic', expected=2)
        self.assertIn('error', failed)
        state = fixtures.runtime.load_state(root)
        self.assertEqual(state['nodes']['semantic']['status'], 'running')
        self.assertEqual(state['nodes']['semantic']['attempts'][0]['agent_id'], fixture_id)
        self.assertFalse(state['nodes']['semantic'].get('artifact_ref'))
        output.write_text(json.dumps({'artifact_type': 'semantic_brief', 'schema_version': 1,
                                      'summary': 'Deterministic empty-input fixture.', 'concepts': []}))
        self.cli('complete', '--run-root', str(root), '--node', 'semantic')
        state = fixtures.runtime.load_state(root)
        self.assertEqual(len(state['invocations']), 1)
        self.assertEqual(state['nodes']['semantic']['attempts'][0]['agent_id'], fixture_id)
        ref = state['nodes']['semantic']['artifact_ref']
        self.assertEqual(ref['sha256'], fixtures.runtime.sha256_path(Path(ref['path'])))


if __name__ == '__main__': unittest.main()

"""Architecture review regressions using disposable artifacts, never model receipts."""
import argparse
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import test_director_runtime as fixtures
import test_review_owner_repair as reviews

runtime = fixtures.runtime


class ClaudeReviewRegressions(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli
    init_run = fixtures.DirectorRuntimeTests.init_run
    complete_json_node = fixtures.DirectorRuntimeTests.complete_json_node
    complete_partial_semantic_and_architecture = fixtures.DirectorRuntimeTests.complete_partial_semantic_and_architecture
    completed_review = reviews.ReviewOwnerRepairTests.completed_review

    def test_failed_init_can_retry_same_id_without_losing_existing_runs(self):
        source = self.workspace/'missing.md'
        args = ['init','--workspace',str(self.workspace),'--request',str(self.request),
                '--run-id','retry-init','--source',str(source)]
        self.cli(*args,expected=2)
        root = self.workspace/'.seomeat-director/runs/retry-init'
        self.assertFalse(root.exists())
        source.write_text('Supplied source.')
        self.cli(*args)
        saved = (root/'state.json').read_bytes()
        self.cli(*args,expected=2)
        self.assertEqual((root/'state.json').read_bytes(),saved)

    def test_init_cleanup_does_not_delete_committed_state(self):
        root=self.workspace/'owned'
        with self.assertRaises(ValueError):
            with runtime.initializing_run(root):
                (root/'state.json').write_text('{}')
                raise ValueError('Later planning failed')
        self.assertEqual((root/'state.json').read_text(),'{}')

    def test_new_review_objective_allowed_but_renamed_duplicate_rejected(self):
        root,_=self.completed_review()
        state=runtime.load_state(root);plan=json.loads(json.dumps(runtime.current_plan(state)))
        original=next(n for n in plan['nodes'] if n['id']=='architecture-review')
        oldbytes=Path(state['nodes']['architecture']['artifact_ref']['path']).read_bytes()
        plan['nodes'].append(dict(original,id='new-scope',objective='Assess only factual promises in the heading hierarchy.'))
        plan['nodes'].append(dict(original,id='same-scope'))
        runtime.install_plan(root,state,plan,'New user-requested review scope');runtime.save_state(root,state)
        self.cli('prepare','--run-root',str(root),'--node','new-scope')
        self.cli('prepare','--run-root',str(root),'--node','same-scope',expected=2)
        self.assertEqual(Path(state['nodes']['architecture']['artifact_ref']['path']).read_bytes(),oldbytes)

    def test_collision_keeps_major_issue_and_retries_only_complete(self):
        root=self.init_run();self.cli('plan-template','--run-root',str(root),'--route','partial-architecture')
        original=self.complete_json_node
        calls=[]
        def complete(root,node,value,checkpoint_decision='accept'):
            value['issues']=[{'id':'issue-1','severity':'major' if node=='semantic' else 'minor','evidence':node}]
            if node=='semantic': return original(root,node,value,checkpoint_decision)
            packet=self.cli('prepare','--run-root',str(root),'--node',node)
            self.cli('mark-spawned','--run-root',str(root),'--node',node,'--agent-id','/root/'+packet['spawn_agent_call']['arguments']['task_name'])
            output=Path(packet['expected_output']);output.write_text(json.dumps(value))
            before=(root/'state.json').read_bytes();artifacts=sorted(p for p in (root/'artifacts').rglob('*'))
            self.cli('complete','--run-root',str(root),'--node',node,expected=2)
            self.assertEqual((root/'state.json').read_bytes(),before)
            self.assertEqual(sorted(p for p in (root/'artifacts').rglob('*')),artifacts)
            value['issues'][0]['id']='architecture-issue-1';output.write_text(json.dumps(value))
            self.cli('complete','--run-root',str(root),'--node',node)
            state=runtime.load_state(root)
            self.assertEqual(state['issues']['issue-1']['severity'],'major')
            self.assertEqual(state['issues']['issue-1']['source_node'],'semantic')
            self.assertEqual(state['issues']['architecture-issue-1']['severity'],'minor')
            self.assertEqual(len(state['invocations']),2)
            calls.append(node)
        self.complete_json_node=complete
        self.complete_partial_semantic_and_architecture(root)
        self.assertEqual(calls,['architecture'])

    def test_checker_fingerprint_changes_when_a_helper_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            plugin=Path(temp)/'plugin';director=plugin/'director';(director/'scripts').mkdir(parents=True)
            (director/'modules').mkdir();rules=director/'quality.json';rules.write_text('{}')
            helper=director/'scripts/helper.py';helper.write_text('VALUE=1\n')
            with patch.object(runtime,'PLUGIN_ROOT',director),patch.object(runtime,'MODULES_ROOT',director/'modules'),patch.object(runtime,'QUALITY_CHECKLIST_PATH',rules):
                old=runtime.checker_fingerprint();helper.write_text('VALUE=2\n')
                self.assertNotEqual(old,runtime.checker_fingerprint())

    def test_review_history_is_not_a_duplicate_review_escape(self):
        inputs={'draft_content':{'sha256':'a'},'previous_review':{'sha256':'b'}}
        before=runtime.input_signature('publication-reviewer',inputs,[],'Review facts')
        inputs['previous_review']['sha256']='c'
        self.assertEqual(before,runtime.input_signature('publication-reviewer',inputs,[],'Review facts'))
        self.assertNotEqual(before,runtime.input_signature('publication-reviewer',inputs,[],'Review readability'))

    def test_independent_modules_cannot_share_a_declared_claude_id(self):
        root=self.init_run();self.cli('plan-template','--run-root',str(root),'--route','partial-architecture')
        self.complete_partial_semantic_and_architecture(root)
        state=runtime.load_state(root);state['invocations'][0]['agent_id']='synthetic-opaque-id'
        runtime.save_state(root,state)
        self.cli('prepare','--run-root',str(root),'--node','architecture-review')
        before=(root/'state.json').read_bytes()
        self.cli('--host','claude_code','mark-spawned','--run-root',str(root),'--node','architecture-review',
                 '--agent-id','synthetic-opaque-id','--host-status','completed',expected=2)
        self.assertEqual((root/'state.json').read_bytes(),before)

    def test_runtime_finding_namespace_preserves_foreign_issue(self):
        state={'issues':{'same':{'source_node':'writer','severity':'major'}}}
        key=runtime.runtime_issue_id(state,'checkpoint:review','same')
        self.assertNotEqual(key,'same')
        state['issues'][key]={'source_node':'checkpoint:review','severity':'minor'}
        self.assertEqual(runtime.runtime_issue_id(state,'checkpoint:review','same'),key)
        self.assertEqual(state['issues']['same']['severity'],'major')

if __name__=='__main__':unittest.main()

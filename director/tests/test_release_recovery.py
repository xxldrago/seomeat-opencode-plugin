from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

import test_director_runtime as fixtures
runtime = fixtures.runtime
from publication_surface import extract_surface, apply_text_patches
from semantic_contract import compile_brief


class ReleaseRecoveryTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli
    init_run = fixtures.DirectorRuntimeTests.init_run
    complete_json_node = fixtures.DirectorRuntimeTests.complete_json_node
    scorecard_path = fixtures.DirectorRuntimeTests.scorecard_path

    def save(self, name, value):
        path = self.workspace / name
        path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        return path

    def plan(self, root, nodes, operation='edit'):
        path = self.save('plan.json', {'schema_version': 1, 'route_id': 'scoped-task', 'goal': 'Only the requested work', 'operation': operation, 'nodes': nodes})
        return self.cli('plan-custom', '--run-root', str(root), '--plan', str(path), '--reason', 'Requested scope')

    def test_parent_path_cannot_override_xlsx_role(self):
        self.assertEqual(runtime.source_roles({'kind': 'xlsx', 'original_path': '/project/brief/task-report.xlsx'}), {'semantic'})
        self.assertIn('context', runtime.source_roles({'kind': 'md', 'path': '/work/brief.md'}))
        self.assertEqual(runtime.source_roles({'kind': 'xlsx', 'path': '/work/x.xlsx', 'roles': ['research']}), {'research'})

    def test_collection_review_rejects_wrong_member_quality_shape_without_mutation(self):
        from collection_adapter import verify_review
        candidate = {'pair_matrix': {'report_sha256': 'matrix'},
                     'members': [{'id': 'first', 'artifact': {}}]}
        for quality in ([], None, {'first': []}):
            review = {'checker_run_id': 'actual-agent', 'pair_matrix_sha256': 'matrix',
                      'member_quality': quality}
            before = json.dumps([candidate, review], sort_keys=True)
            with self.assertRaisesRegex(ValueError, 'object keyed by member ID'):
                verify_review(candidate, review, 'actual-agent')
            self.assertEqual(json.dumps([candidate, review], sort_keys=True), before)

    def test_incomplete_recovery_saves_evidence_without_fake_quality_acceptance(self):
        root=self.init_run()
        self.cli('plan-template','--run-root',str(root),'--route','partial-architecture')
        self.complete_json_node(root,'semantic',{'artifact_type':'semantic_brief','schema_version':1,'summary':'Usable partial decisions','concepts':[]})
        report=self.cli('finish','--run-root',str(root),'--final-artifact-type','semantic_brief','--decision','best_effort_not_ready')
        self.assertEqual(report['task_status'],'limited_or_blocked')
        self.assertEqual(report['publication_status'],'not_assessed')
        self.assertIsNone(report['scope_acceptance'])
        self.assertIsNone(report['quality_scorecard'])
        self.assertTrue(report['recovery_evidence'])
        self.assertIn('architecture',report['incomplete_nodes'])
        self.assertTrue(Path(report['final_artifact']['path']).is_file())

    def test_real_collection_membership_enables_scope_finish_without_second_run(self):
        owner=self.cli('init','--workspace',str(self.workspace),'--request',str(self.request),'--run-id','collection','--operation','collection')['run_root']
        series=json.loads((Path(__file__).parent/'fixtures/collection.json').read_text())['plan']
        self.cli('collection-plan','--run-root',owner,'--path',str(self.save('collection.json',series)))
        baseline=self.workspace/'member.md';baseline.write_text('# Готовый материал\nПолезный ответ читателю.')
        member=self.init_run(baseline=baseline);self.plan(member,[{'id':'edit','module':'editor','depends_on':[],'objective':'Member scope fixture'}],operation='create')
        wrong=self.cli('bind-collection-member','--run-root',str(member),'--collection-root',owner,'--item-id','absent',expected=2)
        self.assertIn('Unknown member',wrong['error'])
        binding=self.cli('bind-collection-member','--run-root',str(member),'--collection-root',owner,'--item-id','clinic')
        self.assertEqual(binding['delivery_decision'],'requested_deliverable_ready')
        prepared=self.cli('prepare','--run-root',str(member),'--node','edit')
        self.cli('mark-spawned','--run-root',str(member),'--node','edit','--agent-id','/root/'+prepared['spawn_agent_call']['arguments']['task_name'])
        Path(prepared['expected_output']).write_text(baseline.read_text())
        self.cli('complete','--run-root',str(member),'--node','edit')
        self.cli('checkpoint','--run-root',str(member),'--node','edit','--director-decision','accept','--reason','Full member text checked')
        # Requested membership completion is distinct from a publication claim.
        report=self.cli('finish','--run-root',str(member),'--final-artifact-type','edited_content','--decision','requested_deliverable_ready')
        self.assertIsNone(report['quality_scorecard'])
        self.assertEqual(report['publication_status'],'not_assessed')
        self.assertEqual(report['collection_membership']['item_id'],'clinic')

    def test_numeric_target_and_foreign_lock_are_checked_in_text(self):
        brief=self.save('brief.json', {'concepts':[{'id':'c','phrases':[{'item_id':'p','text':'умный поиск','target_count':3}]}]})
        locks=self.save('locks.json', {'locks':[{'item_id':'older','text':'полезный сервис','accepted_count':1}]})
        text=self.workspace/'text.md';text.write_text('Умный поиск. Полезный сервис.',encoding='utf-8')
        result=runtime.semantic_scan(text,brief,locks)
        self.assertEqual(result['rows'][0]['deficit'],2)
        self.assertFalse(result['rows'][0]['covered'])
        self.assertEqual(result['lost_locks'],[])

    def test_hidden_html_urls_reports_and_cross_cells_do_not_cover_terms(self):
        brief=self.save('brief.json', {'concepts':[{'id':'c','phrases':['секретный ключ','умный поиск']} ]})
        text=self.workspace/'page.html'
        text.write_text('<html><head><style>секретный ключ</style></head><body><table><tr><td>умный</td><td>поиск</td></tr></table><script>секретный ключ</script><p>Обычный текст.</p></body></html>',encoding='utf-8')
        self.assertEqual([r['count'] for r in runtime.semantic_scan(text,brief)['rows']],[0,0])
        text.write_text('# Текст\n\n[Источник](https://example.test/секретный-ключ)\n\n## SEO-отчёт\nсекретный ключ',encoding='utf-8')
        self.assertEqual(runtime.semantic_scan(text,brief)['rows'][0]['count'],0)

    def test_surface_zones_and_hidden_void(self):
        surface=extract_surface('<html><head><title>Метаданные</title></head><body><input hidden><h1>Заголовок</h1><p>Видимый текст</p></body></html>')
        self.assertEqual(surface['errors'],[])
        self.assertEqual([r['zone'] for r in surface['units']],['T','H1','TXT'])
        self.assertIn('Видимый текст',surface['text'])

    def test_patch_preserves_every_unaffected_character_and_rejects_ambiguity(self):
        old='<html><body data-id="1"><p>Было</p><script>let x=1;</script></body></html>'
        self.assertEqual(apply_text_patches(old,[{'old':'Было','new':'Стало'}]),old.replace('Было','Стало'))
        with self.assertRaises(ValueError): apply_text_patches('дубль дубль',[{'old':'дубль','new':'одно'}])

    def test_source_classification_cannot_be_faked_with_aggregate_counts(self):
        atoms=[{'item_id':f'p{i}','item_type':'recommended_phrase','text':f'фраза {i}'} for i in range(3)]
        brief={'concepts':[{'id':'c','source_item_ids':['p0','p1'],'phrases':[]}], 'tz_coverage':{'coverage_complete':True,'classified_item_count':3}}
        result=compile_brief(brief,atoms)
        self.assertFalse(result['tz_coverage']['coverage_complete'])
        self.assertEqual(result['tz_coverage']['unclassified_items'],['p2'])
        self.assertEqual(len(result['concepts'][0]['phrases']),2)

    def test_positive_negative_and_zero_deltas_keep_baseline_and_zone(self):
        atoms=[{'item_id':f'p{i}','item_type':'zonal_lemma','text':term,'raw_delta':delta,'attributes':{'zone':'TXT','importance':90}}
               for i,(term,delta) in enumerate([('сервис',2),('поиск',-1),('текст',0)])]
        brief=compile_brief({'concepts':[{'id':'c','source_item_ids':['p0','p1','p2']}]},atoms,'Сервис. Поиск и поиск. Текст.')
        rows=brief['concepts'][0]['phrases']
        self.assertEqual([r['target_count'] for r in rows],[3,1,1])
        self.assertEqual(rows[1]['max_count'],1)
        self.assertEqual([r['zone'] for r in rows],['TXT']*3)

    def test_research_only_imports_approved_blueprint_and_preserves_h2s(self):
        root=self.init_run()
        blueprint=self.workspace/'approved.md';blueprint.write_text('# Тема\n\n## Первый\nИсточники.\n\n### Деталь\n\n## Второй',encoding='utf-8')
        result=self.cli('import-artifact','--run-root',str(root),'--artifact-type','content_blueprint','--path',str(blueprint),'--reason','Approved by user')
        imported=json.loads(Path(result['imported']['path']).read_text())
        self.assertEqual([b['heading'] for b in imported['blocks']],['Первый','Деталь','Второй'])
        self.plan(root,[{'id':'research','module':'researcher','depends_on':[],'objective':'Find sources for supplied structure'}], 'research')
        packet=self.cli('prepare','--run-root',str(root),'--node','research')
        invocation=json.loads(Path(packet['prompt_path']).with_name('invocation.json').read_text())
        self.assertEqual(invocation['input_artifacts']['content_blueprint']['sha256'],result['imported']['sha256'])

    def test_prepare_replay_nested_binding_and_complete_replay(self):
        root=self.init_run()
        self.plan(root,[{'id':'research','module':'researcher','depends_on':[],'objective':'Research only'}], 'research')
        first=self.cli('prepare','--run-root',str(root),'--node','research')
        second=self.cli('prepare','--run-root',str(root),'--node','research')
        self.assertTrue(second['replayed']);self.assertEqual(first['expected_output'],second['expected_output'])
        agent='/root/collection/member/'+first['spawn_agent_call']['arguments']['task_name']
        self.cli('mark-spawned','--run-root',str(root),'--node','research','--agent-id',agent)
        replay=self.cli('prepare','--run-root',str(root),'--node','research')
        self.assertEqual(replay['action'],'recover_bound_agent')
        Path(first['expected_output']).write_text(json.dumps({'artifact_type':'evidence_pack','schema_version':1,'summary':'No claim needed','sources':[],'claims':[]}),encoding='utf-8')
        self.cli('complete','--run-root',str(root),'--node','research')
        self.assertTrue(self.cli('complete','--run-root',str(root),'--node','research')['replayed'])

    def test_local_short_edit_finishes_without_publication_certification(self):
        text=self.workspace/'baseline.md';text.write_text('Старое предложение.',encoding='utf-8')
        root=self.init_run(baseline=text)
        self.plan(root,[{'id':'edit','module':'editor','depends_on':[],'objective':'Replace the requested sentence'}])
        packet=self.cli('prepare','--run-root',str(root),'--node','edit')
        self.cli('mark-spawned','--run-root',str(root),'--node','edit','--agent-id','/root/'+packet['spawn_agent_call']['arguments']['task_name'])
        Path(packet['expected_output']).write_text('Новое предложение.',encoding='utf-8')
        self.cli('complete','--run-root',str(root),'--node','edit')
        self.cli('checkpoint','--run-root',str(root),'--node','edit','--director-decision','accept','--reason','Exact requested replacement is present')
        status=self.cli('status','--run-root',str(root))
        self.assertIn('requested_deliverable_ready',status['finalization']['commands'])
        score=self.scorecard_path('requested_deliverable_ready')
        report=self.cli('finish','--run-root',str(root),'--final-artifact-type','edited_content','--decision','requested_deliverable_ready','--scorecard',str(score))
        self.assertEqual(report['task_status'],'completed');self.assertEqual(report['publication_status'],'not_assessed')

    def test_html_editor_contract_preserves_format(self):
        baseline=self.workspace/'page.html';baseline.write_text('<html><body><p>Текст</p></body></html>',encoding='utf-8')
        root=self.init_run(baseline=baseline)
        self.plan(root,[{'id':'edit','module':'editor','depends_on':[],'objective':'Edit text in HTML'}])
        packet=self.cli('prepare','--run-root',str(root),'--node','edit')
        self.assertTrue(packet['expected_output'].endswith('.html'))
        inv=json.loads(Path(packet['prompt_path']).with_name('invocation.json').read_text())
        self.assertEqual(inv['output']['artifact_type'],'html_content')

    def test_rejected_finish_does_not_commit_scorecard(self):
        baseline=self.workspace/'page.md';baseline.write_text('Текст.',encoding='utf-8')
        root=self.init_run(baseline=baseline)
        self.plan(root,[{'id':'edit','module':'editor','depends_on':[],'objective':'Edit text'}])
        state=runtime.load_state(root)
        record=runtime.artifact_record('edited_content',baseline,producer='edit',summary='Test double')
        runtime.add_artifact(state,record)
        state['nodes']['edit'].update(status='pass',checkpoint_status='accepted',artifact_ref=record)
        runtime.save_state(root,state)
        score=self.scorecard_path('publication_ready')
        self.cli('finish','--run-root',str(root),'--final-artifact-type','edited_content','--decision','publication_ready','--scorecard',str(score),expected=2)
        self.assertFalse((root/'reports/quality-scorecard.json').exists())
        self.assertEqual(runtime.load_state(root)['status'],'active')

    def test_research_quality_remains_applicable(self):
        score=self.scorecard_path('requested_deliverable_ready')
        result,_=runtime.validate_scorecard(score,'requested_deliverable_ready','evidence_pack')
        self.assertTrue(next(row for row in result['criteria'] if row['id']=='research_quality')['applicable'])

    def test_ready_with_limits_verdict_is_normalized(self):
        self.assertEqual(runtime._canonical_verdict('publication_ready_with_limits')[0],'pass_with_warnings')

    def test_default_punctuation_is_soft_and_explicit_strict_wins(self):
        packet=self.cli('init','--workspace',str(self.workspace),'--request',str(self.request),'--run-id','default-mode')
        self.assertEqual(runtime.load_state(Path(packet['run_root']))['language_policy']['punctuation_usage'],'soft')
        packet=self.cli('init','--workspace',str(self.workspace),'--request',str(self.request),'--run-id','strict-mode','--punctuation-mode','strict')
        self.assertEqual(runtime.load_state(Path(packet['run_root']))['language_policy']['punctuation_usage'],'strict')

    def test_local_edit_composed_start_and_compact_acceptance(self):
        baseline=self.workspace/'note.md';baseline.write_text('Мы проверяит источники. Команда сохраняет ссылки.',encoding='utf-8')
        locks=self.save('locks.json',{'artifact_type':'term_locks','schema_version':1,'summary':'Existing protected term','locks':[{'item_id':'p1','text':'источники','accepted_count':1}]})
        packet=self.cli('init','--workspace',str(self.workspace),'--request',str(self.request),'--run-id','quick-edit','--baseline',str(baseline),'--route','local-edit','--prepare-first','--import-artifact','term_locks='+str(locks))
        root=Path(packet['run_root']);state=runtime.load_state(root)
        self.assertEqual(state['operation'],'edit');self.assertEqual(len(state['invocations']),1)
        invocation=json.loads(Path(state['invocations'][0]['invocation_path']).read_text())
        self.assertIn('term_locks',invocation['input_artifacts'])
        self.cli('mark-spawned','--run-root',str(root),'--node','edit','--agent-id','/root/'+packet['spawn_agent_call']['arguments']['task_name'])
        Path(packet['expected_output']).write_text('Мы проверяем источники. Команда сохраняет ссылки.',encoding='utf-8')
        completed=self.cli('complete','--run-root',str(root),'--node','edit')
        self.cli('checkpoint','--run-root',str(root),'--node','edit','--director-decision','accept','--reason','Only the requested verb changed; remaining sentence and protected term match the baseline.')
        score=root/'work/quality-scorecard.json';value=json.loads(score.read_text())
        self.assertEqual(set(value['criteria']),runtime.LOCAL_EDIT_SCORE_CRITERIA)
        value.pop('template');value['summary']='Requested agreement fix verified against baseline';value['delivery_status']='requested_deliverable_ready'
        for row in value['criteria'].values():row.update(score=100,status='achieved',evidence=['Full diff changes only проверяит to проверяем; protected источники and the second sentence remain.'])
        score.write_text(json.dumps(value),encoding='utf-8')
        report=self.cli('finish','--run-root',str(root),'--final-artifact-type','edited_content','--scorecard',str(score),'--decision','requested_deliverable_ready')
        self.assertEqual(report['publication_status'],'not_assessed')
        persisted=json.loads(Path(report['quality_scorecard']['path']).read_text())
        self.assertEqual(sum(r['applicable'] for r in persisted['criteria']),3)

    def test_compact_edit_scorecard_cannot_skip_preservation_or_certify_publication(self):
        path=self.scorecard_path('requested_deliverable_ready');value=json.loads(path.read_text())
        value['criteria']={k:v for k,v in value['criteria'].items() if k in runtime.LOCAL_EDIT_SCORE_CRITERIA}
        path.write_text(json.dumps(value))
        with self.assertRaises(runtime.RuntimeErrorWithCode):runtime.validate_scorecard(path,'requested_deliverable_ready','edited_content','create')
        value['delivery_status']='publication_ready';path.write_text(json.dumps(value))
        with self.assertRaises(runtime.RuntimeErrorWithCode):runtime.validate_scorecard(path,'publication_ready','edited_content','edit')
        value['delivery_status']='requested_deliverable_ready';value['criteria'].pop('semantic_preservation');path.write_text(json.dumps(value))
        with self.assertRaises(runtime.RuntimeErrorWithCode):runtime.validate_scorecard(path,'requested_deliverable_ready','edited_content','edit')

    def test_prepare_first_needs_an_explicit_route_before_creating_run(self):
        self.cli('init','--workspace',str(self.workspace),'--request',str(self.request),'--run-id','invalid-init','--prepare-first',expected=2)
        self.assertFalse((self.workspace/'.seomeat-director/runs/invalid-init').exists())

    def test_research_delivery_cannot_select_imported_blueprint(self):
        root=self.init_run();blueprint=self.workspace/'approved.md';blueprint.write_text('# Topic\n\n## Question\n',encoding='utf-8')
        self.cli('import-artifact','--run-root',str(root),'--artifact-type','content_blueprint','--path',str(blueprint),'--reason','Approved user structure')
        self.plan(root,[{'id':'research','module':'researcher','depends_on':[],'objective':'Research only'}],'research')
        self.complete_json_node(root,'research',{'artifact_type':'evidence_pack','schema_version':1,'summary':'Evidence for the approved question','sources':[],'claims':[], 'block_coverage':[{'block_id':'b2','research_type':'no_research','reason':'Synthetic fixture needs no external factual assertion'}]})
        state=runtime.load_state(root)
        self.assertEqual(runtime.recommended_final_artifact_type(state,runtime.current_plan(state)),'evidence_pack')
        score=self.scorecard_path('requested_deliverable_ready')
        rejected=self.cli('finish','--run-root',str(root),'--final-artifact-type','content_blueprint','--decision','requested_deliverable_ready','--scorecard',str(score),expected=2)
        self.assertIn('Operation research requires',rejected['error'])
        self.assertFalse((root/'reports/quality-scorecard.json').exists())

    def test_project_claims_accept_only_declared_snapshot_refs(self):
        source=self.workspace/'project-context-source.json';facts=self.workspace/'project-pack/knowledge/facts.md';facts.parent.mkdir(parents=True);facts.write_text('## Confirmed\nThe product measures visits, not rankings.',encoding='utf-8')
        source.write_text(json.dumps({'pack':{'snapshot_root':str(self.workspace/'project-pack'),'business':{'company':'Fixture'},'allowed_reference_files':[str(facts)]}}),encoding='utf-8')
        bundle=self.save('context.json',{'sources':[{'id':'project-pack','roles':['project'],'path':str(source),'sha256':runtime.sha256_path(source)}]})
        evidence=self.save('evidence.json',{'artifact_type':'evidence_pack','schema_version':1,'summary':'Project facts','sources':[], 'project_evidence':[{'id':'p1','source_ref':'project-pack/knowledge/facts.md#confirmed'}], 'claims':[{'id':'c1','source_refs':['p1','project-context-source.json#pack.business.company'],'evidence_excerpt':'The supplied project confirms the company identity and that it measures visits.'}]})
        ref=runtime.artifact_record('evidence_pack',evidence,producer='research',summary='Evidence')
        state={'current_plan':{'route_id':'article-project'},'nodes':{'research':{'artifact_ref':ref}},'artifacts':{'evidence_pack':[ref],'context_source_bundle':[runtime.artifact_record('context_source_bundle',bundle,producer='runtime',summary='Declared project')]}}
        findings,metrics=runtime._checkpoint_findings(self.workspace,state,'research',runtime.load_modules()['researcher'])
        self.assertEqual(metrics['supported_claim_count'],1)
        value=json.loads(evidence.read_text());value['claims'][0]['source_refs']=['project-pack/knowledge/unregistered.md#fact'];evidence.write_text(json.dumps(value))
        findings,metrics=runtime._checkpoint_findings(self.workspace,state,'research',runtime.load_modules()['researcher'])
        self.assertEqual(metrics['supported_claim_count'],0)
        self.assertIn('checkpoint-research-research-claim-evidence',{r['id'] for r in findings})

    def test_explicit_zonal_decision_overrides_parent_without_false_conflict(self):
        atoms=[{'item_id':'p','item_type':'zonal_lemma','text':'сервис','attributes':{'importance':90}},
               {'item_id':'d','item_type':'zone_directive','text':'сервис','raw_delta':2,'attributes':{'parent_item_id':'p','zone':'TXT','importance':90}},
               {'item_id':'h','item_type':'zone_directive','text':'сервис','raw_delta':2,'attributes':{'parent_item_id':'p','zone':'H','importance':90}}]
        brief=compile_brief({'concepts':[{'id':'c1','source_item_ids':['p'],'numeric_required':True},{'id':'c2','source_item_ids':['p']}], 'excluded_items':[{'source_item_ids':['d'],'reason':'The redundant directive is planning guidance, not a separate semantic concept.'}]},atoms,'# Сервис\n\nСервис.')
        self.assertTrue(brief['tz_coverage']['coverage_complete'])
        self.assertEqual(brief['tz_coverage']['conflicting_item_ids'],[])
        self.assertEqual(brief['tz_coverage']['classified_source_item_count'],3)
        decisions={row['item_id']:row['decision'] for row in brief['source_decisions']}
        self.assertEqual(decisions,{'p':'accepted','d':'rejected','h':'accepted'})
        # The rejected directive remains in the source ledger, not as a count obligation.
        self.assertIn('d',brief['concepts'][0]['source_item_ids'])
        self.assertTrue(all(p['item_id']!='d' for concept in brief['concepts'] for p in concept['phrases']))
        accepted_zone=next(p for p in brief['concepts'][0]['phrases'] if p['item_id']=='h')
        self.assertEqual(accepted_zone['target_count'],3)
        self.assertTrue(accepted_zone['numeric_required'])
        conflict=compile_brief({'concepts':[{'id':'c','source_item_ids':['p']}], 'excluded_items':[{'source_item_ids':['p'],'reason':'Conflicting rejection of the semantic item.'}]},atoms)
        self.assertFalse(conflict['tz_coverage']['coverage_complete'])
        self.assertIn('p',conflict['tz_coverage']['conflicting_item_ids'])

    def test_operational_formula_is_not_forced_to_invent_an_external_citation(self):
        evidence=self.save('method.json',{'artifact_type':'evidence_pack','schema_version':1,'summary':'Proposed method', 'sources':[],
            'claims':[{'id':'formula','claim_type':'operational_formula','source_ids':[],
                       'claim':'Divide positive runs by all valid runs.',
                       'evidence_excerpt':'This proposed denominator makes the calculation reproducible.',
                       'uncertainty':'Valid only for a fixed sampling protocol.'}]})
        ref=runtime.artifact_record('evidence_pack',evidence,producer='research',summary='Method')
        state={'current_plan':{'route_id':'research-only'},'nodes':{'research':{'artifact_ref':ref}},'artifacts':{'evidence_pack':[ref]}}
        findings,metrics=runtime._checkpoint_findings(self.workspace,state,'research',runtime.load_modules()['researcher'])
        self.assertNotIn('checkpoint-research-research-claim-evidence',{r['id'] for r in findings})
        self.assertEqual(metrics['supported_claim_count'],0)
        self.assertEqual(metrics['methodological_claim_count'],1)
        value=json.loads(evidence.read_text());value['claims'][0]['claim_type']='empirical';evidence.write_text(json.dumps(value))
        findings,metrics=runtime._checkpoint_findings(self.workspace,state,'research',runtime.load_modules()['researcher'])
        self.assertIn('checkpoint-research-research-claim-evidence',{r['id'] for r in findings})

    def test_compact_working_brief_keeps_full_hashed_machine_evidence(self):
        atoms=[{'item_id':f'p{i}','item_type':'recommended_phrase','text':f'полезная фраза номер {i}'} for i in range(400)]
        raw={'artifact_type':'semantic_brief','schema_version':1,'summary':'One coherent reader need','concepts':[{'id':'c','decision':'accept_core','source_item_ids':[x['item_id'] for x in atoms],'phrases':['выбор полезного сервиса']} ]}
        original=json.loads(json.dumps(raw));compiled=compile_brief(raw,atoms);full_size=len(json.dumps(compiled))
        (self.workspace/'artifacts').mkdir();state={'artifacts':{}}
        working,_=runtime.externalize_semantic_details(self.workspace,state,'semantic',compiled,original)
        self.assertEqual(working['concepts'][0]['phrases'],['выбор полезного сервиса'])
        self.assertLess(len(json.dumps(working)),full_size/2)
        full_rows=runtime.phrases_from_brief(working)
        self.assertEqual(len(full_rows),401)
        self.assertEqual({r['item_id'] for r in full_rows if r['item_id'].startswith('p')},{x['item_id'] for x in atoms})
        Path(working['canonical_evidence_ref']['path']).write_text('{}')
        with self.assertRaises(runtime.RuntimeErrorWithCode):runtime.phrases_from_brief(working)

    def test_advisory_frequency_is_not_a_forced_insertion(self):
        atoms=[{'item_id':'p','item_type':'zonal_lemma','text':'сервис','raw_delta':20,'attributes':{'zone':'TXT','importance':90}}]
        brief=compile_brief({'concepts':[{'id':'c','source_item_ids':['p']}]},atoms,'Сервис.')
        self.assertEqual(brief['concepts'][0]['phrases'][0]['target_count'],21)
        self.assertFalse(brief['concepts'][0]['phrases'][0]['numeric_required'])

    def test_explicit_concept_numeric_requirement_is_compiled_without_repeating_every_row(self):
        atoms=[{'item_id':'required','item_type':'zonal_lemma','text':'сервис','raw_delta':2,'attributes':{'zone':'TXT','importance':90}},
               {'item_id':'advisory','item_type':'zonal_lemma','text':'команда','raw_delta':5,'attributes':{'zone':'TXT','importance':90}}]
        brief=compile_brief({'concepts':[{'id':'required','source_item_ids':['required'],'numeric_required':True,'reason':'The user explicitly requires these accepted additions.'},
                                          {'id':'advisory','source_item_ids':['advisory'],'reason':'Separate optional source guidance.'}]},atoms,'Сервис. Команда.')
        phrases={p['item_id']:p for c in brief['concepts'] for p in c['phrases']}
        self.assertTrue(phrases['required']['numeric_required'])
        self.assertEqual(phrases['required']['target_count'],3)
        self.assertFalse(phrases['advisory']['numeric_required'])

    def test_collection_uses_native_members_and_complete_pair_binding(self):
        from collection_adapter import prepare_plan, prepare_members, verify_review
        fixture=json.loads((Path(__file__).parent/'fixtures/collection.json').read_text())
        plan=prepare_plan(fixture['plan'])
        members={}
        for key,text in fixture['contents'].items():
            folder=self.workspace/key;folder.mkdir()
            content=folder/'final.md';content.write_text(text,encoding='utf-8')
            report=folder/'report.json'
            artifact=runtime.artifact_record('draft_content',content,producer=key,summary='Synthetic member')
            runtime.write_json(report,{'decision':'requested_deliverable_ready','final_artifact':artifact})
            runtime.write_json(folder/'state.json',{'status':'done','final_report':str(report)})
            members[key]=str(folder)
        candidate=prepare_members(plan,members)
        matrix=candidate['pair_matrix']
        self.assertEqual(matrix['status'],'needs_independent_review')
        self.assertEqual(len(matrix['cross_page_differentiation_pairs']),1)
        review={'checker_run_id':'/root/reviewer','pair_matrix_sha256':matrix['report_sha256'],
                'candidate_sha256':matrix['final_portfolio_candidate_sha256'],'independent':True,
                'reviewed_item_ids':list(matrix['producer_run_ids_by_item']),'producer_run_ids':list(matrix['producer_run_ids_by_item'].values()),
                'unresolved_blockers':[],'agent_verdict':'pass'}
        for dest,src in [('within_page_judgments','within_page_h2_pairs'),('cross_page_judgments','cross_page_differentiation_pairs')]:
            review[dest]=[{**{k:r[k] for k in ('pair_id','left_id','right_id')},'classification':'distinct',
                           'pair_specific_note':f"Synthetic distinct pair {r['pair_id']}: separate reader decisions."} for r in matrix[src]]
        checked=verify_review(candidate,review,'/root/reviewer')
        self.assertEqual(checked['status'],'pass')
        from collection_adapter import delivery_view
        delivered=delivery_view(candidate,checked,'input-file-sha')
        self.assertEqual(delivered['pair_matrix']['checked_cross_page_pair_count'],1)
        self.assertTrue(delivered['pair_matrix']['independent_review']['accepted'])
        self.assertEqual(candidate['pair_matrix']['status'],'needs_independent_review')
        self.assertEqual(delivered['review_input_binding']['pair_matrix_sha256'],matrix['report_sha256'])
        review['pair_matrix_sha256']='0'*64
        with self.assertRaises(ValueError): verify_review(candidate,review,'/root/reviewer')
        (Path(members['clinic'])/'final.md').write_text('Changed without new acceptance',encoding='utf-8')
        with self.assertRaises(ValueError): prepare_members(plan,members)

    def test_training_excerpt_returns_exact_original_span(self):
        from source_adapters import legacy_module
        style=legacy_module('style')
        source='Начало. Полезный\n\nответ\tсразу. Конец.'
        result=style.extract_style_evidence(source,'Полезный ответ сразу.')
        self.assertEqual(result['excerpt'],'Полезный\n\nответ\tсразу.')
        self.assertEqual(source[result['source_char_start']:result['source_char_end']],result['excerpt'])
        with self.assertRaises(ValueError): style.extract_style_evidence('повтор повтор','повтор')

    def test_collection_html_assets_survive_namespacing_and_require_review(self):
        from collection_adapter import prepare_plan, prepare_members, verify_review, write_bundle
        import zipfile
        fixture=json.loads((Path(__file__).parent/'fixtures/collection.json').read_text())
        plan=prepare_plan(fixture['plan']);members={}
        for key in ['clinic','store']:
            folder=self.workspace/key; (folder/'assets').mkdir(parents=True)
            asset=folder/'assets/chart.svg';asset.write_text('<svg>'+key+'</svg>')
            content=folder/'final.html';content.write_text('<html><body><h1>'+key+'</h1><img src="assets/chart.svg"></body></html>')
            record=runtime.artifact_record('html_content',content,producer=key,summary='Native member')
            report=folder/'report.json';runtime.write_json(report,{'decision':'requested_deliverable_ready','final_artifact':record})
            runtime.write_json(folder/'delivery-manifest.json',{'assets':[{'relative_path':'assets/chart.svg','sha256':runtime.sha256_path(asset)}]})
            runtime.write_json(folder/'state.json',{'status':'done','final_report':str(report)})
            members[key]=str(folder)
        candidate=prepare_members(plan,members)
        review={'checker_run_id':'reviewer','pair_matrix_sha256':candidate['pair_matrix']['report_sha256']}
        with self.assertRaisesRegex(ValueError,'omitted a member asset'):verify_review(candidate,review,'reviewer')
        manifest=self.save('candidate.json',candidate); review_path=self.save('review.json',review);bundle=self.workspace/'collection.zip'
        write_bundle(candidate,manifest,review_path,bundle)
        with zipfile.ZipFile(bundle) as z:
            index=json.loads(z.read('delivery-index.json'))
            for key in members:
                native=Path(index[key]);self.assertIn(b'assets/chart.svg',z.read(str(native)))
                self.assertEqual(z.read(str(native.parent/'assets/chart.svg')),('<svg>'+key+'</svg>').encode())
        (Path(members['clinic'])/'assets/chart.svg').write_text('Changed after acceptance')
        with self.assertRaisesRegex(ValueError,'asset missing or changed'):prepare_members(plan,members)

    def test_failed_training_review_commits_verdict_without_activation(self):
        from source_adapters import legacy_module
        project=legacy_module('project_pack');learning=legacy_module('learning')
        project.init_project(self.workspace,'Test training transaction')
        manifest=self.workspace/'project-pack/manifest.json'
        profile=self.workspace/'project-pack/profiles/humanization/default.yaml'
        before=profile.read_bytes()
        intake=learning.prepare_project_learning_intake(self.workspace,
            target_file='profiles/humanization/default.yaml',field='watchlist',new_value=['empty framing'],
            behavior_preview={'subjective_change':True,'example':'State useful answer first'},
            feedback_kind='user_correction',feedback_text='Answer first',producer_id='synthetic-producer',
            expected_manifest_sha256=runtime.sha256_path(manifest))
        binding=intake['review_bindings']
        receipt=learning.prepare_training_review_receipt(**binding,reviewer_id='synthetic-independent-reviewer',
            reviewed_at='2026-09-05T12:00:00+00:00',verdict='fail',blockers=['Insufficient source evidence'],findings=[])
        result=learning.submit_project_learning_review(self.workspace,intake_ref=intake['intake_ref'],
            receipt=receipt,expected_manifest_sha256=runtime.sha256_path(manifest))
        self.assertEqual(result['status'],'review_failed')
        self.assertEqual(profile.read_bytes(),before)
        saved=json.loads((self.workspace/'project-pack'/intake['intake_ref']).read_text())
        self.assertEqual(saved['status'],'review_failed')
        self.assertTrue((self.workspace/'project-pack'/result['review_ref']).is_file())
        self.assertEqual(project.load_project_pack(self.workspace,read_only=True)['manifest_verification']['status'],'pass')

    def test_exact_producer_binding_rejects_parallel_ambiguity(self):
        root=self.init_run()
        nodes=[{'id':key,'module':'researcher','depends_on':[],'objective':key} for key in ('left','right')]
        nodes.append({'id':'collect','module':'researcher','depends_on':['left','right'],'objective':'Use one selected source'})
        self.plan(root,nodes,'research')
        state=runtime.load_state(root)
        for key in ('left','right'):
            path=self.save(key+'.json',{'artifact_type':'evidence_pack','schema_version':1,'summary':key})
            runtime.add_artifact(state,runtime.artifact_record('evidence_pack',path,producer=key,summary=key))
        module={**runtime.load_modules()['researcher'],'accepts':['user_request','evidence_pack']}
        with self.assertRaises(runtime.RuntimeErrorWithCode): runtime.invocation_inputs(module,state,node=nodes[-1])
        bound=runtime.invocation_inputs(module,state,node={**nodes[-1],'input_bindings':{'evidence_pack':'left'}})
        self.assertEqual(bound['evidence_pack']['producer'],'left')

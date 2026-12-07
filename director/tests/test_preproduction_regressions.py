# -*- coding: utf-8 -*-
"""Bounded regressions from PP38; synthetic boundaries are not model quality PASS."""
import copy
import json
from pathlib import Path
import unittest
import test_director_runtime as f
import test_claude_host_lifecycle as host
r=f.runtime

class PreproductionRegressions(unittest.TestCase):
    setUp=f.DirectorRuntimeTests.setUp
    tearDown=f.DirectorRuntimeTests.tearDown
    init_run=f.DirectorRuntimeTests.init_run
    cli=f.DirectorRuntimeTests.cli

    def test_block_alias_is_lossless_idempotent_and_does_not_hide_bad_ids(self):
        rows=[{'block_id':'b1'}, {'block_id':'b1'}, {'id':'', 'block_id':'b2'},
              {'id':'kept', 'block_id':'other'}, {'block_id':None}]
        original=copy.deepcopy(rows)
        value,receipts=r.normalize_json_artifact({'blocks':rows},'content_blueprint')
        self.assertEqual(rows,original)
        self.assertEqual([b.get('id') for b in value['blocks']],['b1','b1','','kept',None])
        self.assertEqual(len([x for x in receipts if x.get('source')=='block_id']),2)
        self.assertEqual(r.normalize_json_artifact(value,'content_blueprint'),(value,[]))

    def test_modified_word_units_without_money_or_character_false_matches(self):
        cases=[('1800–2400 содержательных слов',(1800,2400)),
               ('2 400–3 000 полноценных слов',(2400,3000)),
               ('at least 1800 substantive words; at most 2400 meaningful words',(1800,2400)),
               ('1800–2400 символов или слов',(None,None)),
               ('1800–2400 рублей; нужны слова',(None,None))]
        for text,expected in cases:
            with self.subTest(text=text):
                self.request.write_text(text)
                self.assertEqual(r._requested_word_range(self.request),expected)

    def test_automatic_locks_preserve_requirements_but_not_incidental_repeats(self):
        root=self.init_run();state=r.load_state(root)
        text=self.workspace/'body.md';text.write_text('# Test\n\nПоиск. Поиск. Поиск. Экспорт. Экспорт. Сервис. Сервис.')
        brief=self.workspace/'brief.json'
        r.write_json(brief,{'concepts':[
            {'id':'numeric','phrases':[{'item_id':'n','text':'поиск','numeric_required':True,'target_count':2}]},
            {'id':'exact','lexical_obligation':{'exact_match_required':True},'phrases':[{'item_id':'e','text':'экспорт'}]},
            {'id':'meaning','phrases':[{'item_id':'m','text':'сервис'}]}]})
        record,_=r.persist_term_locks(root,state,text,brief,'unit',policy='semantic_requirements')
        value=r.read_json(Path(record['path']))
        self.assertEqual({x['item_id']:x['accepted_count'] for x in value['locks']},{'n':2,'e':1})
        edited=self.workspace/'edit.md';edited.write_text('# Test\n\nПоиск. Поиск. Экспорт. Платформа.')
        scan=r.semantic_scan(edited,brief,Path(record['path']))
        self.assertFalse(scan['lost_locks'])
        self.assertFalse(next(x for x in scan['rows'] if x['item_id']=='m')['covered'])
        explicit_record,_=r.persist_term_locks(root,state,text,brief,'user')
        explicit=r.read_json(Path(explicit_record['path']))
        self.assertEqual({x['item_id']:x['accepted_count'] for x in explicit['locks']},{'n':3,'e':2,'m':2})
        edited.write_text('# Test\n\nПоиск.')
        self.assertEqual(len(r.semantic_scan(edited,brief,Path(record['path']))['lost_locks']),2)

    def rating_findings(self,card):
        root=self.workspace/'.seomeat-director/runs/test-run'
        if not (root/'state.json').exists(): root=self.init_run()
        state=r.load_state(root)
        path=self.workspace/'evidence.json'
        r.write_json(path,{'artifact_type':'evidence_pack','schema_version':1,
            'candidate_discovery':{'inclusion_criteria':['fit'],'considered_candidates':['A'],'included_candidates':['A']},
            'rating_methodology':{'criteria':[{'id':'cost','weight':100,'max_raw_score':5,'scoring_levels':[0,5]}],
                'normalization_formula':'raw / max * weight','rounding_rule':'one decimal',
                'candidate_scorecards':[card]}})
        state['content_kind']='rating'
        state['nodes']['research']={'artifact_ref':r.artifact_record('evidence_pack',path,producer='research',summary='unit')}
        findings,_=r._checkpoint_findings(root,state,'research',r.load_modules()['researcher'])
        return [x for x in findings if x['id'].endswith('rating-scoring-contract')]

    def test_unknown_unranked_scores_need_explicit_exclusion_and_no_invented_total(self):
        card={'candidate':'A','ranked_in_primary_scenario':False,'exclusion_from_ranking_reason':'Price unknown',
              'total_score':None,'criterion_scores':[{'criterion_id':'cost','raw_score':None,'weighted_score':None}]}
        self.assertFalse(self.rating_findings(card))
        for change in [{'ranked_in_primary_scenario':True},{'exclusion_from_ranking_reason':''},{'total_score':0}]:
            with self.subTest(change=change):
                self.assertTrue(self.rating_findings({**card,**change}))

    def test_known_score_arithmetic_is_checked_even_for_unranked_candidate(self):
        card={'candidate':'A','ranked_in_primary_scenario':False,'exclusion_from_ranking_reason':'Excluded',
              'total_score':None,'criterion_scores':[{'criterion_id':'cost','raw_score':2,'weighted_score':99}]}
        self.assertTrue(self.rating_findings(card))

class ClaudeTimingRegression(unittest.TestCase):
    setUp=f.DirectorRuntimeTests.setUp
    tearDown=f.DirectorRuntimeTests.tearDown
    cli=host.ClaudeHostLifecycleTests.cli
    prepare=host.ClaudeHostLifecycleTests.prepare
    bind=host.ClaudeHostLifecycleTests.bind

    def test_synchronous_completion_does_not_report_registration_latency_as_execution(self):
        root,packet=self.prepare()
        state=r.load_state(root)
        state['nodes']['edit']['attempts'][-1]['started_epoch']-=120
        r.write_json(root/'state.json',state)
        self.bind(root)
        Path(packet['expected_output']).write_text('# Test\n\nSaved local edit.')
        self.cli('complete','--run-root',root,'--node','edit')
        row=r.load_state(root)['invocations'][0]
        self.assertEqual(row['duration_scope'],'prepare_to_registered_completion_including_wait')
        self.assertGreaterEqual(row['duration_seconds'],120)
        self.assertLess(row['registration_seconds'],30)
        self.assertIsNone(row['host_execution_seconds'])

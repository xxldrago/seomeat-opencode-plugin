from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from director_runtime import normalize_json_artifact
from semantic_contract import compile_brief


class SemanticInheritanceTests(unittest.TestCase):
    def setUp(self):
        self.atoms = [
            {'item_id': 'parent', 'item_type': 'zonal_lemma', 'text': 'сервис',
             'attributes': {'importance': 80}},
            {'item_id': 'body', 'item_type': 'zone_directive', 'text': 'сервис', 'raw_delta': -1,
             'attributes': {'parent_item_id': 'parent', 'zone': 'TXT', 'importance': 80}},
            {'item_id': 'heading', 'item_type': 'zone_directive', 'text': 'сервис', 'raw_delta': 2,
             'attributes': {'parent_item_id': 'parent', 'zone': 'H', 'importance': 80}},
        ]
        self.baseline = '# Сервис\n\nСервис помогает. Сервис работает. Сервис доступен.'

    def compile_stably(self, model, baseline=None):
        original = copy.deepcopy(model)
        normalized, _ = normalize_json_artifact(model, 'semantic_brief')
        self.assertEqual(model, original)
        result = compile_brief(normalized, copy.deepcopy(self.atoms), baseline)
        self.assertEqual(compile_brief(copy.deepcopy(result), copy.deepcopy(self.atoms), baseline), result)
        return result

    def decisions(self, result):
        return {row['item_id']: row['decision'] for row in result['source_decisions']}

    def phrases(self, result):
        return {phrase['item_id']: phrase for concept in result['concepts']
                for phrase in concept['phrases'] if isinstance(phrase, dict) and phrase.get('item_id')}

    def test_exact_accepted_parent_overrides_rejected_fallback_and_retains_numeric_detail(self):
        model = {'concepts': [{'id': 'core', 'source_item_ids': ['parent'], 'numeric_required': True}],
                 'excluded_items': [{'source_selector': {'item_type': 'zonal_lemma', 'reason': 'Other lemmas are irrelevant.'}}]}
        result = self.compile_stably(model, self.baseline)
        self.assertTrue(result['tz_coverage']['coverage_complete'])
        self.assertEqual(self.decisions(result), dict.fromkeys(('parent', 'body', 'heading'), 'accepted'))
        phrases = self.phrases(result)
        for key, delta, baseline, target in [('body', -1, 3, 2), ('heading', 2, 1, 3)]:
            with self.subTest(item_id=key):
                self.assertEqual(phrases[key]['delta'], delta)
                self.assertEqual(phrases[key]['baseline_count'], baseline)
                self.assertEqual(phrases[key]['target_count'], target)
                self.assertTrue(phrases[key]['numeric_required'])
                self.assertEqual(phrases[key]['assessment_kind'], 'numeric')
        self.assertEqual(phrases['body']['max_count'], 2)
        self.assertNotIn('max_count', phrases['heading'])

    def test_concept_id_alias_preserves_source_ownership_and_numeric_decisions(self):
        concept = {'id': 'core', 'source_item_ids': ['parent'], 'numeric_required': True,
                   'reason': 'The source explicitly requests these deltas.'}
        expected = self.compile_stably({'concepts': [concept]}, self.baseline)
        aliased = copy.deepcopy(concept); aliased['concept_id'] = aliased.pop('id')
        model = {'concepts': [aliased]}
        actual = self.compile_stably(model, self.baseline)
        self.assertEqual(actual, expected)
        normalized, receipts = normalize_json_artifact(model, 'semantic_brief')
        self.assertEqual(normalized['concepts'][0]['id'], 'core')
        self.assertEqual(receipts[0]['source'], 'concept_id')
        self.assertEqual(normalize_json_artifact(normalized, 'semantic_brief'), (normalized, []))
        self.assertNotIn('id', model['concepts'][0])

    def test_alias_never_invents_ids_overwrites_explicit_ids_or_deduplicates(self):
        rows = [{'concept_id': ''}, {'concept_id': None}, {'concept_id': 7},
                {'id': '', 'concept_id': 'other'}, {'id': 'canonical', 'concept_id': 'other'},
                {'concept_id': 'duplicate'}, {'concept_id': 'duplicate'}]
        value, receipts = normalize_json_artifact({'concepts': rows}, 'semantic_brief')
        self.assertEqual(value['concepts'][:5], rows[:5])
        self.assertEqual([row['id'] for row in value['concepts'][5:]], ['duplicate', 'duplicate'])
        self.assertEqual(len(receipts), 2)  # Existing downstream uniqueness check must still reject duplicates.

    def test_exact_rejected_parent_overrides_accepted_fallback_and_removes_child_phrases(self):
        result = self.compile_stably({
            'concepts': [{'id': 'broad', 'source_selector': {'item_type': 'zonal_lemma'},
                          'reason': 'Relevant group.', 'numeric_required': True}],
            'excluded_items': [{'source_item_ids': ['parent'], 'reason': 'Exact irrelevant exception.'}],
        }, self.baseline)
        self.assertTrue(result['tz_coverage']['coverage_complete'])
        self.assertEqual(self.decisions(result), dict.fromkeys(('parent', 'body', 'heading'), 'rejected'))
        self.assertEqual(self.phrases(result), {})

    def test_direct_child_rejection_overrides_inheritance_and_removes_its_numeric_obligation(self):
        for direct in ({'source_item_ids': ['body']},
                       {'source_selector': {'item_type': 'zone_directive', 'zone': 'TXT'}}):
            with self.subTest(direct=direct):
                result = self.compile_stably({
                    'concepts': [{'id': 'core', 'source_item_ids': ['parent'], 'numeric_required': True}],
                    'excluded_items': [{**direct, 'reason': 'The body count is outside scope.'}],
                }, self.baseline)
                self.assertTrue(result['tz_coverage']['coverage_complete'])
                self.assertEqual(self.decisions(result), {'parent': 'accepted', 'body': 'rejected', 'heading': 'accepted'})
                self.assertEqual(set(self.phrases(result)), {'parent', 'heading'})
                self.assertEqual(self.phrases(result)['heading']['target_count'], 3)

    def test_direct_child_acceptance_overrides_exact_parent_rejection(self):
        for direct in ({'source_item_ids': ['body']},
                       {'source_selector': {'item_type': 'zone_directive', 'zone': 'TXT'}}):
            with self.subTest(direct=direct):
                result = self.compile_stably({
                    'concepts': [{'id': 'body-only', **direct, 'reason': 'Use the explicitly selected body directive.'}],
                    'excluded_items': [{'source_item_ids': ['parent'], 'reason': 'Parent and other zones are irrelevant.'}],
                })
                self.assertTrue(result['tz_coverage']['coverage_complete'])
                self.assertEqual(self.decisions(result), {'parent': 'rejected', 'body': 'accepted', 'heading': 'rejected'})
                self.assertEqual(set(self.phrases(result)), {'body'})

    def test_equal_specificity_parent_contradictions_remain_failures(self):
        for refs in ({'source_item_ids': ['parent']}, {'source_selector': {'item_type': 'zonal_lemma'}}):
            with self.subTest(refs=refs):
                result = self.compile_stably({
                    'concepts': [{'id': 'core', **refs, 'reason': 'Accept the parent.'}],
                    'excluded_items': [{**refs, 'reason': 'Reject the same parent.'}],
                })
                self.assertFalse(result['tz_coverage']['coverage_complete'])
                self.assertEqual(set(result['tz_coverage']['conflicting_item_ids']), {'parent', 'body', 'heading'})

    def test_equal_specificity_child_contradictions_remain_failures(self):
        result = self.compile_stably({
            'concepts': [{'id': 'core', 'source_item_ids': ['parent', 'body']}],
            'excluded_items': [{'source_item_ids': ['body'], 'reason': 'Contradicts the exact accepted child.'}],
        })
        self.assertFalse(result['tz_coverage']['coverage_complete'])
        self.assertEqual(result['tz_coverage']['conflicting_item_ids'], ['body'])

    def test_direct_child_judgment_resolves_only_its_inherited_conflict(self):
        result = self.compile_stably({
            'concepts': [{'id': 'core', 'source_item_ids': ['parent']}],
            'excluded_items': [
                {'source_item_ids': ['parent'], 'reason': 'Contradictory parent judgment.'},
                {'source_item_ids': ['body'], 'reason': 'Independent explicit body judgment.'},
            ],
        })
        self.assertFalse(result['tz_coverage']['coverage_complete'])
        self.assertEqual(set(result['tz_coverage']['conflicting_item_ids']), {'parent', 'heading'})

    def test_explicit_numeric_fields_and_unbound_model_phrases_survive(self):
        result = self.compile_stably({
            'concepts': [{'id': 'core', 'source_item_ids': ['parent'], 'phrases': [
                {'item_id': 'body', 'numeric_required': True, 'target_count': 4, 'max_count': 5,
                 'reason': 'Model explicitly requested this count.'},
                'A free model suggestion.',
            ]}],
            'excluded_items': [{'source_selector': {'item_type': 'zonal_lemma'}, 'reason': 'Exclude the fallback.'}],
        })
        self.assertTrue(result['tz_coverage']['coverage_complete'])
        body = self.phrases(result)['body']
        self.assertTrue(body['numeric_required'])
        self.assertEqual(body['target_count'], 4)
        self.assertEqual(body['max_count'], 5)
        self.assertEqual(body['reason'], 'Model explicitly requested this count.')
        self.assertIn('A free model suggestion.', result['concepts'][0]['phrases'])


if __name__ == '__main__':
    unittest.main()

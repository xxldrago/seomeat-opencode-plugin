from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
import unittest
from concurrent.futures import ThreadPoolExecutor

import test_director_runtime as fixtures
from context_views import residual_groups, expand_residual_reviews, editorial_semantics, lexical_view, model_response, collection_view


class ContextViewTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli
    init_run = fixtures.DirectorRuntimeTests.init_run

    def scan(self):
        return {'text_sha256': 'current', 'rows': [
            {'item_id': 'a', 'concept_id': 'intent', 'text': 'умный поиск', 'covered': False},
            {'item_id': 'b', 'concept_id': 'intent', 'text': 'интеллектуальный поиск', 'covered': False},
            {'item_id': 'c', 'concept_id': 'intent', 'text': 'поиск', 'covered': False, 'numeric_required': True, 'target_count': 3, 'count': 2, 'deficit': 1},
            {'item_id': 'd', 'concept_id': 'intent', 'text': 'сервис', 'covered': True, 'evidence': ['verbose machine evidence'] * 1000},
        ]}

    def test_parallel_same_named_helpers_remain_in_their_prepared_invocation(self):
        baseline = self.workspace/'input.md'
        baseline.write_text('Preserve this supplied source.')
        jobs = []
        for name in ('task-a', 'task-b'):
            packet = self.cli('init', '--workspace', str(self.workspace), '--request', str(self.request),
                              '--run-id', name, '--operation', 'edit', '--baseline', str(baseline),
                              '--route', 'local-edit', '--prepare-first')
            directory = Path(packet['prompt_path']).parent
            brief = json.loads((directory/'worker-brief.json').read_text())
            scratch = Path(brief['scratch_directory'])
            self.assertTrue(scratch.is_absolute())
            self.assertEqual(scratch.parent, directory)
            self.assertTrue(scratch.is_dir())
            script = scratch/'pairs.py'
            script.write_text('from pathlib import Path\nimport sys,time\n'
                              'p=Path(__file__).with_name("pairs.json")\n'
                              'p.write_text(sys.argv[1])\ntime.sleep(0.1)\nprint(p.read_text())\n')
            jobs.append((name, script, Path(packet['expected_output'])))
        def run(job):
            name, script, output = job
            result = subprocess.run([sys.executable, str(script), name], cwd=self.workspace,
                                    capture_output=True, text=True, check=True)
            self.assertFalse(output.exists())  # Scratch data never becomes a module result.
            return result.stdout.strip()
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(run, jobs)), ['task-a', 'task-b'])
        self.assertEqual(baseline.read_text(), 'Preserve this supplied source.')

    def test_group_judgment_keeps_exact_ids_and_allows_a_different_exception(self):
        scan = self.scan(); groups = residual_groups(scan)
        reviews, errors = expand_residual_reviews([
            {'group_id': groups[0]['group_id'], 'verdict': 'covered_by_meaning', 'evidence': 'The opening explains the intelligent search task.', 'except_item_ids': ['b']},
            {'item_id': 'b', 'verdict': 'missing', 'evidence': 'This distinct claim is absent.'},
            {'group_id': groups[1]['group_id'], 'verdict': 'missing', 'evidence': 'Only 2 of required 3 occurrences.'},
        ], scan)
        self.assertEqual(errors, [])
        self.assertEqual([(row['item_id'], row['verdict']) for row in reviews], [('a', 'covered_by_meaning'), ('b', 'missing'), ('c', 'missing')])
        stale = dict(scan, text_sha256='different')
        self.assertTrue(expand_residual_reviews([{'group_id': groups[0]['group_id']}], stale)[1])
        self.assertTrue(expand_residual_reviews([{'group_id': groups[0]['group_id'], 'verdict': 'covered_by_meaning'}], scan)[1])
        self.assertTrue(expand_residual_reviews([{'group_id': groups[0]['group_id'], 'except_item_ids': ['foreign']}], scan)[1])

    def test_numeric_deficit_cannot_be_closed_by_group_or_individual_meaning(self):
        scan = self.scan(); group = residual_groups(scan)[1]
        for review in ({'group_id': group['group_id'], 'evidence': 'It means the same thing.'}, {'item_id': 'c'}, {'item_ids': ['c']}):
            review['verdict'] = 'covered_by_meaning'
            self.assertTrue(expand_residual_reviews([review], scan)[1])

    def test_nested_selector_reason_is_a_shape_normalization_not_a_semantic_repair(self):
        from semantic_contract import compile_brief
        model = {'concepts': [{'id': 'c', 'source_selector': {'item_type': 'zonal_lemma', 'zone': 'TXT', 'reason': 'One accepted reader meaning.'}}],
                 'excluded_items': [{'source_selector': {'item_type': 'competitor_evidence', 'reason': 'Context does not create prose obligations.'}}]}
        atoms = [{'item_id': 'a', 'item_type': 'zonal_lemma', 'text': 'сервис', 'attributes': {'zone': 'TXT'}},
                 {'item_id': 'b', 'item_type': 'competitor_evidence', 'text': 'competitor URL'}]
        normalized, receipts = fixtures.runtime.normalize_json_artifact(model, 'semantic_brief')
        result = compile_brief(normalized, atoms)
        self.assertTrue(result['tz_coverage']['coverage_complete'])
        self.assertEqual(result['concepts'][0]['reason'], 'One accepted reader meaning.')
        self.assertEqual(len(receipts), 2)
        with self.assertRaisesRegex(ValueError, 'same slot'):
            compile_brief({'concepts': [{'id': 'c', 'source_selector': {'item_type': 'zonal_lemma'}}]}, atoms)

    def test_unknown_review_label_is_rejected_before_content_repair(self):
        path = self.workspace/'review.json'
        value = {'artifact_type': 'quality_review', 'schema_version': 1, 'summary': 'Only optional polish.',
                 'reviewed_content_sha256': 'a'*64, 'verdict': 'approve_with_minor_repair',
                 'issues': [{'id': 'polish', 'severity': 'minor'}]}
        path.write_text(json.dumps(value))
        module = fixtures.runtime.load_modules()['publication-reviewer']
        with self.assertRaisesRegex(fixtures.runtime.RuntimeErrorWithCode, 'format error'):
            fixtures.runtime.validate_module_output(path, module)
        value['verdict'] = 'pass_with_warnings'; path.write_text(json.dumps(value))
        self.assertEqual(fixtures.runtime.validate_module_output(path, module)[2]['verdict'], 'pass_with_warnings')

    def test_long_opening_is_an_observation_not_a_forced_rewrite(self):
        body = self.workspace/'article.md'; request = self.workspace/'request.txt'
        request.write_text('Напиши полезную статью.')
        body.write_text('# Полезная статья\n\n' + ('Читатель проверяет исходные сведения. ' * 50) + '\n## Проверка\n' + ('Команда проверила полезные источники. ' * 75))
        ref = fixtures.runtime.artifact_record('edited_content', body, producer='edit', summary='Article')
        req = fixtures.runtime.artifact_record('user_request', request, producer='user', summary='Request')
        state = {'nodes': {'edit': {'artifact_ref': ref}}, 'artifacts': {'edited_content': [ref], 'user_request': [req]}, 'language_policy': {'punctuation_usage': 'soft'}}
        findings, metrics = fixtures.runtime._checkpoint_findings(self.workspace, state, 'edit', fixtures.runtime.load_modules()['editor'])
        self.assertGreater(metrics['opening_word_count'], 160)
        self.assertEqual(next(row for row in findings if row['id'].endswith('long-opening'))['severity'], 'note')

    def test_partial_scorecard_does_not_leak_na_into_continued_publication(self):
        runtime = fixtures.runtime
        state = {'operation': 'structure', 'artifacts': {'content_blueprint': [{'sha256': 'structure'}]}}
        plan = {'nodes': []}
        path = runtime.ensure_scorecard_draft(self.workspace, state, plan, 'content_blueprint')
        original = path.read_bytes()
        self.assertFalse(json.loads(original)['criteria']['writing_quality']['applicable'])
        state['operation'] = 'create'; state['artifacts']['draft_content'] = [{'sha256': 'first prose'}]
        runtime.ensure_scorecard_draft(self.workspace, state, plan, 'draft_content')
        changed = json.loads(path.read_text())
        self.assertTrue(changed['criteria']['writing_quality']['applicable'])
        self.assertTrue(changed['criteria']['opening_quality']['applicable'])
        self.assertEqual(next(path.parent.glob('quality-scorecard-previous-*.json')).read_bytes(), original)
        changed['summary'] = 'Human work in progress'; path.write_text(json.dumps(changed))
        runtime.ensure_scorecard_draft(self.workspace, state, plan, 'draft_content')
        self.assertEqual(json.loads(path.read_text())['summary'], 'Human work in progress')
        changed.update(template=False, summary='Invalid stale scope', delivery_status='publication_ready')
        changed['criteria'] = [{'id': 'writing_quality', 'applicable': False, 'reason': 'Outside the requested operation'}]
        path.write_text(json.dumps(changed))
        with self.assertRaisesRegex(runtime.RuntimeErrorWithCode, 'earlier partial-operation N/A'):
            runtime.validate_scorecard(path, 'publication_ready', 'draft_content', 'create')

    def test_surface_prefilter_preserves_exact_evidence_and_boundaries(self):
        from publication_surface import extract_surface, surface_match, zone_text
        from morphology import MorphologyEngine, check_term
        from copy import deepcopy
        surface = extract_surface('# План\n## Умный поиск\nSEO и AI-видимость. superSEO нельзя считать SEO.\n\nБренд развивается, бренд меняется. Бренд. Отдельный пример.\n\n50 scans и 14 проверок. Онлайн-школы проверили важные источники.\n\n[Ссылка](https://example.test/невидимый-адрес)')
        def exhaustive(term, zone):
            engine = MorphologyEngine('ru'); rows = []
            for i, unit in enumerate(surface['units']):
                if not zone_text({'units': [unit]}, zone): continue
                row = check_term(unit['text'], term, engine)
                if row['count']:
                    for evidence in row['evidence']: evidence.update(surface_unit=i, zone=unit['zone'])
                    rows.append(row)
            if not rows: return check_term('', term, engine)
            result = dict(rows[0]); result['count'] = sum(row['count'] for row in rows)
            result['evidence'] = [item for row in rows for item in row['evidence']]
            return result
        engine = MorphologyEngine('ru')
        for term in ['SEO', 'superSEO', 'AI-видимость', 'бренд бренд', 'бренд отдельный', '50 scans', '14 проверка', 'школа онлайн', 'умный поиск', 'невидимый адрес', 'для', 'онлайн-школы']:
            for zone in [None, 'TXT', 'H', 'T']:
                with self.subTest(term=term, zone=zone):
                    self.assertEqual(surface_match(surface, term, engine, zone), exhaustive(term, zone))
        original = surface_match(surface, 'SEO', engine)
        original['evidence'][0]['matched_text'] = 'caller mutation'
        self.assertNotEqual(surface_match(surface, 'SEO', engine)['evidence'][0]['matched_text'], 'caller mutation')
        surface['units'][0]['text'] = 'Новая фраза'
        self.assertEqual(surface_match(surface, 'Новая фраза', engine), exhaustive('Новая фраза', None))

    def test_body_self_check_excludes_metadata_site_ui_and_service_report(self):
        from publication_surface import extract_surface, zone_text
        html = self.workspace/'page.html'
        html.write_text('<html><head><title>Короткий заголовок</title></head><body>'
                        '<nav><a href="/">Поиск курсов</a></nav><form><h2>Имя: телефон</h2>Ваш телефон</form>'
                        '<h1>Учебный план</h1><p>Проверьте источники перед публикацией.</p>'
                        '<footer>Время: 12:30</footer></body></html>')
        original = html.read_bytes()
        result = self.cli('text-check', '--text', str(html), '--punctuation-mode', 'strict')
        self.assertEqual(result['body_metrics']['word_count'], 4)
        self.assertEqual(result['heading_violations'], [])
        surface = extract_surface(html.read_text())
        self.assertIn('Ваш телефон', zone_text(surface, 'UI'))
        self.assertNotIn('телефон', zone_text(surface))
        self.assertEqual(surface['structure']['forms'], 1)
        self.assertEqual(surface['structure']['hrefs'], ['/'])
        self.assertEqual(html.read_bytes(), original)
        md = self.workspace/'article.md'
        md.write_text('Title: Дополнительные слова не статья\n# Учебный план\nПроверьте источники перед публикацией.\n## Отчёт о выполнении SEO-ТЗ\nСлужебный отчёт здесь.')
        self.assertEqual(self.cli('text-check', '--text', str(md))['body_metrics']['word_count'], 4)
        html.write_text(html.read_text().replace('Короткий заголовок', 'Курс: проверка'))
        self.assertEqual(len(self.cli('text-check', '--text', str(html), '--punctuation-mode', 'strict')['heading_violations']), 1)

    def test_reading_view_retains_heading_levels_in_html_and_markdown(self):
        from publication_surface import extract_surface, surface_markdown
        html='<html><body><h1>Обзор</h1><h2>Школы</h2><h3>Первая школа</h3><p>Условия.</p><h4>Детали</h4></body></html>'
        markdown='# Обзор\n## Школы\n### Первая школа\nУсловия.\n#### Детали'
        for text in [html,markdown]:
            projected=surface_markdown(extract_surface(text))
            self.assertIn('### Первая школа',projected)
            self.assertIn('#### Детали',projected)

    def test_collapsed_faq_and_controlled_panels_remain_content_without_hidden_tracking(self):
        from publication_surface import extract_surface, zone_text
        html = '<html><body><h1>Вопросы</h1><h2>Как выбрать?</h2>'
        html += '<div itemprop="acceptedAnswer" style="display:none"><p>Сравните условия обучения.</p></div>'
        html += '<button aria-controls="details">Показать</button><div id="details" hidden>Уточните цену пакета.</div>'
        html += '<div hidden>Невидимый технический текст</div><script>Отслеживание</script></body></html>'
        surface = extract_surface(html)
        self.assertIn('Сравните условия обучения.', zone_text(surface))
        self.assertIn('Уточните цену пакета.', zone_text(surface))
        self.assertNotIn('Невидимый', zone_text(surface))
        self.assertNotIn('Отслеживание', zone_text(surface))
        self.assertEqual(surface['included_disclosures'], 2)

    def test_unique_article_scope_excludes_related_page_headings_but_keeps_native_structure(self):
        from publication_surface import extract_surface, zone_text
        html = '<html><head><title>Полезная статья</title></head><body><h1>Выбор курса</h1>'
        html += '<div itemprop="articleBody"><h2>Условия</h2><p>Проверьте стоимость.</p></div>'
        html += '<div><h2>Другой материал: реклама</h2><a href="/other">Ссылка</a><form>Контакт</form></div></body></html>'
        surface = extract_surface(html)
        self.assertEqual(surface['content_scope']['kind'], 'articleBody')
        self.assertIn('Выбор курса', zone_text(surface))
        self.assertIn('Проверьте стоимость.', zone_text(surface))
        self.assertNotIn('Другой материал', zone_text(surface))
        self.assertEqual(surface['structure']['hrefs'], ['/other'])
        self.assertEqual(surface['structure']['forms'], 1)
        self.assertEqual(len(surface['headings']), 2)
        ambiguous = extract_surface('<article><h2>Первый</h2></article><article><h2>Второй</h2></article>')
        self.assertTrue(ambiguous['content_scope']['ambiguous'])
        self.assertIn('Первый', zone_text(ambiguous)); self.assertIn('Второй', zone_text(ambiguous))

    def test_markdown_html_example_does_not_turn_prose_into_html_headings(self):
        from publication_surface import extract_surface
        text = '# Основной заголовок\n\nНормальная фраза: пояснение.\n\n## Пример\n\n```html\n<h2>Код: пример</h2>\n<p>Пример разметки.</p>\n```\n\nОбычный текст продолжается.'
        surface = extract_surface(text)
        self.assertEqual(surface['format'], 'markdown')
        self.assertEqual(len(surface['headings']), 2)
        self.assertNotIn('Код: пример', surface['text'])
        self.assertTrue(any(row['text'] == 'Нормальная фраза: пояснение.' and row['zone'] == 'TXT' for row in surface['units']))

    def test_exact_semantic_ids_override_selector_defaults_without_hiding_real_conflicts(self):
        from semantic_contract import compile_brief
        atoms = [{'item_id': key, 'item_type': 'recommended_phrase', 'text': text, 'attributes': {'importance': 20}}
                 for key, text in [('a', 'полезный смысл'), ('b', 'чужая реклама')]]
        brief = {'concepts': [{'id': 'core', 'source_item_ids': ['a'], 'reason': 'Relevant despite low source frequency.'}],
                 'excluded_items': [{'source_selector': {'item_type': 'recommended_phrase', 'importance_lte': 40}, 'reason': 'Other fragments are not relevant.'}]}
        first = compile_brief(brief, atoms)
        self.assertTrue(first['tz_coverage']['coverage_complete'])
        self.assertEqual(first['tz_coverage']['accepted_item_count'], 1)
        self.assertEqual(first['tz_coverage']['rejected_item_count'], 1)
        expected = dict(first['tz_coverage'])
        self.assertEqual(compile_brief(first, atoms)['tz_coverage'], expected)
        inverse = compile_brief({'concepts': [{'id': 'core', 'source_selector': {'item_type': 'recommended_phrase'}, 'reason': 'Broad relevant group.'}],
                                 'excluded_items': [{'source_item_ids': ['b'], 'reason': 'Explicit irrelevant exception.'}]}, atoms)
        self.assertTrue(inverse['tz_coverage']['coverage_complete'])
        self.assertEqual([row['item_id'] for row in inverse['concepts'][0]['phrases']], ['a'])
        conflict = compile_brief({'concepts': [{'id': 'core', 'source_item_ids': ['a']}],
                                  'excluded_items': [{'source_item_ids': ['a'], 'reason': 'Conflicting exact judgment.'}]}, atoms)
        self.assertIn('a', conflict['tz_coverage']['conflicting_item_ids'])

    def test_parent_selector_fallback_cannot_create_false_child_conflicts(self):
        import copy
        from semantic_contract import compile_brief
        atoms = [
            {'item_id': 'parent', 'item_type': 'zonal_lemma', 'text': 'видимость', 'attributes': {'importance': 80}},
            {'item_id': 'child', 'item_type': 'zone_directive', 'text': 'видимость', 'raw_delta': 1,
             'attributes': {'parent_item_id': 'parent', 'zone': 'TXT'}},
            {'item_id': 'noise', 'item_type': 'zonal_lemma', 'text': 'чужой', 'attributes': {}},
            {'item_id': 'noise-child', 'item_type': 'zone_directive', 'text': 'чужой',
             'attributes': {'parent_item_id': 'noise', 'zone': 'TXT'}},
        ]
        brief = {'concepts': [{'id': 'core', 'source_item_ids': ['parent']}],
                 'excluded_items': [{'source_selector': {'item_type': 'zonal_lemma'}, 'reason': 'Other terms are noise.'}]}
        first = compile_brief(copy.deepcopy(brief), atoms)
        self.assertTrue(first['tz_coverage']['coverage_complete'])
        decisions = {row['item_id']: row['decision'] for row in first['source_decisions']}
        self.assertEqual(decisions, {'parent': 'accepted', 'child': 'accepted', 'noise': 'rejected', 'noise-child': 'rejected'})
        self.assertEqual(compile_brief(copy.deepcopy(first), atoms)['source_decisions'], first['source_decisions'])
        # A direct child decision remains more specific than parent inheritance.
        brief['excluded_items'].append({'source_selector': {'item_type': 'zone_directive', 'zone': 'TXT'},
                                        'reason': 'This zone is explicitly outside this task.'})
        overridden = compile_brief(copy.deepcopy(brief), atoms)
        self.assertTrue(overridden['tz_coverage']['coverage_complete'])
        self.assertEqual(next(row['decision'] for row in overridden['source_decisions'] if row['item_id'] == 'child'), 'rejected')
        # Two exact contradictory parent decisions are still real conflicts.
        brief['excluded_items'] = [{'source_item_ids': ['parent'], 'reason': 'Contradicts the exact accepted parent.'},
                                   {'source_item_ids': ['noise'], 'reason': 'Noise.'}]
        contradictory = compile_brief(brief, atoms)
        self.assertEqual(set(contradictory['tz_coverage']['conflicting_item_ids']), {'parent', 'child'})

    def test_optimization_baseline_presence_allows_lower_density_but_explicit_locks_hold(self):
        runtime = fixtures.runtime
        root = self.init_run(); state = runtime.load_state(root)
        original = self.workspace/'dense.md'; original.write_text('Сервис помогает. Сервис работает. Сервис доступен.')
        brief = self.workspace/'brief.json'
        brief.write_text(json.dumps({'concepts': [{'id': 'c', 'decision': 'accept_core', 'phrases': [
            {'item_id': 'p', 'text': 'сервис', 'numeric_required': False, 'delta': -2, 'baseline_count': 3}]}]}, ensure_ascii=False))
        lock, _ = runtime.persist_term_locks(root, state, original, brief, 'baseline', policy='baseline_presence')
        value = json.loads(Path(lock['path']).read_text())
        self.assertEqual(value['locks'][0]['accepted_count'], 1)
        self.assertEqual(value['locks'][0]['observed_baseline_count'], 3)
        revised = self.workspace/'revised.md'; revised.write_text('Сервис помогает читателю и работает стабильно.')
        self.assertEqual(runtime.semantic_scan(revised, brief, Path(lock['path']))['lost_locks'], [])
        explicit, _ = runtime.persist_term_locks(root, state, original, brief, 'explicit')
        self.assertEqual(runtime.semantic_scan(revised, brief, Path(explicit['path']))['lost_locks'][0]['accepted_count'], 3)
        revised.write_text('Платформа работает.')
        self.assertTrue(runtime.semantic_scan(revised, brief, Path(lock['path']))['lost_locks'])

    def test_group_expansion_does_not_copy_the_full_member_list_into_every_row(self):
        ids = [str(i) for i in range(100)]
        rows, errors = expand_residual_reviews([{'item_ids': ids, 'verdict': 'missing', 'evidence': 'Shared absence.'}], {'rows': []})
        self.assertEqual(errors, [])
        self.assertEqual([row['item_id'] for row in rows], ids)
        self.assertTrue(all('item_ids' not in row for row in rows))

    def test_seo_delivery_report_preserves_zone_counts_and_does_not_reuse_stale_judgment(self):
        from delivery_reports import write_seo_report
        scan = self.scan(); groups = residual_groups(scan)
        for row in scan['rows']: row['zone'] = 'TXT'
        brief = {'tz_coverage': {'source_item_count': 6, 'semantic_item_count': 4, 'context_item_count': 2, 'coverage_complete': True}}
        review = {'reviewed_content_sha256': 'current', 'semantic_coverage': {'residual_reviews': [
            {'group_id': groups[0]['group_id'], 'verdict': 'covered_by_meaning', 'evidence': 'Opening explains the task.'},
            {'group_id': groups[1]['group_id'], 'verdict': 'missing', 'evidence': 'One required occurrence absent.'}]}}
        files = write_seo_report(self.workspace, scan, brief, review)
        self.assertEqual(len(files), 2)
        data = json.loads((self.workspace/'seo-coverage.json').read_text())
        self.assertEqual(data['source_units']['source_item_count'], 6)
        self.assertEqual(data['source_units']['semantic_item_count'], 4)
        self.assertEqual(data['zones']['TXT']['covered_by_meaning'], 2)
        self.assertEqual(data['zones']['TXT']['missing'], 1)
        self.assertEqual({r['item_id'] for r in data['rows']}, {'a', 'b', 'c', 'd'})
        self.assertIn('semantic_review', data['rows'][0])
        self.assertTrue(all(fixtures.runtime.sha256_path(Path(row['path'])) == row['sha256'] for row in files))
        review['reviewed_content_sha256'] = 'stale'
        write_seo_report(self.workspace, scan, brief, review)
        data = json.loads((self.workspace/'seo-coverage.json').read_text())
        self.assertFalse(data['current_independent_review'])
        self.assertEqual(data['zones']['TXT']['not_verified'], 3)

    def test_rejected_source_zones_remain_in_report_without_becoming_model_input(self):
        from semantic_contract import compile_brief
        from delivery_reports import write_seo_report
        atoms=[{'item_id':'body','item_type':'recommended_phrase','text':'умный поиск','attributes':{'zone':'TXT'}},
               {'item_id':'ui','item_type':'recommended_phrase','text':'кнопка заказа','attributes':{'zone':'UI'}},
               {'item_id':'anchor','item_type':'recommended_phrase','text':'перейти','attributes':{'zone':'A'}}]
        brief=compile_brief({'concepts':[{'id':'c','source_item_ids':['body']}],
                             'excluded_items':[{'source_item_ids':['ui','anchor'],'reason':'UI and anchors are outside the requested article.'}]},atoms)
        self.assertNotIn('source_decisions',editorial_semantics(brief))
        write_seo_report(self.workspace,{'text_sha256':'current','rows':[]},brief)
        data=json.loads((self.workspace/'seo-coverage.json').read_text())
        self.assertTrue(data['source_classification']['details_complete'])
        self.assertEqual(data['source_classification']['zones']['UI']['rejected'],1)
        self.assertEqual(data['source_classification']['zones']['A']['rejected'],1)
        self.assertEqual({row['item_id'] for row in data['source_classification']['items']},{'body','ui','anchor'})
        self.assertEqual(data['rows'],[])

    def test_semantic_view_keeps_every_meaning_phrase_and_mandatory_quantity(self):
        value = {'concepts': [{'id': 'c', 'reader_meaning': 'reader job', 'source_item_ids': ['raw-id'] * 1000,
                              'phrases': [{'text': 'умный поиск', 'numeric_required': True, 'target_count': 3, 'zone': 'H1'}]}],
                 'excluded_items': [{'reason': 'unrelated topic', 'source_item_ids': ['other'] * 1000}],
                 'tz_coverage': {'coverage_complete': True, 'source_item_count': 2000},
                 'canonical_evidence_ref': {'path': 'full ledger'}}
        working = editorial_semantics(value)
        self.assertEqual(working['concepts'][0]['phrases'], value['concepts'][0]['phrases'])
        self.assertEqual(working['concepts'][0]['reader_meaning'], 'reader job')
        self.assertEqual(working['excluded_items'][0]['reason'], 'unrelated topic')
        self.assertTrue(working['source_coverage']['coverage_complete'])
        self.assertLess(len(json.dumps(working)), len(json.dumps(value)) // 10)

    def test_scanner_view_keeps_all_residual_phrases_and_drops_successful_evidence(self):
        scan = self.scan(); view = lexical_view(scan, self.workspace/'details.json')
        self.assertEqual(view['machine_covered_items'], 1)
        self.assertEqual([phrase for group in view['residual_groups'] for phrase in group['phrases']], ['умный поиск', 'интеллектуальный поиск', 'поиск'])
        self.assertEqual(view['residual_groups'][1]['requirements'][0]['deficit'], 1)
        self.assertLess(len(json.dumps(view)), len(json.dumps(scan)) // 10)

    def test_collection_view_keeps_every_member_and_pair_without_duplicate_bodies(self):
        from source_adapters import legacy_module
        fixture = json.loads((Path(__file__).parent/'fixtures/collection.json').read_text())
        matrix = legacy_module('series').verify_content_series(fixture['plan'], fixture['contents'])
        candidate = {'series_pack': fixture['plan'], 'contents': fixture['contents'], 'pair_matrix': matrix,
                     'members': [{'id': key, 'native_text': text, 'artifact': {'path': '/declared/'+key+'.md', 'sha256': key}}
                                 for key, text in fixture['contents'].items()]}
        view = collection_view(candidate)
        self.assertEqual(view['contents'], fixture['contents'])
        self.assertEqual(view['pair_matrix']['within_page_h2_pairs'], matrix['within_page_h2_pairs'])
        self.assertEqual(view['pair_matrix']['cross_page_differentiation_pairs'], matrix['cross_page_differentiation_pairs'])
        self.assertEqual(view['pair_matrix']['report_sha256'], matrix['report_sha256'])
        self.assertEqual({row['id'] for row in view['members']}, set(fixture['contents']))
        self.assertNotIn('pairs', view['pair_matrix'])
        self.assertTrue(all('native_text' not in row for row in view['members']))

    def test_project_working_source_preserves_facts_profiles_and_citation_paths(self):
        from source_adapters import legacy_module, snapshot_project, project_reference_paths, valid_project_reference
        project = legacy_module('project_pack'); project.init_project(self.workspace, 'Project context test')
        ref = snapshot_project(self.workspace, self.workspace/'snapshot')
        working = json.loads(Path(ref['path']).read_text())['pack']
        full = json.loads((self.workspace/'snapshot/project-context-source.full.json').read_text())['pack']
        for key in ('business', 'authors', 'knowledge_index', 'style_profiles', 'humanization_profiles', 'language_profiles', 'allowed_reference_files'):
            self.assertEqual(working[key], full[key])
        self.assertEqual(working['manifest']['pack_sha256'], full['manifest']['pack_sha256'])
        self.assertNotIn('manifest_verification', working)
        bundle = self.workspace/'bundle.json'; bundle.write_text(json.dumps({'sources': [ref]}))
        aliases = project_reference_paths({'project_source_bundle': {'path': str(bundle)}})
        self.assertTrue(valid_project_reference('project-context-source.json#pack.business', aliases))

    def test_default_cli_has_one_host_call_and_worker_uses_short_bound_brief(self):
        baseline = self.workspace/'page.html'
        baseline.write_text('<html><head><style>' + '.unused{}' * 5000 + '</style></head><body><p>Исправь ошибку.</p></body></html>')
        command = [sys.executable, str(fixtures.RUNTIME_PATH), 'init', '--workspace', str(self.workspace), '--request', str(self.request),
                   '--run-id', 'compact-edit', '--operation', 'edit', '--baseline', str(baseline), '--route', 'local-edit', '--prepare-first']
        process = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(process.returncode, 0, process.stderr + process.stdout)
        packet = json.loads(process.stdout)
        expected_host = fixtures.runtime.build_parser().get_default('host')
        expected_call, other_call = ('claude_agent_call', 'spawn_agent_call') if expected_host == 'claude_code' else ('spawn_agent_call', 'claude_agent_call')
        self.assertIn(expected_call, packet); self.assertNotIn('host_calls', packet); self.assertNotIn(other_call, packet)
        directory = Path(packet['prompt_path']).parent
        brief = json.loads((directory/'worker-brief.json').read_text())
        view = brief['input_artifacts']['baseline_content']
        reading_text = Path(view['path']).read_text()
        self.assertEqual(Path(view['path']).suffix, '.md')
        self.assertIn('Исправь ошибку.', reading_text)
        self.assertNotIn('.unused', reading_text)
        self.assertEqual(Path(view['canonical_html']['path']).read_text(), baseline.read_text())
        checklist = json.loads(Path(brief['input_artifacts']['quality_checklist']['path']).read_text())
        self.assertEqual(len(checklist['criteria']), 3)
        canonical = json.loads((directory/'prepare-packet.json').read_text())
        claude = model_response(canonical, 'claude_code')
        self.assertIn('claude_agent_call', claude); self.assertNotIn('spawn_agent_call', claude)
        self.assertIn('<ACTUAL_RETURNED_AGENT_ID>', claude['mark_spawned_command'])
        self.assertNotIn('mark_spawned_commands', claude)
        root = Path(packet['run_root'])
        self.cli('mark-spawned', '--run-root', str(root), '--node', 'edit', '--agent-id', '/root/edit_a1')
        Path(packet['expected_output']).write_text(baseline.read_text())
        (directory/'worker-brief.json').write_text('{}')
        result = self.cli('complete', '--run-root', str(root), '--node', 'edit', expected=2)
        self.assertIn('integrity mismatch', result['error'])

    def test_report_tail_variants_do_not_count_as_publication_text(self):
        from publication_surface import extract_surface
        for title in ('SEO-отчёт', 'Отчёт о выполнении SEO-ТЗ', 'Отчет о соблюдении ТЗ'):
            self.assertEqual(extract_surface('# Статья\nПолезный текст.\n## ' + title + '\nСкрытый отчётный термин')['text'], 'Статья\nПолезный текст.')
        self.assertIn('Дальнейший текст', extract_surface('# Статья\n## Отчёт о продажах\nДальнейший текст')['text'])

    def test_scoped_acceptance_finishes_without_invented_scores_or_extra_review(self):
        baseline = self.workspace/'text.md'; baseline.write_text('Мы проверяит источники. Остальное сохраняем.\n')
        packet = self.cli('init', '--workspace', str(self.workspace), '--request', str(self.request), '--run-id', 'scoped-edit',
                          '--operation', 'edit', '--baseline', str(baseline), '--route', 'local-edit', '--prepare-first')
        root = Path(packet['run_root'])
        self.cli('mark-spawned', '--run-root', str(root), '--node', 'edit', '--agent-id', '/root/edit_a1')
        Path(packet['expected_output']).write_text(baseline.read_text().replace('проверяит', 'проверяем'))
        self.cli('complete', '--run-root', str(root), '--node', 'edit')
        result = self.cli('checkpoint', '--run-root', str(root), '--node', 'edit', '--director-decision', 'accept',
                          '--reason', 'Full diff changes only the requested agreement error; the second sentence is byte-identical.',
                          '--finish', 'requested_deliverable_ready')
        report = result['finished']
        self.assertIsNone(report['quality_scorecard'])
        self.assertEqual(report['scope_acceptance']['operation'], 'edit')
        self.assertIn('byte-identical', report['scope_acceptance']['node_evidence'][0]['acceptance'])
        self.assertEqual(report['publication_status'], 'not_assessed')
        self.assertEqual(report['final_check_warnings'], [])
        self.assertEqual(Path(report['final_artifact']['path']).read_text(), baseline.read_text().replace('проверяит', 'проверяем'))
        self.assertTrue(self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'edited_content', '--decision', 'requested_deliverable_ready')['replayed'])
        compact = model_response(report)
        self.assertNotIn('artifact_telemetry', compact); self.assertNotIn('checkpoint_telemetry', compact)
        self.assertTrue(Path(compact['report_path']).is_file())

    def test_scoped_finish_cannot_bypass_unresolved_findings_or_publication_checks(self):
        baseline = self.workspace/'text.md'; baseline.write_text('Защищённый термин.\n')
        packet = self.cli('init', '--workspace', str(self.workspace), '--request', str(self.request), '--run-id', 'blocked-edit',
                          '--operation', 'edit', '--baseline', str(baseline), '--route', 'local-edit', '--prepare-first')
        root = Path(packet['run_root'])
        self.cli('mark-spawned', '--run-root', str(root), '--node', 'edit', '--agent-id', '/root/edit_a1')
        Path(packet['expected_output']).write_text(baseline.read_text())
        self.cli('complete', '--run-root', str(root), '--node', 'edit')
        state = fixtures.runtime.load_state(root)
        state['issues']['missing-delivery'] = {'id': 'missing-delivery', 'severity': 'major', 'status': 'open', 'repair_scope': 'Missing requested sentence.'}
        fixtures.runtime.save_state(root, state)
        failed = self.cli('checkpoint', '--run-root', str(root), '--node', 'edit', '--director-decision', 'accept', '--reason', 'A request remains missing.', '--finish', 'requested_deliverable_ready', expected=2)
        self.assertIn('critical and major', failed['error'])
        self.assertFalse((root/'reports/material-report.json').exists())
        self.assertEqual(fixtures.runtime.load_state(root)['status'], 'active')
        self.cli('issue-decision', '--run-root', str(root), '--issue', 'missing-delivery', '--decision', 'resolve', '--reason', 'Test input no longer requires that sentence.')
        failed = self.cli('finish', '--run-root', str(root), '--final-artifact-type', 'edited_content', '--decision', 'publication_ready', expected=2)
        self.assertIn('requires --scorecard', failed['error'])


if __name__ == '__main__': unittest.main()

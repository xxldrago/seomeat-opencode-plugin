"""Actual XLSX -> canonical atoms -> semantic compile -> architect brief.

Only temporary synthetic input data and unit-test host handles are used.
"""
from pathlib import Path
import unittest

import test_director_runtime as fixtures
from source_adapters import legacy_module

runtime = fixtures.runtime
legacy_module('seo_tz')  # Use the bundled dependency path, as the public importer does.
from openpyxl import Workbook


class SourceVolumeTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli
    complete_json_node = fixtures.DirectorRuntimeTests.complete_json_node

    def workbook(self):
        path = self.workspace/'task-report-volume.xlsx'
        book = Workbook()
        sheets = {
            'Конкуренты': [['url', 'title', 'avg_position', 'strength', 'is_user_page'],
                           ['https://example.test/page', 'Example', 1, 10, 0]],
            'Блиц оценка': [['url', 'symbols', 'strength', 'is_user_page'],
                           ['https://example.test/page', 32000, 10, 0]],
            'Зональный анализ': [['words', 'recommendation', 'importance', 'delta'],
                                ['поиск', 'TXT:+1', 80, 1]],
            'Средние объемы': [['zone', 'competitors_lens', 'our_lens', 'delta_lens',
                               'competitors_words', 'our_words', 'delta_words', 'comment'],
                              ['TXT', 34000, 20000, 14000, 5806, 3940, '1\u202f866', 'Ориентир по зоне текста'],
                              ['H', None, None, None, 80, None, None, 'Заголовки отдельно']],
            'Рекомендованные фразы': [['phrase', 'final_score', 'doc_df'],
                                     ['умный поиск', 0.8, 5]],
        }
        book.remove(book.active)
        for title, rows in sheets.items():
            sheet = book.create_sheet(title)
            for row in rows:
                sheet.append(row)
        book.save(path)
        book.close()
        return path

    def test_volume_values_and_units_survive_public_import_compile_and_architect_brief(self):
        source = self.workbook()
        before = source.read_bytes()
        self.request.write_text('Подготовь структуру. Объём будущего текста 2200–3200 слов; таблица служит ориентиром.')
        root = Path(self.cli('init', '--workspace', str(self.workspace), '--request', str(self.request),
                             '--run-id', 'volume', '--operation', 'structure', '--source', str(source))['run_root'])
        latest = runtime.latest_artifacts(runtime.load_state(root))
        sources = runtime.read_json(Path(latest['source_bundle']['path']))['sources']
        projection = runtime.read_json(Path(sources[0]['semantic_projection_path']))
        raw = runtime.read_json(Path(sources[0]['extracted_path']))
        self.assertEqual(raw['artifact_type'], 'xlsx_projection')
        self.assertEqual(raw['schema_version'], 1)  # Raw cells are not a legacy semantic contract.
        raw_volume = next(sheet for sheet in raw['sheets'] if sheet['name'] == 'Средние объемы')
        self.assertEqual(raw_volume['rows'][2], ['H', '', '', '', '80', '', '', 'Заголовки отдельно'])
        self.assertEqual(projection['artifact_type'], 'seo_tz_projection')
        self.assertEqual(projection['schema_version'], 2)
        ids = [row['item_id'] for row in projection['items']]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(name.startswith('tz-') for name in ids))
        volume = {(row['text'], row['metric']): row for row in projection['items']
                  if row['item_type'] == 'zone_volume_guidance'}
        self.assertEqual(volume['TXT', 'words']['competitor_value'], 5806)
        self.assertEqual(volume['TXT', 'words']['our_value'], 3940)
        self.assertEqual(volume['TXT', 'words']['raw_delta'], 1866)
        self.assertEqual(volume['TXT', 'characters']['competitor_value'], 34000)
        self.assertEqual(volume['H', 'words']['competitor_value'], 80)
        self.assertEqual(volume['TXT', 'words']['comment'], 'Ориентир по зоне текста')

        self.cli('plan-template', '--run-root', str(root), '--route', 'partial-architecture')
        self.complete_json_node(root, 'semantic', {
            'artifact_type': 'semantic_brief', 'schema_version': 1,
            'summary': 'One selected meaning. No copied volume fields in model output.',
            'concepts': [{'id': 'search', 'decision': 'accept_core', 'reader_meaning': 'Понять поиск',
                          'source_item_ids': [row['item_id'] for row in projection['items']
                                              if row['item_type'] in {'recommended_phrase', 'zonal_lemma'}]}],
            'excluded_items': [], 'uncertain_items': [],
        })
        packet = self.cli('prepare', '--run-root', str(root), '--node', 'architecture')
        brief = runtime.read_json(Path(packet['expected_output']).parent/'worker-brief.json')
        semantic = runtime.read_json(Path(brief['input_artifacts']['semantic_brief']['path']))
        preserved = {(row['zone'], row['metric']): row for row in semantic['source_volume_guidance']}
        self.assertEqual(preserved['TXT', 'words']['competitor_value'], 5806)
        self.assertEqual(preserved['TXT', 'words']['source_item_id'], volume['TXT', 'words']['item_id'])
        self.assertEqual(preserved['TXT', 'characters']['competitor_value'], 34000)
        self.assertTrue(all(row['role'] == 'advisory_source_average' for row in preserved.values()))
        self.assertEqual(runtime._requested_word_range(self.request), (2200, 3200))
        self.assertEqual(source.read_bytes(), before)

    def test_unrecognized_workbook_keeps_sparse_columns_and_stable_source_ids(self):
        source = self.workspace/'unrecognized.xlsx'
        book = Workbook(); sheet = book.active; sheet.title = 'Custom volumes'
        sheet.append(['zone', 'characters', 'our_words', 'words'])
        sheet.append(['TXT', None, None, 5806])
        book.save(source); book.close()
        raw = runtime.extract_xlsx(source, self.workspace/'raw.json')
        first = runtime.build_xlsx_semantic_projection(raw, self.workspace/'first.json')
        second = runtime.build_xlsx_semantic_projection(raw, self.workspace/'second.json')
        self.assertEqual(first['schema_version'], 1)
        self.assertEqual(first['sheets'], second['sheets'])
        self.assertEqual(first['sheets'][0]['columns'], ['item_id', 'zone', 'characters', 'our_words', 'words'])
        self.assertEqual(first['sheets'][0]['rows'], [['sheet-01-row-000001', 'TXT', '', '', '5806']])

    def test_word_ranges_keep_grouped_thousands_and_exclude_other_units(self):
        cases = {
            'Объём 2 200–3 200 слов': (2200, 3200),
            'Объём 2 200–3200 слов': (2200, 3200),
            'От 2\u00a0200 до 3\u202f200 слов': (2200, 3200),
            'At least 2 200 words, at most 3 200 words': (2200, 3200),
            'Не меньше 2\u202f200 слов; не больше 3\u00a0200 слов': (2200, 3200),
            'Около 5 806 слов по конкурентам': (None, None),
            '2 200–3 200 символов, цена 5 806 рублей': (None, None),
            '100000–200000 слов': (None, None),
        }
        for request, expected in cases.items():
            with self.subTest(request=request):
                self.request.write_text(request)
                self.assertEqual(runtime._requested_word_range(self.request), expected)
        self.assertEqual(runtime._blueprint_block_word_range({'blocks': [
            {'expected_scale': '2 200–3\u202f200 слов'}, {'expected_scale': '200–300 words'}]}), (2400, 3500))
        self.assertEqual(runtime._blueprint_block_word_range({'blocks': [
            {'expected_scale': '2 200–3 200 символов'}]}), (None, None))
        self.assertEqual(runtime._blueprint_block_word_range({'blocks': [
            {'expected_scale': '350–450 слов (2200–2800 знаков)'},
            {'expected_scale': '3000 chars, 500 words'}]}), (850, 950))


if __name__ == '__main__':
    unittest.main()

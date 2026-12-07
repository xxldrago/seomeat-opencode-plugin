"""Renderer regression using the saved synthetic Sonnet36c canonical volume shape."""
from __future__ import annotations

import copy
import json
import unittest

from test_director_runtime import runtime

# Sanitized generated blueprint: original artifact SHA
# 67d17d7a96210aa682e1d689001c8ddb7a67d5bfb0f129cdf88cf125d8fa048e.
SAVED_SHAPE = {'artifact_type': 'content_blueprint',
 'schema_version': 1,
 'title': 'Как организовать базу знаний команды поддержки',
 'h1': 'Как организовать базу знаний команды поддержки',
 'volume_plan': {'zone': 'TXT',
                 'metric_primary': 'words',
                 'block_word_range_sum': {'min': 3800, 'max': 4600},
                 'overall_target_words': {'min': 3800, 'max': 4600, 'anchor': 4200},
                 'reconciliation_note': 'Сумма диапазонов всех 9 блоков (3800–4600 слов) сведена с '
                                        'общим целевым объёмом статьи; отдельного не входящего в '
                                        'блоки объёма текста (только H1/H2 и опциональный список '
                                        'литературы) не предусмотрено, кроме бюджета заголовков '
                                        'ниже.',
                 'source_volume_guidance_preserved': [{'zone': 'TXT',
                                                       'metric': 'characters',
                                                       'our_value': 20000,
                                                       'competitor_value': 34000,
                                                       'delta': 14000,
                                                       'status': 'advisory',
                                                       'source_item_id': 'tz-4541e295e91a7a2d5c8feb99'},
                                                      {'zone': 'TXT',
                                                       'metric': 'words',
                                                       'our_value': 3940,
                                                       'competitor_value': 5806,
                                                       'delta': 1866,
                                                       'status': 'advisory',
                                                       'source_item_id': 'tz-51a08410a7185b4c7e97f04d'},
                                                      {'zone': 'H',
                                                       'metric': 'words',
                                                       'our_value': None,
                                                       'competitor_value': 80,
                                                       'delta': None,
                                                       'status': 'advisory',
                                                       'source_item_id': 'tz-49aa8386310ed3d0b2a50b0a'}],
                 'scale_reasoning': 'Пользователь не задал явного числового объёма в запросе, '
                                    'поэтому источник (ТЗ) используется как advisory-ориентир, а '
                                    'не жёсткое требование. Выбран диапазон 3800–4600 слов — '
                                    'вблизи собственного ориентира источника (our_value=3940 слов '
                                    '/ 20000 символов) и ниже конкурентного среднего '
                                    '(competitor_value=5806 слов / 34000 символов), так как девять '
                                    'чётко разграниченных читательских задач полностью покрываются '
                                    'без искусственного раздувания текста; более высокий конец '
                                    'диапазона (до 4600) оставлен как запас на примеры и списки в '
                                    'блоках «структура» и «шаблон статьи». Единицы (символы и '
                                    'слова) не смешаны: словесный целевой диапазон статьи '
                                    'сверяется со словесным ориентиром источника, символьный '
                                    'ориентир сохранён отдельно как справочный.',
                 'headings_budget': {'zone': 'H',
                                     'metric': 'words',
                                     'target_total_words': 80,
                                     'status': 'advisory',
                                     'note': 'Ориентир 80 слов суммарно на H1 и все H2 взят из '
                                             'competitor_value источника; собственного значения '
                                             '(our_value) источник не задаёт, поэтому это '
                                             'контекст, а не обязательное требование. Заголовки в '
                                             'блоках уже написаны компактно; итоговая проверка '
                                             'суммарной длины заголовков — на этапе финального '
                                             'текста.'}},
 'blocks': [{'id': 'b1-kb-identity',
             'heading_level': 2,
             'heading': 'Что такое база знаний поддержки и зачем она нужна',
             'expected_scale': {'unit': 'words', 'min': 350, 'max': 450}},
            {'id': 'b2-structure',
             'heading_level': 2,
             'heading': 'Как спроектировать структуру базы знаний',
             'expected_scale': {'unit': 'words', 'min': 550, 'max': 650}},
            {'id': 'b3-search',
             'heading_level': 2,
             'heading': 'Как наладить поиск и навигацию по базе знаний',
             'expected_scale': {'unit': 'words', 'min': 400, 'max': 480}},
            {'id': 'b4-templates',
             'heading_level': 2,
             'heading': 'Единый шаблон и формат статьи для авторов',
             'expected_scale': {'unit': 'words', 'min': 500, 'max': 600}},
            {'id': 'b5-maintenance',
             'heading_level': 2,
             'heading': 'Как поддерживать статьи актуальными',
             'expected_scale': {'unit': 'words', 'min': 450, 'max': 550}},
            {'id': 'b6-ownership',
             'heading_level': 2,
             'heading': 'Роли и ответственность за ведение базы знаний',
             'expected_scale': {'unit': 'words', 'min': 400, 'max': 480}},
            {'id': 'b7-access',
             'heading_level': 2,
             'heading': 'Права доступа к статьям базы знаний',
             'expected_scale': {'unit': 'words', 'min': 350, 'max': 420}},
            {'id': 'b8-feedback',
             'heading_level': 2,
             'heading': 'Как собирать обратную связь от читателей статей',
             'expected_scale': {'unit': 'words', 'min': 350, 'max': 420}},
            {'id': 'b9-metrics',
             'heading_level': 2,
             'heading': 'Метрики эффективности базы знаний',
             'expected_scale': {'unit': 'words', 'min': 450, 'max': 550}}]}


class BlueprintVolumeDeliveryTests(unittest.TestCase):
    def test_saved_canonical_ranges_and_source_reasoning_reach_human_delivery(self):
        value = copy.deepcopy(SAVED_SHAPE)
        before = json.dumps(value, ensure_ascii=False, sort_keys=True)
        rendered = runtime.render_blueprint_markdown(value)
        self.assertEqual(before, json.dumps(value, ensure_ascii=False, sort_keys=True))
        self.assertEqual(rendered.count("\n## "), 9)
        for block in value['blocks']:
            scale = block['expected_scale']
            self.assertIn(f"Объём блока: {scale['min']}–{scale['max']} слов", rendered)
        self.assertIn('Общий объём: 3800–4600 слов', rendered)
        self.assertIn('ориентир 4200 слов', rendered)
        self.assertIn('Сумма объёмов блоков: 3800–4600 слов', rendered)
        self.assertIn(value['volume_plan']['reconciliation_note'], rendered)
        self.assertIn(value['volume_plan']['scale_reasoning'], rendered)
        self.assertIn('Ориентир для заголовков: 80 слов', rendered)
        self.assertIn(value['volume_plan']['headings_budget']['note'], rendered)
        self.assertNotIn('объём определяется задачей блока', rendered)

    def test_short_note_target_and_legacy_scale_formats_keep_their_units(self):
        value = {'title': 'Короткая структура', 'blocks': [
            {'id': 'a', 'heading': 'Первый раздел', 'expected_scale': {'min_words': 180, 'max_words': 220}},
            {'id': 'b', 'heading': 'Второй раздел', 'expected_scale': {'body_words': 200, 'format': 'чеклист'}},
            {'id': 'c', 'heading': 'Третий раздел', 'expected_scale': '180–220 слов'},
        ], 'volume_plan': {'overall_target': {'unit': 'words', 'value': 600},
                           'block_sum_range': {'unit': 'words', 'min': 540, 'max': 660},
                           'non_body_words': 'Вступление входит в первый раздел.'}}
        rendered = runtime.render_blueprint_markdown(value)
        self.assertEqual(rendered.count('\n## '), 3)
        self.assertIn('Общий объём: 600 слов', rendered)
        self.assertIn('Сумма объёмов блоков: 540–660 слов', rendered)
        self.assertIn('Вступление входит в первый раздел.', rendered)
        self.assertIn('Объём блока: 180–220 слов', rendered)
        self.assertIn('Объём блока: 200 слов, формат: чеклист', rendered)
        value['blocks'] = [{'heading': 'Диапазон символов', 'expected_scale': {'unit': 'characters', 'min': 1000, 'max': 1200}}]
        value.pop('volume_plan')
        rendered = runtime.render_blueprint_markdown(value)
        self.assertIn('Объём блока: 1000–1200 символов', rendered)
        self.assertNotIn('слов', rendered)


if __name__ == '__main__':
    unittest.main()

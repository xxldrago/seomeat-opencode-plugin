from __future__ import annotations

from pathlib import Path
import re
import tempfile
import unittest

import test_director_runtime as fixtures
from morphology import MorphologyEngine
from publication_surface import extract_surface, surface_markdown, zone_text, surface_match


class ReferenceSurfaceTests(unittest.TestCase):
    def test_footnotes_remain_readable_but_cannot_pad_body_or_lexical_counts(self):
        text = ('# Статья\nЧитатель проверяет факты.[^source]\n\n## Источники:\n'
                '[^source]: [Справочник](https://example.test/source) библиометка.\n'
                '    Дополнение источника.\n\n    Второй абзац сноски.\n')
        surface = extract_surface(text)
        reading = surface_markdown(surface)
        self.assertIn('факты.[^source]', reading)
        self.assertIn('## Источники:', reading)
        self.assertIn('[^source]: Справочник', reading)
        self.assertIn('Второй абзац сноски.', reading)
        body = surface_markdown(surface, include_reference_metadata=False)
        self.assertEqual(body, '# Статья\n\nЧитатель проверяет факты.')
        self.assertNotIn('библиометка', zone_text(surface))
        self.assertNotIn('Источники', zone_text(surface, 'H'))
        self.assertEqual(surface_match(surface, 'библиометка', MorphologyEngine('ru'), 'TXT')['count'], 0)
        self.assertEqual(surface_match(surface, 'факты', MorphologyEngine('ru'), 'TXT')['count'], 1)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)/'article.md'; path.write_text(text)
            self.assertEqual(fixtures.runtime._text_quality_metrics(path)['word_count'], 3)
            self.assertEqual(fixtures.runtime.punctuation_scan(path, 'strict')['heading_violations'], [])

    def test_sources_heading_and_link_annotations_do_not_hide_editorial_sections(self):
        text = ('# Статья\n## Источники\nОбъясняем происхождение данных.[^one]\n'
                '### Документы\n[Первоисточник](https://example.test/docs) задаёт метод.\n'
                '[^one]: Проверенная публикация.\n\n## Следующий шаг\nСохраните редакционный вывод.\n')
        surface = extract_surface(text)
        body = surface_markdown(surface, include_reference_metadata=False)
        for phrase in ('## Источники', 'Объясняем происхождение данных.', '### Документы',
                       'Первоисточник задаёт метод.', '## Следующий шаг', 'Сохраните редакционный вывод.'):
            self.assertIn(phrase, body)
        self.assertNotIn('Проверенная публикация', body)
        self.assertIn('Проверенная публикация', surface_markdown(surface))

    def test_only_resolved_noncode_markers_are_metadata_and_footnote_scope_ends(self):
        text = ('# Статья\nФакт[^one], неизвестная ссылка[^missing] и код `[^one]`.\n'
                '[^one]: Источник факта.\n'
                '```text\n[^inside]: Пример определения в коде.\n```\n'
                'Обычный текст[^inside] продолжается.\n\n[^one]\n')
        surface = extract_surface(text)
        body = surface_markdown(surface, include_reference_metadata=False)
        self.assertIn('Факт, неизвестная ссылка[^missing] и код [^one].', body)
        self.assertIn('Обычный текст[^inside] продолжается.', body)
        self.assertNotIn('Источник факта', body)
        self.assertTrue(surface_markdown(surface).endswith('[^one]'))

    def test_explicit_html_reference_roles_stay_in_reading_even_outside_article(self):
        html = ('<html><body><article><h1>Статья</h1><p>Проверенный факт'
                '<a role="doc-noteref" href="#note">1</a> полезен.</p>'
                '<h2>Следующий шаг</h2><p>Сохраните вывод.</p></article>'
                '<section role="doc-bibliography"><h2>Источники: список</h2>'
                '<p id="note"><a href="https://example.test/source">Справочник</a> библиометка.</p>'
                '</section></body></html>')
        surface = extract_surface(html)
        reading = surface_markdown(surface)
        self.assertIn('1', reading)
        self.assertIn('## Источники: список', reading)
        self.assertIn('Справочник библиометка.', reading)
        body = surface_markdown(surface, include_reference_metadata=False)
        self.assertNotIn('библиометка', body)
        self.assertNotIn('Источники', zone_text(surface, 'H'))
        self.assertNotIn('1', re.findall(r'\b[\w-]+\b', body))
        self.assertEqual(surface['structure']['hrefs'], ['#note', 'https://example.test/source'])
        self.assertIn('Сохраните вывод.', body)
        self.assertEqual(surface_match(surface, 'библиометка', MorphologyEngine('ru'))['count'], 0)

    def test_epub_semantics_work_but_an_id_or_ordinary_citation_link_is_not_a_section_role(self):
        html = ('<article><h1>Статья</h1><section id="references"><h2>Источники</h2>'
                '<p><a href="#details">Документ</a> объясняет происхождение данных.</p></section>'
                '<p>Факт<a epub:type="noteref" href="#note">2</a>.</p>'
                '<aside epub:type="footnote" id="note">Служебное пояснение источника.</aside></article>')
        surface = extract_surface(html)
        body = surface_markdown(surface, include_reference_metadata=False)
        self.assertIn('## Источники', body)
        self.assertIn('Документ объясняет происхождение данных.', body)
        self.assertNotIn('Служебное пояснение', body)
        self.assertIn('Служебное пояснение', surface_markdown(surface))

    def test_html_note_marker_inside_heading_does_not_become_a_new_reading_heading(self):
        surface = extract_surface('<article><h1>Статья<a role="doc-noteref" href="#note">1</a></h1>'
                                  '<p>Сохранённый текст.</p><aside role="doc-footnote" id="note">Источник.</aside></article>')
        reading = surface_markdown(surface)
        self.assertIn('1', reading)
        self.assertNotIn('# 1', reading)
        self.assertNotIn('1', zone_text(surface, 'H'))


if __name__ == '__main__':
    unittest.main()

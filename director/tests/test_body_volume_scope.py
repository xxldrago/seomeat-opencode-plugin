from __future__ import annotations

import unittest

import test_director_runtime as fixtures


class BodyVolumeScopeTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli

    paragraph = 'Редактор сверяет факты, сохраняет выводы и проверяет полезность каждого раздела.'
    headings = ['Проверка', 'Документы', 'Доказательства', 'Выводы', 'Действия']

    def publication(self, kind, title, addition=''):
        paragraphs = [self.paragraph] * 11
        if addition:
            paragraphs.append(addition)
        if kind == 'md':
            return ('Title: Отдельные слова для поискового заголовка\n'
                    'Description: Отдельное описание публикации для выдачи\n'
                    f'# {title}\n\n' + '\n\n'.join(paragraphs) + '[^source]\n\n' +
                    '\n\n'.join('#' * level + ' ' + heading
                                 for level, heading in enumerate(self.headings, 2)) +
                    '\n\n```text\nСлова примера кода не дополняют основной текст.\n```\n'
                    '## Источники\n[^source]: Описание отдельного первичного документа.\n'
                    '    Продолжение библиографической сноски.\n')
        # Visible HTML pre/code is a separate existing extraction gap; this
        # fixture only asserts the established exclusion of executable script.
        return ('<html><head><title>Отдельные слова для поискового заголовка</title>'
                '<meta name="description" content="Отдельное описание публикации для выдачи">'
                '</head><body><nav>Навигация по сайту</nav><article>'
                f'<h1>{title}</h1>' + ''.join(f'<p>{p}</p>' for p in paragraphs) +
                '<a role="doc-noteref" href="#source">1</a>' +
                ''.join(f'<h{level}>{heading}</h{level}>'
                        for level, heading in enumerate(self.headings, 2)) +
                '<script>const example = "Исполняемый код не основной текст";</script>'
                '</article><section role="doc-bibliography"><h2>Источники</h2>'
                '<p id="source">Описание отдельного первичного документа.</p>'
                '<p>Продолжение библиографической сноски.</p></section></body></html>')

    def test_h1_cannot_fill_body_minimum_but_internal_headings_count_in_both_formats(self):
        self.request.write_text('Основной текст 120–180 слов.', encoding='utf-8')
        for kind in ('md', 'html'):
            with self.subTest(format=kind):
                path = self.workspace / f'publication.{kind}'
                path.write_text(self.publication(kind, 'Семь слов заголовка вне объёма основного текста'), encoding='utf-8')
                before = path.read_bytes()
                result = self.cli('text-check', '--text', str(path), '--request', str(self.request))
                # Eleven ten-word paragraphs plus five H2–H6 headings.
                # Counting H1, metadata, references or the MD code would hide
                # this real shortfall; dropping inner headings would overstate it.
                self.assertEqual((result['body_metrics']['word_count'], result['shortfall']), (115, 5))
                self.assertEqual(path.read_bytes(), before)

    def test_baseline_delta_ignores_changed_h1_and_measures_only_added_body(self):
        for kind in ('md', 'html'):
            with self.subTest(format=kind):
                baseline = self.workspace / f'baseline.{kind}'
                candidate = self.workspace / f'candidate.{kind}'
                baseline.write_text(self.publication(kind, 'Проверка'), encoding='utf-8')
                candidate.write_text(self.publication(kind, 'Семь слов заголовка вне объёма основного текста',
                                                     'Добавлен новый вывод.'), encoding='utf-8')
                result = self.cli('text-check', '--text', str(candidate), '--baseline', str(baseline))
                self.assertEqual((result['baseline_body_metrics']['word_count'],
                                  result['body_metrics']['word_count'], result['body_word_delta']),
                                 (115, 118, 3))


if __name__ == '__main__':
    unittest.main()

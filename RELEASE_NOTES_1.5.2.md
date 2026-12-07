# SEOMEAT «Убийца Копирайтеров» 1.5.2

Дата: 26 августа 2026

## Главное

Финальная передача материала теперь всегда содержит короткий проверяемый
`reports/material-report.md` и его машинный источник
`reports/material-report.json`. Отчёт показывает выполненные шаги и проверки,
привязанный контекст, передачу writer-требований до генерации, фактический
объём и закрытие SEO-ТЗ.

Для каждой прошедшей отбор zonal lemma и каждой KEEP-фразы создаётся ровно одна
строка: что закрыто, каким способом, сколько найдено вхождений и где находится
первое подтверждение. В материале без SEO-ТЗ отчёт всё равно фиксирует объём и
честно показывает пустой список обязательных фраз/лемм.

## Автопоиск и смысловое закрытие

- Поиск работает по видимому Markdown-тексту и не засчитывает frontmatter,
  URL, HTML-комментарии, inline/fenced code и служебные reference definitions.
- Точные, регистронезависимые, непрерывные морфологические и ограниченные
  словоформные совпадения различаются явно.
- Для каждого вхождения сохраняются координаты, строки, H2-раздел, фрагмент и
  полный счётчик непересекающихся совпадений.
- Повторяющиеся токены сохраняют кратность; удалённые друг от друга слова не
  собираются в ложное совпадение через весь абзац.
- Zonal lemmas остаются детерминированным hard gate.
- Для recommended/thematic phrases lexical match остаётся диагностикой.
  Semantic-only `COVERED` требует реального видимого quote/span из финального
  текста; target block или декларация ревьюера без позиции не проходят.

## Финальный evidence gate

- Completion report привязан к точным SHA-256 принятого текста, writer-ready
  pack, final reconciliation и явным требованиям объёма.
- Final-quality-check создаёт неизменяемый снимок completion bundle и повторно
  пересобирает отчёт из принятого текста; пропуск, устаревший файл или подмена
  блокируют финальный pass.
- Для `release_ready` completion evidence входит в проверяемый recovery ZIP.
  Для обычного `review_ready` durable receipts по-прежнему не нужны.
- Человекочитаемый Markdown связан с JSON по SHA-256 и проверяется повторно.
- Проверок смысловых повторов по-прежнему ровно две: структура и финал.
  Дополнительный агент для отчёта не создаётся.

## CLI

Добавлена команда `tz-completion-report`. Она сохраняет JSON и Markdown, а в
stdout возвращает только компактный receipt.

```bash
python -m super_uk_content tz-completion-report \
  --text final.md \
  --writer-pack writer-ready-semantic-pack.json \
  --reconciliation final-semantic-reconciliation.json \
  --output tz-completion-report.json
```

## Проверки

- Отдельный suite completion report: **13/13 PASS**.
- Отдельный suite автопоиска и локаций: **12/12 PASS**.
- Отдельный suite итогового material report: **3/3 PASS**.
- Canonical runtime: **188 PASS**, 1 capability-aware symlink test пропущен
  средой (**189 total**).
- Router integration: **43/43 PASS**.

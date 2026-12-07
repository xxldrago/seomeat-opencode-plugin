# Проверка смысловых повторов внутри материала

У каждого материала всегда ровно две обязательные проверки:

1. итоговый blueprint до написания;
2. финальный текст после единого редакторского и семантического прохода.

Семантическая архитектура, первый draft, состояние до редактуры и состояние
после редактуры не создают отдельных отчётов. Локальная редактура может убрать
очевидный повтор, но не является ещё одним gate.

Обе проверки выполняет отдельный host-сабагент в свежем контексте с ролью
`semantic_redundancy_reviewer`. Автор, редактор и основной оркестратор не
подменяют reviewer. На финальном gate этот же независимый execution является
финальным checker: он возвращает один согласованный результат с redundancy
report и полной приёмкой материала. Последовательный запуск ещё одного
post-writer reviewer запрещён. Если отдельный контекст недоступен,
соответствующая из двух проверок остаётся `BLOCKED`.

## Единицы сравнения

Для blueprint единицами служат утверждённые крупные блоки с `reader_job`,
`main_claim` и `new_information`.

Для финального Markdown единица включает `H2` и всё содержимое до следующего
`H2`, включая H3–H6, абзацы, списки и таблицы. Содержательное введение до
первого H2 может быть отдельной единицей `intro`.

Для настоящего короткого текста без H2 весь документ является одной единицей
`single_major_unit`. Blueprint при этом тоже может состоять из одного блока.
Обе обязательные проверки остаются, но полный набор пар пуст: `1 × 0 / 2 = 0`.
Runtime и независимый reviewer подтверждают единицу и пустой pair inventory;
искусственные секции и дополнительные проверки не создаются.

Runtime строит все неупорядоченные пары. Для `n` единиц ожидается строго
`n × (n − 1) / 2` пар. В отчёте не может быть пропущенных, лишних или
повторных пар. Embedding similarity остаётся диагностикой и не сокращает
инвентарь.

## Классы решений

| Класс | Решение |
|---|---|
| `harmful_duplicate` | Один смысл пересказан, блоки нужно объединить или развести |
| `partial_overlap` | Существенная часть совпадает, нужен ремонт |
| `useful_progression` | Второй блок добавляет новый механизм, пример или доказательство |
| `allowed_recap` | Краткое намеренное резюме, разрешённое blueprint |
| `distinct` | Разные reader jobs и содержательные тезисы |
| `contradiction` | Утверждения конфликтуют |

`harmful_duplicate`, `partial_overlap` и `contradiction` блокируют кандидат.
`allowed_recap` требует заранее записанного основания, а
`useful_progression` требует явного semantic delta.

## Runtime

Blueprint:

```bash
python scripts/super_uk_content_cli.py semantic-redundancy-prepare \
  --phase blueprint \
  --producer-run-id writer-run-id \
  --units content-blueprint.json \
  --output structure-redundancy-task.json
```

Финальный текст:

```bash
python scripts/super_uk_content_cli.py semantic-redundancy-prepare \
  --phase final \
  --producer-run-id final-content-producer-run-id \
  --text final.md \
  --output final-redundancy-task.json
```

Отдельный сабагент получает полный кандидат, все units и все required pairs.
Он возвращает ровно одно judgment для каждой пары с независимым
`reviewer_run_id`, `fresh_context: true` и привязкой к candidate SHA.

```bash
python scripts/super_uk_content_cli.py semantic-redundancy-verify \
  --task redundancy-task.json \
  --review independent-review.json \
  --output semantic-redundancy-report.json
```

Если одна из двух проверок нашла блокер, исправляется соответствующий
blueprint или финальный текст и повторяется тот же gate на новом SHA. Текст
возвращается тому же `edit-content`, а финальный verifier его не переписывает.
Это повторное исполнение проверки, а не третий этап пайплайна.

## Финальная приёмка

`verify-semantic-output` отвечает только за coverage, reconciliation и
`tz_completion_report`; он не создаёт и не принимает final redundancy report.
Один execution `final-quality-check` создаёт
`final_semantic_redundancy_report`, выносит общий verdict и вместе с актуальным
`structure_semantic_redundancy_report` передаёт оба файла runtime. Runtime
заново строит units и пары, проверяет hashes, независимость reviewer и
отсутствие блокирующих классов.

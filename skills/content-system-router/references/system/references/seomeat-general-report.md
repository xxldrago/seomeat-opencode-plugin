# SEOMeat general-report compact

`general_report_compact` — поддерживаемый пониженный формат входного SEO-ТЗ.
Он содержит запросы, зоны `A/H/TXT/UI/H1/T`, тематические фразы, `Сим.*` и
конкурентов. Формат можно использовать в обоих режимах, но при недостаточной
конкурентной базе решение должно запросить точечное дополнение, а не придумать
ориентир.

## Правила импорта

- Обрабатываются все непустые физические строки, включая строки после
  десятой.
- Многострочная или составная ячейка раскладывается на атомы; ни один атом не
  теряется.
- Contract v2 сохраняет физическую строку один раз в `*.rows.jsonl`; минимальный
  atom в `*.items.jsonl` хранит стабильные `item_id`, `source_row_id`, sheet,
  row, column, line, source order, тип и нормализованное значение без копии
  row-level raw payload.
- Одинаковый терм в разных зонах остаётся разными items.
- Одинаковые URL, строки и фразы не схлопываются.
- Малый manifest связывает оба ledger по безопасному относительному пути,
  SHA-256, размеру и числу записей. Runtime сверяет manifest, ledger,
  исходный workbook и вычисленный disposition; `inventory_is_truncated`
  всегда `false`.
- Пустые и повторные headers получают стабильную физическую column identity;
  заполненная ячейка с неизвестной ролью становится явным blocker, а не
  исчезает.
- Идентификаторы распознаются как по `ID задачи`, так и по заголовкам номера
  ТЗ (`Номер ТЗ`, `№ ТЗ`, `ТЗ №`, `TZ number`, `Brief ID` и безопасным
  пунктуационным вариантам). Числовые значения переводятся в текст без
  хвоста `.0`, а текстовые номера вроде `007` сохраняют ведущие нули.
- Десятичная запятая в zone directive, например `TXT:+1,5`, разбирается как
  `1.5`, а не как отдельные фрагменты.

Raw workbook, ledgers и hydrated intake являются входом кода, но не модели.
Query и architecture agents получают только hash-bound stage projections без
raw rows/payloads. Writer получает schema-v2 pack с zonal lemmas, zone
directives и только fitness-approved KEEP phrases.

## Политика тематических фраз

Raw `thematic_phrase` сохраняется дословно с `item_id`, source location,
порядком и hash как semantic seed/provenance. Это не exact-match требование и
не готовая языковая конструкция. Runtime сначала закрывает точные дубли,
известный явный шум и service metadata, затем передаёт semantic owner только
остаточный hash-bound shortlist с полным task/cluster context для первичного
отбора. Owner восстанавливает semantic concept и только затем даёт verdict.
Независимый reviewer запускается только при наличии первичных `REVIEW` и
получает только эти спорные строки. Первичные `KEEP` и `REJECT` заморожены;
нерелевантные строки отбрасываются без повторной проверки всего ядра.
Empty/symbol-only остаётся hard `REJECT`, а финал duplicate совпадает с
canonical. Падеж, морфология, согласование, грамматическая форма, порядок слов
и синтаксическая незавершённость исходной строки не являются причинами
`REVIEW` или `REJECT`. Ad-hoc review без context/hash binding не может
маршрутизировать или исключать item.

Semantic Design v3, blueprint, writer, единый editorial executor и read-only checker могут
склонять и переставлять слова, добавлять служебные слова, естественно
интегрировать фрагмент в предложение и перефразировать его. Обязательны
сохранность semantic concept и проверяемая связь `item_id → block/span → source
provenance`. Exact/ordered/morphology phrase match служит только диагностикой;
детерминированное покрытие `zonal_lemma` даёт evidence для порогового gate из
`semantic-optimization.md`, а не отдельный blocker на каждую строку.

## Числовая семантика

Для всех числовых delta действует формула:

```text
competitor_average − our_page
```

| Delta | Интерпретация |
|---|---|
| `> 0` | На нашей странице дефицит относительно среднего ориентира |
| `= 0` | Значение близко к ориентиру |
| `< 0` | Наша страница превышает среднее; в этой зоне нужно сократить или убрать лишние вхождения |

Отрицательное значение нельзя превращать в команду «добавить» и нельзя
оставлять как повод запросить решение пользователя. Runtime передаёт writer
действие `reduce_or_remove`: сократить либо убрать лишние вхождения именно в
указанной зоне, сохранив смысл и полезность текста.

## После normalized intake

Compact import создаёт доказательный ledger требований, а не готовую
архитектуру. Query model получает `semantic_query_projection`, architecture
model — `semantic_architecture_projection`, а затем агент строит Semantic
Design v3 с semantic concept, disposition, target blocks, владельцами тем и
coverage contract. Blueprint, writer и final semantic check получают только
 `writer_ready_semantic_pack`: сначала только phrases с verdict KEEP, затем
остаточные TXT/H zonal lemmas с importance строго выше 40. Леммы, буквально
входящие в KEEP-фразы после trimming и нормализации пунктуации/регистра,
закрываются этими фразами и отдельно в writer gate не входят.

Query set, построенный до fitness, является provisional. Перед architecture
runtime оставляет в `source_item_ids` только final KEEP/model-owned items и
удаляет query rows без разрешённых IDs или непустого текста/intent. Поэтому
design и writer-ready queries/aspects не могут заново протащить REVIEW/REJECT.

`check-coverage` принимает writer-ready pack или его coverage contract: zonal
lemmas проверяет детерминированно, а recommended/thematic phrases закрывает,
когда все значимые нормализованные леммы с учётом кратности находятся в одном
предложении. Только остаток уходит на независимую проверку semantic concept.
Передача необработанного manifest,
hydrated intake или ledger модели блокируется. Финальное закрытие всех строк
строится кодом через item-ID join, а модель получает только unresolved
exceptions. Если источник содержит importance, runtime сохраняет его на шкале
0–100. Без importance действуют fallback-пороги 80% для лемм, 70% для фраз и
50% по плотности. Для зонального анализа fallback не превращает строки без
importance в writer gate: они остаются архитектурным контекстом. Все
не-TXT/H леммы и директивы также остаются в provenance и игнорируются writer и
checker.

В `simple` недостающие сведения закрываются минимальным targeted research. Если
их недостаточно для надёжного решения, система предлагает `standard` или
запрашивает конкретный supplemental input. Hard gates при этом не меняются.

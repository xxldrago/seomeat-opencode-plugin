# SEOMeat task-report extended

`task_report_extended` — основной и предпочтительный формат SEOMeat, когда
доступны оба экспорта. Он даёт более полную конкурентную и зональную основу,
но всё равно проходит atom-level inventory, reconciliation и Semantic Design.

## Назначение листов

| Лист | Использование |
|---|---|
| `Конкуренты` | Полный SERP-пул; строки с `is_user_page=1` исключаются из конкурентных расчётов, но сохраняются в inventory |
| `Блиц оценка` | Реально проанализированная выборка и основной источник `symbols`; объём взвешивается по `strength`, TOP-3 рассматривается отдельно |
| `Зональный анализ` | Термы, важность, покрытие, signed delta и рекомендации по зонам |
| `Средние объемы` | Мягкие ориентиры по словам и символам, не абсолютная команда |
| `Рекомендованные фразы` | `final_score` и `doc_df`; raw phrase хранится как semantic seed/provenance, а не как обязательная форма для вставки |
| `Аспектные кластеры` | Игнорируется для стратегии; каждая строка остаётся `ignored_sheet_row` с причиной |
| `Сравнение оптимизации` | Только advisory; не создаёт абсолютных целей |

## Полнота и происхождение

Contract v2 разделяет доказательный источник и рабочие представления. Малый
JSON manifest хранит сведения о workbook, format detection, итоговые счётчики,
reconciliation и descriptors двух sidecar ledger. `*.rows.jsonl` сохраняет
каждый непустой физический ряд ровно один раз с листом, номером строки,
порядком и исходными значениями. `*.items.jsonl` хранит минимальные атомы со
стабильным `item_id`, `source_row_id`, cell/line provenance, типом и
нормализованным значением. Он не повторяет row-level `raw_value` или
`raw_record`.

Составные ячейки раскладываются на отдельные атомы. Одинаковые URL и термы не
дедуплицируются, потому что их физический и зональный контекст может
отличаться. Производный disposition вычисляется детерминированно; его полная
копия не хранится третьим массивом в manifest.

Reconciliation обязана доказать:

- все непустые non-header rows классифицированы;
- все source rows и semantic items присутствуют в заявленных JSONL ledger;
- каждый item ссылается на существующий `source_row_id` и получает
  детерминированный disposition;
- ignored и advisory rows сохранены с объяснением;
- inventory counts согласованы;
- `inventory_is_truncated: false`.

До чтения runtime проверяет закрытую форму manifest, безопасные относительные
пути, SHA-256, byte size, record count и полную сверку ledger. Run Pack обязан
снимковать manifest вместе с обоими sidecar; один manifest без связанных bytes
не является source evidence.

## Граница model context

Raw workbook, rows ledger, items ledger и hydrated compatibility view не
передаются агентам. Query design получает только
compact `semantic_query_projection` v2, а architecture — только
`semantic_architecture_projection`. Обе проекции строятся кодом, связаны с
manifest hash, не содержат raw rows/payloads и имеют полную disposition summary.

Query projection не разворачивает каждую зональную директиву в отдельную
модельную строку: все фразы сохраняются, только уникальные TXT/H леммы с
importance >40 получают компактные zone targets, остальные items закрываются
count/hash reconciliation.

Blueprint и writer получают schema-v2 `writer_ready_semantic_pack`: zonal
lemmas, zone directives, только KEEP recommended/thematic phrases, concepts,
ownership, coverage, strategy, aspects, queries, volume guidance и provenance.
REVIEW и REJECT в pack запрещены. Финальная сверка выполняет полный
детерминированный join по `item_id`; модели разрешено показать только
unresolved exceptions.

Знаки в рекомендациях зон обрабатываются отдельно для каждой зоны. `TXT:-15`
означает сократить или убрать лишние вхождения в основном тексте, а `UI:+3` —
добавить три вхождения в интерфейсных элементах. Эти действия могут стоять в
одной строке и не противоречат друг другу. Общий отрицательный `delta` строки
не означает удаление леммы из всех зон и не блокирует пайплайн вопросом к
пользователю.

Query set, построенный до fitness, является provisional. Перед architecture
runtime оставляет в `source_item_ids` только final KEEP/model-owned items и
удаляет query rows без разрешённых IDs или непустого текста/intent. Поэтому
design и writer-ready queries/aspects не могут заново протащить REVIEW/REJECT.

## Строгий финальный semantic gate

Для `task_report_extended` финальный coverage-файл не может быть
просто передан из предыдущего шага. `semantic-reconcile` открывает
точные bytes принимаемого текста, заново считает lexical и
morphology matches, counts и locations и обязан сохранить их по
`--rebuilt-coverage-output`. Поля independent semantic review из
входного coverage report могут быть перенесены, но не могут
подменить эти машинные доказательства. Final reconciliation ссылается
именно на rebuilt coverage и SHA-256 финального текста.

После этого `tz-completion-report` получает вместе normalized
Contract v2 intake, Semantic Design, writer-ready pack, rebuilt coverage report
и final reconciliation. Если не передан хотя бы один из этих
пяти артефактов, их hashes или content binding не сходятся, отчёт
блокируется. Так source inventory, design decisions, writer scope,
фактическая реализация и итоговое закрытие остаются одной
неизменяемой lineage. Это детерминированная финальная сверка,
а не автоматический host-level `produce`.

## Политика raw phrase

Каждая `recommended_phrase` сохраняется дословно вместе с `item_id`, sheet,
row, column/line, source order и hash только для reconciliation и provenance.
Эта исходная строка не является шаблоном финального предложения. Runtime
детерминированно закрывает точные дубли, известный явный шум и service
metadata. Semantic owner получает остаточный shortlist с полным hash-bound
task/cluster context, сначала восстанавливает semantic concept и выполняет
первичный отбор. Затем runtime считает `REVIEW + REJECT` по всем исходным
recommended/thematic phrases; duplicate copies наследуют canonical primary
verdict. Независимый reviewer получает hash-bound первичный результат и только
строки с primary `REVIEW`, если они есть. Первичные `KEEP` и `REJECT`, включая
deterministic rejects и duplicate copies, повторно не оцениваются. Reviewer
закрывает спорную строку в `KEEP` или `REJECT`; второй вариант не возвращает
ядро на переделку. Empty/symbol-only остаётся hard `REJECT`, а финал duplicate
совпадает с canonical. Морфология, падеж, согласование, грамматическая неестественность,
исходный порядок слов и синтаксическая незавершённость не являются критериями
`REVIEW` или `REJECT`. Ad-hoc review без полного context binding не может
менять маршрут или исключать строки.

В Semantic Design v3 и downstream-этапах разрешено склонять и переставлять
слова, добавлять служебные слова, синтаксически интегрировать и перефразировать
идею. Runtime закрывает phrase item при наличии всех значимых нормализованных
лемм в одном предложении независимо от форм, порядка и расстояния; модель
проверяет только остаток по связи `item_id → block/span → source provenance`.
Для `zonal_lemma` детерминированная морфологическая
проверка остаётся обязательным evidence, а итоговый gate считается по группам
важности из `semantic-optimization.md`, а не отдельно по каждой строке.

## Несколько XLSX

`import-tz` принимает повторяющийся `--xlsx` и обязательный `--output` для
manifest. Рядом с ним автоматически создаются `*.rows.jsonl` и
`*.items.jsonl`. При одновременной передаче
extended и compact основной книгой выбирается task-report, а единственный
general-report записывается как supplemental source. Он не смешивается с
primary inventory: для него сохраняются отдельные summary, reconciliation и
content-binding SHA-256, а строки и items остаются source-bound. `verify-tz`
заново определяет формат, парсит книги и сверяет ledger bytes. Отсутствие,
замена, дубликат или лишний не объявленный workbook, manifest либо sidecar
блокирует контракт; больше одного файла каждого формата не принимается.

## Объём и семантика

Weighted volume остаётся ориентиром, а не механической длиной текста. TOP-3,
`strength`, пользовательская страница и проанализированная выборка учитываются
явно. Финальное решение принимает Semantic Design v3: каждое требование
получает semantic concept, действие, target blocks и критерий проверки. Для
рекомендованных фраз проверяется смысловое покрытие и provenance, а
морфологический detector используется только как подсказка. Сначала выбираются
фразы, затем буквальным trimmed contiguous-token пересечением закрываются
входящие в них леммы. Детерминированный gate остаётся только для остаточных
TXT/H zonal lemmas с importance строго выше 40, которые Semantic Design
назначил `implement` или `covered_existing` и включил в coverage contract.
Runtime сохраняет
importance 0–100, оставляет остальные зоны для архитектуры и применяет правила
`semantic-optimization.md` до написания и в финальном отчёте.

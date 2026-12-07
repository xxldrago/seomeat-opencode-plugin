# Batch, Series Pack и portfolio gate

Batch и серия решают разные задачи. Batch организует независимые ТЗ по волнам;
Series Pack управляет одной общей структурой, общей фактической базой,
разрешённым reuse и разделением смысловых территорий связанных материалов.

## Типы связанной работы

| Тип | Связь материалов | Обязательная защита |
|---|---|---|
| Batch | Только общая очередь/бюджет; задачи независимы | Отдельные Run Packs, contexts, writer/checker roles и provenance |
| `thematic` series | Общая структура и fact core, разные тексты и смысловые территории | Одинаковые block types/order, уникальные heading wording/reader job/angle и полная final matrix |
| `commercial` series | Общая структура, бизнес-контекст и допустимый reuse | Уникальный смысл текста и доказанный scope цены, срока, гарантии и CTA |
| `portfolio` | Разные площадки, форматы или аудитории | Отдельные angles и независимый portfolio review |

## Состав Series Pack

На уровне серии фиксируются:

- `series_id` и `series_type`;
- один `shared_structure` с последовательностью `block_id`, `block_type`,
  `purpose` и heading level;
- полный `approved_structure_sha256` и отдельный
  `approved_structure_approval_sha256` для изменений, требующих согласования;
- подтверждённый `fact_core`;
- явный `reuse_policy` для фактов, формулировок и структуры;
- глобальный реестр `canonical_owners`.

Каждое значение `canonical_owners` обязано быть `items[].id` этой же серии.
Внешнюю смысловую территорию не добавляют в этот реестр под выдуманным ID:
её фиксируют в `excluded_sibling_scopes`, а целевую внутреннюю ссылку планируют
в тексте отдельно. Иначе portfolio gate не сможет отличить ошибку плана от
редакторской ошибки текста.

Каждый item содержит как минимум:

- уникальный `id`, `page_type`, title и при наличии уникальный `target_url`;
- `intent`, `reader_job` и `angle`;
- `heading_plan`, который привязывает уникальную формулировку к каждому
  общему `block_id`;
- `query_cluster` и `semantic_owners`;
- `excluded_sibling_scopes`;
- при необходимости audience, offer, CTA и competitor mix;
- `canonical_owner`, если территория делегирована другому item;
- уникальный `producer_run_id` до финального portfolio review.

Одинаковые типы, порядок и уровни блоков обязательны и ожидаемы. Item не
создаёт свои `blocks`, `block_types`, `structure` или `page_structure` ради
формальной уникальности. Совпадение каркаса не считается межстраничным дублем.
Различаться должны смысл текста, reader job, query cluster, angle, title и
формулировки заголовков, а не набор типов блоков.

Если пользователь явно задал одинаковые заголовки, сохраните их:
`reuse_policy.headings: shared_by_request` и `heading_request_ref` со ссылкой
на сохранённый запрос. По умолчанию остаётся `unique_per_item`. Исключение
относится к заголовкам принятого плана; оно не разрешает дублирование текста,
смысловой задачи или пропуск независимого попарного ревью.

Явный диапазон объёма относится к каждому item отдельно. Суммарный объём
портфеля не может заменить проверку minimum/maximum каждой страницы.

Точные цены, сроки и гарантии не входят в неразмеченный `fact_core`.
`business_claims` связывает каждое утверждение с item IDs и evidence refs.
Series-wide значение допустимо только с отдельным scope evidence. Общий
`fact_core` проверяется один раз в shared structure report и исключается из
cross-page duplicate scoring, чтобы разрешённый общий факт не давал ложный
сигнал копирования.

## Две физические проверки на всю серию

1. `series-structure-check` создаёт один `series_structure_report` до writing.
2. `series-check` создаёт один `series_final_portfolio_report` после готовности
   всех текстов. В одном отчёте перечисляются и проверяются все unordered H2
   pairs внутри каждой страницы и все unordered page pairs между страницами.

Member Run Packs имеют `local_report_count: 0` и переиспользуют refs/hashes
этих двух общих отчётов. Топология `2N+2` запрещена.

Для второго отчёта используется только managed-последовательность
`series-review-prepare` -> прямой fresh reviewer по возвращённому контракту ->
`series-review-submit` -> `series-finalize`. При детерминированных блокерах
reviewer не запускается, а `series-finalize` записывает repair attempt.
Финальный QC вызывает `series-final-quality-finalize`, повторно проверяет и
переиспользует этот же portfolio report. Generic `final-review-prepare` и
второй independent content reviewer для серии запрещены.

## Атомарное состояние и согласование

`series-state-commit` сначала создаёт неизменяемую ревизию с Series Pack,
`SHARED_STRUCTURE.md` и binding каждого Run Pack, затем одним атомарным
`current.json` переключает читателей на всю ревизию. Частично записанный набор
не становится текущим.

После commit шаг `plan-content-series` записывает только точный Series Pack из
этой текущей ревизии, включая `producer_run_id` каждого item. Writer и final
portfolio review используют hash-bound атомарный snapshot, а не более поздний
незафиксированный черновик.

Повторное согласование структуры требуется только при изменении intent,
promise, CTA или major structure — block IDs/types/order/levels. Редакционная
правка purpose или heading wording обновляет human structure, но сама по себе
не открывает согласование заново.

Target state не угадывается. Existing state, локальный текущий текст или
snapshot являются основанием для `update`; доказанный new state — для
`create`; unknown без явного operation блокирует routing.

## Batch lifecycle

`batch-plan`:

1. Проверяет уникальность task IDs и source provenance.
2. Строит маршрут и бюджетную оценку каждого материала.
3. Выбирает effective workers как минимум task count, platform capacity,
   user limit и budget worker limit.
4. Формирует волны с initial и maximum step-execution estimates.
5. При `hard_limit` блокирует превышение total или parallel budget; при
   `advisory` сохраняет предупреждение.

`batch-init` создаёт физический Run Pack на задачу. `batch-status` собирает
dashboard и resume points. Сам runtime workers не запускает.

## Полное попарное сравнение

После финализации текстов проверяются все `n × (n−1) / 2` межстраничные пары,
а также все `h × (h−1) / 2` пары H2 внутри каждой страницы, без выборки.
Для каждой пары сравниваются:

- title;
- intro;
- headings;
- CTA;
- полный текст;
- query clusters;
- semantic owners;
- reader job;
- angle;
- intent;
- target URL;
- excluded sibling scopes и canonical owner claims.

Текст нормализуется морфологически, а сходство считается по токенам и
n-граммам в зависимости от поверхности. Final portfolio candidate содержит
хеш каждого финального текста, полный within-page и cross-page inventory и
mapping item → producer identity. Любое изменение контента меняет
`final_portfolio_candidate_sha256`, поэтому старый review нельзя
переиспользовать.

## Независимый portfolio review

Детерминированно чистая матрица имеет статус `needs_independent_review`, пока
не передан checker result. Review обязан:

- быть связан с точным `final_portfolio_candidate_sha256`;
- дать pair-specific judgment для каждой within-page и cross-page пары;
- не использовать общий fallback наподобие «всё остальное KEEP»;
- перечислить все `reviewed_item_ids` без пропусков и дублей;
- перечислить полный набор `producer_run_ids`;
- использовать отдельный `checker_run_id`, не совпадающий ни с одним
  producer;
- подтвердить `independent: true`;
- вернуть `agent_verdict: pass` и пустой `unresolved_blockers`.

Review не требует менять типы блоков или общую структуру для снижения
сходства. Ремонтирует он только совпавшие смысловые территории, тексты,
reader jobs, query clusters, angles и формулировки заголовков.

Только сочетание чистого полного inventory и принятого независимого review
даёт серии runtime `pass`. Поля `status`, `final_status` и `completed` в Series
Pack запрещены. Этот же checker execution выносит полную финальную приёмку
серии; отдельный последовательный content reviewer после portfolio review не
запускается. Правило одинаково для `standard` и `simple`.

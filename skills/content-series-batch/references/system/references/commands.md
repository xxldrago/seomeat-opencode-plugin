# CLI и пользовательские команды

Естественный русский язык — основной агентный интерфейс. Slash-команды
работают как короткие алиасы навыков, а Python CLI материализует, проверяет и
связывает файловые артефакты. Если режим не указан, используется `standard`;
`simple` включается только явно. Независимый `context_scope` по умолчанию
равен `auto` и разрешается в `project` или `standalone` до построения маршрута.

CLI можно вызывать как `super-uk-content` после установки пакета или как
`python -m super_uk_content` из исходной поставки. Ниже используется второй
вариант.

Аргументы с именами `--request`, `--profile`, `--contract`, `--design`,
`--constraints`, `--pack`, `--input`, `--environment`, `--new-value` и
подобные указывают на JSON/YAML-файлы; это не inline JSON. `--text` и
`--content` указывают на текстовые файлы, `--output` — на создаваемый JSON или
целевой asset. Исключения с обычным строковым значением явно показаны в
`--help`, например `--name`, `--step`, `--actor`, `--verdict` и
`--changed-component`.

Команды с объёмом O(N) не печатают полный артефакт в stdout. Для них
`--output` обязателен, а stdout содержит только компактный receipt с путём,
SHA-256, размером и доступными счётчиками. Это граница безопасности контекста,
а не рекомендация по удобству. Единственное намеренное исключение —
`text-handoff`: она один раз загружает полный итоговый или последний записанный
текст в host-контекст, чтобы агент действительно выдал его пользователю.

## Проект и маршрут

| Команда | Обязательные аргументы | Назначение |
|---|---|---|
| `init-project` | `--root`, `--name` | Создать пустой Project Pack; `--language` по умолчанию `ru` |
| `migrate-project` | `--root` | Идемпотентно обновить manifest-valid Project Pack 1.0/dev1 до текущего формата; `--storage-scope` задаёт безопасный fallback |
| `brief-save` | `--root`, `--brief`, `--expected-revision`, `--source-ref` | Сохранить одну следующую ревизию после логического блока ответов, перед паузой или сменой задачи |
| `project-status` | `--root` | Загрузить Project Pack и проверить manifest; по умолчанию вернуть компактный статус без полного brief/knowledge inventory; `--verbose` показывает полный pack, `--output` сохраняет JSON в файл |
| `project-diagnose` | `--root` | Без записи сверить manifest, каждый managed-файл, профили и перекрёстные связи; вернуть точную классификацию `healthy|repairable|blocked` |
| `project-repair` | `--root`, `--expected-manifest-sha256` | По умолчанию сделать только dry-run безопасного reseal; `--apply` применяет проверенный план под lock/CAS с внешней резервной копией, а `--allow-inventory-changes` требует осознанно разрешить отличающиеся байты |
| `onboarding-status` | `--root` | Показать честное состояние онбординга, оставшиеся группы вопросов и blocking unknown |
| `onboarding-checkpoint` | `--root`, `--update`, `--expected-revision`, `--source-ref` | Атомарно сохранить блок ответов онбординга со статусами confirmed/inferred/unknown |
| `knowledge-index` | `--root`, `--sources` | Снять snapshot явно перечисленных источников знаний, записать scope, provenance и checksums |
| `knowledge-retrieve` | `--root` и `--query` или `--request` | Собрать ограниченный retrieval-контекст; `personal` включается только явным scope |
| `plan` | `--request` | Создать hash-bound context resolution и route plan; `--root` вместе с `--material-id` создаёт Run Pack только для решения `ready`; `--output` сохраняет JSON |
| `advance-until-model` | `--run-root` | Выполнить runtime-owned переходы и остановиться на следующем model/host/input boundary |
| `run-step` | `--run-root`, `--step` | Открыть контракт отдельного route или ad-hoc шага без изменения статуса всего маршрута |
| `telemetry-record` | `--run-root`, `--event` | Записать фактические время, модель, токены/cache, контекст, сабагентов и retry; неизвестные значения остаются unavailable |
| `telemetry-report` | `--run-root` | Получить сводку фактической host-телеметрии по этапам |
| `term-lock-build` | `--content`, `--requirements` | Зафиксировать уже закрытые в текущем тексте семантические items перед дооптимизацией |
| `term-lock-check` | `--manifest`, `--content` | Запретить правку, которая удаляет ранее закрытый item |
| `incremental-recheck` | `--before`, `--after` | Вычислить изменённые H2-блоки и минимальный model-review scope |
| `validate-system` | нет | Проверить canonical core и, для bundled skill, всю активную установку; `--root` позволяет указать другой корень системы |
| `validate-installation` | `--skills-root` | По release manifest проверить все обязательные skill payloads, единую версию и verifier; `--system-root` переопределяет canonical core |

`init-project` создаёт Project Pack внутри существующего корня, сохраняя
посторонние файлы. `--project-id` задаёт стабильный ID, а `--storage-scope`
различает локальный общий корень, ChatGPT Project Sources и непроверенную
рабочую папку.

Повреждённый или legacy Project Pack не редактируют вручную. Сначала запускают
`project-diagnose`, затем `project-repair` без `--apply`. Применение разрешено
только с SHA-256 именно того manifest, чей diff просмотрен. Конфликт CAS,
глубокая ошибка профилей или неподтверждённое изменение inventory оставляют
Pack заблокированным; CLI не переводит такой запуск в standalone и не
показывает ложные production `can_continue_steps`.

Project Pack не является обязательным для каждого запроса. До route planning
resolver применяет следующие hard gates:

- `auto` + валидный `ready`/`draft` Pack → `project`; draft используется
  частично, уточняются только блокирующие пробелы;
- `auto` + отсутствующий Pack → `standalone`;
- `auto` + повреждённый Pack, неверный manifest или недоступный inventory →
  `blocked`;
- явный `project` без Pack → onboarding без fallback в `standalone`;
- явный `standalone` → найденный Pack игнорируется.

В автономный контур попадают bundled defaults и утверждённые
`context_files`/`style_files`: refs из текущего запроса либо Project Sources,
которые host явно перечислил как context, requirements или style guides.
Обычные inventory-файлы не подходят; Router не угадывает их назначение и не
сканирует workspace рекурсивно. `context_scope` не изменяет
`standard|simple`, семейный граф или обязательные quality gates.

`brief-save` принимает JSON/YAML update по схеме
`schemas/project-brief-update.schema.json`. Это write-through checkpoint:
списки из update заменяют прежние значения, `company` рекурсивно дополняется,
а source ref текущего ответа добавляется автоматически. Неверная
`--expected-revision` блокирует потерю более новой версии.

```bash
python -m super_uk_content brief-save \
  --root ./my-project \
  --brief brief-update.yaml \
  --expected-revision 2 \
  --source-ref chat:working-chat#turn-18
```

После команды агент возвращает и использует
`project-pack/PROJECT_BRIEF.md`; место не выбирается заново. Для ChatGPT
Project флаг `cross_chat_ready` становится true только после успешной записи
этого файла в Sources и проверки typed receipt доверенным verifier хост-
адаптера, связанным с `project_id`, `source_id` и текущим SHA-256. Общего CLI,
который мог бы превратить локальный JSON в такое доказательство, нет.
Текущая test-сборка не поставляет pinned verifier, поэтому для host storage
runtime сохраняет fail-closed `cross_chat_ready: false`; sandbox-, local- и
stale-ref проверку не проходят.

Пример:

```bash
python -m super_uk_content plan \
  --root ./my-project \
  --request request.yaml \
  --material-id material-001 \
  --output route-plan.json
```

`request.yaml` должен задавать `family: article|commercial|rating`,
`operation: create|update|series` и `topic`. Поля
`context_scope: auto|project|standalone`, `context_files`, `style_files`,
`mode: standard|simple`, `content_shape: longform|short|glossary|description`,
`source_tz`, `tz_format`, требования к опыту и
визуалам добавляются по задаче. `delivery_target` принимает `review_ready`
или `release_ready`; по умолчанию используется `review_ready`. `source_tz`
может указывать на исходный XLSX или на уже собранный и проверяемый Contract v2
JSON с двумя ledger-sidecar файлами. Без
`context_scope` используется `auto`, без `mode` — `standard`.
Для `operation: series` поле `series_id` можно не задавать: planner создаёт
портативный стабильный `series-<hash>`, указывает `series_id_origin` и передаёт
один ID всем членам. Явный корректный ID всегда имеет приоритет.

В первоначальном route plan незаданная visual-ветка имеет состояние
`deferred`: активен только `plan-content-visuals`, а production/QA шаги не
учитываются как active. После blueprint router создаёт hash-bound decision с
предыдущим `plan_sha256` и `blueprint_sha256` и переводит ветку в `required`,
`useful` или `not_applicable`. Явный запрос и `requires_visuals: true`
активируют её сразу.

## Batch

| Команда | Обязательные аргументы | Назначение |
|---|---|---|
| `batch-plan` | `--tasks`, `--platform-capacity` | Проверить задачи, вычислить effective workers, бюджет и волны |
| `batch-init` | `--root`, `--plan` | Создать или безопасно переиспользовать отдельные Run Packs |
| `batch-status` | `--root`, `--plan` | Собрать dashboard состояний, resume points и reflection |

Дополнительные ограничения `batch-plan`:

- `--user-max-workers` — верхний предел пользователя;
- `--budget-max-workers` — верхний предел workers по бюджету;
- `--budget` — JSON/YAML policy с `capacity_only`, `advisory` или
  `hard_limit`, а также лимитами total/parallel step executions;
- `--output` — путь итогового JSON.

`batch-plan` только планирует волны. Фактических workers запускает host
dispatcher.

## SEOMeat и семантика

| Команда | Обязательные аргументы | Назначение |
|---|---|---|
| `detect-tz` | `--xlsx` | Определить `task_report_extended`, `general_report_compact` или `recommended_phrases_semantic_only` |
| `import-tz` | один или несколько `--xlsx`, `--output` | Импортировать XLSX в Contract v2: manifest плюс связанные rows/items JSONL |
| `verify-tz` | `--contract`, один или несколько `--xlsx` | Повторно связать manifest, оба ledger и все исходные книги по hash/size/count |
| `validate-normalized-intake` | `--contract` | Проверить полноту и reconciliation Contract v1/v2; v2 загружается по manifest path |
| `tz-url-project` | `--intake`, `--output` | Создать URL-only проекцию кандидатов с dedupe, source binding, исключением пользовательской страницы и без raw rows; каждый URL имеет `needs_fetch_validation=true` и не считается разрешением на fetch |
| `tz-topic-bootstrap` | `--intake`, `--output` | Создать короткий неавторитетный topic bootstrap из task/query/phrase items; `--limit` по умолчанию 12 |
| `semantic-query-project` | `--intake`, `--task-context`, `--output` | Построить компактную hash-bound проекцию v2 для query design без raw rows/payloads: все фразы, только уникальные TXT/H леммы с importance >40, агрегированные зональные цели и hash/count-сводка остальных items |
| `semantic-query-prepare` | `--run-root`, `--output` | Подготовить query-проекцию из текущего Run Pack; без готового SEO-ТЗ создать request-bound bootstrap с пустым semantic inventory, не требуя будущий `semantic_fitness_source` |
| `semantic-fitness-prepare` | `--intake`, `--task-context`, `--run-root`, `--producer-run-id`, `--output` | Построить внутренний candidate inventory и детерминированно закрыть exact duplicates/явный шум/service rows; candidate остаётся runtime-файлом |
| `semantic-fitness-primary-project` | `--candidate`, `--output` | Материализовать hash-bound residual projection для первичного semantic owner; агент получает только этот файл, не candidate |
| `semantic-fitness-review-gate` | `--candidate`, `--primary-selection`, `--output` | Проверить полный primary selection и выдать компактный receipt: independent review нужен только при наличии первичных `REVIEW` |
| `semantic-fitness-independent-project` | `--candidate`, `--primary-selection`, `--output` | Только при required gate материализовать independent projection со спорными primary `REVIEW` и компактным whole-cluster context; `KEEP` и `REJECT` заморожены |
| `semantic-fitness-resolve` | `--candidate`, `--primary-selection`, `--output`; `--independent-review` только при required gate | Собрать Semantic Fitness Review v2 из полного primary selection и условного independent review, сохранив оба доказательных артефакта |
| `semantic-fitness-validate` | `--intake`, `--task-context`, `--run-root`, `--producer-run-id`, `--review`, `--output` | Повторно построить candidate, проверить resolved Semantic Fitness Review v2, вложенные artifacts, exact gate, полный итоговый `KEEP/REVIEW/REJECT`, hashes и reason codes |
| `semantic-fitness-complete` | `--intake`, `--task-context`, `--run-root`, `--producer-run-id`, `--primary-selection`, `--output` | Одной поверхностью заново собрать canonical candidate, открыть gate только для первичных `REVIEW`, разрешить и проверить итоговый review; если independent review нужен, сначала сохранить projection через `--independent-projection-output`, затем повторить с `--independent-review` |
| `semantic-fitness-run-prepare` | `--run-root` | Подготовить managed primary projection; для 120+ items вернуть закрытые fresh-subagent chunks вместо bulk-классификации родителем |
| `semantic-fitness-chunks-merge` | `--run-root`, `--review-kind primary|independent` | Проверить полное непересекающееся покрытие всех chunk-review и детерминированно собрать единый draft для managed finalizer |
| `semantic-fitness-finalize` | `--run-root`, `--primary-selection`; при открытом gate также `--independent-review` | Валидировать managed primary review, подготовить точечную перепроверку primary `REVIEW` или записать завершённый шаг |
| `semantic-architecture-project` | `--intake`, `--review`, `--query-set`, `--output` | Построить короткую проекцию architecture input; `--competitor-pack` добавляет только очищенную полезную сводку |
| `semantic-architecture-finalize` | `--run-root`, `--intake`, `--review`, `--projection`, `--draft`, `--output` | Развернуть компактный модельный список аспектов в полный Semantic Design v3: runtime сам связывает все source IDs, ownership, coverage, research units, task context и записанный fitness review |
| `validate-semantic-design` | `--intake`, `--design`, `--run-root` | Проверить Semantic Design v3 и связать embedded review с реально записанным PASSED `review-semantic-fitness` attempt в integrity-valid Run Pack |
| `semantic-writer-ready` | `--intake`, `--design`, `--run-root`, `--output`; на checker repair также `--strategy-exclusions` | Создать phrase-first pack: активные KEEP phrases, planning-only provenance exclusions, literal lemma intersections и только residual TXT/H lemmas с importance >40 |
| `semantic-strategy-review-prepare` | `--run-root`, `--candidate` | Зафиксировать exact writer-ready candidate, выделить компактную review projection, создать закрытый child-scaffold и вернуть обязательный прямой `spawn_agent` contract; родителю запрещено писать review |
| `semantic-strategy-review-submit` | `--run-root`, `--review` | Только из свежего checker-контекста нормализовать полный ordered review, проверить projection binding и записать hash-bound submission receipt без расхода попытки при protocol error |
| `semantic-strategy-finalize` | `--run-root`, `--candidate` | После child submission проверить неизменность candidate/review/validation, записать единственную strategy attempt и вернуть authoritative `next_action`; прямой `record-step` запрещён |
| `semantic-strategy-repair` | `--run-root`, `--output` | Из последнего принятого strategy review детерминированно собрать точный exclusion contract и выпустить изменённый writer-ready candidate без ручного JSON |
| `writer-policy-compile` | `--style`, `--language`, `--humanization`, `--author`, `--instructions`, `--output` | Собрать hash-bound writer bundle до blueprint и первого draft; language component несёт выбранный `punctuation_usage`, а гибкие инструкции и verbatim constraints разделяются |
| `semantic-redundancy-prepare` | `--phase blueprint|final`, `--producer-run-id`, `--text` или `--units`, `--output` | Выделить крупные блоки, механически создать все пары и подготовить один из двух разрешённых gates; draft/pre-edit/edited запрещены |
| `semantic-redundancy-verify` | `--task`, `--review`, `--output` | Проверить независимость, pair verdicts, repair lineage и hash-bound report; после ремонта добавить `--previous-report` |
| `semantic-output-run-prepare` | `--run-root`, `--candidate` | Для SEO-ТЗ проверить exact writer hash и canonical dependencies, закрыть подтверждённые лексические и морфологические вхождения с допустимой перестановкой лемм, переиспользовать неизменившиеся подтверждённые смыслы, сгруппировать эквивалентные концепты и построить fresh-subagent chunks только для остатка |
| `semantic-output-chunks-merge` | `--run-root` | Проверить identities, полный chunk inventory и точные locatable quotes для `COVERED`, затем присоединить `COVERED|MISSING` verdicts к submitted coverage; родитель не может писать chunk reviews |
| `semantic-finalize` | `--run-root`, `--candidate` | Без ТЗ собрать no-TZ report; с ТЗ после managed merge заново вычислить coverage из exact bytes, собрать reconciliation и TZ completion и записать ровно одну попытку |
| `check-coverage` | `--text`, `--requirements`, `--output` | Проверить residual TXT/H `zonal_lemma` как deterministic hard gate и дать диагностические lexical/morphology signals для approved phrases; phrase-covered lemmas повторно не проверять; `--language` по умолчанию `ru` |
| `semantic-reconcile` | `--intake`, `--design`, `--writer-pack`, `--coverage-report`, `--rebuilt-coverage-output`, `--text`, `--output` | Заново вычислить lexical/count/location evidence из точного финального текста, обязательно сохранить rebuilt coverage и детерминированно закрыть каждый source `item_id`; в model projection оставить только unresolved exceptions |
| `tz-completion-report` | `--text`, `--output`; для SEO-ТЗ обязательно вместе `--writer-pack`, `--reconciliation`, `--intake`, `--design`, `--coverage-report`; необязательные `--volume-requirements`, `--markdown-output`, `--language` | Повторно проверить точный финальный текст, полную semantic lineage, фактический объём и каждую прошедшую отбор фразу/лемму; сохранить JSON и компактный Markdown с автолокациями |

`--xlsx` у `import-tz` и `verify-tz` повторяется для каждой книги:

```bash
python -m super_uk_content import-tz \
  --xlsx primary.xlsx \
  --xlsx supplement.xlsx \
  --output seo-tz-contract.json
```

Рядом с manifest автоматически создаются
`seo-tz-contract.rows.jsonl` и `seo-tz-contract.items.jsonl`. Manifest хранит
для каждого ledger безопасный относительный путь, SHA-256, byte size и record
count. Raw строки находятся только в rows ledger; items ledger не повторяет
row-level `raw_value`/`raw_record`. При `verify-tz` runtime заново сверяет
manifest, sidecars и XLSX. Один скопированный manifest без sidecar невалиден.

Ни workbook, ни JSONL ledgers, ни hydrated compatibility view нельзя
передавать модели. Query и architecture получают отдельные проекции. Query
projection v2 не дублирует каждую зональную директиву отдельной модельной
строкой: для леммы сохраняется компактная сводка TXT/H-целей, а все
неиспользованные на этом этапе items закрываются count/hash reconciliation.
Полный lossless inventory остаётся в Contract v2 и доступен
детерминированному коду:

```bash
python -m super_uk_content semantic-query-project \
  --intake seo-tz-contract.json \
  --task-context task-context.yaml \
  --output semantic-query-projection.json

python -m super_uk_content semantic-architecture-project \
  --intake seo-tz-contract.json \
  --review semantic-fitness-review-v2.json \
  --query-set query-set.json \
  --competitor-pack competitor-semantic-pack.json \
  --output semantic-architecture-projection.json

python -m super_uk_content semantic-architecture-finalize \
  --run-root .super-uk/runs/material-id \
  --intake seo-tz-contract.json \
  --review semantic-fitness-review-v2.json \
  --projection semantic-architecture-projection.json \
  --draft semantic-architecture-draft.json \
  --output semantic-design.json
```

`--competitor-pack` во второй команде необязателен. Runtime удаляет raw rows и
payloads даже из переданной конкурентной сводки. Draft для финализатора
содержит только смысловые аспекты с `aspect_id`, `name`/`title`, `reader_job`,
`main_claim`, `new_information`, `research_question` и при необходимости
`query_ids`; модель не копирует ownership и сотни source IDs вручную.

До создания Run Pack route preflight обязан разрешить parser branch. Если
XLSX ещё нельзя прочитать и формат не следует из имени, request должен явно
задать `tz_format: task_report_extended|general_report_compact|recommended_phrases_semantic_only|zone_semantic_only`.
Если `source_tz` указывает на единственный Contract v2 JSON, XLSX parser-steps
не добавляются: detect проверяет manifest и sidecars, а normalize переиспользует
уже проверенный контракт. Повреждённый JSON, смешанный JSON/XLSX input и
несовпадение объявленного `tz_format` блокируются до вызова workbook parser.

`semantic-fitness-prepare` сохраняет все `recommended_phrase` и
`thematic_phrase` только во внутреннем candidate для reconciliation. Затем
`semantic-fitness-primary-project` материализует residual projection с
уникальными строками после deterministic closure. Semantic owner получает
только этот projection-файл, не candidate, raw intake или ledger. Это первичный
отбор, не independent review; его `reviewer_run_id` равен producer run, а
`independent` равен false.
`--task-context` указывает на material request или отдельный JSON/YAML с family,
operation, topic, primary intent, reader job, audience, target URL, source
context items и semantic cluster. Candidate и resolved Semantic Fitness Review
используют schema v2 и связываются с SHA-256 этого контекста. Точные дубли,
явный шум и service metadata не получают default KEEP, но входят в полный
primary-stage inventory:

```bash
python -m super_uk_content semantic-fitness-prepare \
  --intake seo-tz-contract.json \
  --task-context task-context.yaml \
  --run-root .super-uk/runs/material-id \
  --producer-run-id semantic-producer-1 \
  --output semantic-fitness-candidate.json

python -m super_uk_content semantic-fitness-primary-project \
  --candidate semantic-fitness-candidate.json \
  --output semantic-fitness-primary-projection.json

python -m super_uk_content semantic-fitness-review-gate \
  --candidate semantic-fitness-candidate.json \
  --primary-selection semantic-fitness-primary.json \
  --output semantic-fitness-gate.json

python -m super_uk_content semantic-fitness-resolve \
  --candidate semantic-fitness-candidate.json \
  --primary-selection semantic-fitness-primary.json \
  --output semantic-fitness-review-v2.json

python -m super_uk_content semantic-fitness-validate \
  --intake seo-tz-contract.json \
  --task-context task-context.yaml \
  --run-root .super-uk/runs/material-id \
  --producer-run-id semantic-producer-1 \
  --review semantic-fitness-review-v2.json \
  --output semantic-fitness-verdict.json
```

Gate проверяет, осталась ли после primary хотя бы одна строка `REVIEW`. При их
отсутствии receipt сообщает `independent_review_required: false`: host не
создаёт independent projection и не вызывает отдельного агента. Первичные
`KEEP` и `REJECT` заморожены и повторно не оцениваются.

На high path host после compact gate receipt вызывает
`semantic-fitness-independent-project` и только его output передаёт другому run
identity. В decision inventory входят только primary `REVIEW`; первичные
`KEEP`, `REJECT`, deterministic rejects и duplicate copies остаются закрытыми.
Для трезвой оценки projection содержит hash-bound компактный whole phrase
cluster с `item_id`, text, type и primary verdict; одних cluster IDs
недостаточно. Reviewer закрывает каждую спорную строку в `KEEP` или `REJECT`.
В этом случае
`semantic-fitness-resolve` вызывают с `--independent-review`:

```bash
python -m super_uk_content semantic-fitness-independent-project \
  --candidate semantic-fitness-candidate.json \
  --primary-selection semantic-fitness-primary.json \
  --output semantic-fitness-independent-projection.json

python -m super_uk_content semantic-fitness-resolve \
  --candidate semantic-fitness-candidate.json \
  --primary-selection semantic-fitness-primary.json \
  --independent-review semantic-fitness-independent-review.json \
  --output semantic-fitness-review-v2.json
```

Resolved artifact включает полный проверенный `primary_selection` и полный
`independent_review` на high path либо `null` на low path. Один объявленный SHA
без embedded/file-bound bytes недостаточен. Validator пересобирает полный
primary-stage inventory, заново вычисляет gate и сверяет итог. Только после
обязательного independent review unresolved final `REVIEW` блокирует Semantic
Design v3. Primary selector и условный reviewer восстанавливают concept из
полного task/cluster context и не судят морфологию, падеж, согласование,
грамматику, исходный порядок слов или синтаксическую завершённость raw phrase.
Ad-hoc review без полного context/hash binding остаётся диагностикой.

Перед `semantic-fitness-prepare` в текущем Run Pack должен существовать PASSED
attempt ровно одного контекстного шага, разрешённого для запуска:
`apply-business-context` для project scope или `apply-standalone-context` для
standalone. Если attempt отсутствует, CLI сохраняет fail-closed blocker, но
сообщает `expected_step`, требуемое действие и готовую команду `resume`, а не
оставляет пользователя с одним внутренним кодом ошибки.

`semantic-writer-ready` создаёт не прежний phrase-only export, а полный
`writer_ready_semantic_pack` schema v2. Он включает zonal lemmas, zone
directives, KEEP phrases, concepts, ownership, coverage, strategy, aspects,
queries, volume guidance и provenance; REVIEW/REJECT phrases исключаются.
KEEP-строки, которые Semantic Design оставил planning-only, автоматически
попадают в `strategy_exclusions`. Если независимый checker обнаружил ошибочно
обязательную фразу чужого интента, UI или рейтинга, repair передаёт подписанный
`writer_ready_strategy_exclusions` через `--strategy-exclusions`; повтор
неизменённого кандидата не расходует execution. Эти строки сохраняют источник и
причину, но не входят в writer inventory, coverage, optimization или final
semantic review.
Каждый pack также содержит `strategy_review_projection`: компактный task
context (включая binding `editorial_instructions`), все активные phrase IDs и
все текущие exclusions. Перед `record-step` свежий checker обязан вернуть
self-hashed `writer_ready_strategy_review` с одним решением на каждую строку в
исходном порядке. Runtime отклоняет generic pass, неполное покрытие, повтор
producer identity и любое `EXCLUDE|RESTORE`, пока кандидат не перестроен.
Структурно неполный ответ checker получает `recheck_only` и не расходует попытку
кандидата: для него нужно повторить checker на том же кандидате. Команда
`semantic-strategy-repair` появляется только после валидного решения
`EXCLUDE|RESTORE`.
Literal intersection с KEEP-фразами выполняется первым. Из оставшихся зональных
лемм writer получает только TXT/H importance >40, которые Semantic Design явно
назначил `implement` или `covered_existing` и включил в coverage contract.
`ignored`, `context`, `advisory`, `exclude` и `not_applicable` остаются в полной
reconciliation как `planning_only`; `blocked` и `defer_user_decision` нельзя
тихо скрыть или передать writer как обязательные.
Pre-fitness query set перед architecture очищается до final KEEP/model-owned
source IDs, а строки без разрешённых IDs или непустого содержания удаляются.
Queries/aspects в design и writer-ready не могут ссылаться на non-KEEP.
Ready pack считает primary `REVIEW` low path в
`excluded_review_item_count`, а не как unresolved. Для готового pack
`unresolved_review_item_count` всегда равен нулю, и runtime проверяет
`reviewed_item_count = keep_item_count + rejected_item_count + excluded_review_item_count`;
на high path `excluded_review_item_count` равен нулю.

`check-coverage` принимает список requirements, обёртку `requirements`,
готовый Semantic Design v3 с `coverage_contract` либо schema-v2 writer-ready
pack. Передача одного normalized intake намеренно блокируется: сначала
требуется fitness review и семантическое проектирование. Raw
`recommended_phrase` и `thematic_phrase` — semantic
seed/provenance, а не обязательная surface form. Downstream может склонять,
переставлять, добавлять служебные слова и перефразировать. Runtime закрывает
фразу, если все её значимые нормализованные леммы с учётом кратности находятся
в одном предложении в любых формах, порядке и позициях. Модель получает только
остаток для проверки semantic concept с `item_id`/source provenance. Для
`zonal_lemma` morphology coverage остаётся hard gate.

После `check-coverage` финальную сверку выполняет код, а не модель:

```bash
python -m super_uk_content semantic-reconcile \
  --intake seo-tz-contract.json \
  --design semantic-design.json \
  --writer-pack writer-ready-semantic-pack.json \
  --coverage-report semantic-coverage-report.json \
  --rebuilt-coverage-output final-semantic-coverage-report.json \
  --text final.md \
  --output final-semantic-reconciliation.json

python -m super_uk_content tz-completion-report \
  --text final.md \
  --intake seo-tz-contract.json \
  --design semantic-design.json \
  --writer-pack writer-ready-semantic-pack.json \
  --coverage-report final-semantic-coverage-report.json \
  --reconciliation final-semantic-reconciliation.json \
  --output tz-completion-report.json
```

Входной `--coverage-report` у `semantic-reconcile` может нести
проверенные поля independent semantic review, но не может
подменять lexical match, count и location. Runtime заново строит эти
поля из точных bytes `final.md`, привязывает их к final-content
SHA-256 и обязан записать результат по
`--rebuilt-coverage-output`. Именно этот rebuilt-файл, а не
дофинальный coverage report, передаётся в
`tz-completion-report --coverage-report`.

Если `--writer-pack` передан, `tz-completion-report` работает в
режиме SEO-ТЗ и fail-closed требует весь набор: normalized
intake, Semantic Design, writer-ready pack, rebuilt coverage report и final
reconciliation. Передача только части этих зависимостей
блокирует отчёт. Без SEO-ТЗ остаётся допустимым отдельный
вызов с `--text` и `--output`: он фиксирует объём и пустой
semantic inventory.

Отчёт содержит ровно одну строку на каждый source `item_id`, binding к
intake/design/review/writer-pack/coverage/final-content hashes и закрывает
source row, fitness verdict, disposition, owner, target blocks и coverage.
Встроенная model projection содержит только действительно unresolved semantic
exceptions и никогда не включает raw source payloads.

`semantic-redundancy-prepare` принимает только две канонические фазы:
`blueprint` и `final`. Для финального текста команда выделяет `H2 + всё
содержимое до следующего H2`, затем всегда формирует полный pair inventory.
MiniLM score matrix через `--embedding-evidence` необязательна и не может
удалить пару. Review выполняет отдельный host-сабагент.

## Объективные и предметные проверки

| Команда | Обязательные аргументы | Назначение |
|---|---|---|
| `objective-check` | `--text`, `--constraints` | Проверить измеримые ограничения текста |
| `research-plan-check` | `--plan`, `--profile` | Проверить два независимых relevance-first запроса, отсутствие доменной фиксации общего контура и обоснование каждого official-domain filter |
| `citation-check` | `--text`, `--profile` | Заблокировать публичные research-ссылки, если reader-facing projection явно не включён |
| `language-check` | `--text`, `--profile` | Найти непарные кавычки и собрать диагностический inventory тире и парных кавычек; их частота не имеет числового gate, а legacy `--exception-review` не требуется активной политикой |
| `evidence-check` | `--pack` | Проверить Evidence Pack; `--max-age-days` ограничивает свежесть |
| `rating-calculate` | `--input` | Пересчитать рейтинг по входным критериям и данным |
| `author-layer-check` | `--pack`, `--allowed-authors` | Проверить авторский опыт и допустимые first-person claims |
| `series-check` | `--series-pack`, `--contents` | Построить полную pair matrix и проверить независимый portfolio review |
| `series-review-prepare` | `--run-root`, `--candidate` | Зафиксировать точный portfolio document, разделить его по H1 из Series Pack, пересчитать полную matrix и при отсутствии deterministic blockers вернуть прямой fresh-reviewer spawn contract |
| `series-review-submit` | `--run-root`, `--review` | Проверить и запечатать полный hash-bound ответ назначенного portfolio checker без расхода попытки при protocol error |
| `series-finalize` | `--run-root`, `--candidate` | Повторно проверить immutable candidate, matrix и submission, записать единственную попытку `verify-content-series` или точный repair handoff |
| `series-final-quality-finalize` | `--run-root`, `--candidate` | На `final-quality-check` повторно проверить и переиспользовать принятый portfolio report без второго independent content reviewer |

Для `series-check` файл `--contents` — JSON/YAML map `item_id: path/to/text`.
`--independent-review` передаёт checker result, привязанный к
`pair_matrix_sha256`. Без него чистая детерминированная матрица имеет статус
`needs_independent_review`, а не `pass`.

Managed-команды серии являются единственным маршрутом Run Pack. Ручное
разделение portfolio document, прямой `record-step` и generic
`final-review-prepare` для серии запрещены. Явный диапазон слов проверяется для
каждого члена серии отдельно.

## Визуалы

| Команда | Обязательные аргументы | Назначение |
|---|---|---|
| `visual-select` | `--request`, `--capabilities` | Выбрать raster, SVG или deterministic chart по задаче и возможностям хоста |
| `visual-branch-resolve` | `--run-root`, `--decision`, `--decision-reason` | После принятого blueprint разрешить deferred-ветку в required/useful/not_applicable с hash binding |
| `svg-build` | `--spec`, `--output` | Собрать безопасный SVG из структурированной спецификации |
| `visual-check` | `--manifest`, `--base-dir` | Проверить asset-файлы, хеши, подписи и данные; `--content` связывает их с текстом |
| `html-render` | `--content`, `--page-function`, `--html-output`, `--manifest-output` | Детерминированно собрать новую (без перезаписи) пару UTF-8 HTML5 + manifest из принятого Markdown; обязательный `--page-function` берётся из route-card, а необязательные `--visual-manifest`, `--language`, `--title` связываются в self-hashed manifest |

Если route содержит `delivery_shape: html|html_and_markdown`, финальный
`step_evidence_manifest` обязан передать `delivery_html.html_ref` и
`delivery_html.manifest_ref`. Финальная проверка заново сверяет HTML с точным
accepted Markdown, `page_function` route и принятым visual manifest. Правка
текста после сборки делает HTML устаревшим и блокирует handoff до новой сборки.
Не запускайте renderer без точного `page_function` текущего route: manifest без
этой привязки не является допустимым результатом этапа `render-delivery-html`.

Raster генерирует инструмент хост-среды. Если его нет, результатом ветки
является prompt/spec и явный blocker отсутствующего файла.

## A/B

| Команда | Обязательные аргументы | Назначение |
|---|---|---|
| `ab-environment` | `--environment`, `--task`, `--project-root` | Зафиксировать одинаковую среду, Task и Project Pack |
| `ab-prepare` | `--baseline`, `--candidate`, `--environment`, `--changed-component`, `--task`, `--project-root`, `--public-output`, `--key-output` | Создать слепые A/B assets и отдельный sealed key |
| `ab-record` | `--public`, `--key`, `--verdict`, `--actor`, `--decided-at`, `--decision-receipt`, `--rationale`, `--output` | Записать решение и раскрыть роли после выбора; необязательный `--profile-action` сохраняет действие с профилем в том же receipt |

`--liked` и `--disliked` у `ab-record` — необязательные JSON/YAML-массивы.
`--profile-action` принимает `undecided`, `activate_selected`, `keep_current`
или `rollback`. Если действие уже записано, следующая транзакция использует
этот receipt и не спрашивает подтверждение повторно.
Допустимые verdict: `a`, `b`, `tie`, `both_bad`. `--key-output` должен
находиться вне каталога public pack. Команда не активирует выбранную версию.

## Project Change Management

### Управляемое обучение проекта

| Команда | Обязательные аргументы | Назначение |
|---|---|---|
| `training-reference-import` | `--root`, `--scope style|humanization|research_citations|visuals`, `--source`, `--expected-manifest-sha256` | Скопировать внешний референс в content-addressed хранилище Project Pack и вернуть manifest-bound receipt |
| `project-learning-prepare` | `--root`, `--target-file`, `--field`, `--new-value`, `--behavior-preview`, `--feedback-kind`, один из `--feedback-text|--feedback-file`, `--producer-id`, `--expected-manifest-sha256` | Сохранить неактивный learning intake и proposal; `--training-reference` можно повторять для импортированных receipt |
| `training-review-record` | `--bindings`, `--reviewer-id`, `--reviewed-at`, `--verdict pass|fail` | Записать self-hashed решение независимого reviewer по точным binding из learning intake; `--blocker` и `--finding` повторяются |

Project-trainable поле нельзя активировать напрямую. После `pass` от другого
reviewer команда `change-apply` получает Project Pack-relative
`--learning-intake-ref` и файл `--training-review`. Для configurable-полей эти
аргументы не нужны. Внешний путь к референсу не сохраняется в Project Pack или
receipt, а `/learn` без внешнего файла всё равно создаёт intake из явного
пользовательского feedback и не активирует его автоматически.

| Команда | Обязательные аргументы | Назначение |
|---|---|---|
| `change-preview` | `--profile`, `--target-file`, `--field`, `--new-value`, `--behavior-preview`, `--output` | Создать proposal и вычислить dependency impact. `--profile` — путь к текущему YAML/JSON (например, `project-pack/profiles/research/default.yaml`), а `--target-file` — тот же профиль относительно корня Project Pack (например, `profiles/research/default.yaml`) |
| `change-apply` | `--root`, `--proposal`, `--consent yes|no`, `--rerun none|step|downstream|full`, `--actor`, `--consent-at`, `--consent-receipt` | Версионировать profile и инвалидировать выбранные результаты; project-trainable поле дополнительно требует `--learning-intake-ref` и `--training-review` |
| `change-rollback` | `--root`, `--proposal-id`, `--actor`, `--consent-at`, `--consent-receipt` | Создать новую версию с восстановленным значением |

Незарегистрированное поле блокируется политикой `default_action: deny`.
Affected skills и invalidated steps всегда вычисляются из канонического
реестра зависимостей поставки: CLI не принимает пользовательский реестр или
ручной impact. `--run-root` повторяется для каждого затрагиваемого Run Pack,
`--rerun-step` нужен для точечного rerun. У rollback scope по умолчанию
`downstream`.

Все consent timestamps должны быть ISO-8601 с timezone.

## Run Pack, отчёт и reflection

| Команда | Обязательные аргументы | Назначение |
|---|---|---|
| `execution-identity-issue` | `--run-root`, `--role producer|checker` | Выдать хостовый execution ID и одноразово вернуть секретный token для доказуемого разделения исполнителя и проверяющего |
| `content-register` | `--run-root`, `--content` | Зарегистрировать новую ревизию контента и выборочно инвалидировать только затронутые проверки |
| `record-step` | `--run-root`, `--step`, `--producer-execution-id`, `--producer-identity-token`, `--checker-execution-id`, `--checker-identity-token`, `--candidate`, `--checker` | Сохранить неизменяемый кандидат и решение gate; старое имя `--producer-run-id` остаётся alias, а `--evidence-manifest` передаёт реальные hash-bound reports и persistence proof |
| `resume` | `--run-root` | Найти первый failed/incomplete шаг после проверки целостности |
| `report` | `--run-root` | Построить material report, определить `review_ready|release_ready` и `handoff_ready` относительно target; gaps разделить на `blocking_now`, `blocked_steps`, `can_continue_steps`, а время брать только из runtime timestamps |
| `text-handoff` | `--run-root` | После terminal `done` или при наличии текста в terminal `blocked` загрузить полный кандидат в ответ и записать `reports/text-handoff-receipt.json` |
| `reflect` | `--run-root` | Собрать ремонты и сбои; `--user-interventions` добавляет наблюдения |
| `recovery-build` | `--package`, `--material-id`, `--entries` | Создать byte-deterministic ZIP с внутренним manifest и проверенными source/report bytes |
| `recovery-restore` | `--package`, `--destination` | Холодно восстановить новый каталог только после полной проверки ZIP manifest, paths, sizes и SHA-256 |

`record-step` не принимает шаг до прохождения его зависимостей, сверяет хеш
кандидата с checker result и не допускает четвёртого исполнения. Evidence
manifest обязателен для blueprint, final semantic gate и final quality gate.
Финальный manifest содержит ровно два отчёта проверки смысловых повторов,
accepted content SHA и immutable TZ completion evidence. В SEO-ТЗ bundle
входят normalized intake с ledger sidecars, Semantic Design, writer-ready
pack, rebuilt exact-text coverage report, reconciliation и completion report; без
SEO-ТЗ — completion report с пустым inventory и фактическим
объёмом. Recovery ZIP и
persistence receipts обязательны только при `delivery_target: release_ready`.

После `next-action.action: done` агент обязан выполнить `text-handoff` ровно
один раз и вставить поле `content` полностью в пользовательский ответ. При
terminal `blocked` команда применяется, если уже существует записанный
текстовый кандидат; статус такого текста обозначается как draft/current, но
он тоже не скрывается за ссылкой.

`recovery-build --entries` принимает JSON/YAML-массив с уникальными `role` и
`source_ref`; необязательные `artifact_ref` и `package_path` сохраняют внешний
идентификатор и безопасное имя внутри ZIP. `recovery-restore` запрещает
существующий destination, path traversal, лишние/повторяющиеся ZIP members и
любое расхождение manifest/bytes.

## Slash-команды агентного интерфейса

- `/client-brief`
- `/import-tz`
- `/semantic`
- `/series`
- `/train-style`
- `/train-humanization`
- `/train-research`
- `/train-visuals`
- `/change`
- `/rerun step|downstream|full`
- `/ab-test`
- `/visuals`
- `/create article|commercial|rating [simple]`
- `/batch`
- `/check`
- `/report`
- `/learn`

Slash-команда выбирает skill и не обходит файловые контракты. Audit-команды и
Audit-режима нет.

`/train-style` до сборки style candidate показывает текущий
`punctuation_usage` и предлагает ровно три отдельных language-profile пресета:
`strict`, `soft` (рекомендуется) и `free`. Референсы могут обосновать
рекомендацию или уточнить примеры, но не выбирают и не активируют режим. Пока
явного ответа нет, действует `strict/default_recommended`; обучение стиля
продолжается без блокировки. При явном выборе сохраняется отдельное
`punctuation_usage.mode: strict|soft|free` вместе с
`punctuation_usage.selection_status: explicit_user_choice`, а не стилевой
паттерн.

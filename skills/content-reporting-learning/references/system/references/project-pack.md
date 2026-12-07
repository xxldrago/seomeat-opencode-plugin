# Project Pack и Run Pack

Project Pack — необязательный канонический человекочитаемый источник
проектной правды. Run Pack — изолированный журнал одного материала, явно
привязанный к разрешённому контексту: запрос, context binding, маршрут,
кандидаты, проверки, визуалы и отчёты. Состояние не хранится в SQLite и не
переносится между материалами неявно.

## Context scope

`context_scope` независим от `mode: standard|simple` и не создаёт второй
quality pipeline. Resolver сначала создаёт hash-bound
`context-resolution.json`: requested/resolved scope, `ready`,
`onboarding_required` или `blocked`, причину, состояние inventory и Pack,
минимальные пробелы и blockers. Только решение `ready` получает immutable
context binding с SHA-256 всех использованных контекстных входов.

| Запрос | Результат |
|---|---|
| `auto`, валидный `ready` Pack | `project` |
| `auto`, валидный `draft` Pack | `project` с частичным использованием известных фактов и вопросами только по блокирующим пробелам |
| `auto`, Pack отсутствует | `standalone` |
| `auto`, Pack повреждён / manifest невалиден | `blocked`, без обхода через defaults |
| `auto`, inventory недоступен | `blocked`, потому что отсутствие Pack не доказано |
| явный `project`, Pack отсутствует | onboarding; fallback в `standalone` запрещён |
| явный `standalone` | Project Pack игнорируется даже при наличии |

Resolver использует `context_files` и `style_files`, которые явно передал
пользователь или которые host перечислил в Project Sources как специально
обозначенные context, requirements или style guides. Он не принимает обычные
inventory-файлы и не угадывает правила по именам или рекурсивному workspace
scan. Автономный контекст строится из bundled standalone defaults и этих
утверждённых источников, не создаёт и не изменяет Project Pack.

## Project Pack

`init-project` создаёт следующую структуру:

```text
project-pack/
  project.yaml
  business-profile.yaml
  authors.yaml
  onboarding.yaml
  PROJECT_BRIEF.md
  brief-index.yaml
  storage.yaml
  brief-history/
  manifest.json
  profiles/
    style/default.yaml
    humanization/default.yaml
    visual/default.yaml
    language/default.yaml
    research/default.yaml
    routes/default.yaml
  series/index.yaml
  training/
  changes/change-log.jsonl
```

Назначение основных файлов:

| Файл | Что хранит |
|---|---|
| `project.yaml` | Имя, язык, статус, `default_mode: standard`, семейства и `auto_publish: false` |
| `business-profile.yaml` | Компания, продукты, аудитории, офферы, доказательства, ограничения, конкуренты и конверсии |
| `authors.yaml` | Разрешённые авторы и политика first-person/composite experience |
| `onboarding.yaml` | Атомарный checkpoint интервью: `in_progress`, `paused` или `complete`, факты `confirmed`/`inferred`/`unknown`, оставшиеся группы вопросов и честная готовность |
| `PROJECT_BRIEF.md` | Канонический человекочитаемый бриф и полный машиночитаемый снимок для восстановления без истории чата |
| `brief-index.yaml` | Ревизия, точный путь, SHA-256, статус и доказанный признак межчатовой доступности |
| `storage.yaml` | Тип хранилища, shared-source ref и attestation точного SHA-256 |
| `brief-history/` | Неизменяемые снимки предыдущих ревизий брифа |
| `profiles/style/` | Style Policy v2: девять доказательных блоков, Style Core, динамические overlays и хорошие примеры |
| `profiles/humanization/` | Blind-first правила и запрет выдуманных событий, клиентов, тестов и результатов |
| `profiles/language/` | Язык, термины, бренды, англицизмы, кальки и ссылка на глобальную типографическую политику; register принадлежит style profile |
| `profiles/research/` | Двухконтурный поиск, проектные source preferences, evidence policy и reader-facing citation projection |
| `profiles/routes/` | Два режима, лимит трёх исполнений и handoff policy |
| `profiles/visual/` | Независимые raster, SVG и chart rules |
| `series/` | Реестр Series Packs и владельцев семантических территорий |
| `training/` | Примеры и материалы обучения профилей |
| `changes/` | Append-only журнал consent, версий, invalidation и rollback |

### Style Policy

`profiles/style/default.yaml` следует закрытой схеме
`schemas/style-profile.schema.json`. Runtime управляет версией, статусом,
языком и активацией. Обучаемая часть находится только в `style_policy`, где
также хранятся hash-bound `sources` и точные `evidence` excerpts.

`style_policy.style_core` содержит девять обязательных блоков. Слева указано
пользовательское название, справа — машинный ключ:

1. `01 Context` → `context`;
2. `02 Voice` → `voice`;
3. `03 Language rules` → `language_rules`;
4. `04 Sentence rules` → `sentence_rules`;
5. `05 Paragraph patterns` → `paragraph_patterns`;
6. `06 Article patterns` → `article_patterns`;
7. `07 Good examples` → `good_examples`;
8. `08 Anti-patterns` → `anti_patterns`;
9. `09 Quality checks` → `quality_checks`.

`style_policy.format_overlays` использует ту же структуру частично и хранит
только отличия для конкретного формата, канала, аудитории, автора или их
сочетания. Названия форматов не закрыты enum: новый доказанный формат можно
добавить через `/train-style`, не меняя системную поставку.

Source `contexts` и overlay `applies_to` используют пять измерений:
`formats`, `channels`, `platforms`, `audiences`, `authors`. Значения внутри
измерения альтернативны, а все непустые измерения должны совпасть
одновременно. Поэтому форматно-аудиторная надстройка не сработает только по
одному совпадению.

Паттерны написаны естественным языком и содержат условия применения,
ограничения, силу, вид подтверждения, evidence refs, хорошие примеры и
проверочный вопрос. Источники не смешиваются процентами. Конфликтующие модели
разводятся по overlays; неразрешённый конфликт блокирует активацию.

`good_examples` содержит только точные hash-bound фрагменты принятых
источников. `anti_patterns` хранит описания нарушений и способы исправления,
но не сгенерированные плохие цитаты. Основанием служит бриф, явная обратная
связь, сохранённый отклонённый результат либо инверсия одобренного
положительного паттерна с сохранением его evidence lineage.

Style Policy описывает способ выражения мысли. SEO, семантика, факты,
research, citation projection, медицинская/юридическая безопасность,
бизнес-контекст, route и глобальная типографика в него не обучаются.

### Research и citation projection

`profiles/research/default.yaml` следует
`schemas/research-profile.schema.json`. На каждый research unit система
выполняет два независимых запроса. Первый ищет по общей сети без заранее
заданного домена. Второй ищет official/primary evidence. Если у темы нет
прямо релевантного официального домена, второй запрос остаётся без domain
pinning и ищет первичные исследования, стандарты, статистику или датасеты.
Фильтр конкретного домена допустим только для claim IDs, напрямую связанных
с фактами этой организации, законом, стандартом, официальной статистикой,
оригинальным исследованием или первичным датасетом.

Проект может задать preferred, excluded и required domains для типов
утверждений, но не может отключить general-web контур, внутренний
evidence ledger, fact checking и фиксацию противоречий. Источники
ранжируются сначала по релевантности конкретному claim, затем по доказательности,
независимости, свежести и типу. Статус официального сайта сам по себе
не даёт приоритета.

Внутренняя связь claim → evidence обязательна всегда. Reader-facing
projection по умолчанию имеет `enabled: false` и `format: none`: система
не вставляет research URL, сноски или списки источников в материал.
Включение и формат проекции требуют явного запроса или подтверждённого
изменения отдельного research-профиля.

Нейтральные style, humanization и visual profiles создаются сразу, поэтому их
отсутствие не маскируется неявными значениями. Business profile после
инициализации имеет статус `draft`/`needs_context`. Такой manifest-valid Pack
уже разрешает `project`: система применяет известные доказательные данные и
уточняет только пробелы, реально блокирующие текущий материал.

Инициализация создаёт управляемые каталоги внутри уже существующего корня и
не требует пустой папки. Посторонние файлы проекта не удаляются и не
перемещаются. Ошибкой считается только конфликт с уже существующим
`project-pack/`.

## Write-through сбор брифа

История чата является источником, но не хранилищем брифа. Связанные ответы
собираются в один логический блок и проходят один `brief-save` перед следующим
блоком, сменой задачи или паузой:

1. Текущая `brief_revision` проверяется под project lock; две параллельные
   записи одной ревизии не могут обе завершиться успешно.
2. Предыдущий снимок попадает в `brief-history/`.
3. `business-profile.yaml`, `authors.yaml`, `onboarding.yaml`,
   `PROJECT_BRIEF.md` и `brief-index.yaml` обновляются одной транзакцией.
4. В `source_map` добавляется точный chat/turn source ref.
5. Полная следующая ревизия сначала собирается в stage, затем фиксируется с
   recovery journal и manifest последним; прерванный commit завершается при
   следующей загрузке.
6. Возвращаются вычисленный для текущего корня абсолютный путь, SHA-256,
   ревизия, статус и `cross_chat_ready`; абсолютный путь не сохраняется в
   переносимом индексе.

Незавершённое интервью остаётся доступным файлом со статусом `draft` и
видимыми открытыми вопросами. Онбординг явно сообщает состояние
`in_progress`, `paused` или `complete`; завершение показывает подтверждённые,
выведенные и неизвестные сведения, а также готовность к производству. Просьба
«дай файл» при известном проекте всегда означает канонический
`PROJECT_BRIEF.md`; вопрос о произвольной папке не задаётся.

Для чтения используется `onboarding-status`. Для паузы, продолжения и
завершения используется `onboarding-checkpoint --update ...` с текущим
`brief_revision` в `--expected-revision`. Checkpoint хранит последний
завершённый пакет вопросов, причину паузы, полный список фактов и все ещё
ожидающие группы вопросов. `production_readiness: ready` появляется только
при `status: complete`, пустых blocking unknown и пустых pending groups.
Неизвестное, которое не блокирует производство, можно сохранить как
`unknown`; оно остаётся видимым, но не делает готовность ложной.

Финальный `project.status: ready` выставляется только одновременно с
готовым onboarding state, `brief_status: ready|approved` и отсутствием
`business.unresolved_questions`. Завершение onboarding автоматически
переводит черновой brief в `ready`, если эти условия выполнены. Повторное
открытие завершённого интервью требует `reopen: true` и возвращает проект в
`needs_context` до нового завершения.

Редакционные пожелания пользователя о голосе, форме, прямой речи, заголовках,
порядке блоков и других приёмах хранятся как writing intent. Они не становятся
дословными цитатами, фактическими claims или evidence blockers только из-за
формулировки. Перед производством runtime компилирует их вместе с активными
style, language, humanization и author policies в единый writer policy bundle.

Каноническое поле — `business-profile.yaml.editorial_intents`. По умолчанию
используется `execution_policy: adapt_flexibly`, evidence проверяет только
фактическую нагрузку, а `blocking_policy` равен
`facts_safety_or_impossibility_only`. Например, «начать с прямой речи автора»
означает естественное авторское first-person opening и не требует кавычек или
quote bank. Только явно запрошенный точный/дословный фрагмент получает
`exact_verbatim` и `verbatim_source_required`.

При создании Run Pack активные intents сохраняются до writing в
`inputs/editorial-intents.yaml`; его SHA-256 входит в Project Pack binding и
проверку целостности. Так writer узнаёт форму, язык и humanization до первого
черновика, а не после него.

Для локального проекта общий корень является межчатовым хранилищем. Для
ChatGPT Project каноническая копия должна быть добавлена в Sources или
подключённый постоянный источник. Рабочая папка отдельного чата, transcript и
обычное вложение сами по себе не доказывают доступность другим чатам.
Host adapter attestation hook принимает typed receipt успешной записи только
после проверки доверенным verifier адаптера и связывает его с `project_id`,
host `source_id`, host source ref и SHA-256 текущей ревизии. Общий CLI не может
поднять `cross_chat_ready` из локального JSON. Sandbox/local ref отклоняется.
В test-сборке pinned verifier ещё не поставляется, поэтому host scopes остаются
fail-closed `false`; это честный blocker интеграции, а не основание заявить о
межчатовой доступности. Любое последующее изменение, включая согласованную Project Pack correction,
сбрасывает attestation до новой записи shared source.

Manifest-valid Project Pack 1.0/dev1 обновляется автоматически при загрузке
или явно через `migrate-project`. Миграция идемпотентна, сохраняет известные
факты и не объявляет внешний shared source подтверждённым без нового receipt.

`manifest.json` содержит путь, размер и SHA-256 каждого файла, а также общий
`pack_sha256`. Загрузка проекта проверяет persisted manifest и блокируется при
несанкционированном изменении; она не переписывает manifest молча.

## Управляемое изменение Project Pack

После фиксации рабочего Project Pack profiles изменяются только через Change
Preview и явное согласие:

1. Система показывает старое и новое значение и пример поведения.
2. Dependency registry вычисляет root steps, downstream closure и затронутые
   skills.
3. Пользователь выбирает `none`, `step`, `downstream` или `full` rerun и
   подтверждает actor, timestamp и receipt.
4. Активный profile получает следующую `profile_version`; предыдущая версия
   архивируется, а канонический бриф и `brief_revision` синхронно обновляются.
5. Затронутые Run Packs получают invalidation и новую явную Project Pack
   binding; история старой binding сохраняется.
6. Rollback создаёт ещё одну версию, восстанавливающую старое значение. Он не
   удаляет изменение из журнала.

Наблюдение, reflection или результат A/B сами profile не меняют.

Точечный `step` означает запрошенный root step. Если в Run Pack уже существуют
материализованные downstream-результаты, runtime автоматически добавляет их в
`safety_expanded_steps`, архивирует и инвалидирует: старый текст, финальный
verdict или handoff нельзя оставить поверх нового upstream-кандидата.

## Run Pack

Каждый `material-id` получает отдельную папку:

```text
runs/<material-id>/
  request.yaml
  route-card.yaml
  status.yaml
  inputs/
    context-resolution.json
    context-binding.json
    project-pack-manifest.json   # только для project
    project-pack-binding.json    # только для project
    standalone-context.yaml      # только для standalone
    route-resolution.json
    batch-provenance.json        # только для batch
  steps/<step-id>/
    status.yaml
    attempt-1.yaml
    attempt-2.yaml
    attempt-3.yaml
    artifacts/
      candidate-1.<ext>
      candidate-2.<ext>
      candidate-3.<ext>
  artifacts/
  checks/
  visuals/
  reports/
    material-report.json
    reflection.yaml
```

При создании Run Pack в `inputs/` записываются неизменяемые
`context-resolution.json` и единый `context-binding.json`; binding содержит
SHA-256 точного resolution. Решения `blocked` и `onboarding_required` не
маскируются созданием производственного Run Pack.
Для `project` он связан со snapshot manifest и `project_pack_sha256`; для
`standalone` — с версией bundled defaults, их SHA-256 и manifest только явно
переданных context/style sources. Рядом сохраняется hash-bound resolution
входных SEOMeat/visual-развилок. Каждый доступный `source_tz`, `source_files`,
`context_files`, `style_files`, `attachments` и файловый `current_content` копируется в
`inputs/source-files/`; `source-input-manifest.json` фиксирует ref, byte size и
SHA-256. Неразрешённая внешняя ссылка сохраняется как явный blocker, а не
считается восстановимым входом. В `status.yaml` фиксируются хеши request,
route plan, resolution и source-input manifest. При каждой integrity-проверке
route полностью пересобирается из request и resolution, а все input snapshots
перечитываются: одного самопересчитанного `plan_sha256` недостаточно, чтобы
удалить обязательные шаги, подменить исходник или финальный gate.

Каждая попытка хранит:

- `step_id` и порядковый `execution_number` от 1 до 3;
- отдельный `producer_run_id`;
- путь и SHA-256 snapshot кандидата;
- checker result, привязанный к тому же SHA-256;
- решение gate и список blocker codes;
- SHA-256 всей записи попытки.

Runtime перед новой попыткой повторно проверяет целостность Run Pack:
request/route/context-binding hashes, последовательность попыток, candidate
snapshots, checker binding, пересчитанные решения и согласованность root/step statuses.
Подделанный `passed`, пропавший кандидат или изменённый route блокируют
продолжение.

## Изоляция и возобновление

- Один material-id — один Run Pack и один task context.
- Исполнитель и независимый checker используют разные run identities.
- Batch сохраняет source ref/hash и собственный provenance для каждой задачи.
- Повторный `batch-init` может переиспользовать только полностью совпадающий
  request, route, batch plan и context binding.
- `resume` начинает с первого незавершённого или проваленного шага, а не
  перезапускает прошедшие шаги.
- Смешивание артефактов двух материалов или разных context bindings запрещено.

Финальный report считается `review_ready` при пройденных активных шагах,
чистой проверке целостности и evidence manifest, который связывает точный
`accepted_final_sha256` с двумя отчётами проверки смысловых повторов:
structure и final. Это стандартный handoff.

Только при явном `delivery_target: release_ready` дополнительно обязательны
material persistence receipt, deterministic recovery ZIP и отдельная
квитанция, привязанная к точным ZIP hash/size. Runtime повторно открывает архив
и сверяет каждый byte. Отсутствие этих доказательств блокирует release-ready,
но не отменяет review-ready. `publication_performed` всегда `false`.

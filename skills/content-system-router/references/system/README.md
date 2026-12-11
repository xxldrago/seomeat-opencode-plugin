# SUPER UK Content System

SUPER UK Content System — самостоятельная файловая система производства
статей, коммерческих страниц, рейтингов, серий материалов и связанных
визуалов. В ней ровно два режима: полный `standard` по умолчанию и
упрощённый `simple`. Режима Audit, прежней первичной системы, legacy runtime,
SQLite и автоматической публикации в поставке нет.

Текущий стабильный релиз — `1.5.34`; `1.5.32`, `1.5.31`, `1.5.30`, `1.5.29`, `1.5.28`, `1.5.27`, `1.5.26`, `1.5.25`, `1.5.24`, `1.5.23`, `1.5.22`, `1.5.21`, `1.5.20`, `1.5.19`, `1.5.18`, `1.5.17`, `1.5.16`, `1.5.15`, `1.5.14`, `1.5.13`, `1.5.12`, `1.5.11` и `1.5.10` сохранены как предыдущие стабильные
точки, а `1.5.9`, `1.5.8`, `1.5.7`, `1.5.6`, `1.5.4`, `1.5.3`, `1.5.2`, `1.5.1`, `1.4.0`, `1.3.0`, `1.2.0`, `1.1.1` и `1.0.0` — как более
ранние точки отката.
Правила приёма пользовательских замечаний, обновления установленных
skills и синхронной пересборки экспорта описаны в `TESTING_WORKFLOW.md`.

Система отвечает за воспроизводимый процесс: разрешает источник контекста,
строит маршрут, изолирует каждый материал, связывает кандидаты с проверками по
SHA-256, ограничивает ремонт тремя исполнениями, формирует handoff и сохраняет
наблюдения для управляемых улучшений.

## Два режима

| Свойство | `standard` — по умолчанию | `simple` — пониженный |
|---|---|---|
| Исследование | Полное по существенным вопросам и утверждениям | Точечное по необходимым утверждениям |
| Семантика | Полный intake, design и рабочие артефакты | Компактные, но полные обязательные артефакты |
| Проверяющие роли | Отдельные проверяющие критических этапов | Смежные некритические проверки можно объединить |
| Визуалы | Обязательные, явно запрошенные и действительно полезные | Только обязательные или явно запрошенные |
| Отчёт | Рабочий, с хешами кандидатов и идентичностями проверяющих | Краткий, с итогами и блокерами |
| Reflection | Полный после материала и batch | Краткий после каждого материала |

`simple` выбирается только явно — в запросе или после согласия пользователя на
предложение системы. Он уменьшает объём работы, но не снимает hard gates. В
обоих режимах обязательны:

- точная сверка исходного SEO-ТЗ;
- независимая контекстная проверка semantic concept каждой рекомендации и
  тематической фразы без оценки исходной морфологии или порядка слов;
- concept coverage с `item_id`/source provenance для recommended/thematic
  phrases и детерминированное морфологическое покрытие zonal lemmas;
- доказательства для существенных фактических утверждений;
- relevance-first research в двух обязательных поисковых контурах без
  приоритета официального или vendor-источника по одному только типу домена;
- отсутствие публичных ссылок на research-источники без явной настройки;
- запрет выдуманного опыта от первого лица;
- разделение исполнителя и независимого проверяющего;
- проверка естественности языка и финальный независимый gate;
- для русского текста детерминированная проверка непарных кавычек и
  редакторская диагностика заметного однообразия тире или парных кавычек без
  числовой нормы и отдельного exception-review;
- для русского текста строгий режим функциональной пунктуации по умолчанию и
  явный выбор `strict`, `soft` или `free` при `/train-style`; этот выбор
  попадает writer до структуры, но не создаёт числовой gate;
- не более трёх исполнений одного атомарного шага;
- полное попарное сравнение серии;
- отсутствие автоактивации победителя A/B и автопубликации.

Других режимов запуска нет. `Audit`, `fast`, `deep` и `regulated` не являются
режимами этой системы.

## Семантическая фраза — не exact-match строка

Для `recommended_phrase` и `thematic_phrase` raw `text` сохраняется дословно
как semantic seed и provenance. Это не команда вставить исходную форму в текст.
Semantic Fitness v2 даёт semantic owner полный hash-bound task/cluster context
для первичного `KEEP`/`REVIEW`/`REJECT`. Это ещё не независимое ревью. Owner
сначала восстанавливает semantic concept и не судит падеж, морфологию,
согласование, грамматику, исходный порядок слов или синтаксическую
завершённость. Отдельный независимый reviewer вызывается только для первичных
`REVIEW` и получает только эти спорные строки. Первичные `KEEP` и `REJECT`
заморожены: нерелевантные строки отбрасываются без возврата всего ядра на
перепроверку. Ad-hoc review без полного context/hash binding не может
маршрутизировать, исключать или допускать items.

Semantic Design v3 и все downstream-этапы могут склонять и переставлять слова,
добавлять служебные слова, естественно интегрировать идею в синтаксис и
перефразировать её. Hard gate — сохранение contextual semantic concept и связи
`item_id → block/span → source provenance`. Exact, ordered-token и
morphology-based phrase matches используются только как диагностика. Для
Детерминированное морфологическое покрытие обязательно только для residual
TXT/H `zonal_lemma` с importance >40. Леммы внутри approved phrases закрываются
фразой и повторно не проверяются.

`semantic_fitness` и `semantic_redundancy` являются глобальными locked
политиками поставки. Они одинаковы в `project` и `standalone`, не копируются в
Project Pack, не входят в обучаемые поля проекта и не могут быть изменены
project override, Change Preview или A/B. Найденная legacy-копия в Project
Pack удаляется миграцией из активных настроек и не влияет на маршрут.

## Два контура контекста

`context_scope: auto|project|standalone` выбирает источник контекста и
ортогонален `mode: standard|simple`. Любая комбинация разрешённого контура и
режима проходит один и тот же семейный граф и один контур качества.

| Запрошенный scope | Разрешение |
|---|---|
| `auto` — по умолчанию | Валидный `ready` или `draft` Project Pack даёт `project`; отсутствие Pack даёт `standalone`; повреждённый Pack, неверный manifest или недоступный inventory блокируют запуск |
| `project` | Использовать только Project Pack; если его нет, запустить onboarding и не переходить молча в `standalone` |
| `standalone` | Игнорировать найденный Project Pack и собрать автономный контекст из bundled defaults и утверждённых context/style sources |

В `project` контуре валидный `draft` Pack используется частично: известные
факты сохраняются, а агент уточняет только блокирующие пробелы. В `standalone`
контуре Project Pack не создаётся и не изменяется. В обоих контурах агент
принимает `context_files` и `style_files`, которые назвал пользователь или
которые host перечислил в Project Sources как специально обозначенные
context/requirements/style guides. Обычные файлы inventory не считаются
контекстом, случайное рекурсивное сканирование workspace запрещено.

## Ресерч и публичные ссылки

Без Project Pack действует relevance-first профиль без привязки к заранее
выбранным сайтам. Для каждого исследуемого вопроса агент выполняет ровно два
поисковых контура:

1. `general_web` ищет по общей сети без domain pinning.
2. `official_or_primary` отдельно проверяет официальные или первичные
   свидетельства. Ограничение конкретным доменом разрешено только при прямой
   связи этого домена с утверждением; само упоминание AI, нейросетей или LLM не
   оправдывает автоматический поиск на сайтах OpenAI, Google или другого
   вендора.

Результаты обоих контуров ранжируются прежде всего по связи с проверяемым
утверждением и силе доказательства. Тип `official` или `vendor` сам по себе не
даёт источнику преимущества. В Project Pack можно настроить проектные
research-предпочтения и ограничения источников, но они не отменяют два
контура, relevance-first отбор и обязательные evidence gates.

Публичная проекция research-источников по умолчанию выключена: в готовом
тексте не появляются URL, Markdown-ссылки, сноски или список источников, если
пользователь не выбрал это явно. При настройке стиля агент один раз спрашивает,
нужно ли показывать источники, и предлагает `inline_markdown`,
`numbered_footnotes`, `section_source_list`, `end_source_list` или `none`.
Внутренний evidence trail сохраняется независимо от публичного формата.

## Русская типографика

Глобальная русская политика считает тире и парные авторские кавычки только для
редакторской диагностики. Их естественная частота не имеет целевого нуля,
процентного лимита или обязательного независимого review. Редактор меняет
пунктуацию лишь при явном однообразии или декоративном переизбытке и не
ломает ради этого смысл, защищённые фрагменты или естественный русский
синтаксис. Детерминированно блокируется только непарная кавычка как
повреждённая пунктуация.

На этапе подбора стилистики активный профиль, одобренные референсы и явная
обратная связь дают writer короткие естественно-языковые рекомендации ещё до
blueprint. Форма блока выбирается по задаче читателя: список уместен для
реальных шагов, критериев, признаков, вариантов и сопоставимых элементов;
проза, таблица, пример или мини-кейс используются там, где они объясняют лучше.
Ритм предложений и абзацев оценивается качественно. Система не задаёт число
списков, диапазоны длины, долю синтаксических конструкций, style-score или
веса смешения референсов. Неисполненная рекомендация не блокирует материал и
сама по себе не запускает переписывание. Постоянное изменение профиля и его
активация требуют отдельного явного согласия пользователя.

## Что производит система

Поддерживаются три семейства контента:

- `article` — статья, гайд, справочный или экспертный материал;
- `commercial` — продуктовая, сервисная, категорийная или посадочная страница;
- `rating` — рейтинг, сравнение, shortlist или buyer's guide с проверяемым
  расчётом.

Для каждого семейства доступны операции `create`, `update` и `series`.
Маршрут собирается из семейного графа, условий запроса и выбранного режима.
У обновления добавляются фиксация текущего контента и анализ влияния изменений;
у серии — планирование территорий, правила reuse и portfolio gate.

## Архитектура процесса

| Контур | Назначение | Результат |
|---|---|---|
| Context resolver | Независимое разрешение `context_scope` и фиксация причин решения | Hash-bound `context-resolution.json`, затем context binding для `project` или `standalone` при статусе `ready` |
| Project Pack | Необязательный канонический контекст компании, аудитории, оффера, авторов, языка, стиля, humanization, project research-предпочтений, маршрутов, визуалов и разрешённых обучаемых профилей | Версионированный человекочитаемый пакет с manifest SHA-256 для `project` |
| Standalone context | Bundled defaults и утверждённые user/host-dedicated контекстные/style-источники | Изолированная капсула контекста без Project Pack leakage |
| Request + router | Определение семейства, операции, режима, context scope и условных веток | Хешированная `route-card.yaml` |
| SEOMeat Contract v2 | Lossless импорт без передачи многомегабайтного raw-контракта модели | Малый hash-bound manifest, `*.rows.jsonl`, `*.items.jsonl` и короткие stage projections |
| Run Pack | Полная изоляция одного материала и разрешённого контекста | Снимки контекста и исходных файлов, попытки, артефакты, проверки, визуалы и отчёты |
| Atomic skills | Выполнение шагов по контрактам input/output/acceptance/verifier | Неизменяемые кандидаты и решения `passed`, `repair_required` или `blocked` |
| Final gate | Сверка качества, ровно двух redundancy reports, accepted content SHA, полного TZ completion report и, только для `release_ready`, recovery-пакета | `material-report.json`, короткий `material-report.md` и доказательный флаг `handoff_ready` |
| Reflection | Фиксация сбоев, ремонтов и вмешательств пользователя | Предложения для будущих изменений без автоприменения |

Project Pack — источник проектной правды только для разрешённого `project`
контура. В `standalone` источником является hash-bound автономная капсула.
Run Pack — журнал и контейнер одного материала. Новый материал никогда не
продолжает попытки другого, а batch не делит между задачами контекст
исполнителя или проверяющего.

Сбор брифа работает write-through: после каждого содержательного ответа
обновляются Project Pack, история ревизий и канонический
`project-pack/PROJECT_BRIEF.md`. Ревизии сериализуются и фиксируются staged
commit с восстановлением после прерывания; старые manifest-valid packs
обновляются автоматически. `brief-index.yaml` всегда возвращает вычисленный
для текущего корня путь, SHA-256, ревизию, статус и доказанный флаг
`cross_chat_ready`. В ChatGPT
Project межчатовой считается только актуальная копия в Sources или
подключённом постоянном источнике с receipt, проверенным доверенным host-
adapter verifier; путь временного чата и локальный JSON таким доказательством
не являются. В test-сборке pinned verifier не поставляется, поэтому runtime
честно оставляет host-флаг `false`, а не принимает самодельную квитанцию.

Подробнее: [Project Pack и Run Pack](references/project-pack.md) и
[контур качества](references/quality-loop.md).

## Честная граница исполнения

Python runtime не изображает браузер, LLM, исследователя, редактора или
генератор изображений. Он:

- создаёт Project Pack по явной необходимости и Run Pack для материала;
- классифицирует запросы и строит маршруты;
- импортирует, нормализует и проверяет структурированные данные;
- считает объективные метрики и хеши;
- валидирует кандидатов, проверки, лимиты попыток и целостность пакетов;
- формирует отчёты, batch-планы, A/B-пакеты и Change Preview.

Смысловое исследование, написание, независимая редакторская оценка и raster
generation выполняются агентами и инструментами хост-среды по инструкциям из
`skills/` и `adapters/`. Если нужной возможности нет, ветка должна вернуть
честный blocker или подготовленный prompt/spec, а не фиктивный результат.
Batch-план также не запускает workers сам: его волны исполняет host dispatcher.

## Быстрый старт

Из корня поставки:

```bash
python -m pip install .
python -m super_uk_content validate-system
python -m super_uk_content init-project \
  --root ./my-project \
  --name "Мой проект" \
  --language ru \
  --storage-scope local_project_root
```

`init-project` нужен только для проектного контура. В свежем чате обычный
запрос на текст по умолчанию получает `context_scope: auto`: если валидного
Project Pack нет, router выбирает `standalone`, применяет bundled defaults и
не запускает onboarding. Для принудительного поведения укажите
`context_scope: project` или `context_scope: standalone` в request.

Создание стандартного Run Pack:

```bash
python -m super_uk_content plan \
  --root ./my-project \
  --request examples/request.article.yaml \
  --material-id article-demo \
  --output route-plan.json
```

Если `mode` в request отсутствует, будет выбран `standard`; если отсутствует
`context_scope`, будет выбран `auto`. Для пониженного режима нужно явно
указать `mode: simple`, как в `examples/request.commercial.simple.yaml`.

После создания Run Pack хост-агент проходит активные шаги `route-card.yaml`.
Каждый кандидат регистрируется вместе с независимым checker result:

```bash
python -m super_uk_content record-step \
  --run-root ./my-project/runs/article-demo \
  --step collect-client-brief \
  --producer-run-id writer-article-demo \
  --candidate ./candidate.yaml \
  --checker ./checker-result.yaml
```

Проверить точку продолжения и итог:

```bash
python -m super_uk_content resume --run-root ./my-project/runs/article-demo
python -m super_uk_content report --run-root ./my-project/runs/article-demo
python -m super_uk_content reflect --run-root ./my-project/runs/article-demo
```

Полная справка с обязательными аргументами:
[CLI и пользовательские команды](references/commands.md).

## SEOMeat: три поддерживаемых отчёта

Система принимает четыре формата XLSX:

- `task_report_extended` — расширенный task-report, предпочтительный при
  наличии обоих экспортов;
- `general_report_compact` — компактный general-report;
- `recommended_phrases_semantic_only` — экспорт только с рекомендованными
  фразами и их служебными метриками. Отсутствие зон, объёмов и конкурентов в
  нём штатно и не блокирует работу;
- `zone_semantic_only` — отдельный зональный экспорт со signed directives.

Импорт не обрезает строки после десятой, не схлопывает одинаковые URL или
термы и сохраняет физическое происхождение каждого атома. Contract v2 не
складывает всю книгу в один огромный JSON. Он создаёт небольшой manifest и два
sidecar ledger: в `*.rows.jsonl` каждая физическая строка хранится один раз, а
`*.items.jsonl` содержит минимальные атомы со ссылками на строки. Manifest
связывает оба ledger по безопасному пути, SHA-256, размеру и числу записей.

Допускается не более одного файла каждого формата. При совместной передаче
приоритет основного источника такой: task-report, general-report, затем
semantic-only. Остальные допустимые экспорты сохраняются как отдельно
распарсенные supplemental inputs. Detection, reconciliation, ledger bindings и content binding заново
сверяются при `verify-tz`; лишние, дублирующие, подменённые и не объявленные
книги или ledger блокируют контракт.

```bash
python -m super_uk_content detect-tz \
  --xlsx task-report.xlsx \
  --output detected.json

python -m super_uk_content import-tz \
  --xlsx task-report.xlsx \
  --xlsx general-report.xlsx \
  --output seo-tz-contract.json

python -m super_uk_content verify-tz \
  --contract seo-tz-contract.json \
  --xlsx task-report.xlsx \
  --xlsx general-report.xlsx

python -m super_uk_content validate-normalized-intake \
  --contract seo-tz-contract.json
```

Команда `import-tz` рядом с `seo-tz-contract.json` автоматически создаёт
`seo-tz-contract.rows.jsonl` и `seo-tz-contract.items.jsonl`. Эти файлы нужны
детерминированному runtime и recovery, но не загружаются в model context.
Query design и semantic architecture получают только свои компактные
hash-bound projections. Для всех крупных semantic commands `--output`
обязателен, а stdout возвращает только path/hash/size/count receipt.
В material request `source_tz` может ссылаться прямо на единственный уже
собранный Contract v2 JSON. Route preflight проверит manifest и оба sidecar,
переиспользует контракт и не отправит JSON в workbook parser. Смешанный
JSON/XLSX input, повреждённый manifest и несовпадение `tz_format` блокируются
понятной доменной ошибкой.

Query projection v2 сохраняет все тематические/рекомендованные фразы, но
передаёт модели только уникальные TXT/H леммы с importance >40. Зональные
directives агрегируются в targets родительской леммы, а остальные items
закрываются count/hash-сводкой с полным reconciliation в Contract v2.

Normalized intake — ещё не стратегия размещения. Сначала runtime создаёт
полный Semantic Fitness candidate v2, связанный с task/cluster context, а
semantic owner выполняет reason-coded первичный `KEEP`, `REVIEW` или `REJECT`.
`semantic-fitness-primary-project` материализует для него residual projection;
owner получает только этот файл, а не runtime candidate, raw intake или ledger.
После слияния с deterministic dispositions runtime считает все исходные
recommended/thematic phrases; exact duplicate copies считаются отдельно после
наследования canonical primary verdict. Независимый reviewer запускается, если
после первичного отбора осталась хотя бы одна строка `REVIEW`, и получает
только эти спорные строки. Первичные `KEEP` и `REJECT`, включая deterministic
rejects и duplicate copies, не открываются заново. Reviewer закрывает каждую
спорную строку в `KEEP` или `REJECT`; второй вариант не запускает возврат или
пересборку ядра. Empty/symbol-only остаются hard `REJECT`, а duplicate final
verdict/concept совпадают с canonical. Resolved artifact хранит полный
валидированный `primary_selection` и точечный `independent_review`, когда он
нужен; без спорных строк `independent_review: null`. Gate пересчитывается по полному
primary-stage inventory, восстановленному из candidate, deterministic
dispositions и вложенного selection; один SHA без embedded/file-bound bytes не
считается evidence. Затем агент
создаёт Semantic Design v3
только из финальных `KEEP`, а runtime проверяет
полное disposition каждого атома и формирует schema-v2
`writer_ready_semantic_pack`. В него входят zonal lemmas, zone directives,
KEEP-фразы, concepts, ownership, coverage, strategy и provenance. REJECT и
REVIEW фразы в writing handoff не попадают. Pre-fitness query set перед
architecture очищается до final KEEP/model-owned source IDs; query rows без
разрешённых IDs или непустого содержания удаляются, а design/writer-ready
queries и aspects не могут ссылаться на non-KEEP. В ready pack primary `REVIEW`
low path считается как `excluded_review_item_count`, а не unresolved;
`unresolved_review_item_count` всегда равен нулю, а
`reviewed_item_count = keep_item_count + rejected_item_count + excluded_review_item_count`:

Phrase-first literal intersection выполняется до отбора остаточных лемм. После
него writer получает только TXT/H леммы >40 с disposition
`implement`/`covered_existing` и строкой coverage contract. Леммы, исключённые
Semantic Design, остаются planning-only в полной reconciliation, а
blocked/deferred состояния блокируют pack и не превращаются в обязательные
слова для writer.

```bash
python -m super_uk_content semantic-query-project \
  --intake seo-tz-contract.json \
  --task-context task-context.yaml \
  --output semantic-query-projection.json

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

python -m super_uk_content semantic-architecture-project \
  --intake seo-tz-contract.json \
  --review semantic-fitness-review-v2.json \
  --query-set query-set.json \
  --output semantic-architecture-projection.json

python -m super_uk_content semantic-architecture-finalize \
  --run-root .super-uk/runs/material-id \
  --intake seo-tz-contract.json \
  --review semantic-fitness-review-v2.json \
  --projection semantic-architecture-projection.json \
  --draft semantic-architecture-draft.json \
  --output semantic-design.json

python -m super_uk_content validate-semantic-design \
  --intake seo-tz-contract.json \
  --design semantic-design.json \
  --run-root .super-uk/runs/material-id

python -m super_uk_content semantic-writer-ready \
  --intake seo-tz-contract.json \
  --design semantic-design.json \
  --run-root .super-uk/runs/material-id \
  --output writer-ready-semantic-pack.json
```

Blueprint, writer и финальная смысловая проверка используют только этот pack,
а не исходный XLSX, JSONL ledgers или hydrated intake. Финальная сверка
строится кодом как полный join по `item_id` между источником, fitness verdict,
ownership, target blocks и coverage. Модели передаются только действительно
неразрешённые исключения:

```bash
python -m super_uk_content semantic-reconcile \
  --intake seo-tz-contract.json \
  --design semantic-design.json \
  --writer-pack writer-ready-semantic-pack.json \
  --coverage-report semantic-coverage-report.json \
  --text final.md \
  --output final-semantic-reconciliation.json

python -m super_uk_content tz-completion-report \
  --text final.md \
  --writer-pack writer-ready-semantic-pack.json \
  --reconciliation final-semantic-reconciliation.json \
  --output tz-completion-report.json \
  --markdown-output tz-completion-report.md
```

Последняя команда повторно читает именно финальный текст, автоматически ищет
в нём каждую прошедшую отбор лемму и фразу, фиксирует число вхождений и короткую
локацию, сверяет объём и создаёт машинный JSON плюс компактный Markdown. Для
материала без SEO-ТЗ используются только `--text` и `--output`: отчёт всё равно
фиксирует фактический объём и подтверждает, что список обязательных
фраз/лемм отсутствовал.

В материале ровно две проверки смысловых повторов. Первая сравнивает все
смысловые блоки финального content blueprint до writing. Вторая после единого
editorial+semantic pass выделяет из финального текста `H2 + всё содержимое до
следующего H2`, механически строит все пары и отдаёт их отдельному сабагенту в
fresh context. Semantic Design и промежуточные версии текста отдельных
repeat reports не создают. MiniLM может только аннотировать пары и не
сокращает их список.
См. [проверку смысловых повторов](references/semantic-redundancy.md).

См. [расширенный task-report](references/seomeat-task-report.md),
[компактный general-report](references/seomeat-general-report.md) и
[экспорт рекомендованных фраз](references/seomeat-recommended-phrases-report.md).
Отчёт [БАР](references/bar-workflow.md) принимается как расширенный
task-report и используется маршрутами `bar` и `bar-optimize`.

Только для явно выбранного `release_ready` runtime требует deterministic
recovery ZIP с принятым текстом, двумя отчётами проверки смысловых повторов,
TZ completion evidence и всеми source snapshots. ZIP можно восстановить без
исходного Run Pack:

```bash
python -m super_uk_content recovery-build \
  --package material-recovery.zip \
  --material-id material-001 \
  --entries recovery-entries.yaml

python -m super_uk_content recovery-restore \
  --package material-recovery.zip \
  --destination ./cold-restore
```

Handoff становится готовым только после persistence receipts, связанных с
точными hash/size принятого текста и этого ZIP.

## Batch и серии — разные контуры

Batch — параллельная организация независимых задач. План учитывает capacity,
пользовательский предел workers и бюджет, раскладывает задачи по волнам и
создаёт отдельный Run Pack для каждой.

```bash
python -m super_uk_content batch-plan \
  --tasks tasks.yaml \
  --platform-capacity 4 \
  --user-max-workers 3 \
  --output batch-plan.json

python -m super_uk_content batch-init \
  --root ./my-project \
  --plan batch-plan.json

python -m super_uk_content batch-status \
  --root ./my-project \
  --plan batch-plan.json
```

Series Pack, напротив, связывает материалы общим fact core и явно разделяет их
intent, query cluster, semantic owners, angle, CTA и excluded sibling scopes.
Финальный `series-check` вычисляет все `n × (n−1) / 2` пары. Пройти gate можно
только после независимого portfolio review, привязанного к хешу всей pair
matrix, хешам финальных текстов и producer identities.

См. [Series Pack](references/series-pack.md).

## Визуалы

Визуальная ветка выбирает формат по назначению:

- AI raster — hero, обложка, атмосфера и концептуальная иллюстрация;
- SVG — процессы, матрицы, сравнения и точная инфографика;
- deterministic chart — числовые графики, рейтинги и шкалы.

Точные значения и подписи не передаются генеративному raster. Каждый готовый
asset получает manifest с SHA-256, якорем в тексте, alt и источниками данных.
Подробнее: [визуальный контракт](references/visual-contract.md).

## A/B и управление изменениями

Значимое изменение профиля сначала оформляется как Change Preview: старое и
новое значение, пример поведения, вычисленный dependency impact, затронутые
skills, инвалидируемые шаги, варианты rerun и rollback. Применение требует
явного consent receipt. Откат создаёт новую версию, а не стирает историю.

A/B — необязательный инструмент для субъективных решений. Он меняет ровно один
компонент, фиксирует одинаковую среду, пропускает обе версии через hard gates,
прячет baseline/candidate в отдельном sealed key и допускает ответы `a`, `b`,
`tie`, `both_bad`. Результат никогда не активируется автоматически.

Обучение работает по default-deny реестру полей. Поддерживаются ровно четыре
scope: `style`, `humanization`, `research_citations` и `visuals`, которым
соответствуют `/train-style`, `/train-humanization`, `/train-research` и
`/train-visuals`. Поле можно обучать только при явном правиле
`project_trainable`; обычная настройка использует отдельный класс
`configurable`. Неизвестные поля, runtime metadata, глобальные семантические и
типографические политики отклоняются. Проверка делает полный deep diff всех
изменённых leaf fields, поэтому замена родительского объекта не обходит lock.

Подробнее: [обучение, изменения и A/B](references/training-and-ab.md).

## Адаптеры и skill-пакеты

`skills/` содержит самостоятельные инструкции для router, onboarding,
research, semantic analysis, author layer, writing, language/humanization,
quality control, series/batch, visuals, training, change management и
reporting/learning.

`adapters/` связывает эти инструкции с возможностями ChatGPT Work, Claude
Cowork, Codex, Claude Code, Cursor, Antigravity, generic agents,
workbook-control, image generation, semantic SEO и voice-интеграций. Адаптер
определяет способ вызова возможностей среды, но не меняет два режима и hard
gates системы.

Release manifest объявляет 13 self-contained owner-пакетов и один обязательный
standalone verifier. Внутри owner-пакетов есть согласованная копия contracts,
schemas, operational references и детерминированного runtime; verifier связан
с той же release identity. Installation validator пересчитывает full-skill
payload каждого пакета, запрещает смешанные версии и блокирует отсутствие
обязательной роли. Неявный запуск включён у канонического **SUPER UK — Content
System Router**, чтобы обычный запрос на текст в новом чате сначала прошёл
context resolution. Остальные owner-роли вызываются только маршрутом и не
перехватывают запрос самостоятельно.

## Состав репозитория

```text
super_uk_content/   Python runtime и встроенные resources
registry/           режимы, маршруты, skill-контракты и зависимости
schemas/            JSON Schema для основных артефактов
skills/             инструкции агентных ролей
installable-skills/ self-contained пакеты для персональной установки
adapters/           интеграционные инструкции хост-сред
references/         операционная документация
examples/           примеры request, Series Pack и visual spec
tests/              модульные и сквозные проверки
```

Проверка поставки:

```bash
python -m super_uk_content validate-system
python -m super_uk_content validate-installation --skills-root /path/to/skills
python -m unittest discover -s tests -v
```

Финальная граница всегда одна: проверенный пакет для передачи человеку или
внешнему publishing workflow. Публикацию эта система не выполняет.

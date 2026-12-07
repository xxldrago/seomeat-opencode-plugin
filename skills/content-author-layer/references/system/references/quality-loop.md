# Контур выполнения и проверки

Каждый атомарный шаг выполняется по контракту из
`registry/skill-contracts.yaml`: явные `inputs`, `outputs`, `acceptance`, тип
`verifier`, критичность и `max_executions: 3`. Скрытых четвёртых попыток и
непроверенных переходов нет ни в `standard`, ни в `simple`.

## Context gate

До любого производственного шага система отдельно разрешает
`context_scope: auto|project|standalone` и валидирует hash-bound
`context-resolution.json` по одноимённой schema. Этот выбор ортогонален режиму
и не ослабляет ни один контракт, verifier или финальный gate:

- `auto` использует валидный `ready` или `draft` Project Pack; при draft
  сохраняет известные факты и запрашивает только блокирующие пробелы;
- отсутствие Pack в доступном inventory разрешает `standalone`;
- повреждённый Pack, невалидный manifest или недоступный inventory дают
  `blocked`, а не silent fallback;
- явный `project` без Pack запускает onboarding и не переходит в standalone;
- явный `standalone` игнорирует Pack;
- standalone defaults и утверждённые `context_files`/`style_files` фиксируются
  по SHA-256. Источник должен быть назван пользователем либо явно обозначен
  host inventory как context/requirements/style guide; generic files и
  случайный workspace scan запрещены.

И `project`, и `standalone` затем проходят один семейный граф, одинаковые
hard gates и независимый финальный quality check.

## Жизненный цикл шага

1. Исполнитель получает только утверждённые входы текущего шага.
2. Новый кандидат сохраняется как неизменяемый snapshot с SHA-256.
3. Детерминированный checker проверяет измеримые ограничения, если они входят
   в контракт.
4. Независимый агент проверяет смысловые требования для `agent` и `hybrid`
   verifier.
5. Checker result связывается с точным candidate SHA-256 и producer identity.
6. При провале создаётся конкретный список blocker codes и разрешается новый
   кандидат.
7. После третьего неуспешного исполнения шаг получает `blocked` и
   `may_retry: false`.

Возможные решения:

| Статус | Значение |
|---|---|
| `passed` | Все обязательные verdicts прошли, unresolved blockers пуст |
| `repair_required` | Найдены блокеры и использовано менее трёх исполнений |
| `blocked` | Исчерпан лимит либо нарушена обязательная целостность |
| `invalidated` | Входной context binding или зависимость изменились после consented correction |

Повторная проверка неизменённого SHA-256 возвращает `recheck_only` и не
считается новым исполнением. Новый файл с тем же содержимым также остаётся тем
же кандидатом. Изменение требований создаёт новую версию задания и явную
invalidation, а не дополнительную попытку старого шага.

`advance-until-model` выполняет доступные runtime-owned переходы и
останавливается на первой границе, где нужны модель, host tool или явно
передаваемый артефакт. `run-step` раскрывает контракт одного шага без скрытого
продвижения основного маршрута и без права объявить материал готовым.
Пользовательский `custom_route` сохраняет заданный порядок и не сжимается
compact-policy, но обязан оставить финальные hard gates своего формата.

При изменении текста runtime хранит хеши крупных H2-блоков. Для локальной
правки модель повторно получает только изменённые блоки и пары с их участием;
прежние hash-bound решения остальных блоков сохраняются. Полный дешёвый
детерминированный проход семантики выполняется после каждой правки и не даёт
закрыть новый терм ценой удаления ранее закрытого. Все H2-пары blueprint
передаются одному независимому сабагенту одним заданием, без pair-level
dispatch и без shortlist.

## SEOMeat Contract v2 и model isolation

Импорт SEOMeat создаёт bundle из трёх связанных файлов:

- небольшой JSON manifest с workbook binding, counts и reconciliation;
- `*.rows.jsonl`, где каждая физическая строка записана один раз;
- `*.items.jsonl`, где минимальные semantic atoms ссылаются на source row по
  стабильному ID.

Manifest является единственной точкой входа. Перед гидратацией runtime
проверяет его закрытую форму, безопасные относительные ledger paths, SHA-256,
byte size, record count, item-to-row refs и reconciliation. Run Pack сохраняет
immutable snapshot manifest вместе с обоими ledger и связывает каждый файл с
attempt; подмена, потеря или symlink/path escape блокирует integrity. Один
manifest без sidecar bytes не является полным кандидатом.

Hydrated intake существует только внутри детерминированного кода. Raw workbook,
row/item ledgers, raw payloads и legacy полные массивы никогда не входят в
model context. Вместо них runtime компилирует отдельные hash-bound артефакты:

| Этап | Разрешённый semantic input |
|---|---|
| Query design | compact `semantic_query_projection` v2 |
| Semantic architecture | `semantic_architecture_projection` |
| Blueprint, writing, единый editorial+semantic pass и final semantic check | schema-v2 `writer_ready_semantic_pack` |

Query/architecture projections должны доказать полное reconciliation исходных
items, но содержат только сведения, необходимые этому этапу. Query projection
v2 передаёт все фразы, только уникальные TXT/H леммы с importance >40 и
агрегирует зональные directives внутри леммы; остальной inventory закрывается
count/hash-сводкой, а не тысячами модельных строк. Writer pack
содержит zonal lemmas, zone directives, KEEP recommended/thematic phrases,
concepts, ownership, coverage, strategy, aspects, queries, volume guidance и
provenance. REVIEW и REJECT phrases в нём запрещены. Все O(N) CLI-артефакты
записываются по обязательному output path; stdout ограничен receipt с path,
SHA-256, size и counts.

До architecture runtime очищает pre-fitness query set: оставляет только final
KEEP/model-owned `source_item_ids` и удаляет rows без разрешённых IDs либо
непустого query text/intent. Semantic Design и writer-ready queries/aspects не
могут ссылаться на non-KEEP или оставаться пустыми.

В writer-ready pack primary `REVIEW` low path сознательно исключён и считается
в `excluded_review_item_count`, а не в unresolved. Готовый pack всегда имеет
`unresolved_review_item_count: 0`, runtime проверяет равенство
`reviewed_item_count = keep_item_count + rejected_item_count + excluded_review_item_count`,
а на high path `excluded_review_item_count` равен нулю.

После phrase-first literal intersection writer-ready scope дополнительно
сверяется с Semantic Design. Остаточная TXT/H лемма >40 попадает writer только
при disposition `implement`/`covered_existing` и наличии coverage contract.
Архитектурно исключённые леммы и их directives остаются в полной финальной
reconciliation как planning-only; blocked/deferred disposition блокирует
сборку pack и не маскируется.

После проверки готового текста runtime строит финальную reconciliation
детерминированным join по каждому `item_id`: source row, fitness verdict,
disposition, owner, target blocks, coverage и финальный статус. Количество
закрытых items и ledger hashes пересчитываются кодом. Model reviewer получает
только `unresolved_exceptions`; загрузка исходного XLSX или raw ledger для
финального verdict запрещена.

## Checker result

Минимальная доказательная запись содержит:

- непустой `checker_run_id`;
- `candidate_sha256` и подтверждение `candidate_hash_attested`;
- `independent: true` для agent/hybrid gate;
- `deterministic_verdict` и/или `agent_verdict` по типу verifier;
- массив `unresolved_blockers`;
- обязательный `blind_first: true`, когда это указано verifier-контрактом, и
  структурированные `findings`.

Для agent/hybrid gate `checker_run_id` не может совпадать с
`producer_run_id`. Одной декларации «проверено» без identity, candidate hash и
verdict недостаточно. Финальный checker дополнительно сверяется со всей
producer lineage Run Pack и не может совпасть с writer, исполнителем единого
editorial pass или другим upstream-исполнителем. Финальный смысловой review и
полная приёмка координируются как одна финальная проверка; они не создают две
последовательные команды, переписывающие текст.

Для `review-semantic-fitness` checker дополнительно содержит полный
`semantic_fitness_review`: один первичный и один итоговый `KEEP`, `REVIEW` или
`REJECT` на каждую рекомендацию и тематическую фразу, reason codes, gate counts
и hash binding к normalized intake, candidate и primary selection. Первичный
отбор выполняет semantic owner, а не independent checker. Все item verdicts
фиксируются до расчёта gate. Runtime требует отдельный reviewer ID только если
после первичного отбора осталась хотя бы одна строка `REVIEW`. Duplicate copies
наследуют canonical primary verdict. Checker получает только спорные primary
`REVIEW`; первичные `KEEP` и `REJECT`, deterministic rejects и duplicate copies
заморожены и повторно не оцениваются. Checker закрывает спорную строку в `KEEP`
или `REJECT`; нерелевантная строка отбрасывается без возврата ядра на ремонт.
Empty/symbol-only остаётся hard `REJECT`, а duplicate final verdict/concept
совпадает с canonical. Неполный triggered review, unresolved
final `REVIEW`, self-review или изменившийся hash блокируют semantic ownership.
Resolved review содержит полный валидированный `primary_selection` и полный
`independent_review` на high path; на low path второй объект равен `null`.
Runtime повторно проверяет их bytes/hashes, восстанавливает полный primary-stage
inventory из candidate, deterministic dispositions и nested selection, затем
пересчитывает gate; один объявленный hash без embedded/file-bound artifact
недостаточен.

Сам step остаётся deterministic. На low path checker-result не содержит
`checker_run_id`, `agent_verdict`, `independent`, `blind_first` или checker
attestation, а execution identity evidence содержит ровно producer. На high
path он содержит ровно producer и отдельного checker, `agent_verdict: pass` и
`independent: true`; `blind_first` запрещён и здесь, потому что условный
reviewer обязан видеть первичный результат и его причины для перепроверки.
Candidate и resolved review используют schema v2 и обязательно связаны с полным
`task_context`: темой, family, intent, reader job, аудиторией, target URL,
контекстными source items и semantic cluster. Primary selector и условный
reviewer сначала восстанавливают из этого контекста semantic concept исходного
фрагмента. Они не оценивают
морфологию, падеж, согласование, грамматическую естественность, исходный порядок
слов или синтаксическую завершённость и не может использовать их как причину
`REVIEW` или `REJECT`. Ad-hoc review без полного context/hash binding является
диагностикой и не может маршрутизировать, исключать или допускать item.
`record-step` не доверяет переданному флагу прохождения: он заново строит
candidate из последнего активного `generate-seo-task` либо
`normalize-seo-tz-contract`, детерминированно проверяет полный review и сам
записывает hash-bound runtime attestation. Подменённый или отсутствующий
attestation не может пройти через `decide_step`.

## Редакторская калибровка и разнообразие

До blueprint writer получает hash-bound `writer_policy_bundle` со Style Pack.
На этапе выбора стилистики допускается лёгкая run-local калибровка по активному
профилю, утверждённым референсам и явной обратной связи. Результат — короткие
естественно-языковые редакторские рекомендации для текущего материала, а не
машинно подогнанный стилевой шаблон. Калибровка не создаёт отдельного агента,
шага или gate, ничего не активирует в профиле автоматически и не сохраняет
скрытые изменения. Постоянное изменение профиля сначала оформляется как
предложение и применяется только после явного согласия пользователя.

Форма выбирается по задаче читателя. Список полезен для реальных шагов,
критериев, признаков, вариантов или сопоставимых элементов; в других местах
лучше может работать связная проза, таблица, пример или мини-кейс. Количество
списков и форматов не задаётся, а двоеточие перед настоящим списком остаётся
функциональным знаком. Нейтральный ориентир по ритму — естественный контраст
компактных, обычных и развёрнутых предложений и переход между короткими и
развитыми абзацами по функции мысли. Начала фраз и синтаксис меняются при
заметной монотонности. Это не механическое ABAB-чередование. Запрещены стилевые
баллы, числовые цели, диапазоны слов, квоты, распределения длин и частот, а
также переписывание исправного текста ради формального разнообразия.

Все такие правила имеют редакторский статус `advisory`: неприменённая
рекомендация не входит в `unresolved_blockers`, не меняет pass на fail и не
запускает новую редактуру. Блокирующим может быть только явно обязательное
требование пользователя или Project Pack, а также обычные фактические,
безопасностные и контрактные ограничения.

## Русская типографика

Глобальная политика `registry/language-policies.yaml` работает вместе с
отдельной настройкой language profile
`punctuation_usage: {mode, selection_status}`. Допустимы ровно три режима:

- `strict` — рекомендуемый default и основные грамматические случаи: определения, настоящие
  перечисления, названия/заголовки и прямая речь или прямая цитата в зависимости
  от знака;
- `soft` — дополнительно осмысленный контраст,
  следствие, уточнение или пауза для тире, настоящее пояснение для двоеточия и
  условный либо необычный термин в кавычках, когда это действительно помогает
  ясности;
- `free` — без дополнительного античастотного предпочтения, в границах
  корректной русской пунктуации, авторского замысла и явно одобренных
  референсов.

Акцент, сомнение и ирония разрешены во всех трёх режимах. Редактор сохраняет их
формулировкой, синтаксисом или интонацией, а не добавляет кавычки только для
эффекта. Перед настоящим перечислением двоеточие не запрещается. Выбранный
режим не проверяет каждый знак отдельно. В `strict` его три инструкции
обязательны до первого черновика, а детерминированный контур блокирует только
явно повторяющийся рисунок тире, двоеточий или кавычек по всему материалу.
Один естественный знак и функциональное двоеточие перед настоящим списком не
создают blocker. В `soft` и `free` частота остаётся рекомендацией.

У знаков нет нулевой цели, индивидуальной квоты или обязательного независимого
review каждого occurrence. Строгий порог служит только аварийным ограничителем
серийного злоупотребления и не становится редакционной целью. Malformed
unpaired quotation mark остаётся blocker во всех режимах.

Детерминированный `typography_report` по
`schemas/typography-report.schema.json` остаётся связан с точным candidate
SHA-256 и хранит occurrence inventory и исключённые неавторские зоны для
диагностики. Fenced/inline code, URL destinations, HTML attributes, технические
JSON/YAML и source-ledger metadata исключаются из авторского анализа и
сохраняются byte-for-byte. Видимые labels, headings, list items и table cells
остаются авторским текстом. Writer и единый editorial executor исправляют
только реальную неясность, монотонность, строгий overuse blocker или malformed
unpaired quote. Строгий blocker исправляется перестройкой только затронутых
предложений. Механическое удаление тире, двоеточия или кавычек, замена glyph и
изменение защищённого факта ради прохождения запрещены. После содержательной
синтаксической правки перепроверяются изменённые блоки и глобальная сохранность
semantic coverage, facts, protected spans, citations, links, ratings и
calculations.

## Реализация семантических фраз

Для `recommended_phrase` и `thematic_phrase` исходный `text` — неизменяемый
semantic seed и provenance, а не строка для дословной вставки. Semantic Design
v3 сохраняет semantic concept, исходный `item_id`, source location и hashes.
Blueprint, writer, единый editorial executor и read-only final checker могут
склонять слова, менять согласование и порядок, добавлять служебные слова,
естественно встраивать идею в предложение и перефразировать её. Дословное
совпадение не требуется и не имеет приоритета над естественным языком.

Hard gate для таких фраз — детерминированное наличие всех значимых
нормализованных лемм source phrase в одном предложении либо подтверждённое
моделью наличие semantic concept в нужном блоке. Формы, порядок и расстояние
между леммами внутри предложения не важны, кратность сохраняется, а разные
предложения не объединяются. Проверяемая связь
`item_id → block/span → source provenance` обязательна. Для `zonal_lemma`
детерминированная морфологическая проверка остаётся hard gate. Несколько
семантически эквивалентных source items не теряются: одна естественная
реализация может закрывать несколько `item_id`, если каждая связь сохранена.
Детерминированный отчёт первоначально возвращает `needs_semantic_review`, затем
managed preparation закрывает phrase items с sentence-level lemma evidence и
отдаёт независимому checker только остаток. Финальный `PASS` появляется после
закрытия обоих наборов и проверки provenance. Декларация
`already_sufficient` этого требования не отменяет.

## Неизменяемый финальный semantic gate

После того как единый финальный checker закрыл semantic concept для
phrase items, `semantic-reconcile` открывает точные bytes
финального текста и заново считает lexical/morphology coverage,
counts и locations. Переданный checker-ом coverage report может
дать только разрешённые поля independent semantic verdict и evidence;
он не может подменить машинные matches, частоты и автолокации.

Команда обязана записать пересобранный отчёт по
`--rebuilt-coverage-output`. Final reconciliation связывается именно
с этим файлом и SHA-256 точного финального текста. Дофинальный
coverage report нельзя подставить в completion evidence вместо
rebuilt-артефакта.

Когда в запуске есть SEO-ТЗ, `tz-completion-report` fail-closed
требует полную пятёрку зависимостей: normalized intake, Semantic
Design, writer-ready pack, rebuilt coverage report и final reconciliation.
Все пять артефактов переоткрываются, валидируются и
сверяются с принятым content SHA. Отсутствие или подмена
любого из них блокирует финальную приёмку. Без SEO-ТЗ completion
report по-прежнему фиксирует пустой semantic inventory и
фактический объём. Это ужесточение доказательного gate, а не
новый rewrite-этап и не host-level `produce`.

## Что проверяет код, а что агент

| Проверяемое свойство | Основной verifier |
|---|---|
| Хеши, обязательные поля, лимиты, числа, полнота строк, source provenance, формулы и покрытие `zonal_lemma` | Детерминированный код |
| Покрытие semantic concept для `recommended_phrase` и `thematic_phrase` | Runtime закрывает exact и полный sentence-level набор значимых лемм; единый финальный checker получает только смысловые остатки |
| Фактическая опора и соответствие источнику | Код + независимый фактчекер |
| Intent, полезность, композиция, естественность и жанр | Единый независимый финальный checker |
| Смысловые повторы блоков | Код выделяет H2-секции, механически формирует и хеширует все пары; отдельный reviewer проверяет структуру до writing, а финальные пары разбираются внутри той же скоординированной финальной проверки |
| Язык, humanization и стиль | Полный writer policy bundle и run-local редакторская калибровка до blueprint; детерминированные guards проверяют только контрактные ошибки, а рекомендации по спискам, формату, ритму, длинам и синтаксису не блокируют выпуск |
| Полезность визуала | Независимая оценка только когда визуальная ветка активна |
| Финальное качество материала | Один независимый hybrid gate, который координирует final-repetition review и общую приёмку |

Blind-first означает: проверяющий сначала читает полный кандидат без
машинного отчёта, формирует собственные findings, затем получает
детерминированные результаты и сверяет расхождения. Это обязательно для
humanization, языка, стиля и визуальной читаемости.
Стилевые findings с редакторским статусом остаются рекомендациями и не могут
стать `unresolved_blockers` только из-за того, что writer выбрал другую
естественную форму.

Если хост-среда не может дать независимый clean context, критический
субъективный gate остаётся непройденным до другой агентной сессии или
человеческой проверки. Режим `simple` использует отдельный компактный overlay:
контекст и targeted research, полный writer policy bundle, компактный
blueprint, один writer candidate и одна независимая финальная приёмка.
Отдельных humanize, language, editorial rewrite и commercial-as-article
стадий нет. Writer/checker separation и два repetition artifact не
ослабляются.

## Смысловая неповторяемость

В материале ровно две проверки смысловых повторов: готовый blueprint до
writing и финальный текст после единого editorial+semantic pass.
Семантическая архитектура, draft и состояния до/после
редактуры не создают собственных отчётов.

Для финального текста код берёт каждый `H2` вместе со всем содержимым до
следующего `H2` и механически строит `n × (n − 1) / 2` пар. Отдельный
host-сабагент получает полный кандидат и выносит verdict по каждой паре. На
финальном gate этот же execution возвращает полную приёмку материала; второй
последовательный post-writer reviewer не запускается. `verify-semantic-output`
до этого строит только coverage/reconciliation/TZ completion evidence и не
владеет final redundancy report.
MiniLM остаётся диагностическим score и не сокращает pair inventory. Если
blueprint или финальный кандидат исправлен, повторяется тот же gate на новом
SHA; это не добавляет третий этап. Подробный протокол описан в
`semantic-redundancy.md`.

У короткого формата может быть одна содержательная единица. В этом случае
каждая из двух проверок всё равно создаёт hash-bound отчёт с `unit_count: 1` и
нулевым полным pair inventory; дополнительные псевдоблоки ради проверки не
придумываются.

## Локальные gaps и честный прогресс

Каждый unresolved gap публикуется с тремя областями:

- `blocking_now` — что именно нельзя выполнить прямо сейчас;
- `blocked_steps` — только зависимые шаги, которым реально нужен этот input;
- `can_continue_steps` — независимые готовые шаги, которые можно исполнять.

Один gap не переводит весь run в `blocked`. Независимые шаги продолжаются;
терминальный `blocked` допустим только когда критический путь остановлен и
`can_continue_steps` пуст. Статус, число попыток и длительность берутся только
из сохранённых runtime attempts и timestamp-полей. Если timestamp evidence
нет, время объявляется неизвестным. Агент не обещает ETA, не запускает
разговорный таймер и не изображает фоновую работу.

## Терминальные действия

После успешного `final-quality-check` или доказанного терминального `blocked`
без доступного `can_continue_steps` runtime строит material report. В полном
маршруте он также строит reflection; в
компактном маршруте reflection запускается только по явному запросу или
реальному learning signal. Это внутренние терминальные действия, а не новая
попытка контента. Report показывает:

- статус каждого шага и число исполнений;
- незакрытые блокеры;
- resolved context scope, reason и context-binding SHA-256;
- результат Run Pack integrity;
- `accepted_final_sha256` и состояние evidence manifest;
- достигнутый уровень `working|review_ready|release_ready`;
- результат persistence только для явно запрошенного `release_ready`;
- `handoff_ready`;
- `publication_performed: false`.

`final-quality-check` не может пройти по одной декларации checker-а. Один
независимый checker execution создаёт final redundancy report и общий verdict,
после чего runtime открывает завершённый evidence manifest и проверяет два
реальных отчёта: structure и final. Для обоих он заново строит units и полный
pair inventory из immutable blueprint и exact final candidate, затем сверяет
file/report/candidate hashes и reviewer identity. Semantic completion evidence
из `verify-semantic-output` проверяется отдельно и не считается вторым
repetition report.
Если SEO-ТЗ активно, этот же manifest обязан содержать
file-backed normalized intake, Semantic Design, writer-ready pack, rebuilt
coverage report, final reconciliation и TZ completion report, привязанные
к тому же accepted content SHA.

По умолчанию успешный final gate даёт `review_ready` и обычный handoff без
recovery ZIP. Если request явно выбрал `delivery_target: release_ready`,
manifest дополнительно связывает accepted content SHA с material receipt и
deterministic recovery ZIP. Runtime открывает ZIP, проверяет внутренний
manifest и каждый source/report byte, а затем требует persistence receipt,
привязанный к точным ZIP hash/size.

Persistence receipt принимается только через allowlisted provider adapter.
Для `configured_durable_filesystem` корень задаётся runtime-конфигурацией
`SUPER_UK_DURABLE_ROOT`, а путь выводится из безопасных
`persistent_identity/persistent_version`: receipt не может подставить свой
root или локальный readback ref. Runtime сам перечитывает durable bytes,
проверяет size/SHA-256 и сохраняет их неизменяемый readback snapshot.
Декларации `byte_readback_available: false` и local version metadata блокируют
handoff.

`handoff_ready` вычисляется относительно запрошенного delivery target.
Отсутствующий durable receipt не мешает review-ready handoff, но не позволяет
заявить `release_ready`.

Reflection группирует repairs, failures и вмешательства пользователя, но
никогда не меняет Project Pack или bundled standalone defaults автоматически.
Повторяющееся наблюдение сначала становится Change Preview.

# SUPER UK Content System

Load `skills/content-system-router/SKILL.md` for any content-system request.
Use `standard` by default and `simple` only when explicitly selected or
accepted. Never expose Audit or legacy runtime modes.

Resolve `context_scope: auto|project|standalone` independently from
`standard|simple`. In `auto`, a valid ready or draft Project Pack selects
project; no pack selects standalone; corrupt context or unavailable project
inventory blocks. Explicit project never falls back, and explicit standalone
ignores Project Pack. Accept context/style refs supplied by the user or
host-enumerated Project Sources explicitly designated as context,
requirements, or style guides. Never treat generic inventory files as context
or scan arbitrary workspace files.

Validate and hash `context-resolution.json` before route execution. Only a
`ready` resolution may produce an immutable context binding and production
Run Pack; preserve onboarding and blocked outcomes explicitly.

Project Pack is canonical reusable project context; a hash-bound standalone
context capsule belongs only to one Run Pack. Both use the same quality
policy. `simple` and explicit short content shapes use the compact registered
graph: context and targeted research, policy-bound writing, exactly the
blueprint and final repetition artifacts, then one independent final
acceptance. They do not inherit redundant long-article stages. Read the
matching owner skill and atomic contract before every step. Enforce
deterministic and independent-agent checks, maximum three executions, writer
and final-checker separation, direct SEOMeat reconciliation, proposal-only
learning, and handoff-only delivery.

Every business-profile field has a truthful `filled`, `empty`, or
`not_applicable` status. Generation steps consume only the immutable
`business_generation_context` projection. Never pass an empty,
not-applicable, unresolved, or metadata-only business field to semantic
design, research, blueprinting, or writing.

Treat `semantic_fitness` and `semantic_redundancy` as global locked system
policies. Apply the same registry-backed policies in project and standalone
runs. Never write them into Project Pack, expose them as project training or
configuration targets, or honor legacy project overrides.

Create one research unit for every semantic/content block; eight blocks mean
eight independently covered units. Research relevance-first through exactly
two web lanes for every research unit.
Run `general_web` without domain pinning, then run `official_or_primary` as a
separate lane. A domain filter in the second lane requires direct relevance to
the claim; an AI topic alone never justifies pinning OpenAI, Google, or another
vendor. Rank evidence by claim relevance and evidence strength, not by an
automatic official/vendor preference. Project research preferences may refine
selection but must preserve both lanes and evidence gates.

In project scope, the research agent first inspects the knowledge index. When
it is useful, run one additional knowledge search for every research unit and
limit it to company experience, product knowledge, or instructions. Express
the missing information as a semantic question with a rationale; an exact
keyword, SEO phrase, or copied block title is not a valid KB query. A missing
or weak KB may be skipped only with an explicit `missing` or `insufficient`
assessment and per-unit skip reason. Research emits one hash-bound writer
handoff covering every unit; writer receives that handoff, never raw KB.

Keep public research citation projection disabled by default. Never add URLs,
Markdown links, footnotes, or source lists to public prose unless the active
project profile explicitly enables a format. During style setup, ask once
whether sources should be visible and offer `none`, `inline_markdown`,
`numbered_footnotes`, `section_source_list`, and `end_source_list`. Always keep
the internal evidence trail.

Treat every `recommended_phrase` and `thematic_phrase` raw string as an
immutable semantic seed and provenance record, never as a required surface
form. Semantic Fitness must first reconstruct the concept from the complete,
hash-bound task and semantic-cluster context. It must not judge or reject an
item because of morphology, case, agreement, grammar, source word order or
syntactic incompleteness. An ad-hoc review without that bound context cannot
route, exclude or approve an item.

Before semantic ownership, deterministically close exact normalized
duplicates, empty/known unrecoverable noise and metadata/service phrases. Give
the semantic owner only `semantic_fitness_model_projection`, the residual
shortlist, and treat its item-specific reason-coded decisions as the primary
selection, not as independent review. Materialize that projection with
`semantic-fitness-primary-project`; the owner never receives the internal
candidate. Merge decisions with deterministic
dispositions; exact duplicate source phrases inherit the canonical primary
verdict but remain separate denominator items. Let `non_keep` be primary
`REVIEW + REJECT` and `total` be every source recommended/thematic phrase.
Spawn an independent semantic-fitness reviewer only when at least one primary
`REVIEW` remains. The independent reviewer receives the bound primary result
and only those disputed `REVIEW` rows. Primary `KEEP` and `REJECT` decisions,
including deterministic rejects and duplicate copies, stay frozen; an
independent `REJECT` is discarded without returning the kernel for repair. Its input
also contains compact whole-cluster context (`item_id`, text, type and primary
verdict) for every source phrase; cluster IDs alone are insufficient. Truly
empty/symbol-only items remain hard `REJECT`; duplicate copies must finish with
their canonical verdict and concept. Without the trigger, primary `REVIEW` is
excluded from writer-ready semantics but is non-blocking. With the trigger,
unresolved final `REVIEW` blocks. Embed and revalidate the complete
`primary_selection` plus the complete triggered `independent_review`; set the
latter to `null` on the low path. Rebuild the complete primary-stage inventory
from candidate, deterministic dispositions and the validated nested selection,
then recompute the gate. A hash without embedded or file-bound artifact bytes
is insufficient evidence. Never
use a blanket rule that everything else is KEEP.

Treat SEOMeat Contract v2 as a file boundary, not a model prompt. Its compact
manifest binds the source workbooks and exactly two sidecar ledgers:
`*.rows.jsonl` for one copy of each physical row and `*.items.jsonl` for
minimal semantic atoms that reference those rows. Before use or Run Pack
snapshotting, deterministically validate the closed manifest shape and every
ledger path, SHA-256, byte size, record count and reconciliation count. Never
load raw rows, raw workbook payloads, hydrated compatibility views or either
ledger into a model context.

Recognize all three SEOMeat XLSX variants: extended task-report, compact
general-report and `recommended_phrases_semantic_only`. The third variant is a
complete valid intake even when it contains only a `phrase` table plus scoring
and frequency metrics. Import every data row as `recommended_phrase`, preserve
the metrics in source-row provenance, and send the phrases through the normal
Semantic Fitness flow. Missing competitors, zonal lemmas, volume corridors or
other sections are expected in this variant and must not create blockers or be
invented.

Give query design only `semantic_query_projection`, semantic architecture only
`semantic_architecture_projection`, and blueprint/writing/final semantic
checks only the hash-bound schema-v2 `writer_ready_semantic_pack`. The writer
pack must contain zonal lemmas, zone directives and only fitness-approved KEEP
phrases, with concepts, ownership, coverage, strategy and provenance. Build
final SEO-TZ reconciliation as a deterministic item-ID join; a model may see
only explicitly unresolved exceptions. Materialize every O(N) CLI artifact to
an explicit output path and keep stdout to a small path/hash/size/count receipt.

Before semantic architecture, treat the pre-fitness query set as provisional:
prune every `source_item_ids` array to final KEEP/model-owned requirements and
drop query rows with no allowed IDs or empty text/intent. Semantic Design and
writer-ready queries/aspects must neither reference non-KEEP items nor survive
as empty shells.

Downstream semantic design, blueprint, writing, the combined editorial pass and
quality-control agents may inflect or reorder words, add function words,
integrate the concept into natural syntax and paraphrase it. Verbatim insertion
is neither required nor preferred. The hard gate is contextual semantic-concept
coverage bound to the original `item_id` and source provenance. Exact,
ordered-token and morphology-based phrase matches are diagnostic only for
`recommended_phrase` and `thematic_phrase`. Select approved phrases first.
After trimmed literal contiguous-token intersection, deterministic coverage
remains a hard gate only for residual TXT/H `zonal_lemma` requirements with
importance strictly above 40. Intersected lemmas close through the phrase;
other zonal lemmas remain planning/provenance only.

For Russian authored prose, inventory dashes and quotation marks on the exact
candidate, but treat ordinary paired punctuation as an editorial diagnostic,
not a numeric target or release gate. Preserve natural punctuation and rewrite
only clear repetitive or ornamental overuse when the edit improves the text.
Resolve the separate `punctuation_usage` language setting before blueprint and
first draft. Its only presets are `strict`, `soft` and `free`; missing or legacy
profiles use recommended `strict`. `/train-style` may use references to explain a
recommendation, but only an explicit user answer may persist a non-default
choice. All three presets are advisory and keep real lists plus a functional
colon before a genuine enumeration available. Emphasis, doubt and irony are
allowed; express them through wording, context and syntax rather than
decorative quotation marks, without removing the rhetorical effect.
Do not require an independent review for each occurrence. An unpaired
restricted quote still blocks as malformed punctuation; protected facts and
exact spans remain immutable.

Treat semantic coverage, density credit and term locks as separate signals.
Deduplicate phrase aliases by semantic concept before density aggregation and
scale aggregate density requirements to the measured text volume; never force
an impossible sum of independent deltas into a short text.
Use one word-count-bound delivery budget across phrase concepts and residual
lemmas. Residual TXT/H lemmas remain coverage obligations but their density is
advisory unless a lemma is explicitly main. Reader-visible examples inside
code formatting count toward the requested material volume, while they remain
excluded from semantic closure evidence. A passed semantic evaluation closes
its repair lineage. Later changed content receives a fresh
lineage with the same limit of one initial evaluation and two repairs, while a
mere `content-register` without a pass never resets the budget. Promote a
semantic-only lock only from a passed exact-SHA completion report with a
verified evidence span; preserve that span or re-attest only its changed block.

Require exactly two hash-bound semantic-redundancy reports per material: one
for the final blueprint before writing and one for the final text after one
combined editorial and semantic pass. Semantic architecture,
draft and intermediate editorial states do not have separate repetition gates.
For final text, form every unordered pair of H2 sections including all
descendants. A dedicated host subagent in fresh context must adjudicate every
pair; similarity scores cannot filter the inventory. A true one-unit short
material still emits both reports with one reviewed unit and zero pairs.
`verify-semantic-output` supplies coverage, reconciliation and TZ completion
only. The final fresh-context checker produces the final redundancy report and
the full-material verdict in the same execution; do not add a sequential
post-writer reviewer.

Infer business claims from content, not only a caller flag. Commercial family,
brand, offer, price, term, guarantee, promised result and CTA make the evidence
check applicable. `business_claims_required: false` cannot switch it off.

Compile and hash-bind one `writer_policy_bundle` before blueprint construction
and the first draft. It must carry style, language, humanization, author policy
and direct user/project instructions classified as explicit mandatory
constraints or advisory editorial guidance. Keep
`editorial_instructions` separate from `verbatim_constraints`: authorial direct
speech or first-person wording is editorial by default, and only an explicit
exact/verbatim request activates literal-quote verification. Apply language,
humanization and editing together in one editorial pass after writing. By
default, H1-H6 headings avoid the `Тема: пояснение` construction, while colons
remain allowed in ordinary prose and exact user-supplied headings or protected
official titles remain unchanged.
The writer consumption receipt also binds the passed task business contract,
semantic strategy, and complete research evidence bundle before generation.
An empty mandatory policy component or missing upstream hash blocks writing.

Embed `natural-editorial-variation-v2` in the compiled Style Pack before
blueprint and drafting. Choose prose, lists, tables, examples, mini-cases or
another form by reader need. Lists are useful for real steps, criteria, signs,
options and comparable items, but there is no minimum-list quota. Sentence
and paragraph rhythm starts from meaning-led contrast between compact,
ordinary and developed units. Repeated openings, syntax, visible length and
neighboring block forms are reviewed qualitatively for genuine monotony. There
is no fixed short-long alternation, numeric distribution target or release
blocker, and a sound passage must not be rewritten solely to satisfy a
recommendation. Each paragraph owns one micro-thought and is not split or
merged just to manufacture variation.
Blueprint fields such as reader job, main claim and new information are compact
planning metadata for ownership and the first repetition review. They do not
prescribe the same opening, paragraph sequence, length or internal shape for
every section.

Default handoff is `review_ready`. Require recovery packaging and durable
persistence receipts only when the request explicitly selects `release_ready`.
Terminal reports and their reflection are frozen against their source attempt.
Append-only host telemetry may continue after closure but must not invalidate
or regenerate those artifacts. Repeated `report`, `reflect` without new
interventions, and `text-handoff` return the same signed generation; a content
revision archives the whole prior handoff bundle before a new generation.

Use host subagents for independent checkers and batch workers when supported.
A local Python batch plan does not itself prove that workers ran.

Apply training with default deny. Support only `style`, `humanization`,
`research_citations`, and `visuals`, routed by `/train-style`,
`/train-humanization`, `/train-research`, and `/train-visuals`. Train only
fields explicitly classified as `project_trainable`; handle `configurable`
fields as configuration, not training. Reject unknown fields, metadata, and
global locked policies. Compute the complete before/after leaf-field diff so a
parent-object replacement cannot bypass a child lock.

For `/train-style`, use Style Profile v2 only. The agent builds one complete,
evidence-bound candidate with nine Style Core blocks and dynamic overlays,
then asks for one activation decision. Old `register`, `desired_traits`,
`forbidden_patterns`, `structure_preferences` and `bad_examples` fields are
not trainable. Never invent source weights or negative quotations. Store exact
reference snapshots under `project-pack/training/style-sources/`, require every
active rule to resolve to evidence, and compile only core plus overlays that
match the current run. Source contexts and overlay conditions use the closed
format/channel/platform/audience/author dimensions with OR inside one
dimension and AND across non-empty dimensions. Bind the compiled pack before
blueprint construction, not only before drafting. Style rules cannot own SEO, semantic, research,
citation, fact, business, route, safety or global typography behavior.
When style is selected for a production run, reuse this training logic as a
lightweight calibration from approved references and explicit feedback even
without a slash command. Put its result into run-local natural-language
editorial recommendations before blueprinting. Do not add another checker or
generation stage, calculate fit scores, prescribe length/list/syntax quotas,
or activate a persistent profile automatically. A persistent Project Pack
change still follows proposal and explicit consent.

For a series, one shared structure and identical block IDs, types, order and
levels are expected. Never create item-specific block sets for formal
uniqueness. Differentiate page meaning, text, query cluster, reader job, angle,
title and heading wording. One final portfolio checker returns both the shared
final report and full-series acceptance; downstream final QC only verifies and
binds that result and never launches another content checker.

Scope every unresolved gap as `blocking_now`, `blocked_steps` and
`can_continue_steps`; continue independent ready steps and use global `blocked`
only when none can continue on the critical path. Report attempts and elapsed
time only from persisted runtime timestamps. Never invent an ETA, start a chat
timer or imply background work that the host did not record.

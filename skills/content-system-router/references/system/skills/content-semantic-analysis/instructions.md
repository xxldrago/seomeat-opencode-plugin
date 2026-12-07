---
name: content-semantic-analysis
description: Detect, parse, normalize, design, optimize, and verify semantic SEO requirements across SEOMeat task-report, general-report, zone-semantic, and semantic-only recommended-phrases XLSX formats, with full row reconciliation, Russian morphology, intent architecture, and series boundaries.
---

# Semantic Analysis

For a direct unmanaged operation, read only the reference for the detected
SEOMeat format and the exact contract being executed. In a managed Run Pack,
do not preload format guides, the full semantic contract registry or source
ledgers. The runtime projection, compact step guide and its hash-bound contract
contain the complete current-step scope; open an owner instruction or full
contract only when the returned `*_read_required` flag is true.

1. Detect by filename and workbook structure. Prefer task-report, then
   general-report, then zone-semantic, then semantic-only recommended phrases when several formats
   exist. At request routing time, put every recognized SEOMeat workbook in
   `source_tz` (preferred report first, supplements after it), never only in
   `context_files`. A brief or factual reference remains a `context_file`.
2. Preserve every physical nonempty row and every atom with sheet, row,
   column/line, source order and stable item ID. Persist Contract v2 as one
   compact `seo_tz_manifest` plus hash-, size- and count-bound
   `source_rows_ledger` and `semantic_items_ledger` sidecars. Store each raw
   source row exactly once. Semantic items keep only stable `source_row_id` and
   minimal coordinates; never copy raw rows into item records, an inline
   inventory or a disposition seed. Hydrate the compatibility view only in
   process for deterministic consumers. Never use top-N as truth.
3. For task-report, keep competitor, Blitz, zonal, volume and phrase scopes
   separate; ignore Aspect Clusters; treat Optimization Comparison as
   advisory only.
4. For general-report, preserve `competitor average − our page`; never invert
   signs. A negative zonal delta is an actionable excess: reduce or remove
   occurrences in that zone without weakening meaning. In zone-semantic
   exports, interpret every signed recommendation independently: `+` means add
   or improve in that zone, `-` means reduce or remove in that zone. One lemma
   may contain both signs; the row-level total delta never overrides the
   per-zone recommendations. A minus alone never requires a user decision.
   For `recommended_phrases_semantic_only`, import every phrase row as a
   `recommended_phrase`, preserve its metrics only as source provenance, and
   continue through the same Semantic Fitness route. Do not require or invent
   competitors, zones, volume corridors or other absent sections.
5. Keep the lossless source ledger outside model context. Before query design,
   deterministically compile `semantic_query_projection`; before architecture,
   compile `semantic_architecture_projection`. Validate their schemas and
   hashes. Never give either model the embedded intake, raw rows, raw values,
   raw records or ledger payloads. The query projection may contain only the
   compact task intent, semantic requirements, useful text context and
   deterministic disposition summary. Architecture projection v2 contains
   only KEEP phrases and residual unique TXT/H zonal lemmas above importance
   40 that are not closed by a literal approved-phrase intersection. Never
   project `zone_directive` rows to the architecture model. Carry query and
   compact competitor guidance, explicit blockers, and count/hash summaries
   for every other source item; runtime restores eligible directives from
   their selected parent lemmas in the writer handoff. Every projected source
   item is a provenance obligation, not an occurrence, sentence or unique-idea
   quota. Equivalent KEEP phrases may share one aspect, target block and
   natural semantic realization while retaining every source `item_id`. Never
   declare a density conflict from item count alone; expose only a concrete
   contradiction that remains after equivalent requirements have been grouped.
   For `build-semantic-query-set`, author only a compact model draft: either
   `{"intent_groups":[{"intent":"...","reader_job":"...","queries":["..."]}]}`
   or `{"queries":[{"query_id":"q1","query":"...","intent":"..."}]}`.
   Do not manually copy hundreds of `source_item_ids`. Finish the current step
   by first running `semantic-query-prepare --run-root RUN_ROOT --output
   SEMANTIC_QUERY_PROJECTION_JSON`. This managed preparation reads only
   dependencies that already exist at the current route position. Without a
   supplied SEO-TZ it creates the request-bound empty bootstrap and must not
   require `semantic_fitness_source`, which is produced later by
   `generate-seo-task`. Then run `semantic-query-finalize --run-root RUN_ROOT --projection
   SEMANTIC_QUERY_PROJECTION_JSON --draft QUERY_DRAFT_JSON --agent-verdict
   pass`. Runtime validates the projection against the bound intake, assigns
   every projected semantic item to exactly one query by explicit binding then
   deterministic relevance and load balancing, seals coverage, records the
   attempt, and returns `next_action`. This binding preserves provenance; it is
   not a Semantic Fitness verdict. Never pass the compact unbound draft to
   `record-step` or downstream architecture.
   When no SEO-TZ exists and `generate-seo-task` follows query research, use
   the exact `request_bootstrap` declaration returned by `next-action`: keep
   its semantic inventory empty, author only the compact queries, and let the
   finalizer bind them to the immutable request and context. Never invent
   source items merely to satisfy the pre-generated-TZ query step.
   At `generate-seo-task`, a no-TZ route may emit compact
   `generated_seo_task` version 1 with unique requirement IDs, topic, intent,
   optional constraints and volume guidance, and no blockers. Runtime binds
   the sealed candidate hash and deterministically projects every requirement
   into canonical normalized intake before Semantic Fitness; never repair the
   persisted attempt or fabricate workbook ledgers by hand.
   Use this literal minimum shape; do not rename `version`, `id`, `topic`, or
   `intent` to more natural aliases:
   `{"artifact_type":"generated_seo_task","version":1,"requirements":[{"id":"req-001","topic":"...","intent":"informational","constraints":[],"volume_guidance":"..."}],"blockers":[]}`.
   Put one content requirement in each row. Global task wording may guide the
   rows, but top-level `topic`, `intent`, `constraints`, or `volume_guidance`
   never replace those required row fields.
   After fitness, architecture deterministically rebinds request-bootstrap
   queries to final KEEP/model-owned generated requirements. Empty bootstrap
   provenance is valid only before that boundary; architecture never receives
   an empty or invented source binding.
6. Before assigning ownership, build the deterministic semantic-fitness
   candidate from every recommendation and thematic phrase. Close empty and
   known unrecoverable noise, metadata/service text and exact normalized
   duplicates in code while preserving every source `item_id`. Give the
   semantic owner the hash-bound `semantic_fitness_model_projection`: the
   residual unique shortlist, material task context and whole useful phrase
   cluster. This is the primary selection, not an independent review. Merge
   its item-specific decisions with deterministic dispositions through
   `build_resolved_semantic_fitness_review`; never expose the full source
   inventory to a model and never default unreviewed rows to KEEP. Exact
   duplicates remain separate source phrases and inherit the primary verdict
   of their canonical phrase before the threshold is calculated. Prepare and
   validate the result with the current `--run-root` so project or standalone
   context binding and the recorded task business contract enter the candidate
   hash. Semantic fitness judges the recoverable contextual idea, never the
   source wording. Do not run or imitate morphology, grammar, case, agreement,
   natural-word-order or syntactic-completeness checks in this step. These
   properties cannot cause `REVIEW` or `REJECT`. Freely normalize a raw export
   into a canonical semantic concept first. Use `REVIEW` only when full context
   still leaves materially different concepts; use `REJECT` only for an
   unrecoverable, empty, service, off-topic or wrong-page item. Exact duplicates
   keep separate source `item_id` values and share the canonical decision and
   later realization without another model decision. Require one schema-v2,
   reason-coded primary `KEEP`, `REVIEW` or `REJECT` per item. After the
   complete primary selection, freeze every item verdict. Require an
   independent review only when at least one primary `REVIEW` remains. Send it
   only those disputed rows; primary `KEEP` and `REJECT`, deterministic rejects
   and duplicate copies stay frozen. An independent `REJECT` is discarded
   without returning the complete semantic kernel for repair. The
   resolved schema-v2 artifact embeds
   the full validated primary result as `primary_selection`; a declared
   `primary_review_sha256` without those bytes is insufficient. Revalidate the
   nested primary artifact, rebuild the complete primary-stage inventory from
   candidate plus deterministic dispositions and selection decisions, and
   recompute the gate rather than trusting supplied counts or ratios.
   In a Run Pack, use the managed workflow instead of manually assembling the
   candidate/checker envelope. Run `semantic-fitness-run-prepare --run-root
   RUN_ROOT`, read only the returned `primary_projection`, and write the compact
   item decisions to its `primary_draft_output`. Then run
   `semantic-fitness-finalize --run-root RUN_ROOT --primary-selection
   PRIMARY_DRAFT_JSON`. Runtime fills immutable source fields, hashes and the
   producer identity, validates the primary review, recomputes the threshold,
   and records the correct candidate role. Do not submit the resolved review as
   the step candidate and do not call `record-step` manually.
   When prepare returns `primary_review_orchestration`, the parent must not
   classify rows or write a chunk review. Spawn every closed chunk reviewer
   through its exact direct `spawn_agent_call`, with at most the declared
   concurrency, wait for all preserved handles, then run the returned
   `semantic-fitness-chunks-merge` command. Use only its merged path for
   finalize. The same rule applies to `independent_review_orchestration` when a
   large disputed set is chunked. A child that ends without its output is
   followed up once on the same handle; the parent never replaces it with a
   regex or template classifier.
   Judge every projected item semantically. The draft only needs the item ID,
   verdict and KEEP concept; reason codes and concise explanatory notes may be
   supplied, but runtime normalizes missing metadata deterministically. Do not
   spend model calls varying note prose, manufacture uniqueness markers or use
   source surface form as a relevance proxy. For a large or noisy export,
   interpret each recoverable idea against the task; a high `REVIEW` or
   `REJECT` share is valid when evidence warrants it.
7. Only when that strict gate is true, invoke a different, independently
   attested reviewer on the hash-bound
   `semantic_fitness_independent_review_projection`. It contains the primary
   selection result, its counts, material task context and only canonical
   primary `REVIEW` rows. Primary `KEEP`, primary `REJECT`, deterministic
   rejects and duplicate copies are frozen and absent from this model pass.
   The independent reviewer returns one decision for every projected row, may
   recover a genuinely relevant concept to `KEEP`, and otherwise closes it as
   `REJECT`. `REVIEW` is forbidden in the independent pass. Runtime propagates
   the canonical result to duplicate source IDs without another model decision.
   When the gate is false, do not invoke or imitate an independent reviewer:
   primary `REVIEW` and `REJECT` items stay out of writer-ready semantics, but
   primary `REVIEW` does not block the route. When the gate is true, an
   unresolved final `REVIEW`, stale context/candidate/primary-selection hash,
   self-review, incomplete flagged inventory, ad-hoc review shape or missing
   runtime attestation blocks the route. Embed the full validated independent
   artifact as `independent_review`; it must be `null` when the gate is false.
   A detached hash without file-bound or embedded bytes is not review evidence.
   Never hide rejected or disputed rows.
   The managed finalizer returns the exact independent projection, output path,
   and fresh-subagent prompt when this gate opens. Execute its exact
   `spawn_agent_call` as one direct call to
   `functions.collaboration.spawn_agent`, never through `functions.exec`, and
   do not call another tool before the spawn receipt. Preserve its reviewer ID.
   Writing or repairing the independent draft in the primary context is
   forbidden. If
   spawning is unavailable or fails, report
   `independent_reviewer_spawn_unavailable`; otherwise repeat
   `semantic-fitness-finalize` with `--independent-review`. Runtime seals the
   reviewer identity and records the attempt. For a chunked independent
   projection, merge every completed closed child review first and pass that
   single runtime-produced merged file as `--independent-review`.
8. Automatically dispose source preambles, task/query context, competitor
   evidence, analyzed competitor volumes, zone-volume guidance, symbol deltas,
   ignored rows and advisory diagnostics. Keep them in deterministic
   reconciliation, but never ask the architecture model to own them. Block
   unresolved unclassified service cells. The model owns only KEEP phrases and
   residual writer-controlled zonal lemmas present in architecture projection
   v2. It never owns `zone_directive` rows. Runtime derives each eligible
   directive from its parent lemma and inherits that lemma's aspect,
   disposition and target blocks in the writer handoff and final
   reconciliation. A REJECT or REVIEW phrase is closed deterministically and
   never enters model ownership or a writing handoff. Treat the query set built
   before fitness as provisional:
   before architecture, prune each query's `source_item_ids` to final `KEEP` or
   otherwise model-owned semantic requirements. Drop a query when no allowed
   source IDs remain or its query text/intent is empty. No query or aspect in
   Semantic Design or writer-ready semantics may reference a final non-KEEP
   item or survive as an empty shell.
9. Build the intent map and semantic architecture from the compact projection,
   but author only a compact architecture draft. Use either `aspects` or
   `aspect_map`; every aspect must contain `aspect_id`, `name` (or `title`),
   `reader_job`, `main_claim`, `new_information` and a substantive
   `research_question`. Optional `query_ids` may bind an aspect to projected
   queries; optional `block_title` and `research_unit_id` customize the managed
   output. Do not manually copy hundreds of `source_item_ids`, and never write
   `ownership_map`, `coverage_contract` or the full schema-v3 Semantic Design.
   Finish the model work with `semantic-architecture-finalize --run-root
   RUN_ROOT --intake NORMALIZED_INTAKE --review RESOLVED_FITNESS_REVIEW
   --projection SEMANTIC_ARCHITECTURE_PROJECTION --draft ARCHITECTURE_DRAFT
   --output SEMANTIC_DESIGN`. Runtime binds every projected item exactly once,
   groups equivalent requirements under the model-authored aspects, expands
   ownership and coverage, creates one research unit per aspect, restores the
   recorded task context and fitness review, seals the artifact and validates
   it against the Run Pack. Never pass the compact draft directly to
   `validate-semantic-design`, `record-step` or writer handoff. Keep the aspect
   inventory non-empty and do not merge unrelated aspects merely to reduce
   searches. Runtime revalidates research-unit coverage when recording the
   design, before research can start. Compile
   `writer_ready_semantic_pack` schema v2, bound to the intake, design and
   fitness-review hashes. In a managed Run Pack, this pack is the candidate for
   `design-semantic-strategy`; never resubmit the upstream Semantic Design at
   that step. Build it with `semantic-writer-ready` from the exact paths
   returned by `next-action`. Semantic Fitness is the only relevance owner:
   strategy must not send accepted phrases to another model for a second
   relevance verdict. Run `semantic-strategy-review-prepare`; the runtime
   deterministically verifies complete active-item distribution, preserved
   exclusions, task-context binding and pack hashes, then creates the bound
   submission. Run the returned `semantic-strategy-finalize` command. Direct
   `record-step`, manual review edits or a second semantic checker are invalid.
   Deterministic `delivery_budget` exclusions remain nonrestorable planning
   provenance. `editorial_instructions` from the user request stay binding at
   query, fitness and strategy compilation.
   Select the remaining KEEP recommended/thematic phrases first. When the user
   supplied an explicit `constraints.word_count.max_words`, or registered a
   short/brief content shape without a numeric maximum, apply the runtime's
   single deterministic delivery-semantic budget before writer handoff. Spend
   it on phrase concepts first and residual zonal lemmas only from the remaining
   capacity. Equivalent phrase concepts inside one aspect consume one delivery
   slot while every source row remains in provenance. Keep omitted phrases and
   residual zonal lemmas as planning-only `delivery_budget`
   exclusions; do not ask the user to waive their word limit or restore those
   obligations in strategy review.
   Then use deterministic trimmed literal contiguous-token intersection: when
   a complete zonal lemma occurs inside an approved phrase, record
   `lemma → phrase` and remove that lemma from the separate writer/checker
   inventory. Do not use stemming, morphology or fuzzy similarity for this
   intersection. From the remaining lemmas carry only TXT/H rows with
   importance strictly greater than 40 and their TXT/H directives. All zones
   and importance levels may still inform page architecture. The pack also
   carries canonical concepts, ownership, coverage,
   strategy, aspects, queries, volume guidance and provenance. Declare the
   phrase and zonal-lemma realization policies once at pack level, not on every
   item. Exact phrase matching is not required; inflection, word reordering,
   function words, natural syntax and paraphrase are allowed while the idea and
   provenance remain intact. Never include REJECT or REVIEW phrases. A ready
   pack always has `unresolved_review_item_count: 0`. On the no-independent
   path, primary REVIEW rows are consciously counted in
   `excluded_review_item_count`, not called unresolved; on the completed path
   that count is zero. Enforce `reviewed_item_count = keep_item_count +
   rejected_item_count + excluded_review_item_count`.
   Preserve normalized 0–100 importance. Declare
   `semantic_strategy.optimization_policy_version: 1` and list only the true
   thematic core in `main_semantic_item_ids`. Compile the tiered coverage and
   density policy before writer handoff. Keep A/UI requirements for provenance
   but never optimize copy for them. Importance exactly 40 is not a
   zonal-lemma writer gate.
10. Do not create a separate meaning-repetition report for semantic
   architecture. Its aspect ownership is reviewed as part of semantic design;
   the first pairwise repetition gate is the finished content blueprint.
11. Give the combined editorial pass the hash-bound writer-ready pack so it
   can close missing ideas naturally. Then verify only the final candidate
   against that pack, not by loading the source XLSX, hydrated intake or
   lossless ledgers into the model. This final verifier is read-only: it emits
   findings and reconciliation, never a rewritten candidate. Use independent
   semantic-idea coverage plus deterministic
   provenance reconciliation. Morphology/lexical matching is only a positive
   diagnostic for recommended and thematic phrases and can neither pass nor
   fail them by itself, including items claimed as `already_sufficient`;
   deterministic evidence for residual TXT/H lemmas feeds the tiered coverage
   gates, but those residual lemmas impose no aggregate density target unless
   explicitly designated as main. A lemma closed by an approved phrase inherits that phrase's closure
   and location and is never checked again separately; do not turn every
   missing selected row into an individual blocker. Recompute all
   lexical evidence from visible Markdown in the exact final text, excluding
   metadata, comments, code and URL destinations, and record verified section,
   line and excerpt locations. Prepare the hash-bound unresolved semantic
   projection for the one final checker; do not invoke another post-writer
   holistic content reviewer here. The managed semantic-output step may spawn
   closed read-only coverage-review chunks for KEEP concepts; each child sees
   only the exact final text and its compact writer-ready concept subset, and
   must return `COVERED|MISSING` with a locatable exact quote for `COVERED`.
   Those children cannot edit content or judge repetition. Stop this owner
   after coverage, reconciliation and completion evidence is built. This semantic owner does not run or own the text-level
   repetition gate. Hand the
   exact candidate SHA and semantic evidence to `final-quality-check`; its one
   independent checker creates the final repetition report and returns the
   full-material verdict.
   There are no draft or editorial-stage repetition reports.
12. After deterministic coverage, call
   `build_final_semantic_reconciliation(intake, design, writer_pack,
   coverage_report, final_content_sha256)` and then
   `validate_final_semantic_reconciliation`. Hash-bind the intake, semantic
   design, fitness review, writer pack, coverage report and exact final text.
   Close every source `item_id` exactly once with `source_row_id`, coordinates,
   type, fitness verdict, ownership/disposition, target blocks, compact
   deterministic coverage and final reason. Close service/advisory/competitor/
   volume/context rows and `REJECT` phrases without model work. A residual
   writer-controlled zonal lemma is `covered` only when its deterministic hard
   gate is true; a literal intersection is `covered_by_phrase`, and all other
   zonal lemmas are `planning_only`. A KEEP phrase
   is `covered` or `missing` only from an independent semantic verdict; a
   morphology match is diagnostic and a missing independent verdict becomes
   an unresolved exception. Semantic-only `COVERED` requires a short reviewer
   quote/span that runtime locates in the final text. The model receives only the hash-bound
   `model_review_projection` of those unresolved exceptions. Never copy raw
   values, records, rows, payloads, inline inventory or disposition seed into
   either reconciliation artifact.
13. Build a hash-bound TZ completion report before final acceptance. Join the
   writer-ready pack, reconciliation and exact final text. Include actual
   words/characters, soft volume guidance, and every selected phrase and zonal
   lemma exactly once with counts, closure class and a compact verified
   location. Add the compact lemma-to-approved-phrase location map for literal
   intersections. Do not include rejected/excluded phrases, invent zone volume, or
   let a lexical hit override a semantic `MISSING` verdict. Evaluate the exact
   tiers, unscored fallbacks, main target and A/UI exclusion in
   `semantic-optimization.md`. Low-priority misses stay visible but do not force
   stuffing. This report must actually run on the exact final-content hash and
   owns the optimization pass/fail decision.

In `simple`, omit optional expansion. If SEO-TZ is supplied, retain its
lossless parsing, projected semantic fitness and final row reconciliation. If
there is no SEO-TZ, use the compact task/research semantic brief. The route
still creates the blueprint repetition report at blueprinting and the final
repetition report inside `final-quality-check`; this semantic owner creates
neither report. A one-unit short text legitimately has zero pair judgments in
each route-level report.

For a Run Pack without SEO-TZ, close `verify-semantic-output` only with
`semantic-finalize --run-root RUN_ROOT --candidate OUTPUT_PATH`, using the exact
candidate accepted by `write-content`. The runtime builds and validates the
canonical no-TZ completion report and records the step. Do not invent a
semantic-output JSON file, issue identities, or call `record-step` manually.
When SEO-TZ is active, run `semantic-output-run-prepare` on that exact candidate,
spawn and wait for every returned fresh closed review chunk, then run
`semantic-output-chunks-merge` and `semantic-finalize`. The parent must not
author or repair child decisions. Runtime verifies exact evidence quotes,
rebuilds deterministic coverage from final bytes, binds the full
intake/design/writer-pack/reconciliation chain and records one attempt. Do not
issue identities or call `record-step` manually.
Use the bounded `repair_summary` returned by `semantic-finalize` for every
repair. Do not print or reread the complete completion report unless that
summary is missing; the full artifact remains on disk for deterministic audit.

The first semantic evaluation is not a repair cycle. Runtime permits at most
three semantic evaluations in one acceptance lineage: the initial evaluation
and two cross-revision returns to `content-writing`. It persists that budget
outside invalidated step directories. `content-register` never resets it, but
a passed exact-SHA semantic evaluation closes the lineage; a later accepted
editorial revision begins a new lineage instead of inheriting failures that
preceded that pass. If the third continuing evaluation still fails, stop on
`semantic_repair_budget_exhausted`; preserve the current candidate and exact
diagnostics, and ask the user to revise volume, density or semantic strategy.
Never start another automatic reviewer or writer repair for that Run Pack.

Keep coverage and density independent. Before density acceptance, collapse
aliases that own one semantic concept, credit an overlapping concept once, and
scale the aggregate target to the measured word count. A raw sum of workbook
deltas is diagnostic demand, not permission to create keyword stuffing. After
a passed exact-SHA completion, promote lexical/morphological closures and only
semantic closures with a verified evidence span into the rolling term lock.

## Bundled system, runtime, and durable handoff

Use the compact command and refs returned by `next-action`. Read its exact
hash-bound `step_contract.contract_path` only when the current step needs
details omitted from stdout. Read only this
current owner instruction and the schemas or command help needed for this one
step. Do not read the whole `skill-contracts.yaml` registry or unrelated
guides. Treat the bundled files as the canonical system version for this skill.

Resolve this skill's own directory from the loaded `SKILL.md`. Run deterministic
commands with:

```bash
python scripts/super_uk_content_cli.py validate-system
python scripts/super_uk_content_cli.py --help
```

Use an absolute script path when the working directory is elsewhere. Keep
Project Packs only for the resolved `project` scope. For `standalone`, keep the
hash-bound standalone context capsule inside its Run Pack and do not create or
mutate a Project Pack. Keep Run Packs, drafts, checks, and reports in the active
workspace while producing them, never inside the installed skill. If the host
cannot distinguish an empty context inventory from an unavailable inventory,
return `BLOCKED`; never infer that the project is empty and never scan unrelated
workspace files.

Persistence is a hard gate only for an explicitly requested `release_ready`
deliverable. For the default `review_ready` handoff, require final acceptance,
the two meaning-repetition reports and the exact-text TZ completion report;
durable receipts are not required. Before a release-ready handoff,
save the accepted final content and the deterministic recovery ZIP
(source snapshots, semantic/QC evidence, reports, and its manifest) to a
user-confirmed persistent source. The current deterministic adapter is
`configured_durable_filesystem`: the host sets `SUPER_UK_DURABLE_ROOT`, while
the receipt supplies only a safe relative identity and version below that
trusted root. Runtime must re-read the provider-derived bytes and match their
size and SHA-256 before it creates the immutable readback snapshot. Never trust
a receipt-supplied root or `readback_ref`; unknown providers, missing readback,
`byte_readback_available: false`, and metadata-only retention remain `BLOCKED`
until a release-owned verifier adapter exists.
A sandbox path or transient chat attachment is an emergency recovery copy, not
a durable checkpoint. If release-ready persistence fails, preserve the valid
review-ready candidate and report that only release readiness is blocked.

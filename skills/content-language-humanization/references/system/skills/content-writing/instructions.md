---
name: content-writing
description: Build blueprints, draft, edit, and specialize SUPER UK articles, commercial pages, and evidence-based ratings from approved semantic, business, research, style, and author-layer inputs. Use for production after planning inputs pass.
---

# Content Writing

Read `references/system/references/semantic-redundancy.md`,
`references/system/references/semantic-optimization.md`, and
`references/system/registry/language-policies.yaml`.

Use contracts `build-content-blueprint`, `write-content`, `edit-content`,
`verify-commercial-page`, and `calculate-and-verify-rating`.

Before blueprint or drafting, compile a run-local Style Pack from the exact
active Style Policy v2 hash. Include `style_policy.style_core` plus only overlays
whose declared format/channel/platform/audience/author conditions match the
current task. Values inside one dimension are alternatives; all non-empty
dimensions must match together. If no overlay matches, use core only. Never load every overlay,
average sources or invent blending weights. If equally applicable overlays
contradict each other, keep the already valid core style and record the
conflict as a non-blocking editorial uncertainty. Do not guess a blend and do
not interrupt production. Invalid persistent overlay combinations are rejected
when the profile candidate is checked, while the currently active valid profile
remains usable. Record the profile hash, selected overlay IDs, pattern IDs and
good example IDs in the Run Pack.

For a project run, use only the hash-bound `inputs/style-instructions.json`
compiled by runtime and shaped by
`references/system/schemas/style-instruction-pack.schema.json`. For a standalone run, use
the neutral Style Policy v2 in
the standalone context capsule plus any explicitly snapshotted `style_files`
as run-local requirements. Do not persist or activate a project profile from a
standalone writing request; `/train-style` requires an explicit Project Pack.

Use this compiled pack while building the blueprint as well as while drafting.
Expose applicable paragraph and article patterns before accepting the
blueprint so the author can consider them early. Only an explicitly mandatory
user or brief rule becomes an acceptance condition; `preferred` and
`situational` patterns remain editorial recommendations. Do not postpone
whole-material style until the writing step.

Read `editorial_recommendation_policy` from the compiled pack. It is an
editorial aid, never a checklist gate. During style selection, calibrate it
from approved references, the active Style Policy and explicit user feedback
as run-local natural-language recommendations. Do not calculate fit scores,
sentence or paragraph length targets, syntax distributions, source weights or
format quotas. Do not persist or activate this calibration without the normal
Project Pack proposal and explicit consent.

Read the resolved `punctuation_usage` from the language component before the
blueprint and first draft. It is separate from Style Policy and must contain
one of `strict`, `soft` or `free`; an unanswered project choice uses `strict`
as `default_recommended`. In strict mode, restricted punctuation constructions
are a hard quality gate. Soft and free modes keep the same report advisory.

Use the selected natural-language patterns and exact good examples by their
text function; do not imitate source subject matter or copy an example as a
template. Style instructions cannot override the current task, approved
semantics, facts/evidence, business context, route, research/citation policy,
language policy or any global quality gate.

1. Before blueprint construction or writing, load only the runtime-generated
   `writer_semantic_projection` returned in `runtime_required_inputs` or
   `writer-prepare.input_paths.semantic_strategy`. It is hash-bound to the
   validated schema-v2 `writer_ready_semantic_pack` retained as a runtime
   sidecar. Do not open that full sidecar, the original XLSX, raw row ledger,
   excluded inventory or full SEO-TZ contract in a model step. Use every row in
   `phrases`, `zonal_lemmas`, aggregated `zone_requirements`, queries, aspects
   and volume guidance as the complete model-facing semantic handoff. Stop
   adding occurrences at the target; never pad text to exceed density or close
   an omitted planning-only row.
2. Build a blueprint that assigns every required semantic, business and
   evidence item to a block or explicit exception. Record a reader job, main
   claim, new information and recap decision as compact planning metadata for
   each block. These fields support ownership and the first repetition review;
   they are not a repeated prose recipe and do not require every section to use
   the same opening, paragraph sequence, length or internal shape. Also choose
   a likely presentation form by reader need: prose, a list, a table, an
   example, a mini-case or another useful form. Use lists for genuine steps,
   criteria, signs, options or comparable items. There is no required number
   of lists, and the selected form may change during writing when another form
   reads better.
   A minimal blueprint candidate is one JSON object with
   `schema_version: 1`, `artifact_type: content_blueprint`, and `blocks`; every
   block contains `block_id`, `title`, `reader_job`, `main_claim`,
   `new_information`, and `recap_allowed`. Use the exact runtime scaffold when
   it supplies additional fields. Do not inspect tests or sibling runs to infer
   this shape.
   Store blocks in a non-empty JSON `blocks` array. Every block must have a
   unique non-empty `block_id` plus non-empty `reader_job`, `main_claim` and
   `new_information`; use `title` for its heading. `recap_allowed` is optional,
   but when it is `true`, add a non-empty `recap_reason`. This is the complete
   runtime shape required by `blueprint-review-prepare`; do not search for a
   separate content-blueprint schema.
3. Mechanically build every blueprint-block pair and use the host subagent
   mechanism to send the complete task to a new
   `semantic_redundancy_reviewer` in fresh context. Accept only
   its hash-bound report with no harmful duplicate, overlap or contradiction.
   For the Run Pack blueprint gate, do not assemble identities, task hashes,
   evidence manifests or `record-step` arguments by hand. Run the exact
   `blueprint-review-prepare` command returned by `next-action`. Its result
   returns an exact `spawn_agent_call`: make that the very next direct tool call
   to recipient `functions.collaboration.spawn_agent`, exactly once and never
   through `functions.exec`. Do not call another tool before the spawn receipt;
   preserve its reviewer ID. The subagent validates its response with
   `blueprint-review-submit` and creates the atomic submission receipt; only
   then run `blueprint-finalize`. The main agent must never write or repair the
   independent review file itself. If `spawn_agent` is unavailable or fails,
   leave this step blocked with `independent_reviewer_spawn_unavailable` and do
   not draft. The runtime binds the reviewer to an immutable prepared candidate
   snapshot, so do not edit the source blueprint until its submission is sealed.
   When completing a repair review, preserve every prefilled
   `repair_lineage.previous_pair_id`, fill its resolution and explanation, and
   write the review JSON with one complete file operation; never target the same
   path more than once in one `apply_patch` call.
4. Write only from the current blueprint, its bound writer-ready semantic pack
   and approved profiles. Preserve
   protected facts, structure, ratings and author-layer boundaries. Treat every
   recommended/thematic source phrase as a semantic seed, not a protected
   string. Do not paste awkward source wording for formal coverage. Freely
   change case, number, agreement, word order, function words and surrounding
   syntax, or paraphrase it naturally. Preserve the approved semantic concept,
   `item_id`, source provenance and item-to-block/span mapping. Write approved
   phrases before considering residual lemmas. One natural span
   may close several equivalent source item IDs.
   Final semantic preparation closes a phrase deterministically when all its
   significant normalized lemmas occur, with multiplicity, anywhere inside
   one sentence. Do not ask a model to recheck those rows; independent semantic
   review receives only the unresolved remainder and handles true paraphrases.
   In a Run Pack, run `writer-prepare` with the intended output path before
   creating or changing the candidate. Read only its exact `input_paths`, then
   write the candidate, satisfy any returned `objective_constraints` using the
   runtime word-count method, and run `writer-finalize`. For a registered final
   repair, re-read those inputs and finalize the already repaired candidate
   without making a meaningless extra edit. The runtime creates the consumption
   receipt and execution identities. It also checks the accumulated semantic
   term lock before accepting every writer repair. In simple or custom routes
   without `edit-content`, the accepted writer candidate establishes or expands
   that rolling lock; in standard routes the combined editor owns promotion.
   Never construct those records by hand and never call `record-step` directly
   for `write-content`.
5. Keep claim-to-evidence links in the internal ledger, but do not project
   research URLs into reader-facing text unless the resolved research profile
   has public_projection.enabled: true with an explicit non-none format. The
   safe default is no inline links, footnotes or source lists. Do not infer
   permission from the presence of URLs in the Evidence Pack.
6. For Russian authored prose, follow the selected functional punctuation
   preset. In `strict`, reserve punctuation for basic grammatical functions:
   definitions, genuine enumerations, names/titles and direct speech or direct
   quotation as applicable. In `soft`, also use a dash for a meaningful
   contrast, consequence, clarification or deliberate pause; a colon for a
   real explanation; and quotation marks for a genuinely conditional or
   unusual term when they improve clarity. In `free`, add no anti-frequency
   preference beyond correct Russian punctuation and the author's or approved
   reference's intent. Emphasis, doubt and irony are allowed in every mode;
   express them through wording, context and syntax rather than adding
   quotation marks solely to manufacture those effects. A colon before a
   genuine list remains useful. Keep the candidate-bound inventory, but do not
   aim for zero or request an independent review for each natural paired
   occurrence. Do not delete or swap punctuation mechanically, and preserve
   facts, exact spans, citations and verbatim quotations. Repair an unpaired
   restricted quote as malformed punctuation.
   Reach the page task in the opening paragraph. Do not precede it with a
   generic history, broad market observation, definition the reader already
   knows, or a promise about what the article will discuss. A longer opening is
   valid only when its concrete evidence or scene is necessary for the next
   decision.
7. In the single combined editorial pass, look qualitatively for monotonous
   neighboring block forms, repeated sentence openings, recurring syntax and
   unnecessarily uniform sentence or paragraph rhythm. Let compact, ordinary
   and expanded sentences contrast naturally; let compact and developed
   paragraphs follow the movement of the thought. Do not impose an ABAB
   sequence, length range or distribution. Vary only where the change improves
   clarity, emphasis or genre fit. Do not rewrite solely to satisfy a
   recommendation, and do not fail the material because a recommendation was
   not used.
8. For commercial pages, preserve offer, proof, objections and CTA; do not
   turn the page into an article.
9. For ratings, consume the sealed
   `research_evidence_bundle.rating_research` as the complete candidate
   universe and evidence catalog. Its count must match
   `rating_candidate_count`, and every candidate must already have the two
   research lanes plus source-bound availability, capability, and pricing
   facts. Freeze one neutral criteria set and anchored rubric before scoring,
   recalculate scores, and prevent a predetermined winner. Do not substitute a
   convenient product list or defer missing candidate research to drafting.
10. After the combined edit, hand off the exact final candidate and stop this
    owner. The writer must not run or own the second semantic-redundancy gate.
    `final-quality-check` segments `H2 + everything below it until the next H2`,
    builds all `n*(n-1)/2` pairs and gives the complete inventory to its one
    fresh-context checker. That same checker response contains the final
    redundancy component and full-material acceptance. Do not add draft,
    pre-edit, post-repair or sequential post-writer reviewer gates; repair and
    rerun only the failed final gate on a new candidate SHA.
11. Re-run affected semantic, factual, commercial/rating, citation-projection
   and language checks,
   including the typography report on the new candidate hash.
   Bounded lexical and morphology hits may close deterministically with their
   verified location, including inflection and supported word-order changes.
   A phrase with no such evidence requires independent semantic-idea coverage
   with provenance; an unsupported paraphrase is never auto-closed.
12. Stop after the third failed candidate for a step. For
    `verify-semantic-output`, the runtime budget spans archived content
    revisions inside the current acceptance lineage: the initial evaluation
    may grant at most two writer repairs, for three evaluations total.
    `content-register` does not reset it; a passed exact-SHA semantic evaluation
    closes the lineage, so a later editorial revision does not inherit older
    failed attempts. On
    `semantic_repair_budget_exhausted`, preserve the candidate and diagnostics
    and return control to the user without another edit or semantic reviewer.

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

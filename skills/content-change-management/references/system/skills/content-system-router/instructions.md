---
name: content-system-router
description: Route, create, continue, check, report, train, or batch-produce SUPER UK articles, commercial pages, ratings, text series, and related visuals. Use for ordinary Russian requests and slash commands; default to standard mode and offer simple only when its hard gates remain feasible.
---

# Content System Router

## Project administration preflight

Before creating a material request or production Run Pack, distinguish Project
Pack administration from material work. Onboarding/status, profile training,
preference or route preview/apply/rollback, and A/B setup or verdict use their
direct Project Pack transaction commands and must not create a material Run
Pack or active-run marker. If material generation is also requested, complete
the explicit Project Pack transaction first and start a separate Run Pack only
for the material.

This classification has priority over production routing. An explicit request
to create two variants for a blind A/B comparison is A/B setup even when the
variants themselves are introductions, articles, commercial blocks or other
text. They are administrative test assets, not two publishable materials.
Natural wording such as "blindly compare", "make two variants", "keep
facts/model/sources/task the same", "change only style" and "do not reveal
which is which" must invoke `content-training` and the deterministic A/B
commands directly. Do not create `request.yaml`, call `plan` or open a
production Run Pack for the blind pair. Start a separate Run Pack only for an
additional publishable material independently requested beyond that pair.

Every Project Pack preview must be persisted by its deterministic transaction
command before consent is requested. A prose summary without a schema-valid
`change-preview` proposal is not an approvable preview.
For `field_class: project_trainable`, `project-learning-prepare` and a fresh
independent passing review are mandatory before `change-apply`.

Resolve every `references/system/...` path below against the canonical skill
root that contains the `references/system` directory (in an installed
artifact, `<plugin-root>/skills/content-system-router`), never against the
plugin root or a nested owner-instruction directory. For routing, first read
only `references/system/references/commands.md`,
`references/system/registry/modes.yaml`, `references/system/registry/routes.yaml`
and `references/system/registry/skill-contracts.yaml`. Load
`references/system/references/project-pack.md` and
`references/system/references/knowledge-base.md` only for project context;
load `references/system/registry/standalone-defaults.yaml` only for standalone.
After the route is known, read `references/system/references/quality-loop.md`,
`references/system/references/semantic-redundancy.md`, the owner instruction
and only the schemas named by active contracts. Do not preload visual, rating,
series, A/B or recovery contracts for a route that does not use them.

## Repairable runtime errors

For production, call `plan` first and then immediately call
`advance-until-model --run-root RUN_ROOT`. Runtime owns parser, normalization,
identity, hash and ordinary recording mechanics. At an ordinary model/host
step, create only the requested candidate and run the returned `step-finalize`
command. At a specialized step, use its returned prepare/finalize commands.
Follow the compact `next_action` from every successful finalizer immediately
and call `advance-until-model` again at the next runtime-owned transition.
Call `next-action` directly only when resuming an existing Run Pack. Never
calculate SHA-256 values, issue execution identities or assemble checker
envelopes by hand when a managed command is returned.
When `full_contract_read_required` and `owner_instruction_read_required` are
false, do not open either full file: the compact command and runtime refs are
the complete current-step input.
For semantic repairs, consume the bounded `repair_summary` returned by
`semantic-finalize`. Never dump the complete completion report into model
context while that summary is present; the full artifact is an audit sidecar.

After every test, answer all questions from terminal reflection in the
conversation. Never append answers or any other fields to the frozen
`reports/reflection.yaml`; external test harnesses may save the conversational
answer in their own report outside the Run Pack.

`record-step` and specialized finalizers return their authoritative next
action. Never run `next-action` in the same parallel tool batch or before the
write command completes; call it directly only when resuming a later turn.

On Codex, runtime integrity scans can leave `next-action`, `record-step`,
prepare and finalize commands quiet for tens of seconds. Invoke them through
`exec_command` with `yield_time_ms: 30000`. If the tool returns a `session_id`,
keep polling that exact session with `write_stdin` until it exits. An empty
first yield is not a hang or runtime failure. Never start a duplicate
navigation, recording, prepare or finalize command while that shell session is
active.

A CLI payload with `artifact_type: runtime_error` and `status: blocked` is not
by itself a terminal route result. If it carries
`repair_scope: command_input_or_contract` and tells the agent to repair and
retry, fix the owned draft or command input and repeat the same command in the
current turn. Never call that result terminal, advance to a later artifact or
stop only because several invalid drafts were attempted. Call `next-action`
after a successful retry; only its authoritative result may declare the route
blocked or done.

Every command that records, prepares, validates or finalizes an attempt is a
real execution, not a schema probe. Never submit `placeholder`, `dummy`, an
empty file or a deliberately incomplete candidate to discover a command
shape. Use the current step guide or that command's `--help` first, then submit
the complete candidate. An invalid probe consumes the same bounded execution
budget as any other failed attempt.

An existing-page request limited to style, tone, punctuation, humanization,
sentence rhythm or introduction length is a lightweight audit unless the user
also asks for SEO optimization or a revised publishable candidate. Capture the
page once and compare it directly with the active style, humanization and
language profiles. Do not open the semantic, competitor, research,
architecture or writing route for a read-only audit.

## Resume authority

On every resumed production turn, after loading this instruction and before
waiting, inspecting a supposed reviewer output or describing progress, call
`next-action` for the existing Run Pack. A conversational claim from an earlier
turn is not enough unless the host session still has the exact non-empty handle
returned by spawn. If that `task_name`, `agent_path`, `agent_thread_id` or
`thread_id` is still known for the current preparation, wait or resume only it
and do not spawn a duplicate. Otherwise execute the current prepare command and
its direct `spawn_agent_call`, preserve the returned handle and only then wait.
An empty `receiver_thread_ids` list in exported Codex v2 wait telemetry is not
conclusive when a `task_name` handle was returned. If spawn fails or returns no
accepted handle, report `independent_reviewer_spawn_unavailable`.
After any successful spawn, wait on the exact returned handle with a long
timeout (120000 ms when supported). If it times out while the reviewer is still
running, repeat the wait in the same parent turn. Do not end that turn with a
progress-only response or start a new CLI resume while the reviewer is active;
continue until it is terminal or needs attention.
If a preserved reviewer handle is terminal or aborted without the required
submission, call `functions.collaboration.followup_task` once on that exact
handle with the original reviewer prompt, then repeat the long wait in the same
parent turn. Do not call a successfully spawned reviewer `spawn_unavailable`.
If that recovery also ends without the submission, report
`independent_reviewer_submission_missing`.

Before any workspace read, surface the route state machine and, for standalone,
materialize the exact source allowlist from current request fields and explicit
host-designated Project Sources. Deny every unlisted workspace/prior-run read;
never inspect a convenient earlier artifact to fill missing context. A low-level
checker or calculator report is `acceptance_scope: diagnostic_only`. Only a
passed, self-hashed Run Pack finalize receipt may grant `review_ready` or
`release_ready`.

1. Identify family (`article`, `commercial`, `rating`), operation (`create`,
   `update`, `series`), independent `page_function`, independent
   `delivery_shape`, execution mode and requested `context_scope`. Use
   `standard` and `context_scope: auto` when the user did not choose them.
   Mode accepts only `standard` or `simple`; `fast` is a host service tier,
   never a request mode. Do not invent family or operation enum values.
   Context scope is orthogonal to `standard|simple`; it never acts as a third
   quality mode. Family, page function and delivery shape are separate axes:
   a rating requested as a commercial landing in HTML keeps the rating gate,
   adds commercial-page verification and adds HTML rendering.
   Preserve every explicit word-count range in
   `request.constraints.word_count` with `min_words` and `max_words`;
   free-form editorial instructions must not be its only representation.
2. Never expose or invent Audit, fast, deep, regulated, route maturity or the
   previous SQLite runtime.
3. Resolve context before building the route. In `auto`, use a manifest-valid
   ready or draft Project Pack as `project`; use `standalone` only when the
   pack is absent. A valid draft pack is partial project context: preserve its
   known facts and ask only questions that block this material. A corrupt,
   incomplete or manifest-invalid pack is `BLOCKED`, never a reason to fall
   back silently. If project inventory cannot be inspected, return `BLOCKED`
   instead of claiming that no context exists.
   Persist the exact decision as a schema-valid, self-hashed
   `context-resolution.json`; distinguish `ready`, `onboarding_required` and
   `blocked`. Create a context binding and production Run Pack only for
   `ready`.
4. Respect explicit scope. `project` without a Project Pack delegates to
   `content-project-onboarding` and cannot fall back to standalone.
   `standalone` ignores every Project Pack even if one exists. It uses only
   the current request, approved `context_files` and `style_files`, and
   hash-bound bundled defaults. Approved refs are either supplied by the user
   or enumerated by the host from Project Sources explicitly designated as
   context, requirements or style guides. Build an exact allowlist from those
   refs and other explicit request inputs; do not read any unlisted prior-run
   or workspace file. Never treat generic inventory files as context or
   discover them by recursive/heuristic workspace scanning.
5. Build one family graph with context, operation, mode, page-function and
   delivery-shape overlays. An overlay may add a gate but cannot remove or
   replace a family gate. Project
   and standalone use the same quality policy. `simple` and an explicit short
   content shape select the registered compact graph: bound context and
   targeted research, the complete writer policy bundle, a compact blueprint,
   one writer candidate and one independent final acceptance. They do not
   inherit broad competitor research, a separate editorial rewrite,
   commercial-as-article review or routine reflection. Keep exactly the
   blueprint and final-text repetition artifacts even when a short material is
   a single unit with zero possible pairs. Do not weaken gates because context
   is standalone. Resolve one research profile before research: the Project Pack
   profile for project scope or the hash-bound bundled profile for standalone,
   overlaid only by a structured explicit run-local `public_projection` choice.
   Both require one unpinned general-web query and one independent
   official/primary query. A named official domain is allowed only when it is
   directly tied to claim IDs. Official or platform-vendor status is never a
   default relevance boost.
6. Load the owner skill for each active atomic step. Enforce its contract and
   verifier. Allow no more than three executions of one step.
7. Use separate run identities for writer and final checker. In `simple`, the
   writer applies the policy-complete draft and combined self-edit inside one
   execution, producing the final candidate; there is no extra
   humanize/language/editor agent. The final checker remains independent.
8. Resume the first failed or incomplete step. Do not rerun valid upstream
   work unless its hash-bound context or another dependency changed.
9. For a package, load `content-series-batch`; dispatch the maximum safe
   concurrency supported by the host and keep one Run Pack per task.
10. Finish with a checked handoff that always links or attaches the automatic
    short `reports/material-report.md` and includes the full accepted text.
    After terminal `done`, run the exact `text-handoff --run-root ...` command
    returned by runtime once and include its complete `content` field inline;
    the receipt is required and a path alone is not delivery. Do the same for a
    terminal blocked run whenever a recorded text candidate exists, labeling
    it as current or draft. Compute readiness only from a passed
    `run_pack_finalize_receipt` which revalidates Run Pack integrity, the exact
    final attempt and its immutable evidence. Never promote an ad-hoc checker,
    rating, visual or hand-written report to handoff authority. Never publish
    automatically. State volume only from the report's measured word count;
    never estimate a conflicting rounded count.
    Treat terminal material report, reflection and text-handoff receipt as one
    frozen generation bound to the terminal source attempt. Repeated reads are
    idempotent. Host telemetry appended by those reads is observational and
    must never send the run back to integrity repair. A new content revision
    archives the prior generation before another handoff can be created.
    Link local deliverables as `[label](/absolute/path)` with no padding around
    the destination. If the real path contains spaces, use
    `[label](</absolute/path with spaces>)`; never write `(< /path >)`.
    A progress note is commentary, not a final response. While the
    authoritative action is `execute_step` or `repair_step` and no user input
    is required, execute that step in the same turn. Never end the turn merely
    by announcing the next stage or describing its requirements. Continue
    until the Run Pack is terminal `done`, terminal `blocked`, or explicitly
    requires user attention.
11. Treat a SEOMeat SEO-TZ as Contract v2: one compact manifest plus bound
    `*.rows.jsonl` and `*.items.jsonl` sidecars. Verify the closed manifest,
    safe relative paths, ledger SHA-256/size/count, item-to-row refs and full
    reconciliation before use. Snapshot all three files into Run Pack; a lone
    manifest is incomplete evidence. Never load the workbook, raw ledgers,
    hydrated compatibility view or raw payloads into model context. Compile
    query and architecture stage projections deterministically, and give each
    model only its projection. Materialize every O(N) CLI artifact to an
    explicit output path; stdout may contain only a small receipt.
    On a canonical compact route with a supplied SEO-TZ, runtime builds the
    bounded context-query binding without SEO expansion, uses one Semantic
    Fitness model boundary, keeps semantic architecture as the only planning
    model boundary and finalizes the writer-ready strategy deterministically.
    Do not repeat demand or competitor semantic analysis and do not spawn a
    strategy reviewer.
12. Before semantic ownership, deterministically close empty rows, exact
    normalized duplicates, known unrecoverable noise and service/metadata
    phrases. Preserve every source item ID in reconciliation, and give the
    semantic owner the hash-bound residual
    `semantic_fitness_model_projection` for a reason-coded primary selection.
    Materialize it with `semantic-fitness-primary-project`; give the model only
    that projection file, never the internal candidate. This first model is not
    an independent reviewer. Merge its decisions with
    deterministic dispositions and bind the result to the material request,
    full phrase cluster and exact current Run Pack context binding/task
    business contract; both prepare and validate commands receive the same
    `--run-root`. Invoke a separate independent reviewer only when at least one
    primary `REVIEW` remains. Freeze primary `KEEP` and `REJECT`, deterministic
    rejects and duplicate copies. Give the reviewer the hash-bound primary
    result and only disputed `REVIEW` rows; it closes each in `KEEP` or `REJECT`
    without returning the full kernel for repair. Its projection also includes the compact whole
    phrase cluster (`item_id`, text, type, primary verdict); a list of cluster
    IDs is not enough, while decisions remain limited to disputed items. The
    resolved result embeds
    the full validated primary selection and, only on the triggered path, the
    full validated independent review; the latter is `null` otherwise. Rebuild
    the complete primary-stage inventory from candidate, deterministic
    dispositions and the embedded selection, then recompute the gate. Hash
    declarations without embedded or file-bound bytes are insufficient
    evidence. The selector and any triggered reviewer must judge the
    recoverable semantic idea, not morphology, case, grammar, source word
    order or whether the raw export is a complete natural phrase. Those surface
    properties can never justify `REVIEW` or `REJECT`. Reject only an
    unrecoverable, empty, service, off-topic or wrong-page item. Accept only the
    schema-v2 resolved result produced by `semantic-fitness-resolve`, then
    accepted by `semantic-fitness-validate` and recorded with runtime
    attestation; never route an ad-hoc reviewer JSON. Only final reason-coded
    `KEEP` items may enter the writer-ready view. If the threshold is not
    exceeded, primary `REVIEW` is excluded but non-blocking and counted as
    `excluded_review_item_count`, never unresolved; a ready pack always reports
    `unresolved_review_item_count: 0`. If independent review is required, an
    unresolved final `REVIEW` blocks before export and excluded count is zero.
    When `semantic-fitness-run-prepare` returns
    `primary_review_orchestration`, the parent is forbidden to classify the
    large inventory itself. Spawn the exact closed chunk calls with at most the
    declared concurrency, preserve and wait for every handle, then run
    `semantic-fitness-chunks-merge` and finalize only its merged draft. Apply
    the same chunk protocol to `independent_review_orchestration`; never fill a
    missing child output with a parent-authored regex or template bank.
    When the managed finalizer opens that gate, execute its `spawn_agent_call`
    as exactly one direct tool call to recipient
    `functions.collaboration.spawn_agent`; never route it through
    `functions.exec` and do not call another tool before the spawn receipt. A
    reviewer exists only after that receipt contains its ID. The primary context
    cannot write the independent draft. If spawning is unavailable or fails,
    report `independent_reviewer_spawn_unavailable` explicitly.
    Before architecture, prune the pre-fitness query set to final
    KEEP/model-owned source IDs and drop rows with no allowed IDs or empty query
    content. Semantic Design and writer-ready queries/aspects cannot reference
    non-KEEP items or remain empty. Pass the structured realization policy to
    every downstream owner and
    checker: source text is a semantic seed/provenance record, exact matching is
    not required, and natural inflection, word reordering, syntax and paraphrase
    are allowed while semantic idea and `item_id` mapping are preserved.
    After accepted Semantic Design, compile a schema-v2
    `writer_ready_semantic_pack` by selecting KEEP phrases first, closing any
    literally contained zonal lemma through trimmed contiguous-token
    intersection, then passing only residual TXT/H lemmas above importance 40
    and their TXT/H directives. Other zones and priorities remain available to
    architecture as planning/provenance. Include concepts, ownership, coverage,
    strategy and provenance.
    Blueprint, writing and final semantic checks must use this pack and cannot
    reopen the SEO-TZ ledgers. Reconcile the final text through a deterministic
    item-ID join and expose only unresolved exceptions to a model.
13. Keep exactly two meaning-repetition gates in both modes: the accepted
    blueprint before writing and the final text after one combined editorial
    and semantic pass. Semantic architecture, draft and pre/post-edit states do not
    produce separate reports. For both gates, explicitly load
    `content-semantic-redundancy-review` and
    invoke the host `spawn_agent` tool with a new
    `semantic_redundancy_reviewer` in fresh context; a role-play in the main
    response is invalid. Execute the prepare result's `spawn_agent_call` as
    exactly one direct call to `functions.collaboration.spawn_agent`, never via
    `functions.exec`, before any other tool. Preserve the returned reviewer ID.
    Progress claims without a spawn receipt and parent-authored review files are
    invalid; if spawning fails, report
    `independent_reviewer_spawn_unavailable`. For
    text, mechanically form every unordered pair of
    `H2 + all descendants until the next H2`; require `n*(n-1)/2` judgments.
    A genuinely one-unit short material still produces both reports with one
    reviewed unit and zero pairs. Similarity scores cannot filter pairs.
    For `operation: series`, these are two shared physical reports for the
    whole portfolio, not two reports per member: one common-structure report
    before any writer starts, then one final portfolio report containing both
    every within-page H2 pair and every cross-page differentiation pair.
    Individual member Run Packs suppress their local blueprint/final-repeat
    gates and bind to the same two shared refs and hashes. Common block IDs,
    types, order and levels must match on every page and are not duplication;
    page meaning, text, query cluster, reader job, angle and heading wording
    vary. Check allowed `fact_core` once and exclude it from
    cross-page duplicate false positives. Coordinate the final-text repetition
    review and full-material acceptance as one final checker execution; do not
    send the finished text through sequential independent content reviewers.
    Apply every explicit word-count range to each member independently. At
    `verify-content-series`, follow only `series-review-prepare`, its returned
    direct fresh-reviewer spawn when required, `series-review-submit`, and
    `series-finalize`; do not assemble member snapshots, matrix or review files
    manually. At downstream final QC use `series-final-quality-finalize`, which
    revalidates and reuses the accepted portfolio checker. Never call generic
    `final-review-prepare` or launch a second content reviewer for a series.
14. `verify-semantic-output` owns only coverage, reconciliation and the TZ
    completion report; it must not create or accept final redundancy. At final
    QC, pass the exact candidate, the current structure report and the immutable
    TZ completion evidence bundle. The one independent final checker execution
    creates the final-text repetition report and the full-material verdict
    together; its completed step evidence manifest contains exactly the current
    structure and final reports plus the accepted content hash. Include the
    writer-ready pack and reconciliation when SEO-TZ semantics exist, plus the completion report
    produced by actually running `verify-semantic-output` on that exact final
    candidate. Architecture, duplicate or structure checks cannot substitute
    for semantic completion, and the route cannot report `pass` when its
    evidence is absent, stale or failed. Apply
    `references/system/references/semantic-optimization.md` so priority groups
    close without keyword stuffing. Stop optimization when every applicable
    group and main/core target passes; do not keep rewriting to close each
    allowed medium, unscored or low-priority miss. The completion report carries
    actual volume, every selected phrase/residual lemma exactly once, and the
    lemma-to-approved-phrase location map for literal intersections.
    Semantic-only closure needs a quote/span the
    runtime can find; target blocks alone are not a lexical match. Default
    handoff target is `review_ready`; it does not require recovery or durable
    receipts. Only an explicit `release_ready` target additionally requires
    material persistence, a deterministic recovery ZIP and a receipt bound to
    that ZIP.
15. Before blueprint and first draft, require one hash-bound
    `writer_policy_bundle` containing style, language, humanization, author and
    direct user/project instructions. Keep flexible creative requests in
    `editorial_instructions`; only explicit exact/verbatim requirements enter
    `verbatim_constraints`. Embed a natural-language Style Pack before the
    blueprint. Its lightweight style-selection calibration is run-local and
    may use only the active profile, approved references and explicit feedback.
    It produces editorial recommendations, not a fitted template: do not add
    scores, numeric targets, sentence/paragraph-length distributions, list or
    format quotas, syntax-frequency targets, a new agent, a new gate or
    automatic profile activation. A durable profile change remains a proposal
    until the user explicitly approves it.
    Resolve the separate language-profile field `punctuation_usage` before the
    bundle is compiled. Its only modes are `strict`, `soft` and `free`; the
    default is `strict` with `selection_status: default_recommended`. During
    `/train-style`, show all three presets and the current value. References may
    support a recommendation and refine examples, but never infer or activate
    this configurable choice. Save an explicit answer separately from Style
    Policy with `selection_status: explicit_user_choice`. An unambiguous answer
    to the offered punctuation or public-projection choices is consent for
    exactly that configurable value. Run each field's separate Change Preview
    and apply transaction in the same turn with `rerun: none` unless the user
    asks for another scope. Do not wait for Style Policy consent, ask for
    duplicate confirmation, bundle the two fields together, or send either
    field through training review.
    Choose prose, a useful list, a table, an example or a mini-case by the
    reader's need. By default, create a natural contrast between compact,
    ordinary and expanded sentences and between compact and developed
    paragraphs, changing length, openings and syntax according to the thought
    rather than an alternating template. Lists remain available whenever a
    genuine sequence, criteria set, signs, options or comparison reads better
    that way. Recommend a change only for real monotony; never manufacture
    variety or rewrite a sound passage to satisfy a pattern. These
    recommendations cannot block release or trigger another rewrite by
    themselves. Only an explicit mandatory user/project requirement may be a
    style blocker. Then enforce the resolved public_projection and selected
    punctuation mode inside `ru-minimal-dash-quotes-v1` as editorial guidance.
    `strict` reserves the signs for basic grammatical functions: definitions,
    genuine enumerations, names/titles and direct speech or quotation as
    applicable. `soft` also permits a meaningful contrast, consequence,
    clarification or pause for a dash; a real explanation for a colon; and a
    genuinely conditional or unusual term in quotation marks when clarity
    needs it. `free` adds no anti-frequency preference beyond correct Russian
    punctuation and the author's or approved reference's intent. Emphasis,
    doubt and irony are valid rhetorical moves in every mode; express them
    through wording, context and syntax rather than decorative quotation marks.
    Public research links are forbidden while projection is disabled.
    Punctuation modes have no numeric target, quota or per-occurrence review;
    only a malformed unpaired quotation mark is a typography blocker. By
    default, avoid H1-H6 shaped as `Тема: пояснение`; a colon before a genuine
    list or in an otherwise justified prose construction remains available.
16. Before blueprint, keep an unspecified visual branch as `deferred`, never
    `not_applicable`. Keep only `plan-content-visuals` active; exclude deferred
    select/generation/QA steps from active counts. After the accepted
    blueprint, resolve the branch to `required`, `useful` or `not_applicable`
    with a decision bound to the previous plan and blueprint SHA-256. An
    explicit user request, required flag or requested format activates the
    branch immediately in every mode.
17. Treat Project Pack form requests as flexible `editorial_intents`. An
    authorial direct-speech or first-person opening is not evidence of a
    verbatim quotation. Only explicitly exact/verbatim wording activates the
    source-quote requirement; otherwise hard-block only for facts, safety or
    genuine impossibility. For a series, unknown target state cannot silently
    default to create: existing/snapshot evidence resolves update, proven new
    state resolves create, and unresolved state must be surfaced.
18. Scope every unresolved gap as `blocking_now`, `blocked_steps` and
    `can_continue_steps`. A gap blocks only the steps that depend on it; execute
    independent ready steps and call the whole run `BLOCKED` only when nothing
    useful can continue on the critical path. Derive status, attempts and
    elapsed time only from persisted runtime state and timestamps. Never invent
    an ETA, promise completion in a number of minutes, start a conversational
    timer or imply background work that the host has not recorded.
19. For a rating, freeze the complete candidate universe and eligibility rule
    before any scoring. Apply eligibility to every candidate, freeze one
    criteria set, weights and anchored rubric for the whole universe, and bind
    every score to evidence IDs plus a plain-language rationale. Recalculate
    totals deterministically, apply an explicit tie epsilon and perturb every
    weight in both directions for sensitivity. Disclose a tie or unstable
    winner; an independent methodology review remains part of the rating gate.
    Preserve an explicit requested universe size in `rating_candidate_count`.
    The preceding research step must seal a `rating_research` handoff with
    exactly that many eligible candidates. Require one unpinned general-web
    query, one separate official/primary query, and source-bound current
    availability, capability, and pricing facts for every candidate; rating
    calculation is not a deferred discovery step.
    Runtime must reject a calculation whose `candidate_universe_count` differs
    from that structured field or from an unambiguous number in the user's
    natural constraints (for example, six tools or top 10).
20. Final visual acceptance must bind every referenced asset byte-for-byte to
    the exact latest passed raster/SVG producer attempt. Snapshot that asset,
    its manifest and visual QA inside final evidence, and revalidate both the
    snapshot and the working file at handoff. Editing or replacing the working
    asset after acceptance invalidates the receipt and requires a new producer
    attempt. Scan for stale assets only inside manifest-bound asset roots, not
    across the Run Pack or workspace.
21. If a Project Pack fails preflight, call `project-diagnose`; never repair
    manifest or managed profile files by hand. Show the dry-run result from
    `project-repair` first and apply only against the exact reviewed manifest
    SHA. A terminal preflight exposes no production `can_continue_steps`.
22. For a normalized SEO-TZ, use `tz-url-project` when research needs
    competitor URLs and `tz-topic-bootstrap` when the request lacks a compact
    topic statement. These projections contain provenance and hashes but no
    raw workbook rows. Every projected URL is only a candidate with
    `needs_fetch_validation=true`: validate DNS resolution, the connected
    address and every redirect at fetch time before network access. Exclude the
    user's page and never hand ledgers to an agent. For a series without an
    explicit portable `series_id`, accept the deterministic ID emitted by the
    route plan and keep it for every member.
23. Use `semantic-fitness-complete` to rebuild and validate the canonical
    candidate around a primary selection; it opens the independent branch only
    when the strict greater-than-30-percent gate says so. When HTML was
    requested, execute the registered `html-render` surface after visual QA and
    before final quality. Bind its HTML and manifest in final step evidence;
    rebuild them if the accepted Markdown changes. Do not hand-author an HTML
    file or reuse an existing output path and call it accepted.
24. Training references must first be copied into the governed Project Pack by
    the registered training-source surface. Any trained profile change needs a
    hash-bound independent training-review receipt and explicit consent.
    Project-Pack-only `/learn` feedback may omit external files, but it still
    produces a preview and cannot activate itself.
    For every persistent candidate, read `project-learning-prepare` output and
    execute its `review_orchestration` as the immediate next action. Preparation
    itself creates no reviewer. Call `functions.collaboration.spawn_agent`
    directly with the returned `spawn_agent_call`; do not call `wait_agent`
    until spawn returns a non-empty reviewer handle in `task_name`, `agent_path`,
    `agent_thread_id` or `thread_id`, and then wait or resume only that exact
    handle. The parent must not run `training-review-record`, author findings or
    accept a receipt it wrote itself. An empty `receiver_thread_ids` list in
    exported Codex v2 wait telemetry does not disprove a valid `task_name`
    receipt. If direct spawn fails or returns no accepted non-empty handle,
    report `independent_reviewer_spawn_unavailable` and keep the candidate
    inactive. After a successful spawn, keep this parent turn open and repeat
    long waits after timeouts until the reviewer is terminal or needs attention.
    Recover a known terminal or aborted handle once with
    `functions.collaboration.followup_task`; if it again ends without the
    receipt, report `independent_reviewer_submission_missing` rather than
    `independent_reviewer_spawn_unavailable`.

For requests such as “дай файл брифа” or “где бриф”, resolve
`project-pack/brief-index.yaml` first and return the exact canonical artifact.
Do not guess from chat history and do not claim cross-chat availability when
`cross_chat_ready` is false.

Do not initialize or update Project Pack in standalone. Material-specific
commercial facts may still be blocking; ask only for those facts and keep the
run standalone rather than starting a full project interview.

Infer business-claim applicability from the requested content. A commercial
family, brand, offer, price, term, guarantee, promised result or CTA enables
claim evidence checks even when the caller supplied
`business_claims_required: false`; that flag cannot waive the check.

If `simple` lacks enough evidence for a hard gate, show the gap and offer
`standard`; never silently lower a threshold.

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

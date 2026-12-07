# Persistent profile training

Read only the schema for the selected scope and the applicable field-policy
rules from references/system/registry/profile-field-policy.yaml. Use targeted
selection by target_file/training_scope; runtime validates the complete policy.
The training-and-ab reference is for a missing command payload or A/B question,
not a mandatory second copy of these instructions. Paths in this guide are
relative to the content-training skill root.


1. Train one implemented scope at a time: style, humanization, research
   preferences or visuals. Business facts, language dictionaries, visible
   citation format, `punctuation_usage` and route mode are explicit
   configuration, not inferred training.
2. Apply default deny. A field is eligible only when the most-specific
   `profile-field-policy.yaml` rule classifies it as `project_trainable`, has
   `action: allow`, and names the same training scope. Never infer
   `configurable` values from examples; only an explicit project setup or
   consented correction may change them. `metadata` and `global_locked` are
   never project-trainable.
3. Treat `semantic_fitness`, phrase realization and `semantic_redundancy` as
   global locked release policy. A Project Pack, example, feedback item or A/B
   verdict cannot override, weaken or shadow them.
4. Build a candidate profile from approved examples and feedback. Compute the
   complete deep diff against the verified baseline. Expand a parent-object
   replacement to changed leaf paths; every leaf must match one allowed rule in
   the same scope. An unmatched or ambiguously classified leaf blocks the
   candidate. Do not edit base skill code during project training.
   For research preferences, put claim-specific source priorities, required
   study metadata and missing-evidence behavior in the closed
   `project_preferences.research_policy.evidence_rules` envelope. Put
   block-oriented knowledge needs in
   `project_preferences.research_policy.knowledge_search.information_needs`.
   Never encode an abstract instruction as a fake domain. This envelope cannot
   weaken the global research and fact-check gates or fill an unknown
   knowledge gap with an adjacent fact.
5. Show the complete field diff and a behavior preview on a representative task
   before asking for activation consent. Do not use caller-supplied manual
   impact as a substitute for a registered dependency closure.
6. During style setup, ask once whether research-source links should appear in
   reader-facing text. Offer: no public links (recommended), inline Markdown
   links on source names, numbered footnotes, a source list after each section,
   or one source list at the end. Do not write this answer into the style
   profile. Create a separate configurable proposal for
   profiles/research/default.yaml -> public_projection, with
   selection_status: explicit_user_choice. Until the user answers, retain
   enabled: false and format: none. When the user gives an unambiguous answer
   to these offered choices, that message is explicit consent for exactly that
   configurable value. In the same turn, run its separate Change Preview and
   apply it with `rerun: none` unless the user requests another rerun scope.
   Do not leave the choice only in chat, wait for Style Policy approval, ask a
   duplicate confirmation, or place it inside the style candidate.
   During research training and initial style setup, also ask once whether to
   use discovered PDFs for needed facts: «Да, при необходимости» (recommended)
   or «Нет, использовать веб-страницы». Explain in plain language that primary
   facts may exist only in a PDF, while large documents, tables and scans can
   increase time and context consumption. Only selected pages will be read;
   automatic OCR is not included. Reuse a saved explicit choice rather than
   asking on every training run. Persist the answer in a separate configurable
   proposal: profiles/research/default.yaml ->
   `pdf_sources: {mode: allow|skip, selection_status: explicit_user_choice}`.
   The exact answer authorizes preview/apply in the same turn with `rerun: none`;
   no extra approval or independent training review is needed for this choice.
   It cannot be inferred from examples or placed inside a trainable candidate.
   Missing/legacy profiles use `ask/default`: continue HTML research and ask only
   if a required fact needs a PDF. Allow does not mean read every discovered PDF.
7. During `/train-style`, also show the current punctuation setting and offer
   exactly three presets: `strict`, `soft` (recommended) and `free`. Explain
   them in plain language: strict keeps punctuation to basic grammatical uses
   such as definitions, genuine enumerations, names/titles and direct speech;
   soft additionally allows a purposeful dash, colon or pair of quotation
   marks where contrast, consequence, clarification, explanation or an
   unusual term genuinely benefits; free adds no anti-frequency preference
   beyond correct Russian punctuation and authorial or approved-reference
   intent. In every preset, emphasis, doubt and irony remain fully allowed,
   but express them through wording, syntax and intonation rather than putting
   them in quotation marks solely for that effect. Do not offer a fourth
   preset, build numeric budgets or turn any preset into an acceptance gate.
   References may support a recommendation and refine examples, but they must
   never infer, select or activate this configurable value. Persist an explicit
   answer only as a separate language-profile proposal
   with `punctuation_usage.mode: strict|soft|free` and
   `punctuation_usage.selection_status: explicit_user_choice`. The explicit
   preset answer itself is consent for that exact configurable value: preview
   and apply it in the same turn with `rerun: none` unless another rerun scope
   was requested. Keep this transaction separate from public projection and
   from the Style Policy proposal; neither transaction needs a training
   reviewer. Until the user answers, retain `mode: soft` and
   `selection_status: default_recommended`.
8. Verify objective boundaries and require a persisted independent checker
   report for each persistent profile candidate. Bind each report to the actual
   artifact hash; checker and producer run IDs must differ, deterministic and
   agent gates must pass, and unresolved candidate blockers must be empty.
   After `project-learning-prepare`, follow its `review_orchestration` literally:
   preparation is not a reviewer spawn. The producer must directly call
   `functions.collaboration.spawn_agent` with the returned `spawn_agent_call`
   and wait only after it returns a non-empty reviewer handle in `task_name`,
   `agent_path`, `agent_thread_id` or `thread_id`. Preserve and use that exact
   handle for wait or resume. The producer must never run
   `training-review-record`, write independent findings or wait without a
   previously returned reviewer handle. An exported wait event can contain an
   empty `receiver_thread_ids` list for a valid Codex v2 `task_name`, so that
   telemetry alone is not proof that no reviewer exists. Only the spawned
   reviewer writes the review receipt. After spawn, wait on the exact handle
   with a long timeout (120000 ms when supported). If the wait times out while
   the reviewer is still running, repeat it in the same parent turn. Do not end
   that turn with a progress-only response while the reviewer is active. If a
   preserved handle is terminal or aborted without its receipt, call
   `functions.collaboration.followup_task` once on that exact handle with the
   original reviewer prompt and wait again in the same turn. A successfully
   spawned but interrupted reviewer is not `spawn_unavailable`; if follow-up
   also ends without a receipt, report
   `independent_reviewer_submission_missing`. If direct spawn fails or returns
   no accepted non-empty handle, report
   `independent_reviewer_spawn_unavailable` and leave the candidate inactive.
   Run-local style calibration is not a profile candidate and must not create a
   separate checker, agent or acceptance gate.
9. Offer, but never require, blind A/B for an important subjective change.
   Attest the bytes of the actual Task and current verified Project Pack plus
   model, tools and budget. Change exactly one declared component.
10. Copy both verified artifacts to fresh read-only neutral files named only
   `variant-A` and `variant-B`. The public pack contains their hashes and
   attestations, but no source identities or answer-key path. Store the sealed
   key outside the public pack directory and do not overwrite either pack.
11. Record one verdict (`a`, `b`, `tie` or `both_bad`) together with actor,
   timezone-aware timestamp, decision receipt, rationale, liked aspects and
   disliked aspects. Reveal the answer key only after this record is complete.
12. Never activate a winner from the verdict alone. Activation, keeping the
   current profile and rollback each require a separate explicit user choice.
13. Save approved profile versions and keep rollback. Persist the matched field
    class, training scope, policy rule ID and exact policy SHA-256 with the
    proposal; a changed policy invalidates the proposal.

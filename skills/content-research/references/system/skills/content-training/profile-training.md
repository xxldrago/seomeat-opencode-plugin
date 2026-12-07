# Persistent profile training

Use command help for the active transaction and the matching field rule in
`../../registry/profile-field-policy.yaml`. Read only the applicable contract
section in `../../references/training-and-ab.md` when a returned packet leaves
a field unclear. Do not load the full registry or A/B contracts for ordinary training.

1. Train one implemented scope at a time: style, humanization, research
   preferences or visuals. Business facts, language dictionaries, visible
   citation format, `punctuation_usage` and route mode are explicit
   configuration, not inferred training.
   Route these `configurable` corrections to
   `../content-change-management/instructions.md` and save a canonical
   `change-preview --output PROPOSAL`; preview does not activate it. Keep source references
   and any user-requested independent review with the saved proposal; a passing
   review does not supply activation consent. This path does not use
   `project-learning-prepare` or a training receipt. Reserve the learning intake
   and its native reviewer orchestration for `project_trainable` profile changes.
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
   Never encode an abstract instruction as a fake domain. The envelope cannot
   disable semantic information-need search, permit exact-keyword or
   topical-similarity-only lookup, or fill an unknown gap with an adjacent
   fact. It also cannot weaken the global dual-lane discovery, fact-check or
   contradiction gates.
5. For a persistent profile candidate, show the complete field diff and a
   behavior preview on a representative task before asking for activation
   consent. Do not use caller-supplied manual impact as a substitute for a
   registered dependency closure.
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
7. During `/train-style`, also show the current punctuation setting and offer
   exactly three presets: `strict`, `soft` (recommended) and `free`. Explain
   them in plain language: strict keeps punctuation to basic grammatical uses
   such as definitions, genuine enumerations, names/titles and direct speech;
   soft additionally allows purposeful contrast, consequence, clarification,
   explanation or an unusual term; free adds no anti-frequency preference
   beyond correct Russian punctuation and authorial or approved-reference
   intent. In every preset, emphasis, doubt and irony remain fully allowed,
   but express them through wording, context and syntax rather than quotation
   marks added solely for that effect. Do not offer a fourth preset, numeric
   budget or acceptance gate. References may recommend a preset and refine
   examples, but they never infer, select or activate this configurable value.
   Persist an explicit answer only as a separate language-profile proposal with
   `punctuation_usage.mode: strict|soft|free` and
   `punctuation_usage.selection_status: explicit_user_choice`. The explicit
   preset answer itself is consent for that exact configurable value: preview
   and apply it in the same turn with `rerun: none` unless another rerun scope
   was requested. Keep this transaction separate from public projection and
   from the Style Policy proposal; neither transaction needs a training
   reviewer. Until the user answers, retain `mode: strict` and
   `selection_status: default_recommended`.
8. Verify objective boundaries and require a persisted independent checker
   report for each persistent profile candidate. Bind each report to the actual
   artifact hash; checker and producer run IDs must differ, deterministic and
   agent gates must pass, and unresolved candidate blockers must be empty.
   After `project-learning-prepare`, use its host-specific `review_orchestration`:
   preparation creates no reviewer. Invoke only the returned native spawn packet
   through its declared recipient. Codex uses `spawn_agent_call`; Claude uses
   the `claude_agent_call` tool and arguments. Preserve the actual returned
   reviewer handle and observed status. A prepared label or review-artifact ID
   is not a host agent ID, and a background acknowledgement is not completion.
   The producer must never run `training-review-record` or write independent
   findings. Only the fresh checker writes the bound review receipt. Wait for
   that same worker through the current host's documented mechanism; do not
   finish the parent turn while the reviewer is still running. If it becomes
   terminal without submitting, use the returned recovery contract once for
   that same actual handle, preserving candidate and source hashes. Do not
   reset the candidate or silently replace the reviewer. A failed creation is
   `independent_reviewer_spawn_unavailable`; a created worker that cannot submit
   after recovery is `independent_reviewer_submission_missing`. Keep the
   candidate inactive in either case. A complete passing receipt does not
   replace explicit user consent for activation.
   Run-local style calibration is not a profile candidate and must not create a
   separate checker, agent or acceptance gate.
13. Save approved profile versions and keep rollback. Persist the matched field
    class, training scope, policy rule ID and exact policy SHA-256 with the
    proposal; a changed policy invalidates the proposal.


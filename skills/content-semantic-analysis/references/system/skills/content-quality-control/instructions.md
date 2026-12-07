---
name: content-quality-control
description: Verify every SUPER UK atomic step and perform independent final material acceptance with deterministic, agent, hybrid, or human checks, bounded repair, blind-first review, and no false pass. Use for /check and all critical release boundaries.
---

# Quality Control

Read `references/system/references/quality-loop.md`,
`references/system/references/semantic-redundancy.md`,
`references/system/references/semantic-optimization.md`, and contract
`final-quality-check` plus the contract of the step being checked. For Russian
content, also read `references/system/registry/language-policies.yaml` and the
typography report schema under `references/system/schemas/`. The retained
exception-review schema is legacy compatibility and is not required by the
active advisory typography policy.

1. Verify the exact candidate hash and required input versions.
2. Run only objective checks in code. Treat list use, format choice, sentence
   rhythm, paragraph length and repeated syntax as qualitative editorial
   observations only. Never turn them into quotas, scores, target ranges,
   pattern-conformance checks, fixed templates, machine-fitting, or additional
   gates. Do not let numeric heuristics decide style, naturalness, intent fit
   or usefulness.
   A qualitative reviewer may note an unnaturally flat run of similar sentence
   or paragraph shapes and suggest a natural contrast of compact, ordinary and
   expanded units. It must not demand mechanical alternation or treat an
   unimplemented list or rhythm suggestion as a failure.
3. Run the contract's independent checker when required. Prove its run identity
   differs from the producer.
4. A subjective pass cannot override an objective fail, and an objective pass
   cannot replace required agent review.
5. For `ru-minimal-dash-quotes-v1`, also resolve the language-profile
   `punctuation_usage.mode` (`strict`, `soft` or `free`) and bind the occurrence
   inventory to the exact candidate SHA. In `strict`, fail only obvious
   repeated patterns of dashes, colons or paired quotation marks; do not fail a
   natural individual occurrence or a functional list-introducing colon. This
   deterministic tripwire does not require another agent or per-occurrence
   exception review. In `soft` and `free`, frequency remains diagnostic advice.
   A malformed unpaired restricted quote blocks every mode; quote-glyph
   substitution must not conceal it. In every mode, emphasis,
   doubt and irony are permitted but should not be created by quotation marks
   alone; preserving those effects through wording or syntax is not a defect.
6. Never repair typography by mechanically deleting or swapping characters.
   After a strict-mode failure, rebuild only the affected sentences for clear,
   natural syntax while preserving facts, semantic terms, protected spans,
   rhetorical intent, structure, citations, links, ratings and calculations.
   Recheck affected blocks and global semantic coverage. Preserve excluded
   non-authorial zones byte-for-byte.
7. Recompute public citation projection on the final text. When the resolved
   research profile has enabled: false and format: none, any reader-facing
   research URL, footnote or source list is a blocker. The internal evidence
   ledger remains mandatory and is not a license to expose links.
8. For recommended and thematic phrases, close an item deterministically when
   every significant lemma from the phrase occurs, with required multiplicity,
   anywhere inside one sentence. Accept natural inflection and any lemma order;
   bind the exact sentence location and all equivalent `item_id` provenance.
   Do not send these closed items to a model. Send only the unresolved residual
   to independent semantic review, which may accept a genuine contextual
   paraphrase. Keep deterministic
   hard matching only for residual TXT/H zonal lemmas above importance 40.
   A lemma present as a trimmed contiguous whole-token sequence inside an
   approved phrase is `covered_by_phrase`; verify the phrase once and never
   demand a separate lemma occurrence.
9. Validate `final_semantic_reconciliation` before final acceptance. Require
   its schema and deterministic rebuild to close every intake `item_id`
   exactly once and preserve `source_row_id` plus coordinates. Verify that its
   hashes bind the intake, semantic design, fitness review, writer-ready pack,
   coverage report and accepted content SHA. The nested model-review
   projection must have the declared artifact type/schema, repeat the report's
   intake, writer-pack, coverage and content bindings exactly, and contain
   only unresolved KEEP-phrase exceptions. Raw rows, values, records,
   payloads, inline inventory and disposition seeds are forbidden. Close
   automatic dispositions and REJECT phrases without a model; enforce only
   residual writer-controlled zonal lemmas as deterministic hard gates and
   accept planning-only/intersection dispositions for the rest. A valid
   all-lemma sentence hit closes a KEEP phrase without an independent verdict.
   Any other morphology fragment cannot close it: require an independent
   `COVERED` or `MISSING` semantic verdict.
   Any missing item, missing verdict, unresolved exception, invalid binding or
   reconciliation status other than `pass` blocks handoff.
10. Require the deterministic TZ completion report bound to the accepted text,
   writer-ready pack and reconciliation. It must list every selected phrase
   and residual zonal lemma once with recomputed counts and locations, plus a
   compact lemma-to-approved-phrase location map for intersections. Semantic-only
   phrase closure requires a reviewer-supplied quote/span that runtime locates
   in the final text. Missing, fabricated, omitted or stale evidence blocks.
11. Return actionable findings for repair. Keep qualitative observations about
   lists, formats, rhythm, paragraph length, repeated syntax, dashes and paired
   quotation marks in non-blocking advisory findings or recommendations.
   Never place an advisory finding in `unresolved_blockers`, and
   never let it change the step status, final acceptance, `handoff_ready`, or
   release status. Count only a newly generated candidate as another
   execution.
   Do not flag a colon that introduces a genuine list merely because colons are
   used sparingly, and do not demand a list where connected prose serves the
   reader better.
12. After three failed executions, mark that step blocked and show valid user
   actions. Scope every gap as `blocking_now`, `blocked_steps` and
   `can_continue_steps`. A blocked step stops only itself and its dependants;
   continue any independent ready steps. Call the whole run `blocked` only when
   the next critical path cannot proceed and `can_continue_steps` is empty.
13. At final acceptance, reconstruct all required gates from snapshotted files,
   the evidence manifest and original sources; do not trust the writer's or
   checker's declaration.
   When a TZ writer pack exists, require proof that `verify-semantic-output`
   actually produced the current schema-valid `tz_completion_report` on the
   exact final-content hash. Recompute its tiered coverage, density and main
   gates. A duplicate or structure pass is not optimization evidence. Missing,
   stale or failed completion is a blocker. Exclude A/UI and reduction-only
   items and never demand low-priority stuffing.
14. Grant default `review_ready` handoff with no unresolved blocker and exact
   accepted SHA; persistence is not required. Require persistence additionally
   only for explicit `release_ready`. Any later content change invalidates the
   handoff. Never publish.
15. Require exactly two semantic-redundancy reports: the accepted blueprint and
   the final text after the one combined editorial and semantic edit. Re-segment
   text by `H2 + all descendants`, recompute every pair and verify fresh
   independent reviewer identities. Produce the final report and the complete
   acceptance verdict in this same independent checker execution; do not run a
   semantic reviewer first and another final reviewer afterwards. The
   `verify-semantic-output` step supplies coverage evidence only and cannot own
   or pre-approve final redundancy. Do not require draft, intermediate,
   pre-edit, post-edit, or separate list/style/rhythm repetition reports or
   gates. For a series, verify and bind the existing one-portfolio-checker
   result that already contains the shared final report and full-series
   acceptance; never launch another content checker from downstream final QC.
   In that same final checker, explicitly inspect whether the opening reaches
   the user's task without a generic preamble and whether neighboring sentences
   and paragraphs form an unnaturally monotonous rhythm. Treat clear
   material-level monotony or a materially overlong introduction as a quality
   failure; do not invent sentence-length quotas or demand mechanical
   alternation.
16. For explicit `release_ready`, open the deterministic recovery ZIP and verify its internal manifest, the
   accepted content, every source input snapshot and all required reports by
    byte size and SHA-256. Require both the material receipt and the receipt
    bound to the exact recovery-package ZIP hash/size; a receipt for the JSON
    manifest alone is insufficient. Local paths without these proofs cannot
   make `handoff_ready` true.
17. Report status and elapsed time only from persisted runtime attempts and
   their timestamps. Never invent an ETA, start a conversational timer, promise
   completion “in N minutes”, or imply background work that the host did not
   record. If timing evidence is unavailable, say so instead of estimating it.
18. Always attach or link the automatic short `reports/material-report.md` in
   the final handoff; it carries step/check/context proof, volume and the full
   compact phrase/lemma closure table.

For an atomic Run Pack, close `final-quality-check` only through the managed
three-command protocol. Run `final-review-prepare` with the exact candidate,
then make its exact `spawn_agent_call` the very next direct tool call to
recipient `functions.collaboration.spawn_agent`, exactly once and never through
`functions.exec`. Do not call another tool before the spawn receipt; preserve
its checker ID. If `spawn_agent`
is unavailable or fails, stop with `independent_reviewer_spawn_unavailable`.
After the checker completes `final-review-submit`, run `final-finalize`. The
same checker response owns both the exhaustive final repetition review and the
full-material verdict. The parent agent must not write or repair that review,
issue identities, assemble final evidence, or call `record-step` manually.
The checker reads the immutable candidate snapshot returned by preparation. It
must preserve prefilled `repair_lineage.previous_pair_id` rows, complete their
resolution and explanation, and write the review JSON with one complete file
operation; one `apply_patch` call must not target that path more than once.
If `final-finalize` returns `repair_step`, do not request another independent
review of the unchanged candidate. Run `final-repair-prepare`, read its exact
final report and writer inputs, repair only the listed blockers, and then run
`final-repair-register`. Continue from the returned `next_action` so every
invalidated fact, writer, semantic and final check is rebuilt against the new
candidate hash.

For a series, `runtime_evidence_retry.status: ready` means the accepted
portfolio and its independent review already passed and only the deterministic
semantic evidence bundle must be rebuilt. Run the exact returned
`series-final-quality-finalize` command on the unchanged writer candidate. Do
not edit Markdown, call `final-repair-prepare`, or launch another portfolio
reviewer. A hash-bound `protocol_recovery` may grant exactly one additional
non-content attempt when an older runtime already consumed all three attempts
on the missing Contract v2 ledger bug; it does not increase any writer or
semantic repair budget.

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

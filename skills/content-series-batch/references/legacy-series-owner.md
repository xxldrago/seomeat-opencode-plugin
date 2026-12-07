# Series and Batch

Read `references/system/references/series-pack.md`, and use contracts
`plan-content-series`, `verify-content-series`, and `run-content-batch`.

1. Distinguish independent batch, thematic series, commercial series and
   multi-platform portfolio.
2. For a series, create and approve one `shared_structure` before writing.
   Every page uses the same block types, order, and levels. This sameness is
   expected, not a duplication defect, and never a reason to invent
   item-specific block sets. Keep page meaning, text, query cluster, reader
   job, angle, title, and each block heading wording distinct. Apply an
   explicit word-count range independently to every member, never to the
   summed portfolio.
3. Run exactly two redundancy stages: one shared-structure check before
   writing and one final portfolio pass after all texts are ready. There are
   no intermediate series redundancy gates.
4. Permit reuse only for approved shared facts and compatible dimensions.
   Never place an exact price, term, or guarantee in the unscoped fact core.
   Bind it to the covered item IDs, or prove that the claim is series-wide.
5. Compare every unordered pair in the one final portfolio pass; never sample.
   At `verify-content-series`, use only the managed sequence
   `series-review-prepare`, the exact returned direct fresh-reviewer spawn when
   requested, `series-review-submit`, and `series-finalize`. Do not split the
   portfolio or write review artifacts manually. Bind the independent review
   to `pair_matrix_sha256`. Without that review, return
   `needs_independent_review`, never `pass`. If deterministic blockers exist,
   skip the model spawn and let `series-finalize` record the repair attempt.
6. Resolve each series item into a material request before routing. Existing
   target state or a current-content snapshot means `update`; a proven new
   target means `create`. Commercial items carrying brand, price, timing,
   guarantee, offer, or CTA signals set `business_claims_required: true`.
7. For a batch, classify all tasks, retain the full task body plus source and
   content hashes, create one Run Pack per task (use `batch-init` after a
   file-only plan), and schedule typed waves at the maximum safe host capacity
   and explicit budget policy.
8. Keep writer and the final portfolio checker roles distinct. The final
   checker covers both repetitions inside the finished texts and page-to-page
   distinctness and returns full-series acceptance in the same response.
   Downstream final QC must use `series-final-quality-finalize` to revalidate
   and bind that result without launching another independent content
   reviewer. Generic `final-review-prepare` is forbidden for a series. Do not
   create extra series redundancy stages, and do not claim a Python planner
   launched model workers.
9. Treat Project Pack editorial intents as flexible writing instructions.
   For example, "direct speech from the author at the start" means an
   authorial first-person opening, not a sourced verbatim quote. Only an
   explicitly exact/verbatim request activates quote evidence. A form request
   may hard-block only on fact, safety, or genuine impossibility conflicts;
   otherwise adapt it and continue.
10. Do not accept a Semantic Fitness fallback that marks every remaining item
   `KEEP`. Every verdict must carry an item-specific semantic concept and
   reviewer note grounded in that phrase and page context. Repeated boilerplate
   notes or one generic rationale copied across items are unresolved.
11. Resume only failed or incomplete steps and finish with a batch dashboard.
   Budget estimates use initial and maximum route-step executions; do not
   present them as token or currency forecasts.
12. Use `batch-status` to reconcile the plan with physical Run Packs. Report
   `completed`, `blocked`, `in_progress`, and `pending`, with resume references.
   Emit compact batch reflection only when every Run Pack is complete;
   otherwise reflection status is `needs_completion`.

Use runtime-derived series status only. Never copy a claimed final status from
Series Pack or a stale structure document.

## Bundled system, runtime, and durable handoff

When a router Run Pack invokes this owner, use the exact current contract
embedded by `next-action`. Read only this owner skill, its current owner
instruction and the schemas or command help needed for that step. Do not read
the whole `skill-contracts.yaml` registry or unrelated guides. For a direct
owner invocation without a Run Pack, create the Run Pack through
`content-system-router` first. Treat the bundled files as the canonical
system version for this skill.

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

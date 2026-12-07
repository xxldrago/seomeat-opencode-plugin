---
name: content-series-batch
description: Plan and verify text series from one shared structure or process a batch of independent SUPER UK briefs with safe concurrency, isolated contexts, resumable steps, and one final portfolio check.
---

# Series and Batch

Read `../../references/series-pack.md`, and use contracts
`plan-content-series`, `verify-content-series`, and `run-content-batch`.

1. Distinguish independent batch, thematic series, commercial series and
   multi-platform portfolio.
2. Create and approve one `shared_structure` before writing. Every series page
   must reuse the same block IDs, types, order and levels. This sameness is the
   series model, not a duplication defect and not a reason to invent different
   block sets. Page meaning, text, query cluster, reader job, angle, title and
   the wording of every planned heading remain distinct. Apply an explicit
   word-count range independently to every member, never to the summed
   portfolio.
3. Produce exactly two physical series reports in total: one shared structure
   report before writing and one shared final portfolio report after every
   page is complete. Member Run Packs set local redundancy report count to
   zero and reuse both shared report refs/hashes. The one final portfolio
   checker execution returns both that report and the full-series acceptance;
   downstream final QC only verifies and binds the same result, never launches
   another independent content reviewer. Never create a 2N+2 topology.
4. The one final portfolio report must enumerate and judge every unordered H2
   pair inside every finished page and every unordered page pair across the
   series. Similarity can diagnose, but cannot filter the pair inventory. At
   `verify-content-series`, use only `series-review-prepare`, its returned
   direct fresh-reviewer spawn when required, `series-review-submit`, and
   `series-finalize`. Do not split the portfolio or author matrix/review files
   manually. If deterministic blockers exist, skip the model spawn and let
   `series-finalize` record the repair attempt.
5. Permit reuse only for approved `fact_core`. Check it once in the shared
   structure report and exclude that exact allowed core from cross-page
   duplicate scoring. Exact price, term or guarantee requires item scope and
   evidence; never copy an unscoped commercial claim to every page.
6. Resolve each item to create/update before routing. Existing target proof or
   a current snapshot means update; proven new state means create. Unknown
   state without an explicit operation blocks instead of silently creating.
7. Persist Series Pack, human-readable common structure and every member Run
   Pack binding as one revision switched by one atomic pointer. Structure
   reapproval is required only for intent, promise, CTA or major block
   ID/type/order/level changes; wording-only documentation changes do not
   reopen approval.
   Record `plan-content-series` from that exact current revision, including all
   producer bindings. Every `canonical_owners` value must be an item ID from
   the same Series Pack; represent off-series territory as an excluded sibling
   scope instead of inventing an external owner ID.
8. Every semantic verdict requires a pair- or item-specific note. Reject
   boilerplate fallbacks such as “everything else KEEP”. Project Pack form
   requests are flexible editorial intent; first-person/direct-speech opening
   is not a verbatim quote unless the user explicitly requests exact wording.
9. For a batch, classify all tasks, retain the full task body plus source and
   content hashes, create one Run Pack per task (use `batch-init` after a
   file-only plan), and schedule typed waves at the maximum safe host capacity
   and explicit budget policy.
10. Keep writers and the one final portfolio checker distinct. Downstream final
   QC uses `series-final-quality-finalize`; generic `final-review-prepare` and a
   second content reviewer are forbidden. Do not claim a Python planner
   launched model workers.
11. Resume only failed or incomplete steps and finish with a batch dashboard.
   Budget estimates use initial and maximum route-step executions; do not
   present them as token or currency forecasts.
12. Use `batch-status` to reconcile the plan with physical Run Packs. Report
   `completed`, `blocked`, `in_progress`, and `pending`, with resume references.
   Emit compact batch reflection only when every Run Pack is complete;
   otherwise reflection status is `needs_completion`.

Series status is computed only from runtime state. Series Pack cannot declare
itself complete. Series QA is not weakened in `simple`.

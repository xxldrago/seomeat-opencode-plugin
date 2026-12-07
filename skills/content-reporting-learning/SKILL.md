---
name: content-reporting-learning
description: Build standard or concise SUPER UK material and batch reports, record automatic post-run reflection, group recurring failures, and prepare user-approved improvement proposals without changing active behavior automatically.
metadata:
  opencode/autoinvoke: false
---

# Reporting and Learning

Use contracts `build-material-report`, `reflect-on-run`, and
`propose-improvement`.

1. For every terminal run, return both `reports/material-report.json` and the
   short human-readable `reports/material-report.md`. Include the Markdown
   report in the final handoff. For local files, use an absolute Markdown link
   with no padding inside its destination; wrap only a path that actually
   contains spaces in `<...>`.
2. Show verified steps/checks, bound context scope and evidence, actual volume,
   accepted final SHA-256, exactly two meaning-repetition statuses (blueprint
   and final text), readiness and blockers. Join the immutable TZ completion
   artifact and list every selected phrase and zonal lemma exactly once with a
   compact closure method and verified location. In `simple`, compress only
   the surrounding detail, never the mandatory rows or failed gates.
3. Reflect automatically after each material and batch: record repairs,
   failures, missing context, checker disagreements and user interventions.
4. Scope every unresolved gap as `blocking_now`, `blocked_steps` and
   `can_continue_steps`. Do not label the run globally blocked while an
   independent ready step can continue. For a true terminal block, show the
   exact stopped critical path and valid resume action.
5. Report attempts and elapsed time only from persisted runtime timestamps.
   If timestamp evidence is absent, mark timing unavailable. Never publish an
   invented ETA, conversational timer or claim of unrecorded background work.
6. Group recurring observations and propose the smallest project-profile or
   workflow improvement.
7. Show evidence, expected benefit, risk, tests and rollback. Obtain explicit
   consent before applying anything.
8. Offer optional A/B for material subjective changes. Never alter skills,
   routes, profiles, thresholds or active output automatically.
9. Never show `handoff_ready: true` from step statuses alone. Revalidate the
   evidence manifest, exact accepted content, both repetition reports and the
   TZ completion report. Require a located quote/span for semantic-only phrase
   closure. Revalidate persistence receipts only for explicit `release_ready`.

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

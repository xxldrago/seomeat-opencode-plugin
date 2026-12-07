---
name: content-change-management
description: Preview, approve, apply, roll back, and rerun project-level content-system corrections. Use when the user asks the system to behave differently, change a learned rule, stop a recurring behavior, or regenerate a step/downstream/full route after feedback.
metadata:
  opencode/autoinvoke: false
---

# Project Correction

Read `references/system/references/training-and-ab.md`, `references/system/references/project-pack.md`,
`references/system/registry/profile-field-policy.yaml`, and contracts
`change-impact-analysis` and `apply-project-correction`.

1. Treat `references/system/registry/profile-field-policy.yaml` as the sole field-level
   authority and apply its `default_action: deny`. Do not create a proposal for
   an unknown field or for a field classified as `global_locked` or `metadata`.
   Global semantic policy, including `semantic_fitness` and
   `semantic_redundancy`, is never a Project Pack correction.
   Before previewing a correction, run `project-diagnose`. When its manifest
   passes and `research_project_policy_required` is the only underlying deep
   blocker, run `migrate-project` immediately, then diagnose again. This
   structural migration may add only the runtime's locked safe default
   envelope and reseal the manifest; it is not activation of the requested
   research behavior and needs no separate user consent. Show the migration
   alongside the later preview. Any other deep or manifest blocker remains
   blocking and must not be hidden by migration.
2. Compute the complete recursive before/after diff down to every changed leaf,
   including changes caused by replacing a parent object or collection. Every
   changed leaf must resolve to an explicit `allow` rule; one denied or unknown
   leaf blocks the whole proposal.
3. Keep each proposal single-scope. All changed leaves must belong to the same
   non-null training scope, or all must be explicit `configurable` fields with
   `training_scope: null`. Never combine training and configuration or multiple
   training scopes in one proposal.
4. Determine the user-facing reach of the correction: fragment, material,
   series, family, visual profile, route profile or whole project. This reach
   does not expand which fields may be changed.
5. Show Change Preview before writing: old value, new value, complete changed
   leaf list, concrete behavior example, affected skills, invalidated outputs,
   checks and rollback. Derive impact only from
   `references/system/registry/dependencies.yaml`. Reject a custom dependency registry and
   caller-supplied affected-skill, invalidated-step or other manual impact data.
6. Bind the proposal to the canonical field-policy rule id and SHA-256, the
   dependency-registry hash, and the current target-profile hash. Obtain
   explicit consent and persist its actor, timezone-aware timestamp and
   receipt. A complaint alone does not authorize an unstated wider change.
7. Before apply, recompute the target hash and complete deep diff, reload the
   current canonical field policy, and revalidate every changed leaf plus the
   stored rule id and policy hash. Any drift or newly denied leaf blocks apply.
   Apply an accepted value as a new immutable Project Pack profile version,
   preserving before/after snapshots and hashes. Never modify base skill code.
8. Treat `profiles/research/*.yaml:public_projection.*` as explicit project
   configuration, not training: `field_class: configurable` and
   `training_scope: null`. Keep the internal evidence ledger intact when only
   reader-facing source projection changes.
   Treat `profiles/language/*.yaml:punctuation_usage.*` the same way: it is
   explicit `configurable` project language setup with `training_scope: null`,
   never a style inference. Accept only `strict`, `soft` or `free`. Automatic
   initialization alone may retain `default_recommended`; any user-selected
   correction records `selection_status: explicit_user_choice`.
   Reference evidence may support the preview recommendation but cannot supply
   consent or activate the new value. An unambiguous direct selection made by
   the user after the agent offers the closed configuration choices, or a
   direct instruction to save an exact allowed value, is explicit consent for
   exactly that value. Run `change-preview` and `change-apply` in the same turn,
   bind that message as the consent receipt and use `rerun: none` unless the
   user requests another scope. Do not ask a second confirmation. Apply
   punctuation and public projection as separate proposals, never as part of a
   trainable profile candidate. A complaint, reference example or inferred
   preference still is not consent.
9. Offer rerun scope: none, one dependency-derived step, downstream closure or
   all active steps. If Run Packs are selected, invalidate them explicitly,
   archive prior attempts and retain an invalidation receipt; never silently
   delete their evidence.
10. Verify the regenerated result under the same skill contracts and an
    independent checker contract. A producer cannot approve its own candidate.
11. Provide `change-rollback` as an explicit, consented operation. Before
    rollback, reload the current canonical field policy, recompute its hash and
    the restoring deep diff, and revalidate every leaf. Rollback is blocked if
    the restored value is no longer allowed. Otherwise it creates another
    profile version and never erases history.
12. Offer optional A/B for a material subjective change. Do not force or start
    it automatically.

## Bundled system, runtime, and durable handoff

When a router Run Pack invokes this owner, use the exact current contract
embedded by `next-action`. Read only this owner skill, its current owner
instruction and the schemas or command help needed for that step. Do not read
the whole `skill-contracts.yaml` registry or unrelated guides. For a direct
Project Pack preview, apply, rollback or A/B setup, use the transaction
commands without a production Run Pack. Create a Run Pack through
`content-system-router` only when this owner is changing or regenerating an
actual material. Treat the bundled files as the canonical system version for
this skill.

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

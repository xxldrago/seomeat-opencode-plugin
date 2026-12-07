---
name: content-change-management
description: Preview, approve, apply, roll back, and rerun project-level content-system corrections. Use when the user asks the system to behave differently, change a learned rule, stop a recurring behavior, or regenerate a step/downstream/full route after feedback.
---

# Project Correction

Direct Project Pack preview, apply, rollback and A/B setup are administrative
transactions and must not create a material Run Pack or active-run marker. A
Run Pack is required only when this owner changes or regenerates an actual
material.

Read `../../references/training-and-ab.md`, `../../references/project-pack.md`,
`../../registry/profile-field-policy.yaml`, and contracts
`change-impact-analysis` and `apply-project-correction`.

1. Treat `../../registry/profile-field-policy.yaml` as the sole field-level
   authority and apply its `default_action: deny`. Do not create a proposal for
   an unknown field or for a field classified as `global_locked` or `metadata`.
   Global semantic policy, including `semantic_fitness` and
   `semantic_redundancy`, is never a Project Pack correction.
   Before previewing a correction, run `project-diagnose`. When its manifest
   passes and `research_project_policy_required` is the only underlying deep
   blocker, run `migrate-project` immediately and diagnose again. This is a
   structural safe-default migration, not activation of the requested policy,
   and needs no separate consent. Surface it with the preview. Any other deep
   or manifest blocker remains blocking.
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
   `../../registry/dependencies.yaml`. Reject a custom dependency registry and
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

---
name: content-semantic-redundancy-review
description: "Independently detect semantic duplication, partial overlap, useful progression, allowed recap, distinct intent, and contradictions at exactly two content gates: the accepted blueprint before writing and the final text after the combined editorial and semantic pass. Use as a mandatory fresh-context subagent and compare every mechanically generated pair of major blueprint blocks or final H2 sections with all content beneath each H2."
metadata:
  opencode/autoinvoke: false
---

# Semantic Redundancy Review

Read the canonical protocol at
`references/system/references/semantic-redundancy.md` before reviewing.

Operate as the dedicated `semantic_redundancy_reviewer` in fresh context.
Do not write, edit or humanize the candidate in the same run. At the blueprint
gate, return only the redundancy review. At the final gate, the router may load
this skill inside the one independent `final-quality-check` execution so the
same checker response contains both the final redundancy component and the
full-material verdict. Never create a second sequential post-writer reviewer.

Treat the router-provided reviewer scope as a closed allowlist. Read only the
exact task, scaffold, candidate, evidence and previous-report paths named in the
spawn prompt, plus the installed runtime entrypoint named by its exact submit
command. Never run recursive discovery outside that Run Pack and never inspect
sibling runs, scenarios, workspaces, prior materials, reviews or submissions as
examples. The prepared task and scaffold are the complete protocol; a missing
field must be resolved from that protocol or rejected by the supplied submit
command, not borrowed from another run.

1. Receive the complete candidate, phase, producer run identity, and prepared
   review task.
2. For Markdown, treat each `H2` plus every descendant until the next `H2` as
   one major unit. Preserve a substantive introduction as its own unit.
3. For semantic architecture or blueprint, use the explicit aspects or blocks
   and require `reader_job`, `main_claim`, and `new_information` for each unit.
4. Mechanically review every unordered pair. The required count is
   `n * (n - 1) / 2`; never filter pairs with similarity, embeddings,
   adjacency, sampling, or intuition.
5. Return one protocol-valid judgment for every required `pair_id`, with the
   mandated evidence and repair for each blocking class.
6. Bind the review to the exact candidate SHA-256 and a reviewer run identity
   different from the producer. Missing pairs, a stale hash, self-review, or an
   unresolved blocking class means `fail`.
7. After repair, require a new candidate hash, a new fresh-context reviewer,
   complete pair reconstruction, and explicit repair lineage. A rerun of the
   same blueprint or final gate is not a third pipeline stage.

This verifier is additive: it never replaces semantic analysis, writing,
humanization, editorial or fact-check. In the final phase it is a component of
the one final-quality gate, not an earlier semantic-completion gate. If the host
cannot create a separate reviewer context, return `BLOCKED` for that gate.

Use the unified deterministic CLI:

```bash
python scripts/super_uk_content_cli.py semantic-redundancy-prepare \
  --phase blueprint --producer-run-id blueprint-producer-run \
  --units content-blueprint.json --output structure-redundancy-task.json

python scripts/super_uk_content_cli.py semantic-redundancy-prepare \
  --phase final --producer-run-id final-content-producer-run \
  --text final.md --output final-redundancy-task.json

python scripts/super_uk_content_cli.py semantic-redundancy-verify \
  --task final-redundancy-task.json \
  --review independent-review.json \
  --output final-semantic-redundancy-report.json
```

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

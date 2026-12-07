---
name: content-language-humanization
description: Humanize and check language naturalness for Russian, Ukrainian, English, and other SUPER UK content while preserving facts, semantics, structure, and genre. Use after drafting or when training/reviewing humanization and language profiles.
metadata:
  opencode/autoinvoke: false
---

# Language, Humanization, and Editorial Pass

Read `references/system/references/quality-loop.md` and
`references/system/registry/language-policies.yaml`. Use contract
`edit-content`.

Language and humanization are not late surprises. Their resolved profiles are
already hash-bound inside the `writer_policy_bundle` used by the first draft.
This step is the only post-writer rewrite pass. It combines editorial and
semantic repair instead of handing the text through serial rewriting agents.

1. Read the candidate cleanly, then use the exact writer bundle and any
   producer-local findings. This is a single production pass, not another
   independent-agent approval loop.
2. In one pass, repair machine phrasing, calques, foreign syntax, register,
   ordinary editing defects and missing semantic ideas identified from the
   hash-bound writer-ready pack. Judge rhythm and local repetition
   editorially. Treat list use, format choice, sentence rhythm, paragraph
   length and repeated syntax as qualitative recommendations, not quotas,
   scores, target ranges, fixed templates, machine-fitting instructions, or
   new gates. Preserve a justified variation whenever a mechanical
   normalization would make the text less natural.
   As the neutral rhythm recommendation, allow compact, ordinary and expanded
   sentences to contrast naturally and let compact and developed paragraphs
   follow the size and function of each thought. Repair visibly repeated
   openings or constructions, but never impose a mechanical alternation,
   length range or distribution.
3. Preserve approved terms, facts, semantic concepts, structure and author
   boundaries. Apply explicit mandatory editorial constraints; consider
   advisory `editorial_instruction` rows without forcing them.
4. Do not interpret a flexible author-voice request as a verbatim quotation.
   Only rows carrying an explicit `exact: true` or `verbatim: true` flag are
   normalized into `verbatim_constraints` and trigger exact-span handling.
5. For Russian prose, apply `ru-minimal-dash-quotes-v1` together with the
   resolved language-profile `punctuation_usage.mode` as editorial guidance.
   `strict` keeps the signs to their basic grammatical uses, including
   definitions, genuine enumerations, names/titles and direct speech or direct
   quotation as applicable. `soft` also permits a purposeful dash for contrast,
   consequence, clarification or pause, a colon for a real explanation, and
   quotation marks around a genuinely conditional or unusual term when clarity
   benefits. `free` adds no anti-frequency preference beyond correct Russian
   punctuation and authorial or approved-reference intent. Emphasis, doubt and
   irony are allowed in every mode; preserve that rhetorical intent through
   wording, syntax or intonation rather than quotation marks added only
   for the effect. In `strict`, the writer-bundle punctuation rows are
   mandatory and the deterministic check blocks only an obvious repeated
   pattern of dashes, colons or paired quotation marks across the text. A
   single natural occurrence and a functional colon before a real list do not
   fail. Repair a failed pattern by rebuilding the affected sentences, not by
   deleting or swapping glyphs. Preserve facts, semantic terms, citations,
   protected spans and rhetorical intent, then recheck affected blocks plus
   global semantic coverage. Frequency stays diagnostic in `soft` and `free`.
   A malformed unpaired restricted quote blocks every mode. Preserve excluded
   technical zones byte-for-byte.
6. In H1–H6, avoid the template `Тема: пояснение` unless the exact heading was
   required or is a protected official title. A colon before a genuine list or
   in another function justified by the selected mode remains allowed.
7. Naturalize recommended and thematic phrases freely while preserving their
   semantic concept and `item_id` provenance.
8. Recheck claims, semantic coverage, protected spans, citations, links,
   objective typography defects, ratings and calculations after edits. Keep
   list, format, rhythm, paragraph-length and repeated-syntax observations
   advisory. Dash, colon and paired-quote frequency is advisory in `soft` and
   `free`; only the strict obvious-overuse tripwire is blocking. Produce
   `final_content`; no later verifier may rewrite it.
9. Do not run a separate check of meaning repetition here. Across the entire
   route there are exactly two such checks: the accepted blueprint and the
   final text after this combined editorial and semantic pass. Draft,
   intermediate, pre-edit and post-edit states have no additional repetition
   check or gate.
10. Do not fabricate texture, experience, clients, tests, results or quotes.
11. Use deterministic producer-local guards here. Reserve the independent
    blocking content review for final acceptance; do not bounce this text
    through another editorial agent before that point. Qualitative advisory
    findings must remain recommendations: never copy them into
    `unresolved_blockers` or use them to change step, final, handoff, or release
    status.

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

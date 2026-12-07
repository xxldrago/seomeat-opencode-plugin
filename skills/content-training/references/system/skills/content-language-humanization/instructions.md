---
name: content-language-humanization
description: Apply humanization, native-language editing, and semantic repair in one pass while preserving facts, structure, genre, and direct user instructions.
---

# Language, Humanization, and Editorial Pass

Read `../../references/quality-loop.md` and
`../../registry/language-policies.yaml`. Use contract `edit-content`.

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
   boundaries. Runtime checks any existing term-lock manifest before accepting
   this candidate. After a passed `edit-content`, it advances the baseline and
   adds every newly covered writer-ready item to the rolling lock without
   dropping prior items. Treat that promotion as runtime-owned; do not build,
   edit or weaken the manifest manually. Apply explicit mandatory editorial
   constraints; consider advisory `editorial_instruction` rows without forcing
   them.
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
   wording, syntax or intonation rather than quotation marks added only for the
   effect. Record the frequency of dashes and well-formed paired quotation marks
   only as diagnostic advice. Do not rewrite syntax mechanically or merely to
   meet a count, ratio, ceiling, or target. Only a malformed unpaired restricted
   quote is a blocking typography defect. Preserve excluded technical zones
   byte-for-byte.
6. In H1–H6, avoid the template `Тема: пояснение` unless the exact heading was
   required or is a protected official title. A colon before a genuine list or
   in another function justified by the selected mode remains allowed.
7. Naturalize recommended and thematic phrases freely while preserving their
   semantic concept and `item_id` provenance.
8. Recheck claims, semantic coverage, protected spans, citations, links,
   objective typography defects, ratings and calculations after edits. Keep
   list, format, rhythm, paragraph-length, repeated-syntax, dash-frequency and
   paired-quote-frequency observations advisory. Produce `final_content`; no
   later verifier may rewrite it.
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

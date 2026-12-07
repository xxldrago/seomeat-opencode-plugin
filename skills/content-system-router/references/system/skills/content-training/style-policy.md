## `/train-style`: Style Policy v2

For `training_scope: style`, use `../../schemas/style-profile.schema.json`.
This branch replaces the old free-form `register`, `desired_traits`,
`forbidden_patterns`, `structure_preferences`, `good_examples` and
`bad_examples` profile. Do not create or preserve those fields in a v2
candidate.

`/train-style` creates persistent project behavior and therefore requires an
explicit Project Pack. The run-local calibration in `run-local-style.md` may still guide one
standalone or project run without creating a Project Pack. In a standalone
chat, ordinary writing works with the bundled neutral style and approved
run-local style files, but `/train-style` must first ask to create or select the
Project Pack instead of silently saving project behavior. Never promote a
run-local calibration into this persistent branch without explicit consent.

Before assembling the style candidate, show the separate current
`punctuation_usage` value and the three presets `strict`, `soft` and `free` as
described in `profile-training.md`. This is a configurable language choice, not one of the nine
Style Policy blocks. Punctuation in references may justify a recommendation or
provide contextual examples, but it may not fill this field, create another
preset, or activate a choice. Continue with recommended `strict` if the user does
not answer; the missing answer is never a production blocker.

Accept company voice/style briefs, approved reference texts and explicit user
feedback. Good references are sufficient: never require the user to provide a
bad example. Snapshot the exact accepted input, calculate its SHA-256 and add a
source record to `style_policy.sources` before extracting rules. A profile
page, catalogue page or URL without captured article text is not a reference
text. Classify each source by its useful role and closed `contexts` dimensions:
`formats`, `channels`, `platforms`, `audiences` and `authors`. Keep an unknown
dimension empty instead of guessing it. Never invent percentages, source
weights or a blended formula such as `60/30/10`.

The agent must discover the profile contents rather than select from a closed
catalogue of styles. Segment each reference by text function and context, then
build the following schema-closed nine-block policy:

1. Context (`style_core.context`) — audience, author role, communication goal
   and boundaries of applicability.
2. Voice (`style_core.voice`) — relationship with the reader, author presence, directness,
   confidence, emotional range and other observed voice patterns.
3. Language rules (`style_core.language_rules`) — vocabulary, terminology, explanation techniques,
   characteristic wording and style-specific lexical choices.
4. Sentence rules (`style_core.sentence_rules`) — sentence rhythm, syntax, questions, imperatives,
   modality and other observed sentence behavior. They may refine how natural
   contrast in length and construction works for the trained voice, but never
   prescribe numeric distributions or mechanically alternating patterns.
5. Paragraph patterns (`style_core.paragraph_patterns`) — natural-language descriptions of how one idea develops.
6. Article patterns (`style_core.article_patterns`) — openings, progression, comparisons, examples,
   transitions, conclusions and other whole-material patterns.
7. Good examples (`style_core.good_examples`) — exact, hash-bound excerpts with their text function,
   explanation and supported pattern IDs.
8. Anti-patterns (`style_core.anti_patterns`) — sourced descriptions of deviations and corrections,
   never fabricated negative quotations.
9. Quality checks (`style_core.quality_checks`) — style-only self-review questions and repair
   recommendations derived from the trained patterns. Reference-derived `preferred` and
   `situational` patterns never create pass/fail conditions.

Put cross-format behavior in `style_policy.style_core`. Discover any needed format,
channel, audience or author overlay from the inputs and store only its material
differences in `style_policy.format_overlays`. The overlay vocabulary is open:
guides, medical articles, commercial pages, ratings, cases and future formats
do not require a release change. Do not average conflicting behavior. Assign it
to separate overlays. If it still conflicts in the same activation context,
preserve the alternatives and uncertainty in the summary. A persistent
candidate may remain inactive until the user explicitly chooses, but production
continues with the current active or bundled neutral style; a reference conflict
is not a blocking production question.
Use the same five dimensions in every overlay `applies_to`: alternatives
inside one dimension are OR, while all non-empty dimensions are combined with
AND. A `medical_article + doctors` overlay must not activate from only one of
those matches.

Describe every learned pattern in natural language using the schema fields:
instruction, description, applicability, exceptions, pattern steps, strength,
origin, evidence refs, check and optional overlay replacement refs.
`mandatory` is reserved for an explicit brief requirement or a user-confirmed
rule and is never inferred from references or repetition. Reference-derived
observations may only be `preferred` or `situational`, and both strengths remain
advisory editorial guidance. A `preferred` reference-derived Style Core rule
still needs evidence from at least two independent source snapshots and two
declared formats; this is provenance sufficiency for a persistent candidate,
not a writing quota or numeric style target. Otherwise keep it `situational`
or place it in the supported overlay. Never use invented numeric confidence,
tone scores or source weights. Rule origin must agree with evidence source
type, and a derived anti-pattern must inherit the exact evidence lineage of its
positive rules.

Apply a style-scope firewall before preview and again before activation. Style
training may learn how a correct idea is expressed, but it must not create or
change SEO rules, key/lemma placement, heading requirements, word counts,
metadata, link/citation behavior, research behavior, fact-checking, medical or
legal safety, business facts, route policy, global typography, semantic
fitness, phrase realization or semantic redundancy. These constraints remain
owned by their existing task, project or global policies even when a reference
contains them.

The selected `punctuation_usage.mode` is also outside the style candidate. A
reference may refine examples inside style guidance after the explicit choice,
but it cannot silently change `strict`, `soft` or `free` or convert that mode
into counts, quotas or hard checks.

Every pattern must resolve to captured evidence. An anti-pattern may come only
from an explicit brief rule, explicit user feedback, a captured rejected
output, or the stated inverse of an approved positive pattern. In the last
case, preserve the positive pattern's evidence lineage. Never synthesize a bad
quote or attribute generated text to the user or a reference.

The agent may assemble the complete candidate and ask for one decision on the
whole Style Policy. Before that decision, render a human-readable Markdown
summary of all nine blocks, sources, discovered overlays, conflicts and weak
observations. Validate the structured candidate against the v2 schema, check that
every source/example/pattern reference resolves, run the style-scope firewall
and show a preview generated from fixed facts, meaning and task constraints.
Only expression may differ in this preview. A/B remains optional. A verdict
does not activate the candidate by itself, but one combined, persisted decision
may contain both the verdict and the explicit profile action; never request a
duplicate confirmation after that. An inactive, rejected or still-undecided
candidate does not block production: keep the current active or bundled neutral
style and continue.

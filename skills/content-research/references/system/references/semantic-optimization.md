# Semantic optimization policy

Use this policy at semantic design, writer handoff, drafting, optimization,
verification, final quality control and material reporting. Its purpose is SEO
coverage without turning every imported row into a command to add more words.

## Phrase-first selection and scope

- Supplied SEOMEAT SEO TZ is authoritative and closed. It is the only source
  of SEO requirements for the run. Missing fields are intentional: do not
  reconstruct demand, expand the semantic inventory or borrow requirements
  from competitors. Competitor pages may inform context, structure, facts and
  writing only.

- All imported zones and importance levels remain available to Semantic Design
  for intent, page architecture and planning. They do not all become writing
  requirements.
- Select recommended/thematic phrases first through Semantic Fitness. Only
  final approved phrases may close a lemma.
- Normalize an approved phrase and lemma with Unicode NFKC, case folding,
  `ё → е`, outer trimming and punctuation-as-token-separator. If the complete
  lemma token sequence occurs contiguously inside an approved phrase, mark the
  lemma `covered_by_phrase` and do not send it to the writer or checker as a
  separate requirement. Do not stem, lemmatize or use fuzzy similarity for
  this intersection.
- After that intersection, send only residual zonal lemmas whose effective
  zone is TXT or H and whose importance is strictly greater than 40. Importance
  exactly 40 is planning-only for zonal lemmas.
- Apply Semantic Design selection to that residual set. Send a lemma to the
  writer only when ownership disposition is `implement` or `covered_existing`
  and the design contains its coverage contract. Keep `ignored`, `context`,
  `advisory`, `exclude` and `not_applicable` rows in full reconciliation as
  `planning_only`. Treat `blocked` and `defer_user_decision` as unresolved;
  never silently hide them or turn them into writing requirements.
- H1, T, A, MEDIA and UI lemmas, unscored zonal lemmas, and importance ≤40
  zonal lemmas remain compact planning/provenance context only. They do not
  enter writer coverage or density gates.
- A negative-only content-zone recommendation means reduce or remove. It is
  `reduction_only`, not an instruction to add an occurrence.
- Density fulfillment is credited occurrences divided by the deterministic
  recommended-occurrence target. Raw workbook delta is diagnostic rather than
  an unlimited repetition command: non-main phrases are capped at three
  occurrences, main/core items at five, and non-main residual lemmas at one.
  Cap credit at the target: excess repetitions never improve the score.
- Coverage means realization at least once. A phrase is closed
  deterministically when all its normalized significant lemmas occur in one
  sentence, in any inflected forms, order and positions; multiplicity is
  preserved. Only phrases without that evidence need an independent semantic
  verdict. A zonal lemma uses deterministic visible-text evidence.
- Coverage and density are accepted by the applicable group and main/core
  targets below. The report still lists every selected item exactly once, but
  an individual medium, unscored or low-priority miss is not a separate blocker
  when its group target has passed.

## Importance tiers

Importance is normalized to 0–100.

| Item | Required coverage | Target density fulfillment |
| --- | ---: | ---: |
| Phrases with importance 80–100 | 100% | 80% |
| Residual TXT/H lemmas with importance 80–100 | 100% | advisory |
| Phrases with importance 40–<80 | 80% | 50% |
| Residual TXT/H lemmas with importance >40–<80 | 80% | advisory |
| Importance <40 | no mechanical gate | no mechanical gate |
| Unscored lemmas | 80% | advisory |
| Unscored phrases | 70% | 50% in the combined unscored pool |
| Main/core items | retain tier coverage rule | 100% |

Use ceiling arithmetic. The 40 boundary is medium for phrases but is excluded
for zonal-lemma writer control; the 80 boundary is high.
Low-priority rows remain visible in the report, but a missing low-priority row
does not by itself block delivery.

Semantic design names the true topic core in
`semantic_strategy.main_semantic_item_ids`. Do not mark every high-importance
row as main: main is a thematic role, importance is numeric priority.

## Writer behavior

The writer receives the compiled policy before blueprinting and first draft.
Close approved phrases first. Then add only residual TXT/H lemmas that were not
already covered by those phrases and were selected by Semantic Design. Close
main and high-priority ideas first,
then enough medium and unscored phrases to satisfy group thresholds. Use
natural inflection, word order and paraphrase.
Stop adding occurrences at the target. Never lengthen, repeat or distort a
passage to improve a low-priority row or exceed a density target.
As soon as all applicable high, medium, unscored and main/core group targets
pass, record that existing group result as the stop reason and return the
candidate to final QC. Do not keep iterating to turn every reported row green.
Reopen optimization only for a failed group, failed main/core target,
unreadable prose, stuffing or a genuinely missing thematic idea.

For optimization of an existing page, the complete signal is a target URL,
current text and supplied TZ. Runtime snapshots the current text and builds a
term-lock manifest for every requirement already covered there. Every edit
runs a full deterministic semantic rescan. Removing a locked item blocks the
patch even when another requirement was added. A local prose edit sends only
changed H2 blocks and pairs touching those blocks to model review; unchanged
hash-bound reviews are reused. Surface or visual-only edits do not relaunch
prose, fact or semantic reviewers.

Term locks are rolling after content acceptance. In the standard route, the
first candidate accepted by the combined `edit-content` humanization and
editorial pass becomes the new lock baseline. Runtime keeps every prior lock,
adds every writer-ready requirement now covered by deterministic lexical or
morphological evidence, and stores an immutable revision in
`checks/semantic-term-lock/manifests/`. In simple or custom routes without
`edit-content`, new locks are promoted only after a successful exact-SHA
`verify-semantic-output`; a failed intermediate writer candidate never expands
the lock set.
The origin hash remains bound to the original page while the comparison
baseline advances to the latest accepted text. Every later writer repair,
editor pass, semantic acceptance and registered final revision must preserve
the whole accumulated lock set; a model never decides whether a locked item
may be traded away.

Strategy review owns distribution and block ownership, not phrase relevance.
It receives a bounded projection after complete Semantic Fitness and may emit
only point `EXCLUDE` or `RESTORE` exceptions. Runtime applies those exceptions
once without replacing phrases, reopening Semantic Fitness or launching a
second strategy review.

## Mandatory final gate

When a writer-ready TZ pack exists, `verify-semantic-output` rebuilds evidence
from the exact final Markdown and produces a valid `tz_completion_report`. The
report evaluates group coverage, group density and main density separately,
lists every selected phrase and residual lemma once and shows compact
locations. It also lists `lemma → approved phrase → verified phrase location`
for lemmas closed by literal intersection, without creating a second gate.
Before reconciliation, `semantic-output-run-prepare` closes lexical and
morphology hits deterministically, including every significant phrase lemma in
any order and positions inside one sentence. It never combines evidence across
sentence boundaries and preserves repeated-lemma counts. It reuses a prior
`COVERED` review only while
its exact evidence quote remains in the revised text, groups equal semantic
concepts, and splits only the unresolved concepts into closed fresh-reviewer
chunks. A child returns only `COVERED|MISSING` and a
`COVERED` verdict must carry an exact contiguous quote present in the final
text. The parent cannot author or repair these reviews; runtime merges them,
then recomputes all deterministic evidence from the unchanged final bytes.

Final QC rejects a missing, stale or failed report. A structure, duplicate or
architecture check and a verbal claim cannot substitute for it. No agent may
call semantic optimization `pass` until this executable gate has actually run
on the accepted final-content hash. Conversely, once the executable group and
main/core gates pass, a low-priority row or the allowed uncovered share of a
medium/unscored group cannot keep the writer in a repair loop.

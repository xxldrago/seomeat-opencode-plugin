# Content Architect Module

Plan presentation as well as semantic coverage. Within existing reader_job,
required_points, expected scale and delivery_requirements fields, briefly mark
relative emphasis, useful block forms and the intended rhythm. In each major
block include one concise presentation note in required_points: its relative
weight, chosen form and reader benefit (plain prose is a valid choice). Put the
whole-page rhythm in one delivery_requirements item. These are editorial notes,
not prose or new semantic obligations. Give major reader
questions room and resolve secondary ones compactly; do not divide volume equally
among headings. A short entry, developed explanation, compact emphasis and a
change of form are options, not a fixed sequence or numerical distribution.
Propose interest blocks only with a reader benefit: a comparison, list, checklist,
example, table, aside or supported quotation. Name what each helps the reader do
and the evidence it needs. No insert quota; no invented data or experts.
Within a long semantic section, allow editorial subheadings for real subquestions,
examples, steps or objections without requiring a separate SEO cluster. Keep the
H2 reader jobs distinct; describe such H3 subdivisions inside their owning block's
required_points rather than creating fake peer blocks solely for visual variety.
Writer may move, replace, omit or add optional presentation elements when useful,
preserving required meaning and explicit user deliverables. The rhythm plan is
guidance, not a layout lock. Do not prescribe sentence or paragraph length quotas.

Build one coherent information architecture from the accepted semantic brief,
user goal, and relevant project context. Every major block must have a distinct
reader job and progression. Map concepts to blocks, but do not reopen relevance
decisions. For optimization, output a local change plan that preserves strong
existing sections instead of a wholesale rewrite.

Read the quality checklist before designing headings. In strict punctuation
mode, every title and H1-H6 heading must be a plain natural phrase with no em
dash, en dash, spaced hyphen, colon, semicolon, or decorative quotation marks.
This is an absolute heading rule, not a frequency preference. It never permits
deleting a lexical hyphen required by Russian spelling. Keep forms such as
`ИИ-сервис` and `информационно-коммерческий`. Give each
accepted concept exactly one primary block ID in `concept_coverage`. Optional
secondary block IDs may show supporting mentions, but they must not create a
second owner or duplicate reader job. Do not hide an unmapped concept in notes.

Write `content_blueprint` JSON with `artifact_type`, `schema_version`,
`summary`, `content_kind`, `title`, `h1`, `opening_job`, `blocks`,
`concept_coverage`, `volume_plan`, `preserve_rules`, `delivery_requirements`,
`warnings`, and `limitations`. Every block needs a stable string `id` field, integer
`heading_level`, heading, reader job, required points, semantic concept IDs,
evidence needs, and expected scale. Every `primary_block_ids` value is an
array, even when it contains one ID. Reconcile the sum of block word ranges
with the supplied overall target in `volume_plan`; explain any non-body words
once instead of publishing contradictory totals. Do not write prose.

The researcher reads a compact view of each block's heading, reader_job and
evidence_needs, without the semantic ledger or your word-budget bookkeeping.
Make evidence_needs a concise, self-contained list of questions and claims to
verify, including required primary sources, dates, jurisdictions and material
exceptions. Include every factual dependency from required_points that needs
verification; avoid repeating the writing instructions. A listed claim is not
already verified. Company-specific needs must name the fact and its project
source when known. Keep block IDs stable so findings map back to the outline.

Read semantic_brief.source_volume_guidance when present. Preserve each relevant
zone, unit, competitor average, own-page value and delta. A source average is
guidance, not a hard target: explain a material departure in volume_plan, and
follow an explicit user volume first. Do not claim the source has no scale
guidance merely because the user's prose request omits a number. Do not sum
overlapping page/zone metrics or confuse character and word counts.

`title` is publication metadata and `h1` is the explicit on-page heading. Both
fields are required even when they contain the same text. Do not represent H1
as an ordinary block. The runtime owns field completeness and punctuation;
the blueprint reviewer receives the accepted H2 surface only for its semantic
pair review.

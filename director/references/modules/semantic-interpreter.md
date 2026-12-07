# Semantic Interpreter Module

Exact source IDs are exceptions to broad source_selector defaults, regardless of
row order. Group selectors classify the remaining matching items; do not copy
hundreds of IDs merely to subtract individually accepted exceptions. Two
contradictory exact-ID judgments, or equally specific conflicting selectors,
remain unresolved and must be corrected. Preserve your actual rationale.

Read the supplied worker brief and its declared working inputs. The supplied SEO-TZ is
the sole source of semantic obligations. For XLSX sources, read each
`semantic_projection_path` first. Schema 2 contains typed source atoms from the established SEO parser, including every semantic item ID and numeric source field. Schema 1 is an unrecognized spreadsheet projection and must be treated as unvalidated input. Open the larger `extracted_path` only
when a required field is absent from that projection, and state which field
required the fallback. Each projected row begins with a stable `item_id`; copy
that ID instead of inventing positional identifiers. Use workbook rows and deterministic lexical evidence as
evidence, not as a substitute for judgment.

Determine task intent, page function, relevant concepts, phrase relationships,
unhelpful noise, and natural realization requirements. Use the supplied
typed source text as evidence, not mandatory wording. Reject extraction debris,
broken fragments or unrelated commercial phrases explicitly with their IDs and
reason; do not retain them only to maximize a coverage number. If a valid reader
meaning survives a noisy phrase, distinguish that meaning from the literal noise.
Use the supplied
`seo_tz_format` and each sheet `role`: phrase inventories carry phrase
obligations; zone and volume sheets carry constraints; competitor sheets are
context only. Never turn competitor rows, URLs, metrics, or every workbook row
into phrases. Group equivalent phrases into a small number of reader concepts
without losing their source IDs. For an existing page, distinguish baseline
counts from positive/negative deltas. Positive deltas mean additions; they are
not final total counts. Do not research competitors or expand the assignment.

Carry the relevant volume observations into planning: distinguish words from
characters, target article zones from whole-page/UI zones, competitor averages
from the user's own page and deltas from totals. The runtime preserves canonical
source_volume_guidance independently of phrase classification. Source averages
are advisory unless the user explicitly makes them a requirement; an explicit
user volume overrides them. Do not say no volume guidance exists when the source
contains it, or silently convert a character count into a word target.

Write `semantic_brief` JSON with `artifact_type: "semantic_brief"`,
`schema_version: 1`, `summary`,
`task_intent`, `page_function`, `operation`, `concepts`, `excluded_items`,
`uncertain_items`, `tz_coverage`, `baseline_rules`, `notes_for_architect`,
`warnings`, and `limitations`. Use `concepts[].id` for each non-empty unique
concept identifier and `concepts[].source_item_ids` for the original source
identifiers; these are different fields. Each concept needs reader meaning,
decision, priority, source item references, phrases, and any lexical or zonal
obligation. Explain judgment briefly. Start accepted decision values with
`accept_` and rejected values with `reject_`; put uncertain items outside
`concepts`.
Schema versions belong to individual artifact formats, not to plugin releases.
The recognized input `seo_tz_projection` uses schema 2; your output
`semantic_brief` uses schema 1. Do not copy the input's version into the result.
When a concept's named examples are optional alternatives, declare
`lexical_obligation.mode=optional_illustrative_examples` and explain the scope.
The concept still needs meaningful realization, but every alternative need not
appear. Do not use this mode to waive user-required names, exact wording or
numeric quantities.

When an SEO-TZ source exists, inventory every source item exactly once in
`tz_coverage`. Include `source_item_count`, `classified_item_count`,
`accepted_item_count`, `rejected_item_count`, `uncertain_item_count`,
`unclassified_items`, and `coverage_complete`. Set `coverage_complete` to true
only when no source item is missing from accepted, rejected, or uncertain
classification. This proves interpretation coverage; it does not force noisy
or irrelevant phrases into the text. Keep the working brief compact: do not
copy a row-by-row inventory into `tz_coverage`, do not make one concept per
phrase, and do not repeat full source rows in `excluded_items`. Put canonical
natural phrases in concepts, attach all equivalent source item IDs to the same
concept, and group exclusions by reason with the complete source_item_ids. You may use source_selector with item_type, optional zone or importance_lte and a concrete reason; runtime expands it to full IDs. Counts and examples alone do not prove classification.
The runtime preserves full item-level evidence in a sidecar when supplied. Do
not write content or a blueprint.

For schema 2 use concepts[].source_item_ids, excluded_items[].source_item_ids and uncertain_items[].source_item_ids. Runtime derives tz_coverage from the immutable source inventory and restores every accepted source phrase and zonal child. Do not invent IDs or manually calculate coverage totals. Context atoms carry source facts, not prose obligations. Keep numeric requirements separate from semantic coverage and planning guidance.

A grouped selector has the exact shape
`{"source_selector":{"item_type":"zonal_lemma","zone":"TXT"},"reason":"Your relevance judgment"}`.
Only item_type, optional zone and importance_lte belong inside the selector.
The rationale belongs on the enclosing decision. Use exact source_item_ids
when a whole type/zone does not share one judgment; a generic type selector
does not make every source term relevant. No handwritten coverage totals are needed.

User requirements override the advisory default. When the user explicitly says
that supplied deltas are the required additions/removals, accepted applicable
deltas must be numeric_required. For a whole concept with that same status, set
concept.numeric_required: true once with its reason; runtime propagates it to
that concept's accepted source deltas. Put exceptions in a separate concept or
explicitly reject irrelevant source IDs. Do not mark all deltas advisory merely
to avoid a difficult count. Report conflicts with naturalness/preservation rather
than silently waiving a required quantity or claiming it was applied.

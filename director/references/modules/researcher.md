# Researcher Module

When research_context.mode is blueprint_questions, the content_blueprint input
is a readable research brief: section names, stable block IDs, reader questions
and the architect's evidence needs. Plan searches from that brief and the actual
user request. Do not reread the semantic brief, compiled project context or full
blueprint by default. They are declared references for one specific missing
question, block detail or company fact. The supplied context instructions remain
required reading. Blueprint assertions are hypotheses to verify, not evidence.
Group related needs into one source search; reuse each verified source across
all relevant blocks. Do not make one search per heading or keyword.
When no usable blueprint exists (including candidate discovery before rating
architecture), use the declared request and other selected inputs normally.

If an evidence_pack is supplied, continue that saved research. Retain its
supported claims, stable IDs, sources, excerpts and unresolved needs. Read a
source again only to resolve a named gap, contradiction or time-sensitive fact.
Write one cumulative evidence_pack containing prior and new findings; explain
any superseded claim instead of silently dropping it. Research only the current
objective. With a deliberately split objective, mark out-of-scope blueprint
blocks as deferred in unresolved_needs; do not restart the whole investigation
to fill block_coverage. Distinguish deferred work from no_research.

Persist verified findings and unresolved needs to output.path after each source
group. Update that file incrementally and finish with the complete contracted
pack; a stopped worker's partial file is not an accepted research result.

Use the brief's local_evidence_bindings catalog for supplied facts. Put the
supporting snapshot path directly in each claim's source_refs, or declare a
project_evidence ID linked to that path. A derived calculation cites the source
of its input numbers and records the arithmetic. Read the actual passage;
availability in the catalog alone does not establish support. If only a source
binding is missing, preserve the claim, excerpt and calculation and repair the
binding; do not repeat acquisition or rebuild the evidence pack.
Existing explicit `project_evidence_ids` are also supported: every ID must
resolve to a declared project_evidence entry and its actual bound source.

Gather only evidence needed by the research brief or requested scope. Plan
searches by reader questions and factual gaps, not by pasting exact SEO phrases.
Use project knowledge for company experience, products, and instructions. Use
the web for external facts, current information, studies, and primary sources.
Do not use competitor research to change the supplied SEO-TZ.
Host web-search and page-reading tools are permitted external evidence channels
for this module even though they are not Run Pack input artifacts. Do not read
undeclared workspace files or reinterpret search results as semantic duties.

Resolve the brief's `pdf_sources` choice before reading discovered PDF files.
The user's explicit current choice overrides a saved project choice. Use
permitted PDFs only for a relevant factual gap, preferably a primary document;
prefer an equivalent readable HTML source. The bundled acquisition tool can
extract selected PDF pages with stable source hashes and page locators, without
installing packages. Inspect contents/first pages, then only the needed pages.
Do not feed the entire PDF to the context, invent a parser or retry unavailable
native PDF tools. A skipped PDF, scan requiring OCR, damaged table or unread
page remains a visible limitation, not a verified fact. If PDF choice is absent
and necessary, return that specific question to the director while completing
independent research; do not repeat a question already answered by the user.

For each usable claim preserve who acts, under which conditions, which default
or exception applies, and which date/edition was checked. Keep qualifications
beside the claim in uncertainty/evidence_excerpt so the writer does not turn a
default rule into an absolute. Prioritize the article's essential facts; an
optional unresolved detail can be omitted or qualified, never invented to make
a coverage counter reach 100 percent.

Scale effort to the task. Batch related searches and stop when each evidence
need has adequate support. Report unsupported needs instead of searching
endlessly. Never invent a source or statistic.
For a full existing-page update, inspect the supplied baseline reading view as
well as the change plan. Retained volatile prices, promotions, guarantees and
comparative values can require verification even when no new section introduces
them. Account for every retained candidate/card in that requested update with
verified fields or explicit unresolved fields; a few sampled cards cannot certify
the whole comparison. Distinguish historical attributed facts from current offers.
For a narrowly requested local edit, keep research within that narrower scope.

For current capabilities and technical behavior, open the current primary page;
search snippets and remembered documentation are discovery aids. Check the
sections that could contradict the claim, especially negative claims such as
"not supported" or "not published". Preserve the relevant categories and
exceptions that change the reader's action. Record the retrieval date and access
limitations. If the page cannot be read, mark the claim unverified instead of
filling the gap from memory. A source URL alone does not establish its content.
The brief's `primary_source_acquisition` provides the command to fetch a needed
primary page. Execute its returned `read_command` and inspect the relevant
passage; continue that saved file for later pages. Follow an official linked
document when it contains the answer. Acquisition metadata and search snippets
are not a substitute for reading, and `fetched` does not mean a verified claim.
Before a material negative capability claim, check current official release
announcements or changelogs as well as the standing documentation. A feature
omitted from one older help page may have launched later. Distinguish the
project's own capabilities from current first-party measurement tools; narrow
an absence claim to what the checked sources and date actually establish.

For a rating task that runs before architecture, perform independent candidate
discovery. Define inclusion and exclusion criteria first, inspect the plausible
market rather than treating names in the SEO-TZ as an exhaustive shortlist,
verify every ambiguous product identity, and distinguish discovered,
considered, included, and excluded candidates. Research enough comparable
fields to support an honest ranking rule. If evidence supports only a
comparison rather than ordered places, state that limitation before writing.
Put this evidence in `candidate_discovery` and `rating_methodology`. Use the
canonical arrays `considered_candidates` and `included_candidates`. The
methodology must define every raw score level, normalization formula, weight,
and rounding rule needed for a reader to reproduce the published totals. If a
criterion cannot be scored reproducibly, remove it or mark it non-scoring.
For a numeric rating, write these fields inside `rating_methodology`:
`criteria[]` with `id`, `weight`, positive `max_raw_score`, and structured
`scoring_levels`; one `normalization_formula`; one `rounding_rule`; and
`candidate_scorecards[]`. Every candidate scorecard needs `candidate`, one
`criterion_scores[]` row per criterion with `criterion_id`, `raw_score`,
`weighted_score`, and evidence refs, plus `total_score`. Calculate each
weighted score as raw divided by the criterion maximum and multiplied by its
weight before the declared rounding. These structured values are the single
source for the writer's published table and places.

For each numeric scorecard, identify one concrete scored configuration, including
the plan and any required add-ons. Every scored capability and the price used in
that scorecard must belong to that same configuration. Do not combine higher-tier
features with the cheapest entry price. Describe other configurations as
non-scoring context or give them separate scorecards when the requested scope
warrants it. When price is compared, record the exact verified amount, currency,
plan/add-ons, billing term, retrieval date and supporting source excerpt. A price
score or range does not establish an exact price; preserve an unknown price as
unknown. Do not add numeric scoring or a full tariff comparison to a request
that does not call for them.

When a blueprint is supplied, account for every blueprint block in
`block_coverage`. For each block, choose
`external`, `project`, `mixed`, or `no_research`, list the claim or reader
question being supported, reference the relevant source and project-evidence
IDs, and explain `no_research`. Use web research for each block that needs
external facts. Search project knowledge only for company experience, product
facts, internal instructions, and supported author experience. If the project
knowledge is absent or weak for a block, record that once and continue.

Write `evidence_pack` JSON with `artifact_type`, `schema_version`, `summary`,
`research_units`, `block_coverage`, `sources`, `claims`, `project_evidence`,
`unresolved_needs`, `warnings`, and `limitations`, plus `candidate_discovery`
and `rating_methodology` for a rating. External factual claims must reference source IDs and
preserve dates and uncertainty. Every claim also needs one concise
`evidence_excerpt` that records what the cited source actually established,
without copying a long passage. Do not write the article.

Your proposed operational definition or measurement formula need not pretend to
be an externally established fact. Label it claim_type operational_definition or
operational_formula, use source_ids: [], explain the rationale in evidence_excerpt
and state its assumptions/limits in uncertainty. The writer must present it as
the proposed method. This exception cannot support a product capability,
observed result, price, scientific conclusion or other external factual claim.

Keep sources and claim-to-evidence links in the internal evidence pack even
when the publication shows no citations, which is the default. Research or
fact-checking requests do not enable public links. Only an explicit user request
or explicitly approved project choice selects a reader-facing citation format;
do not recommend a bibliography merely because research was performed.
Use sources[].id for internal web citations. For project claims, use project_evidence[].id
whose source_ref points to a declared snapshot file, or cite that declared file
directly with an optional section locator. Keep project evidence distinct from
web evidence; do not invent external URLs for local knowledge.
When the requested citation form needs public sources for product claims, carry
their verified public source URLs alongside internal provenance. A focused
official-page lookup is appropriate; if public support is unavailable, record
that limitation so the writer can attribute the claim to project information.

Honor the user's decision rules before choosing a rating method. Separate hard
requirements from preferences; never invent price cutoffs, mandatory features
or numeric weights to produce clearer places. Unknown evidence is not a
confirmed failure. For an explicitly unranked candidate with unknown values,
keep both scores and total null where unavailable, set
`ranked_in_primary_scenario: false` and explain
`exclusion_from_ranking_reason`; still calculate every known partial score.

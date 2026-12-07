---
name: content-research
description: Research evidence and independently fact-check claims for SUPER UK articles, commercial pages, ratings, and series. Use when material claims, market facts, proof, calculations, competitors, or current evidence must be gathered or verified.
---

# Research and Fact-check

Use contracts `research-evidence` and `fact-check-claims`.

For a project run, consume only the run-local `knowledge_retrieval_context`
whose snapshot hash, `index_sha256` and internal `context_sha256` match the
complete knowledge tuple in `run_context_binding`. Never load the full
knowledge index, source directory or original workspace paths into the model.
Treat retrieved chunks as scoped project context, not as proof of an external
fact: material claims still go through the ordinary evidence and fact-check
flow. `personal` chunks are allowed only when that scope was explicitly
requested and must never be presented as team or company experience. A
standalone run has no knowledge retrieval context.

1. Derive one research unit for every semantic/content block supplied by the
   semantic strategy. Do not merge or silently omit blocks. Copy every
   `unit_id` verbatim from `semantic_strategy.research_units` into both the
   query plan and writer handoff; aspect IDs, block slugs and invented IDs are
   not substitutes. Materialize the plan under
   `schemas/research-query-plan.schema.json` and bind the active
   `schemas/research-profile.schema.json` policy. When runtime reports missing
   or unexpected IDs, repair those exact IDs before repeating the step.
2. For every research unit, always plan a general-web lane without a domain or
   `site:` restriction. This lane is the baseline in both project and
   standalone scope.
3. Always execute one separate official/primary query in parallel. Keep it
   unpinned when the topic has no directly relevant authority. It may seek
   original research, standards, official statistics or primary datasets
   without assuming a vendor domain.
   A lane is `executed` only after the host web-search tool was actually called
   with that exact query and at least one returned source was inspected. A
   query merely written into the JSON plan is not execution. Record the exact
   inspected result IDs in that lane's `source_ids`; general and
   official/primary lanes must use disjoint source IDs. When batching is
   supported, every declared lane query must still appear as a separate query
   in the actual tool input. Never infer search completion from a plausible URL
   or prior model knowledge. On Codex, the `research-finalize` hook captures
   completed hosted WebSearch events and the runtime matches every lane query
   and selected source URL against that telemetry. A
   `host_web_search:query_not_observed` blocker means execute the exact missing
   search; do not merely change `status` or counters in the JSON. The writer
   handoff block must use exactly the
   union of these two source sets, and every referenced source must have title,
   URL, retrieval date and source class in `source_ledger`.
4. Add an official domain filter only for a named entity's own fact, law,
   regulation, standard, official statistic, original research, primary
   dataset, or an explicit project rule tied to named claim IDs. Record the
   direct relation and rationale for every filter. A `site:domain` token inside
   the query is a domain filter: declare the same domain in `domain_filters`
   and justify it, while any such token is forbidden in the general-web lane.
   Never query OpenAI, Google
   or another platform vendor merely because a broad topic mentions AI,
   neural networks or that vendor's product category.
5. Rank candidates by claim fit first, then evidence strength, independence,
   freshness and source class. Official status alone is never a quality or
   relevance shortcut. Apply the active
   `project_preferences.research_policy.evidence_rules` only within that
   relevance-first order. A `require_when_directly_related` rule may require
   the named entity's own documentation or another directly related primary
   source, but it never justifies a generic vendor-domain pin. Record every
   requested context field and follow the rule's missing-evidence policy.
6. In project scope, inspect the run-local knowledge context before planning
   queries. If it is useful, execute one additional knowledge search per
   research unit for company experience, product knowledge or instructions.
   Express a semantic information need and rationale that describes the
   concrete experience, mechanism, limitation, procedure, example or product
   fact needed by the block. Never search only by the block title, exact SEO
   phrase or copied brief wording, and do not use this lane to repeat brief
   collection. Add the active project research policy's `information_needs`
   to the block-specific need when relevant. Its fixed `preserve_unknown`
   policy forbids filling a missing answer with a merely adjacent fact.
7. If the knowledge base is absent or too weak, use the exact closed mapping
   in every unit: assessment `missing` → lane status `skipped`, reason
   `knowledge_base_missing`; assessment `insufficient` → lane status
   `skipped`, reason `knowledge_base_insufficient`; standalone assessment
   `not_applicable` → lane status `not_applicable`, reason `standalone_scope`.
   Never invent knowledge hits or omit the reason.
8. Record the research unit, both executed web queries, the knowledge query or
   skip reason, any justified domain
   restriction, source identity, retrieval date, source class, supported claims,
   limitations and contradictions.
9. For a rating, complete candidate discovery in this owner step before
   `research-finalize`. Build the separate `rating_research` object for exactly
   the requested `rating_candidate_count`, or for a clearly declared count when
   the user supplied none. Freeze the complete candidate universe and
   eligibility rule before any scoring and include only currently available
   eligible candidates. For every candidate, execute one unpinned general-web
   query and one separate official/primary query. Record selected sources from
   both lanes plus current, source-bound claims for
   availability, capabilities, and pricing. A missing public price is valid
   only as an explicit finding
   supported by current primary evidence. Every rating source must carry a
   title, URL, retrieval date, and source class in `source_ledger`. Declare the
   candidate's actual `official_domains`; availability and pricing must each
   cite a candidate-owned page on one of those domains. Never use another
   product's official page as evidence. A search-result URL is not a source:
   inspect and record the actual result page.
   Do not seal an incomplete pool and expect `calculate-and-verify-rating` to
   discover or
   research the missing candidates later.
10. Maintain internal claim → evidence links for every material claim even when
   reader-facing citations are disabled.
11. Public source projection is disabled with format `none` by default. Do not
   place research URLs, source lists, footnotes or inline source links into the
   generated material unless the current request or a verified Project Pack
   research profile explicitly enables one declared format. A request to
   research, verify, use or rely on primary/current sources controls internal
   evidence only; it is not consent to expose those sources to the reader.
12. Separate source acquisition from fact-checking. The fact checker must not
   trust the researcher's summary without source evidence.
13. Recalculate numbers and rating inputs deterministically. Remove, qualify or
    block unsupported material claims.
14. Infer business-claim applicability from actual content. Commercial family,
    brand, offer, price, term, guarantee, promised result and CTA require
    evidence even when the request says `business_claims_required: false`.
    A general price may be applied to a specific service only with evidence;
    otherwise remove or qualify it.
15. In `simple`, research only substantial claims and emit a compact semantic
    brief for blueprint construction instead of broad article/competitor
    expansion, but keep the same dual-lane
    relevance policy, internal evidence requirements and public-projection
    default.
16. In a Run Pack, write the semantic research payload without inventing
    lineage hashes or changing the resolved public-projection policy. Finish
    through the `research-finalize` command returned by `next-action`; it binds
    trusted runtime hashes, canonicalizes duplicate source URLs, projects each
    writer-handoff block's web and knowledge IDs from its research lanes,
    reconciles counts, records the attempt and returns the next action. Author
    the questions, inspected sources, facts and KB findings; do not calculate
    those deterministic fields manually.
    Never switch to drafting when that command reports a repair step.
    Run `research-finalize` alone and wait for it to finish; never start
    `next-action` in parallel with it or before it completes. Use the embedded
    next action, and call `next-action` directly only when resuming a later
    turn. If only host WebSearch telemetry was missing, execute the reported
    queries and rerun the same candidate: new captured telemetry is valid
    evidence revision and does not require cosmetic JSON edits. A deterministic
    `recheck_only` preflight does not spend an execution. Repair every reported
    structural, coverage, source-ledger, handoff, and rating-research blocker
    in one complete draft before rerunning; do not submit incremental empty
    scaffolds merely to learn the next schema error. On Codex, create or repair
    that JSON path with one complete `apply_patch` file operation per call.
    Never put multiple `Add File` or `Update File` operations for the same path
    in one patch. Read the returned scaffold or schema at most once; never
    inspect tests or sibling runs to reverse-engineer output fields.

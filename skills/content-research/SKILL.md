---
name: content-research
description: Research evidence and independently fact-check claims for SUPER UK articles, commercial pages, ratings, and series. Use when material claims, market facts, proof, calculations, competitors, or current evidence must be gathered or verified.
metadata:
  opencode/autoinvoke: false
---

# Research and Fact-check

Use contracts `research-evidence` and `fact-check-claims`.

1. Derive one `research_unit` for every semantic/content block supplied by the
   semantic strategy. Do not merge or silently omit blocks. Materialize the
   plan under `schemas/research-query-plan.schema.json`, bind the semantic
   strategy hash and reconcile the declared search counts. Copy every
   `unit_id` verbatim from `semantic_strategy.research_units` into both the
   plan and writer handoff; an aspect ID, block slug or newly invented ID is
   not a substitute. When runtime reports missing or unexpected IDs, repair
   those exact IDs before repeating the step.
2. For every research unit, always execute a general-web lane without a domain or
   `site:` restriction. This lane is the baseline in both project and
   standalone scope.
3. For every research unit, execute one separate official/primary query. Keep it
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
   search; do not merely change `status` or counters in the JSON.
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
   relevance shortcut. Apply active project `research_policy.evidence_rules`
   within that order, record their required context fields and follow their
   missing-evidence policy. A directly related source rule never permits a
   generic vendor-domain pin.
   Respect `research_profile.pdf_sources` and the explicit current request:
   allow uses relevant PDFs when needed, skip uses HTML alternatives and records
   remaining gaps. An absent choice means ask only if a required source needs PDF.
   Read selected pages through the host's supported reader, retaining page
   locators, qualifications and table context; never load a whole long PDF,
   install packages or improvise a parser. OCR requires separate scope. A skipped,
   unread or unsuccessfully extracted page cannot support a verified claim.
6. In project scope, inspect the knowledge index before planning queries. If it
   has useful material, execute one additional knowledge search per research
   unit. Search only for company experience, product knowledge, or instructions.
   Formulate a semantic information need and rationale; never submit only the
   block title, exact keyword, or SEO phrase. The query should describe what
   concrete experience, mechanism, limitation, procedure, example, or product
   fact would make that block useful. This lane supplements the brief and does
   not repeat brief collection. Add relevant project
   `research_policy.knowledge_search.information_needs`; preserve an unknown
   gap instead of substituting a merely adjacent fact.
7. If the knowledge base is missing or too weak for useful research, use the
   exact closed skip mapping in every unit: assessment `missing` → lane status
   `skipped`, reason `knowledge_base_missing`; assessment `insufficient` →
   lane status `skipped`, reason `knowledge_base_insufficient`; standalone
   assessment `not_applicable` → lane status `not_applicable`, reason
   `standalone_scope`. Do not invent hits, omit the reason or use unrelated
   personal material.
8. Record the research unit, both executed web queries, the knowledge query or
   skip reason, any justified domain
   restriction, source identity, retrieval date, source class, supported claims,
   limitations and contradictions.
9. Build `research-evidence-bundle.schema.json` and a writer handoff covering
   every research unit. Author the questions, executed lanes, inspected sources,
   usable facts and KB findings. Do not calculate bundle hashes, handoff counts
   or reconcile source-ID unions manually: `research-finalize` canonicalizes
   duplicate URLs, projects each block's web and knowledge IDs from its lanes,
   binds the semantic strategy and business context, and computes lineage.
   Every selected source still needs title, URL, retrieval date and source class
   in the ledger.
10. For a rating, finish candidate discovery inside this research step before
    sealing the bundle. Build the separate `rating_research` object for exactly
    the requested `rating_candidate_count` (or a clearly declared universe
    when the user gave no count), freeze its universe and eligibility rule
    before scoring, and include only currently available eligible candidates.
    For every candidate, execute one unpinned general-web query and one
    separate official/primary query. Record selected sources from both lanes
    and current, source-bound claims for
    availability, capabilities, and pricing; an absent public price must be an
    explicit source-backed finding, never a guess. Declare the candidate's
    actual `official_domains`; availability and pricing must each cite a
    candidate-owned page on one of those domains. An official page for another
    product is never transferable evidence. A search-result URL is not a
    source: inspect and record the actual result page. Rating sources need
    title, URL, retrieval date, and source class in the ledger. Do not seal an incomplete pool.
    If any requested candidate
    lacks this evidence, repair the research step instead of handing it to
    rating calculation.
11. Maintain internal claim → evidence links for every material claim even when
   reader-facing citations are disabled.
12. Public source projection is disabled with format `none` by default. Do not
   place research URLs, source lists, footnotes or inline source links into the
   generated material unless the current request or a verified Project Pack
   research profile explicitly enables one declared format.
13. Separate source acquisition from fact-checking. The fact checker must not
   trust the researcher's summary without source evidence.
14. Recalculate numbers and rating inputs deterministically. Remove, qualify or
    block unsupported material claims.
15. In `simple`, research only substantial claims, but keep the same per-unit dual-lane
    relevance policy, internal evidence requirements and public-projection
    default.
16. Run `research-finalize` alone and wait for it to finish. Its response already
    contains the authoritative next action; never start `next-action` in
    parallel with it or before it completes. Call `next-action` directly only
    when resuming a later turn. If only host WebSearch telemetry was missing,
    execute the reported queries and rerun the same candidate: new captured
    telemetry is valid evidence revision and does not require cosmetic JSON
    edits. A deterministic `recheck_only` preflight does not spend an
    execution. Repair every reported structural, coverage, source-ledger,
    handoff, and rating-research blocker in one complete draft before
    rerunning; do not submit incremental empty scaffolds. On Codex, create or
    repair that JSON path with one complete `apply_patch` file operation per
    call. Never put multiple `Add File` or `Update File` operations for the
    same path in one patch. Read the returned scaffold or schema at most once;
    never inspect tests or sibling runs to reverse-engineer output fields.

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

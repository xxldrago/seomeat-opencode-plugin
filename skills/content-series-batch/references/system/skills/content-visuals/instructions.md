---
name: content-visuals
description: Plan, select, generate, validate, and train SUPER UK content visuals using available AI image generation for covers/concepts, native SVG for infographics, and deterministic charts for exact data.
---

# Content Visuals

## Visual Profile administration

Project-only visual training is a Project Pack transaction and must not create a material Run Pack
or active-run marker. Read the live visual profile and run
`change-preview` separately for every changed trainable envelope such as
`raster`, `svg`, or `charts`. `--profile` is the live YAML/JSON path;
`--target-file` is its Project Pack-relative path, for example
`profiles/visual/default.yaml`. Do not request consent until every promised
proposal file exists; prose alone is not a managed preview. After exact
approval, use the project-learning preparation, independent review and
`change-apply` gates for each proposal.

Proposals previewed as one set share a CAS baseline. After approval, apply them
in a stable order. Before every field after the first, create a fresh proposal
against the current live profile with exactly the already approved new value
and behavior preview, record the original-to-rebased proposal mapping, then
prepare, independently review and apply it. This rebase inherits the set-level
consent only when value and behavior are byte-for-byte unchanged. Never submit
a stale proposal, silently change a field during rebase, or reuse consent after
the same field was changed by another transaction.

Read `../../references/visual-contract.md` and use all `visuals` contracts.

1. Give every visual a content job, anchor, format, evidence and alt text.
2. Select raster AI for covers/concepts, SVG for structured exact labels, and
   deterministic charts for numbers.
3. Detect the host image-generation capability. Use it when available; when
   absent, return an executable prompt and mark the asset missing.
4. Build SVG masters with safe XML and responsive viewBox. Recalculate chart
   values from verified data.
5. Validate files, hashes, labels, values, sources, alt, article anchors,
   derivatives and stale assets.
6. Ask an independent agent to judge utility and readability after technical
   checks.
7. Train raster, SVG and chart rules separately in Visual Profile and offer
   optional A/B after important visual changes.

Before the first manual `record-step` for any visual step, validate the checker
envelope against `../../schemas/checker-result.schema.json`. Agent and hybrid
visual verifiers require the exact candidate SHA-256, `checker_run_id`,
`independent: true`, `agent_verdict`, the required deterministic verdict, and
an explicit `unresolved_blockers` array. Spawn the independent reviewer before
submitting the first attempt; a parent-authored utility judgment is not an
independent checker. An invalid checker envelope returns `recheck_only` and
must be repaired for the same candidate before any content or asset retry.

Record actual visual bytes, not merely a prose description of them. A producer
step with one asset may use that PNG/SVG file as its candidate. A producer step
with multiple assets must use a JSON/YAML asset manifest as its candidate; its
`assets` array must contain one unique row per downstream asset with the exact
same `id` and SHA-256. Downstream `accepted_candidate.candidate_sha256` then
binds every listed asset to that passed manifest attempt, while each asset's
own `sha256` binds its working bytes. Keep every separately planned content
anchor as a separate manifest asset and a separate HTML insertion. Do not
collapse several requested block visuals into one tall atlas merely to fit one
producer attempt; an atlas may be an optional derivative only.

At `render-delivery-html`, pass the exact currently accepted content and the
passed visual manifest to the managed HTML renderer. Let that renderer place
the figures. Do not copy the accepted Markdown, inject image markup into the
copy, or call `content-register` merely to obtain visual HTML: that opens a new
content revision and invalidates the visual evidence it was meant to consume.
`content-register --output`, when genuinely needed earlier in the route, must
stay outside the Run Pack so a receipt cannot overwrite runtime-owned state.

For a deferred branch that is genuinely not useful to the reader, run
`visual-plan-finalize --run-root RUN_ROOT --reason REASON`. The runtime binds
the accepted blueprint, resolves the branch, records the empty visual plan and
issues both identities. Do not create identity files or call `record-step`
manually for this no-op path. Required or useful visuals must continue through
the normal format, asset and visual-QA steps.

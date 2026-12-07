# ChatGPT Work adapter

Load `skills/content-system-router/SKILL.md`. Use available subagents for
separate researcher, writer and checker roles. Use the built-in
image-generation capability for raster visuals when available; use
`super_uk_content.visuals` for SVG and exact charts.

Resolve `context_scope` before onboarding. Store reusable project state only
in Project Pack and material state only in Run Packs. A standalone run does
not create or mutate Project Pack. Do not require a database or workbook.
Preserve independent checker context, maximum three executions per step, and
handoff-only delivery.

## Context discovery

Use `auto` unless the user explicitly selects `project` or `standalone`.

- First determine whether the host can inspect the active project's source
  inventory. If an active project exists but inventory is unavailable, return
  `BLOCKED`; do not equate lack of access with an empty project.
- A manifest-valid ready or draft Project Pack resolves to `project`. Draft
  means partial project context, not standalone.
- No Project Pack resolves to `standalone`. Explicitly available context or
  style sources may still be passed as `context_files` or `style_files` and
  snapshotted inside that Run Pack.
- A corrupt or manifest-invalid Project Pack is `BLOCKED`; never ignore it.
- Explicit `project` with no pack starts onboarding and has no automatic
  fallback. Explicit `standalone` ignores the Project Pack.
- Inspect the active project's host-provided source inventory. Besides the
  canonical Project Pack, accept refs supplied in the current request and
  Project Sources explicitly designated by their host metadata/description as
  context, requirements or style guides. Normalize those dedicated refs into
  `context_files`/`style_files` even when the current prompt does not name
  them. Do not treat generic project files as context, infer a role from a
  guessed filename, or recursively scan the chat workspace, Library or
  unrelated files.

Persist the decision in a schema-valid, self-hashed
`inputs/context-resolution.json` for every `ready` Run Pack. Keep
`onboarding_required` and `blocked` as explicit route outcomes; do not create a
production binding that hides either state.

Context scope does not change `standard|simple`. Both scopes use the same
research, semantic, writing, independent-review and final handoff gates.

Use exactly two semantic-redundancy gates. Spawn a fresh dedicated reviewer for
the accepted blueprint. For the final text, the one fresh independent final
checker is the dedicated reviewer: give that execution the full candidate, all
units and every mechanically generated `n*(n-1)/2` H2 pair, and require one
response containing semantic-concept verdicts, final redundancy and
full-material acceptance. MiniLM may add scores but cannot filter pairs. The
writer, editor and router cannot self-award either gate; do not create another
post-writer reviewer or redundancy checks in intermediate steps.
For a series, one final portfolio checker returns the shared final report and
full-series acceptance; downstream final QC only verifies and binds that result.

## Project storage

Distinguish the host before collecting a brief:

- In a local project with an attached primary folder, keep Project Pack in
  that folder. Chats in the local project share those files.
- In a ChatGPT Project, the per-chat work directory is not the shared source
  of truth. Keep the current `PROJECT_BRIEF.md` in the active project's
  Sources or in a connected persistent source exposed to every project chat.
- The active ChatGPT Project is the default storage owner. A company, product
  or client mentioned in the brief does not by itself select another sidebar
  project.

After every substantive intake answer, update the local Project Pack with
`brief-save`, then replace the shared `PROJECT_BRIEF.md`. Record
cross-chat attestation only through a trusted host-adapter verifier using the
successful write receipt bound to the active `project_id`, host `source_id`
and exact current SHA-256. The generic CLI intentionally cannot perform this
attestation. Never construct a receipt from user text or a local path. A
Library or chat attachment that has not been added to the
project's Sources is durable output but is not yet cross-chat project context.

This test build has no pinned host verifier. Even after a successful Sources
write, keep the runtime flag fail-closed and report the concrete host source
result separately; never turn task-authored JSON into `cross_chat_ready: true`.

If the host cannot write Sources directly, create and return the canonical
file without asking for an arbitrary destination. State that
`cross_chat_ready` is false and ask the user for the single required action:
add that file to the active project's Sources. Never say “saved for other
chats” based only on a sandbox path, transcript, attachment guess or filename.

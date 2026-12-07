---
name: content-project-onboarding
description: Collect or update the client brief, business profile, authors, language rules, proof, site context, and human-readable Project Pack for resolved project work or an explicit Project Pack request.
---

# Project Onboarding

Direct Project Pack onboarding and project-status checks are administrative
transactions and must not create a material Run Pack or active-run marker. A
Run Pack begins only for a separately requested material after onboarding.

Use the instructions below and the compact response of the current command.
Read command help for the next action, then only the relevant section of
`../../references/project-pack.md` or the named `collect-client-brief`,
`build-project-pack`, or `apply-business-context` contract when a field or
recovery condition is unclear. Do not load the whole registry or runtime.
When running in ChatGPT Work or a ChatGPT Project, also read
`../../adapters/chatgpt-work/PROJECT_INSTRUCTIONS.md` before choosing storage.

Run this skill only after context resolution selected `project`, or when the
user explicitly asks to create or update Project Pack. Never initialize a
Project Pack for resolved `standalone` work.

1. Resolve the storage owner before the first write. An active project is the
   default; a product/client named in the brief does not imply another storage
   project. Ask one short question only when no project is active or the user
   explicitly names conflicting destinations.
2. Confirm the storage owner, project identity and intended project root before
   the first write, then initialize Project Pack once. A non-empty project root
   is valid; preserve unrelated files. If a manifest-valid 1.0/dev1 pack
   exists, run its idempotent migration before intake instead of
   reinitializing it.
   If `context_scope: project` was explicit and the pack is absent, complete
   this onboarding before material production; do not offer standalone as an
   automatic fallback.
3. Import facts from the explicitly approved sources first. Then gather only
   unresolved company, product/service, audience, offer, proof, restriction,
   conversion, author, language, channel and publication fields. Ask related
   unresolved fields in one adaptive batch instead of one field per turn. Do
   not ask again for a value already confirmed or safely resolved from an
   approved source. Also ask for research preferences that are genuinely
   project-specific: preferred or excluded domains, mandatory domains for
   named claim types, freshness, languages and regions. These preferences may
   guide ranking but cannot disable the unpinned general-web query, the second
   official/primary query, evidence ledger, fact checking or contradiction
   handling.
4. Ask once whether reader-facing text should show research-source links.
   Offer no public links (recommended), inline Markdown links on source names,
   numbered footnotes, a source list after each section, or one source list at
   the end. Persist the explicit answer only in
   profiles/research/default.yaml -> public_projection. If unanswered, keep
   enabled: false and format: none. Style setup reuses this answer and asks the
   same question only when no explicit choice exists. Treat an unambiguous
   answer to the offered choices as consent for that exact configurable value;
   preview and apply it in the same turn with `rerun: none` unless the user
   requests another scope. Do not postpone it to style training or ask again.
   Initialize the separate language-profile `punctuation_usage` with
   `mode: strict` and `selection_status: default_recommended` when the project has
   no explicit choice. Do not infer another value from reference texts. The
   user may explicitly choose `strict`, `soft` or `free` during onboarding, and
   `/train-style` will show the current value and offer the same three presets.
   Persist an explicit preset through its own same-turn configurable
   preview/apply transaction. Keep it separate from public projection and all
   trainable candidates; it does not require an independent training review.
5. Run one `brief-save` checkpoint after each coherent answer batch, before a
   task switch, or before pausing the interview. Do not create a new revision
   for every short field inside the same logical batch. Use the current
   `brief_revision` as `--expected-revision` and bind the exact chat/turn as
   `--source-ref`. Include the matching `onboarding` update so status, complete
   fact ledger and pending question groups are committed with the business
   changes. `onboarding-checkpoint` is the shorthand when only interview state
   changes; `onboarding-status` resumes from the persisted checkpoint. Never
   keep accepted facts only in conversation context. Let the runtime serialize
   and recover the staged commit; do not hand-edit managed files.
6. Preserve the source of every business fact. Separate confirmed facts, user
   statements, inferences and unresolved questions. Treat user preferences
   about form, voice, headings, openings, direct speech and other editorial
   choices as writing intent, not as factual claims or verbatim-quotation
   evidence requirements. A stopped interview remains an accessible `draft`,
   not an unsaved conversation.
7. Treat `project-pack/PROJECT_BRIEF.md` as the canonical human-readable file
   and `project-pack/brief-index.yaml` as its locator. Build Project Pack as
   the primary source of truth; do not require SQLite.
8. Before a material, select only relevant business context and bind proof to
   claims. A manifest-valid draft pack remains project context: reuse confirmed
   fields, expose unresolved fields and ask only gaps that can change a hard
   requirement, business claim or final result. Never add a new business fact
   from plausibility.
9. Run deterministic schema/source reconciliation and an independent
   sufficiency review. Repair up to the shared limit.
10. In `simple`, reuse a current approved pack and ask only blocking gaps. Do
    not weaken proof or claim rules.
11. Maintain an explicit onboarding state: `in_progress`, `paused` or
    `complete`. When another task starts, checkpoint the current batch and
    report the remaining blocking questions instead of silently abandoning the
    interview. On completion, return a compact summary split into `confirmed`,
    `inferred`, `unknown` and `production_readiness`. Mark production ready
    only after pending question groups and blocking unknown IDs are empty;
    preserve non-blocking unknowns instead of inventing answers.
12. Recover intent before asking another clarification. Distinguish how to
    search from which sources to trust, and distinguish an editorial form
    request from a factual quotation requirement. After a clear correction by
    the user, apply the safest likely interpretation and state it briefly;
    repeat a question only when the alternatives materially change facts,
    safety or delivery.

If project inventory is unavailable, stop with `BLOCKED`; inability to inspect
the project is not proof that Project Pack is absent. Do not search arbitrary
workspace files for a substitute brief.

When the user asks to make, give or locate the brief and the project is known,
do not ask where to save it. Return the canonical filename, exact path or
source link, SHA-256, `brief_revision`, draft/readiness status and
`cross_chat_ready`. Say that it is available to other chats only after the
typed host receipt, bound to the active project/source and exact SHA-256, is
accepted by a trusted host-adapter verifier. Never infer this from a local JSON
or user statement. This test build has no pinned verifier, so its runtime flag
for host storage remains fail-closed. If shared storage is unavailable, create the
file anyway, mark the fallback as not cross-chat ready and give one concrete
action for adding it to the active project's shared sources.

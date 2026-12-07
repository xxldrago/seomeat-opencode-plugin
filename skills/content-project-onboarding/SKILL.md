---
name: content-project-onboarding
description: Collect or update the client brief, business profile, authors, language rules, proof, site context, and human-readable Project Pack for resolved project work or an explicit Project Pack request.
metadata:
  opencode/autoinvoke: false
---

# Project Onboarding

This is the complete direct-onboarding brief. Use the current operation's scoped
CLI help and the schema of the payload you are writing. Do not load the whole
registry, runtime Python, production protocols or Project Pack inventory into
model context. `references/system/references/project-pack.md` is an addressable
reference for a missing field or storage question, not a second mandatory read.
When running in ChatGPT Work or a ChatGPT Project, also read
`references/system/adapters/chatgpt-work/PROJECT_INSTRUCTIONS.md` before choosing storage.

Every delegated producer or independent reviewer uses a closed brief and
`fork_turns: "none"`. Name the actual request, task scope, exact source paths,
candidate/output path and applicable checks. Never inherit the parent history.
The sufficiency reviewer reads sources and proposed facts, not the parent's
conclusions or full runtime. Batch independent source reads and make one
evidence-backed review; use follow-up only for a concrete unfinished finding.

Run this skill only after context resolution selected `project`, or when the
user explicitly asks to create or update Project Pack. Never initialize a
Project Pack for resolved `standalone` work.

1. Resolve the storage owner before the first write. An active project is the
   default; a product/client named in the brief does not imply another storage
   project. Ask one short question only when no project is active or the user
   explicitly names conflicting destinations.
2. Initialize Project Pack before or immediately after the first substantive
   answer. A non-empty project root is valid; preserve unrelated files. If a
   manifest-valid 1.0/dev1 pack exists, run its idempotent migration before
   intake instead of reinitializing it.
   If `context_scope: project` was explicit and the pack is absent, complete
   this onboarding before material production; do not offer standalone as an
   automatic fallback.
3. Gather company, product/service, audiences, offers, proof, restrictions,
   conversion actions, competitors, authors, language and channels. Also ask
   for research preferences that are genuinely project-specific: preferred or
   excluded domains, mandatory domains for named claim types, freshness,
   languages and regions. These preferences may guide ranking but cannot
   disable the unpinned general-web query, the second official/primary query,
   evidence ledger, fact checking or contradiction handling.
   Keep a runtime-derived `filled`, `empty`, or `not_applicable` status for
   every business field. `not_applicable` is an explicit disposition, not a
   synonym for unanswered.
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
   `mode: soft` and `selection_status: default_recommended` when the project has
   no explicit choice. Do not infer another value from reference texts. The
   user may explicitly choose `strict`, `soft` or `free` during onboarding, and
   `/train-style` will show the current value and offer the same three presets.
   Persist an explicit preset through its own same-turn configurable
   preview/apply transaction. Keep it separate from public projection and all
   trainable candidates; it does not require an independent training review.
   Also ask once: «Использовать найденные PDF, если они нужны для проверки
   фактов?» Offer «Да, при необходимости» (recommended) and «Нет, использовать
   веб-страницы». Explain: «PDF могут дать первичные факты, которых нет на сайте.
   Большие документы, таблицы и сканы увеличивают время и расход контекста;
   читаем только нужные страницы, автоматический OCR не включён».
   Persist the explicit answer separately in profiles/research/default.yaml
   as `pdf_sources: {mode: allow|skip, selection_status: explicit_user_choice}`,
   using the same configurable preview/apply transaction with `rerun: none`.
   This is an explicit setting, not a trainable preference inferred from examples.
   Do not require an extra confirmation or independent training review. Reuse
   an existing explicit choice. Until answered, use `ask/default`: continue HTML
   research and ask only if a needed source is PDF-only; do not label silence consent.
5. After every substantive answer, run a `brief-save` checkpoint before asking
   the next question. Use the current `brief_revision` as
   `--expected-revision` and bind the exact chat/turn as `--source-ref`.
   Never keep accepted facts only in conversation context. Let the runtime
   serialize and recover the staged commit; do not hand-edit managed files.
6. Preserve the source of every business fact. Separate confirmed facts,
   user statements, inferences and unresolved questions. A stopped interview
   remains an accessible `draft`, not an unsaved conversation.
   Import supplied sources once. Keep supported visual/style instructions
   available as cited context, but distinguish source preservation from profile
   activation. If the profile remains neutral pending independent training and
   consent, record that reason and state it in the handoff; do not silently imply
   that the imported guide is already an active profile. Optional profile setup
   does not block a factual task that can use the confirmed context.
7. Treat `project-pack/PROJECT_BRIEF.md` as the canonical human-readable file
   and `project-pack/brief-index.yaml` as its locator. Build Project Pack as
   the primary source of truth; do not require SQLite.
8. Before a material, load only `inputs/business-generation-context.json` and
   create a hash-bound `task_business_contract` under its schema. Select source
   fields only from the projection's `included_fields`; never reopen the full
   business profile to recover a field marked `empty` or `not_applicable`.
   Bind relevant proof to claims. A manifest-valid draft pack remains project
   context: reuse confirmed fields, expose unresolved fields and ask only gaps that can change a hard
   requirement, business claim or final result. Never add a new business fact
   from plausibility.
9. Run deterministic schema/source reconciliation and an independent
   sufficiency review. Repair up to the shared limit.
10. In `simple`, reuse a current approved pack and ask only blocking gaps. Do
   not weaken proof or claim rules.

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

## Bundled system, runtime, and durable handoff

When a router Run Pack invokes this owner, use the exact current contract
embedded by `next-action`. Read only this owner skill, its current owner
instruction and the schemas or command help needed for that step. Do not read
the whole `skill-contracts.yaml` registry or unrelated guides. Direct Project
Pack onboarding and project-status work without a production Run Pack. Create
a Run Pack through `content-system-router` only for a material requested after
onboarding is complete. Treat the bundled files as the canonical system
version for this skill.

Resolve this skill's own directory from the loaded `SKILL.md`. Run deterministic
commands with:

```bash
python3 scripts/super_uk_content_cli.py project-status --root PROJECT_ROOT
python3 scripts/super_uk_content_cli.py init-project --root PROJECT_ROOT --name PROJECT_NAME
python3 scripts/super_uk_content_cli.py brief-save --help
```

Use an absolute script path when the working directory is elsewhere. Keep
Project Packs only for the resolved `project` scope. For `standalone`, keep the
hash-bound standalone context capsule inside its Run Pack and do not create or
mutate a Project Pack. Keep Run Packs, drafts, checks, and reports in the active
workspace while producing them, never inside the installed skill. If the host
cannot distinguish an empty context inventory from an unavailable inventory,
return `BLOCKED`; never infer that the project is empty and never scan unrelated
workspace files.

This operation ends with the saved Project Pack, usable confirmed context and
concrete remaining questions. Material publication, SEO reports, all-pairs
content reviews and release-ready content archives are separate operations.

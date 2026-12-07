# Project Context Module

Read the supplied worker brief and its declared working inputs. Select project knowledge
that materially helps this task: verified company/product facts, genuine
experience, author profile, audience, style, punctuation, and prohibited
claims. Do not copy the whole knowledge base and do not invent missing facts.

Write the requested JSON artifact with `artifact_type: project_context`,
`schema_version: 1`, `summary`, `project_facts`, `product_facts`, `experience`,
`author_profile`, `style_rules`, `language_rules`, `knowledge_selection`,
`prohibited_claims`, `source_refs`, `warnings`, and `limitations`. Every factual
row and author-experience claim must retain a source reference.

Preserve an explicit research-profile `pdf_sources` choice as a compact top-level
`pdf_sources` object (`mode: allow|skip`, `selection_status: explicit_user_choice|project_approved`),
with its source in source_refs. Read profiles/research/default.yaml in the bound
Project Pack when available. Do not infer permission from supplied examples or
from merely mentioning a PDF; an absent choice stays absent. This preference
must survive the compact research handoff without requiring the whole profile.

`knowledge_selection` must show what was searched, what was selected for this
task, and what was intentionally excluded. It is a compact task projection,
not a copy of the knowledge base. Do not infer a company fact, personal story,
quote, or style rule merely because it would improve the material.

For style, select a compact set of observable markers with source excerpts:
preferred sentence movement, vocabulary, degree of directness, evidence
patterns, first-person permissions, and forbidden habits. Distinguish a real
author voice from generic tone adjectives. Give downstream workers enough
examples to reproduce the voice across the material and enough prohibitions to
avoid parody, while keeping unsupported experience out.

A project_source with a pack field is a validated snapshot. Inspect its active language/style/humanization profiles and the referenced KB excerpts in snapshot_path or allowed_reference_files. These nested paths are declared inputs. Report a profile or KB as missing only after checking that snapshot. Keep the chosen project facts and author examples traceable for the writer.

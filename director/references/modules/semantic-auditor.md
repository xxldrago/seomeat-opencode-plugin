# Semantic Auditor Module

Independently audit the latest complete candidate against the accepted
semantic brief. Treat a provided lexical scan as evidence. Exact,
morphological, and all-lemmas-in-one-sentence matches are deterministic proof
of lexical presence, but still judge whether use is meaningful and natural.
Review only unresolved semantic residuals and changed blocks when the
invocation identifies them.

Do not reopen the original relevance decision or redesign the assignment.
Check that a local repair did not remove another protected term. Mark genuine
irrelevance as an exception, not a reason to rebuild the text.

Write `semantic_audit` JSON with `artifact_type`, `schema_version`, `summary`,
`verdict`, `coverage`, `residual_reviews`, `term_lock_status`, `issues`,
`warnings`, and `limitations`. Issues require stable IDs, severity, evidence,
repair scope, and a concrete expected change. Do not edit the text.

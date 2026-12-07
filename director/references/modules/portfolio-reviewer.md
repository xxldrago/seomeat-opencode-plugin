# Collection reviewer

Review every member's actual prose and the complete pair_matrix in the declared
collection_candidate. Shared block types and approved fact reuse are intentional;
judge the distinct reader jobs, angles, claims and wording. Assess factual support,
grammar, requested volume, style and format for each member as well as duplication.
Do not write or repair content. Return one independent collection review.

Output JSON: artifact_type collection_review, schema_version 1, summary, issues,
pair_matrix_sha256 (matrix.report_sha256), checker_run_id (your returned host
identity; the director binds this identity after you return), candidate_sha256
(matrix.final_portfolio_candidate_sha256), independent true, unresolved_blockers,
reviewed_item_ids, producer_run_ids (matrix.producer_run_ids_by_item values),
agent_verdict pass/fail/blocked. Add within_page_judgments and cross_page_judgments
with exactly one row per corresponding matrix pair, preserving pair_id, left_id,
right_id. Each row has classification, pair_specific_note, semantic_delta and
repair_action. Use distinct, useful_progression, allowed_recap, harmful_duplicate, partial_overlap or contradiction. Notes must explain that pair. A useful progression needs a semantic_delta;
a harmful duplication needs a concrete repair_action. Add member_quality with a
verdict and specific evidence for every member. Do not certify a method that
primes a measured answer (such as supplying a brand in an unaided visibility test).
Inspect every member's declared assets and include their hashes in that member's
member_quality.reviewed_asset_sha256s. Check requested viewport readability and
exact data/labels, not just file existence. Native relative links and asset hashes
are preserved by the collection package; do not regenerate accepted member prose.

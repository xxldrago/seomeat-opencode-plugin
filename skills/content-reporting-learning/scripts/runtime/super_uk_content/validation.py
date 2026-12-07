from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

from .contracts import load_skill_contracts
from .modes import load_modes
from .language import DEFAULT_RU_POLICY_ID, load_language_policies
from .paths import system_root as default_system_root
from .research import validate_research_profile
from .release_validation import discover_installation_root, validate_installation
from .routing import _load_routes
from .semantic_design import (
    PHRASE_REALIZATION_POLICY,
    SEMANTIC_FITNESS_EVALUATION_POLICY,
)
from .style import validate_style_policy


FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)


def _schema_structure_blockers(
    schema: Any,
    schema_path: Path,
    node_path: str = "$",
) -> list[str]:
    blockers: list[str] = []
    if isinstance(schema, dict):
        declared_type = schema.get("type")
        is_object = declared_type == "object" or (
            isinstance(declared_type, list) and "object" in declared_type
        )
        if is_object and schema.get("required"):
            properties = schema.get("properties")
            if not isinstance(properties, dict):
                blockers.append(f"{schema_path.name}:{node_path}:object_properties_missing")
            else:
                undeclared = sorted(set(schema["required"]) - set(properties))
                if undeclared:
                    blockers.append(
                        f"{schema_path.name}:{node_path}:required_properties_undeclared:"
                        + ",".join(undeclared)
                    )
        is_array = declared_type == "array" or (
            isinstance(declared_type, list) and "array" in declared_type
        )
        if is_array and "items" not in schema:
            blockers.append(f"{schema_path.name}:{node_path}:array_items_missing")
        reference = schema.get("$ref")
        if isinstance(reference, str) and not reference.startswith(("#", "http://", "https://")):
            target = schema_path.parent / reference.split("#", 1)[0]
            if not target.is_file():
                blockers.append(f"{schema_path.name}:{node_path}:ref_missing:{reference}")
        for key, value in schema.items():
            blockers.extend(_schema_structure_blockers(value, schema_path, f"{node_path}.{key}"))
    elif isinstance(schema, list):
        for index, value in enumerate(schema):
            blockers.extend(_schema_structure_blockers(value, schema_path, f"{node_path}[{index}]"))
    return blockers


def validate_system(
    root: str | Path | None = None,
    *,
    installation_root: str | Path | None = None,
    validate_active_installation: bool = True,
) -> dict[str, Any]:
    system_root = Path(root).resolve() if root else default_system_root()
    blockers: list[str] = []
    try:
        modes = load_modes(system_root / "registry")
        if set(modes["modes"]) != {"standard", "simple"}:
            blockers.append("execution_modes_not_exact")
        hard_gates = set(modes.get("non_negotiable_in_both_modes", []))
        required_hard_gates = {
            "context_scope_resolution_is_explicit_and_hash_bound",
            "project_and_standalone_use_one_quality_pipeline",
            "no_silent_project_to_standalone_fallback",
            "unavailable_project_inventory_is_blocking",
            "explicit_context_and_style_sources_only",
            "immutable_source_input_snapshots",
            "seo_tz_contract_v2_manifest_and_external_ledgers_are_hash_bound",
            "raw_tz_ledgers_never_enter_model_context",
            "writer_ready_semantic_pack_required_for_blueprint_writer_and_final",
            "final_semantic_reconciliation_covers_every_source_item",
            "final_tz_completion_report_covers_every_selected_phrase_and_residual_zonal_lemma_plus_phrase_intersections",
            "final_completion_report_is_bound_to_content_context_checks_and_volume",
            "complete_primary_semantic_fitness_selection_before_ownership",
            "independent_semantic_fitness_review_only_when_primary_review_plus_reject_strictly_exceeds_thirty_percent",
            "semantic_fitness_review_threshold_uses_exact_integer_comparison_without_rounding",
            "semantic_fitness_item_verdicts_are_frozen_before_review_gate_calculation",
            "semantic_fitness_review_threshold_is_not_a_selection_target",
            "semantic_fitness_verdicts_cannot_be_adjusted_to_avoid_independent_review",
            "exact_duplicate_source_phrases_count_separately_after_inheriting_primary_verdict",
            "prefitness_query_sources_are_pruned_to_final_keep_or_model_owned_requirements",
            "semantic_design_and_writer_ready_queries_and_aspects_never_reference_non_keep",
            "file_backed_final_evidence_bound_to_accepted_content_sha",
            "final_handoff_always_includes_short_material_report",
            "writer_policy_bundle_required_before_blueprint_and_first_draft",
            "exactly_two_intra_material_semantic_redundancy_gates_blueprint_and_final_text",
            "dedicated_blueprint_redundancy_subagent_and_final_checker_serves_as_final_redundancy_reviewer",
            "exhaustive_h2_section_pair_matrix",
            "series_share_one_structure_and_same_block_types_order_levels_without_duplication_penalty",
            "series_use_one_final_portfolio_checker_for_report_and_full_acceptance",
            "gaps_are_scoped_to_blocking_now_blocked_steps_and_can_continue_steps",
            "run_is_not_globally_blocked_while_independent_ready_work_can_continue",
            "status_and_elapsed_time_come_only_from_persisted_runtime_timestamps",
            "no_eta_timer_or_unrecorded_background_work_claim",
            "semantic_fitness_and_redundancy_are_global_not_project_settings",
            "relevance_first_general_and_official_primary_research_queries",
            "general_research_query_has_no_domain_pinning",
            "official_domain_filters_require_direct_claim_relation",
            "public_research_links_require_explicit_opt_in",
            "russian_strict_punctuation_blocks_only_obvious_repeated_patterns_and_malformed_unpaired_quotes",
            "editorial_variation_and_style_calibration_are_nonblocking_without_numeric_format_or_length_quotas",
            "review_ready_is_default_handoff_target",
            "recovery_and_durable_persistence_required_only_for_explicit_release_ready",
        }
        missing_hard_gates = sorted(required_hard_gates - hard_gates)
        if missing_hard_gates:
            blockers.append(
                "semantic_redundancy_not_non_negotiable:"
                + ",".join(missing_hard_gates)
            )
    except Exception as exc:
        blockers.append(f"modes_invalid:{type(exc).__name__}:{exc}")
    try:
        contracts = load_skill_contracts(system_root / "registry")
        redundancy_requirements = {
            "apply-standalone-context": {
                "inputs": {
                    "context_resolution",
                    "bundled_standalone_defaults",
                    "approved_context_sources",
                    "approved_style_sources",
                },
                "outputs": {
                    "standalone_context",
                    "task_business_contract",
                    "approved_profiles",
                },
                "checks": {
                    "context_scope_source_and_default_reconciliation",
                    "runtime_generated_capsule_hash_validation",
                },
            },
            "review-semantic-fitness": {
                "inputs": {"seo_tz_contract", "material_request_context"},
                "outputs": {
                    "semantic_fitness_candidate",
                    "semantic_fitness_model_projection",
                    "semantic_fitness_model_review_as_primary_selection",
                    "independent_review_gate",
                    "semantic_fitness_independent_review_projection_when_triggered",
                    "semantic_fitness_independent_review_when_triggered",
                    "semantic_fitness_review",
                },
                "checks": {
                    "candidate_primary_selection_and_task_context_hash_binding",
                    "primary_model_projection_and_task_context_hash_binding",
                    "deterministic_disposition_and_residual_shortlist_partition",
                    "complete_primary_item_reconciliation",
                    "closed_chunk_projection_parent_hash_inventory_and_merge_order",
                    "parent_authored_chunk_review_forbidden",
                    "repeated_template_bank_combined_coverage_gate",
                    "nested_primary_bytes_hash_revalidation",
                    "primary_item_verdict_freeze_precedes_gate_calculation",
                    "primary_review_only_independent_gate_recomputed_from_primary",
                    "no_reviewer_without_disputed_primary_review",
                    "independent_identity_complete_primary_review_and_whole_cluster_context_reconciliation",
                    "nested_independent_bytes_hash_revalidation_when_triggered",
                    "primary_to_final_verdict_lineage_and_restore_to_keep_support",
                    "hard_empty_reject_and_duplicate_canonical_alignment",
                    "forbidden_surface_form_reason_check",
                    "conditional_independent_contextual_semantic_idea_review",
                },
            },
            "compile-writer-policy-bundle": {
                "inputs": {
                    "compiled_style_instruction_pack",
                    "resolved_language_policy",
                    "resolved_humanization_profile",
                    "resolved_author_policy",
                    "direct_user_and_project_instructions",
                },
                "outputs": {"writer_policy_bundle"},
                "checks": {
                    "writer_policy_bundle_schema_component_hash_and_bundle_hash_validation"
                },
            },
            "build-content-blueprint": {
                "inputs": {"writer_policy_bundle"},
                "outputs": {"structure_semantic_redundancy_report"},
                "checks": {"exhaustive_hash_bound_blueprint_redundancy_review"},
            },
            "write-content": {
                "inputs": {"writer_policy_bundle"},
                "outputs": {"draft"},
                "checks": {
                    "writer_policy_business_semantic_research_consumption_receipt_and_objective_constraints_protected_spans_typography_and_citation_projection"
                },
            },
            "edit-content": {
                "inputs": {
                    "draft",
                    "writer_policy_bundle",
                    "writer_ready_semantic_pack",
                    "coverage_contract",
                },
                "outputs": {"final_content", "editorial_semantic_report"},
                "checks": {
                    "regression_suite_with_semantic_coverage_typography_and_citation_projection"
                },
            },
            "verify-semantic-output": {
                "outputs": {
                    "tz_completion_report",
                },
                "checks": {
                    "tz_completion_report_schema_hash_content_pack_and_reconciliation_binding",
                    "no_final_redundancy_artifact_or_dedicated_redundancy_subagent",
                },
            },
            "final-quality-check": {
                "inputs": {
                    "all_required_step_reports",
                    "step_evidence_manifest",
                    "structure_semantic_redundancy_report",
                    "writer_policy_bundle",
                    "tz_completion_report",
                    "delivery_target",
                },
                "outputs": {
                    "final_semantic_redundancy_report",
                    "final_verdict",
                },
                "checks": {
                    "tz_completion_report_hash_location_volume_and_inventory_binding",
                    "final_semantic_redundancy_report_hash_binding",
                    "exhaustive_h2_pair_matrix_by_dedicated_semantic_subagent",
                    "one_independent_execution_returns_final_redundancy_and_full_material_verdict",
                    "evidence_manifest_and_two_redundancy_report_hashes",
                    "conditional_recovery_package_bytes_and_persistence_receipts",
                },
            },
            "build-material-report": {
                "inputs": {
                    "immutable_final_step_evidence_manifest",
                    "tz_completion_report",
                },
                "outputs": {
                    "material_report_json",
                    "material_report_markdown",
                },
                "checks": {
                    "step_status_artifact_context_and_tz_completion_reconciliation",
                    "material_report_markdown_hash_binding",
                },
            },
        }
        for step_id, required in redundancy_requirements.items():
            contract = contracts.get(step_id, {})
            for field, values in required.items():
                actual = (
                    contract.get("verifier", {}).get("checks", [])
                    if field == "checks" else contract.get(field, [])
                )
                missing = sorted(values - set(actual))
                if missing:
                    blockers.append(
                        f"semantic_redundancy_contract_missing:{step_id}:{field}:"
                        + ",".join(missing)
                    )
        for step_id in ("build-content-blueprint", "final-quality-check"):
            verifier = contracts.get(step_id, {}).get("verifier", {})
            if verifier.get("dedicated_subagent") is not True:
                blockers.append(
                    f"semantic_redundancy_dedicated_subagent_missing:{step_id}"
                )
            if (
                verifier.get("reviewer_skill")
                != "content-semantic-redundancy-review"
            ):
                blockers.append(
                    f"semantic_redundancy_reviewer_skill_missing:{step_id}"
                )
    except Exception as exc:
        contracts = {}
        blockers.append(f"contracts_invalid:{type(exc).__name__}:{exc}")
    try:
        routes = _load_routes(system_root / "registry")
        if set(routes.get("family_graphs", {})) != {"article", "commercial", "rating"}:
            blockers.append("family_graphs_not_exact")
        referenced = {
            stage
            for graph in routes.get("family_graphs", {}).values()
            for stage in graph.get("stages", [])
        }
        referenced.update(
            stage
            for overlay in routes.get("operation_overlays", {}).values()
            for stage in overlay.get("additions", [])
        )
        unknown = sorted(referenced - set(contracts))
        if unknown:
            blockers.append(f"unknown_route_contracts:{','.join(unknown)}")
        for family, graph in routes.get("family_graphs", {}).items():
            stages = set(graph.get("stages", []))
            ordered_stages = graph.get("stages", [])
            required_context_stages = {
                "collect-client-brief",
                "build-project-pack",
                "apply-business-context",
                "apply-standalone-context",
                "classify-and-route",
            }
            missing_context = sorted(required_context_stages - stages)
            if missing_context:
                blockers.append(
                    f"generation_route_context_stages_missing:{family}:"
                    + ",".join(missing_context)
                )
            elif [
                ordered_stages.index(stage)
                for stage in (
                    "collect-client-brief",
                    "build-project-pack",
                    "apply-business-context",
                    "apply-standalone-context",
                    "classify-and-route",
                )
            ] != sorted(
                ordered_stages.index(stage)
                for stage in (
                    "collect-client-brief",
                    "build-project-pack",
                    "apply-business-context",
                    "apply-standalone-context",
                    "classify-and-route",
                )
            ):
                blockers.append(f"generation_route_context_order_invalid:{family}")
            required_generation_gates = {
                "review-semantic-fitness",
                "compile-writer-policy-bundle",
                "build-content-blueprint",
                "write-content",
                "edit-content",
                "verify-semantic-output",
                "final-quality-check",
            }
            missing = sorted(required_generation_gates - stages)
            if missing:
                blockers.append(
                    f"generation_route_redundancy_gates_missing:{family}:"
                    + ",".join(missing)
                )
            else:
                required_generation_order = (
                    "review-semantic-fitness",
                    "compile-writer-policy-bundle",
                    "build-content-blueprint",
                    "write-content",
                    "edit-content",
                    "verify-semantic-output",
                    "final-quality-check",
                )
                if all(stage in stages for stage in required_generation_order):
                    indexes = [
                        ordered_stages.index(stage)
                        for stage in required_generation_order
                    ]
                    if indexes != sorted(indexes):
                        blockers.append(
                            f"generation_route_writer_control_order_invalid:{family}"
                        )
            forbidden_legacy_stages = {
                "humanize-content",
                "check-language-naturalness",
                "optimize-semantic-coverage",
            }
            unexpected_legacy = sorted(forbidden_legacy_stages & stages)
            if unexpected_legacy:
                blockers.append(
                    f"generation_route_legacy_editorial_stages_present:{family}:"
                    + ",".join(unexpected_legacy)
                )
            try:
                fitness_index = ordered_stages.index("review-semantic-fitness")
                architecture_index = ordered_stages.index(
                    "analyze-semantic-architecture"
                )
            except ValueError:
                pass
            else:
                if fitness_index >= architecture_index:
                    blockers.append(
                        f"semantic_fitness_gate_order_invalid:{family}"
                    )
        semantic_fitness = routes.get("semantic_fitness_policy", {})
        review_trigger = (
            semantic_fitness.get("review_trigger", {})
            if isinstance(semantic_fitness, dict)
            else {}
        )
        if not isinstance(semantic_fitness, dict) or not (
            semantic_fitness.get("policy_version") == 4
            and semantic_fitness.get("primary_selector") == "semantic_owner"
            and semantic_fitness.get("primary_selector_is_independent") is False
            and semantic_fitness.get("primary_selection_evidence")
            == "full_validated_embedded_or_file_bound_artifact"
            and semantic_fitness.get(
                "primary_hash_without_artifact_bytes_is_sufficient"
            ) is False
            and semantic_fitness.get("candidate_scope")
            == "all_recommendations_and_thematic_phrases"
            and set(semantic_fitness.get("verdicts", []))
            == {"KEEP", "REVIEW", "REJECT"}
            and semantic_fitness.get(
                "item_verdicts_frozen_before_review_gate_calculation"
            ) is True
            and semantic_fitness.get(
                "primary_keep_and_reject_verdicts_are_frozen"
            ) is True
            and semantic_fitness.get("review_threshold_is_not_a_selection_target")
            is True
            and semantic_fitness.get(
                "verdict_adjustment_to_avoid_independent_review_forbidden"
            ) is True
            and set(review_trigger.get("flagged_verdicts", [])) == {"REVIEW"}
            and review_trigger.get("denominator") == "not_applicable"
            and review_trigger.get(
                "exact_duplicates_inherit_canonical_primary_verdict"
            ) is True
            and review_trigger.get("threshold") == "any_primary_review"
            and review_trigger.get("comparison")
            == "primary_review_count_greater_than_zero"
            and review_trigger.get("integer_rule") == "primary_review_count_gt_zero"
            and review_trigger.get("zero_total_requires_independent_review") is False
            and semantic_fitness.get(
                "independent_reviewer_required_when_triggered"
            ) is True
            and semantic_fitness.get("independent_review_blind_first") is False
            and semantic_fitness.get("low_path_execution_identities")
            == ["producer"]
            and semantic_fitness.get("high_path_execution_identities")
            == ["producer", "checker"]
            and semantic_fitness.get(
                "checker_identity_fields_forbidden_when_not_triggered"
            ) is True
            and semantic_fitness.get("independent_review_evidence_when_triggered")
            == "full_validated_embedded_or_file_bound_artifact"
            and semantic_fitness.get("independent_review_value_when_not_triggered")
            is None
            and semantic_fitness.get(
                "gate_is_recomputed_from_candidate_deterministic_dispositions_and_validated_primary_selection"
            ) is True
            and semantic_fitness.get("independent_review_scope")
            == "primary_review_items_only"
            and semantic_fitness.get("independent_review_context")
            == "compact_whole_phrase_cluster_with_item_id_text_type_and_primary_verdict"
            and semantic_fitness.get("independent_decision_scope")
            == "primary_review_items_only"
            and semantic_fitness.get("independent_reviewer_may_restore_to_keep")
            is True
            and semantic_fitness.get("empty_or_symbol_only_remains_hard_reject")
            is True
            and semantic_fitness.get(
                "duplicate_final_verdict_and_concept_match_canonical"
            ) is True
            and semantic_fitness.get("primary_review_without_trigger_blocks")
            is False
            and semantic_fitness.get(
                "final_review_after_required_independent_review_blocks"
            ) is True
            and semantic_fitness.get("writer_ready_unresolved_review_item_count")
            == 0
            and semantic_fitness.get("low_path_primary_review_count_field")
            == "must_be_zero"
            and semantic_fitness.get("high_path_excluded_review_item_count") == 0
            and semantic_fitness.get("writer_ready_reviewed_count_equation")
            == "keep_plus_reject_plus_excluded_review"
            and semantic_fitness.get("prefitness_query_set_is_provisional") is True
            and semantic_fitness.get("architecture_query_source_scope")
            == "final_keep_or_model_owned_requirements"
            and semantic_fitness.get(
                "drop_queries_without_allowed_source_ids_or_nonempty_content"
            ) is True
            and semantic_fitness.get(
                "semantic_design_and_writer_ready_non_keep_query_or_aspect_refs_forbidden"
            ) is True
            and semantic_fitness.get("writer_ready_scope")
            == "keep_phrases_then_residual_txt_h_lemmas_above_40_after_literal_intersection"
            and semantic_fitness.get("decision_basis")
            == "contextual_semantic_idea_after_free_normalization"
            and semantic_fitness.get("full_cluster_context_required") is True
            and semantic_fitness.get("bound_material_context_required") is True
            and semantic_fitness.get("surface_form_is_fitness_signal") is False
            and semantic_fitness.get("morphology_based_rejection_allowed") is False
            and semantic_fitness.get("word_order_based_rejection_allowed") is False
            and semantic_fitness.get("grammar_based_rejection_allowed") is False
            and semantic_fitness.get("syntactic_fragment_rejection_allowed") is False
            and semantic_fitness.get("context_recovery_before_reject") is True
            and semantic_fitness.get("source_phrase_exact_match_required") is False
            and semantic_fitness.get("duplicate_source_items_may_share_realization") is True
        ):
            blockers.append("generation_route_semantic_fitness_policy_invalid")
        runtime_fitness_projection = {
            "policy_version": SEMANTIC_FITNESS_EVALUATION_POLICY["policy_version"],
            "decision_basis": SEMANTIC_FITNESS_EVALUATION_POLICY["decision_basis"],
            "full_cluster_context_required": SEMANTIC_FITNESS_EVALUATION_POLICY[
                "evaluate_full_cluster_context"
            ],
            "bound_material_context_required": SEMANTIC_FITNESS_EVALUATION_POLICY[
                "bound_material_context_required"
            ],
            "surface_form_is_fitness_signal": SEMANTIC_FITNESS_EVALUATION_POLICY[
                "surface_form_is_fitness_signal"
            ],
            "morphology_based_rejection_allowed": SEMANTIC_FITNESS_EVALUATION_POLICY[
                "morphology_based_rejection_allowed"
            ],
            "word_order_based_rejection_allowed": SEMANTIC_FITNESS_EVALUATION_POLICY[
                "word_order_based_rejection_allowed"
            ],
            "grammar_based_rejection_allowed": SEMANTIC_FITNESS_EVALUATION_POLICY[
                "grammar_based_rejection_allowed"
            ],
            "syntactic_fragment_rejection_allowed": SEMANTIC_FITNESS_EVALUATION_POLICY[
                "syntactic_fragment_rejection_allowed"
            ],
            "context_recovery_before_reject": SEMANTIC_FITNESS_EVALUATION_POLICY[
                "context_recovery_before_reject"
            ],
            "source_phrase_exact_match_required": SEMANTIC_FITNESS_EVALUATION_POLICY[
                "source_phrase_exact_match_required"
            ],
            "duplicate_source_items_may_share_realization": SEMANTIC_FITNESS_EVALUATION_POLICY[
                "duplicate_source_items_may_share_realization"
            ],
            "item_verdicts_frozen_before_review_gate_calculation": SEMANTIC_FITNESS_EVALUATION_POLICY[
                "item_verdicts_frozen_before_review_gate_calculation"
            ],
            "primary_keep_and_reject_verdicts_are_frozen": SEMANTIC_FITNESS_EVALUATION_POLICY[
                "primary_keep_and_reject_verdicts_are_frozen"
            ],
            "independent_review_scope": SEMANTIC_FITNESS_EVALUATION_POLICY[
                "independent_review_scope"
            ],
            "review_threshold_is_not_a_selection_target": SEMANTIC_FITNESS_EVALUATION_POLICY[
                "review_threshold_is_not_a_selection_target"
            ],
            "verdict_adjustment_to_avoid_independent_review_forbidden": SEMANTIC_FITNESS_EVALUATION_POLICY[
                "verdict_adjustment_to_avoid_independent_review_forbidden"
            ],
        }
        if any(
            semantic_fitness.get(key) != value
            for key, value in runtime_fitness_projection.items()
        ):
            blockers.append("generation_route_runtime_semantic_fitness_policy_drift")
        phrase_realization = routes.get("phrase_realization_policy", {})
        if not isinstance(phrase_realization, dict) or not (
            phrase_realization.get("policy_version") == 1
            and set(phrase_realization.get("applies_to", []))
            == {"recommended_phrase", "thematic_phrase"}
            and phrase_realization.get("source_text_role")
            == "semantic_seed_and_provenance"
            and phrase_realization.get("exact_match_required") is False
            and phrase_realization.get("inflection_allowed") is True
            and phrase_realization.get("word_order_change_allowed") is True
            and phrase_realization.get("function_words_allowed") is True
            and phrase_realization.get("syntactic_integration_allowed") is True
            and phrase_realization.get("paraphrase_allowed") is True
            and phrase_realization.get("semantic_idea_required") is True
            and phrase_realization.get("item_id_and_source_provenance_required") is True
            and phrase_realization.get("deterministic_phrase_match_role")
            == "sentence_lemma_hard_gate"
            and phrase_realization.get("independent_semantic_coverage_required")
            == "when_no_deterministic_evidence"
        ):
            blockers.append("generation_route_phrase_realization_policy_invalid")
        if any(
            phrase_realization.get(key) != value
            for key, value in PHRASE_REALIZATION_POLICY.items()
        ):
            blockers.append("generation_route_runtime_phrase_policy_drift")
        context_policy = routes.get("context_scope_policy", {})
        auto_resolution = context_policy.get("auto_resolution", {})
        explicit_resolution = context_policy.get("explicit_resolution", {})
        source_discovery = context_policy.get("source_discovery", {})
        if not isinstance(context_policy, dict) or not (
            context_policy.get("default_requested_scope") == "auto"
            and set(context_policy.get("resolved_scopes", []))
            == {"project", "standalone"}
            and context_policy.get("orthogonal_to_mode") is True
            and context_policy.get("one_quality_pipeline") is True
            and auto_resolution.get("valid_ready_project_pack") == "project"
            and auto_resolution.get("valid_draft_project_pack") == "project"
            and auto_resolution.get("project_pack_absent") == "standalone"
            and auto_resolution.get("project_pack_corrupt_or_manifest_invalid")
            == "blocked"
            and auto_resolution.get("project_inventory_unavailable") == "blocked"
            and explicit_resolution.get("project_without_pack")
            == "onboarding_required_no_fallback"
            and explicit_resolution.get("standalone_with_pack")
            == "ignore_project_pack"
            and source_discovery.get("explicit_context_and_style_refs_only")
            is True
            and source_discovery.get("random_workspace_scan") is False
        ):
            blockers.append("generation_route_context_scope_policy_invalid")
        route_redundancy = routes.get("semantic_redundancy_policy", {})
        expected_route_gates = {
            "blueprint",
            "final_after_editorial_semantic_pass",
        }
        if not isinstance(route_redundancy, dict) or not (
            route_redundancy.get("dedicated_subagent_required") is True
            and route_redundancy.get("fresh_context_per_candidate") is True
            and route_redundancy.get("major_text_unit")
            == "h2_with_all_descendants_until_next_h2"
            and route_redundancy.get("pair_generation")
            == "complete_unordered_combinations"
            and route_redundancy.get("embedding_can_filter_pairs") is False
            and route_redundancy.get("exact_gate_count") == 2
            and route_redundancy.get("keep_step_local_redundancy_checks") is False
            and set(route_redundancy.get("gates", [])) == expected_route_gates
            and route_redundancy.get("gate_steps") == {
                "blueprint": "build-content-blueprint",
                "final_after_editorial_semantic_pass": "final-quality-check",
            }
            and route_redundancy.get("semantic_completion_owns_final_gate") is False
            and route_redundancy.get("final_report_and_acceptance_same_execution")
            is True
        ):
            blockers.append("generation_route_semantic_redundancy_policy_invalid")
        delivery_policy = routes.get("delivery_policy", {})
        if not (
            delivery_policy.get("default_target") == "review_ready"
            and set(delivery_policy.get("targets", []))
            == {"review_ready", "release_ready"}
        ):
            blockers.append("generation_route_delivery_policy_invalid")
    except Exception as exc:
        blockers.append(f"routes_invalid:{type(exc).__name__}:{exc}")

    try:
        dependencies = yaml.safe_load(
            (system_root / "registry" / "dependencies.yaml").read_text(encoding="utf-8")
        )
        graph = dependencies.get("step_dependencies", {})
        if not isinstance(graph, dict):
            blockers.append("dependency_graph_not_object")
            graph = {}
        unknown_graph_steps = sorted(set(graph) - set(contracts))
        if unknown_graph_steps:
            blockers.append(
                "dependency_graph_unknown_steps:" + ",".join(unknown_graph_steps)
            )
        unknown_dependencies = sorted({
            dependency
            for values in graph.values()
            if isinstance(values, list)
            for dependency in values
            if dependency not in contracts
        })
        if unknown_dependencies:
            blockers.append(
                "dependency_graph_unknown_dependencies:"
                + ",".join(unknown_dependencies)
            )
        if any(not isinstance(values, list) for values in graph.values()):
            blockers.append("dependency_graph_edges_not_lists")

        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(step_id: str) -> None:
            if step_id in visited:
                return
            if step_id in visiting:
                raise ValueError(step_id)
            visiting.add(step_id)
            for dependency in graph.get(step_id, []):
                if dependency in graph:
                    visit(dependency)
            visiting.remove(step_id)
            visited.add(step_id)

        try:
            for step_id in graph:
                visit(step_id)
        except ValueError as exc:
            blockers.append(f"dependency_graph_cycle:{exc}")

        for rule in dependencies.get("field_rules", []):
            if not isinstance(rule, dict):
                blockers.append("dependency_field_rule_not_object")
                continue
            roots = rule.get("root_steps")
            if not isinstance(roots, list) or not roots:
                blockers.append(f"dependency_field_rule_roots_missing:{rule.get('id')}")
                continue
            unknown_roots = sorted(set(roots) - set(contracts))
            if unknown_roots:
                blockers.append(
                    f"dependency_field_rule_unknown_roots:{rule.get('id')}:"
                    + ",".join(unknown_roots)
                )
            if str(rule.get("field", "")).startswith(
                ("semantic_fitness", "semantic_redundancy")
            ):
                blockers.append(
                    f"global_semantic_policy_registered_as_project_field:{rule.get('id')}"
                )
    except Exception as exc:
        blockers.append(f"dependencies_invalid:{type(exc).__name__}:{exc}")

    try:
        field_policy = yaml.safe_load(
            (system_root / "registry" / "profile-field-policy.yaml").read_text(
                encoding="utf-8"
            )
        )
        if field_policy.get("schema_version") != 1 or field_policy.get(
            "default_action"
        ) != "deny":
            blockers.append("profile_field_policy_not_default_deny")
        policy_rules = field_policy.get("rules", [])
        if not isinstance(policy_rules, list) or not policy_rules:
            blockers.append("profile_field_policy_rules_missing")
            policy_rules = []
        rule_ids = [str(rule.get("id", "")) for rule in policy_rules if isinstance(rule, dict)]
        if len(rule_ids) != len(set(rule_ids)):
            blockers.append("profile_field_policy_rule_ids_duplicate")
        for rule in policy_rules:
            if not isinstance(rule, dict):
                blockers.append("profile_field_policy_rule_not_object")
                continue
            field_class = rule.get("field_class")
            action = rule.get("action")
            scope = rule.get("training_scope")
            if field_class in {"global_locked", "metadata"} and (
                action != "deny" or scope is not None
            ):
                blockers.append(
                    f"profile_field_policy_locked_rule_weakenable:{rule.get('id')}"
                )
            if field_class in {"project_trainable", "configurable"} and action != "allow":
                blockers.append(
                    f"profile_field_policy_allowed_class_denied:{rule.get('id')}"
                )
        semantic_denies = {
            (str(rule.get("field")), rule.get("field_class"), rule.get("action"))
            for rule in policy_rules
            if str(rule.get("target_file", "")).startswith("profiles/routes/")
        }
        required_semantic_denies = {
            ("semantic_fitness", "global_locked", "deny"),
            ("semantic_fitness.*", "global_locked", "deny"),
            ("semantic_redundancy", "global_locked", "deny"),
            ("semantic_redundancy.*", "global_locked", "deny"),
        }
        if not required_semantic_denies.issubset(semantic_denies):
            blockers.append("profile_field_policy_semantic_global_locks_missing")
        training_scopes = {
            str(rule.get("training_scope"))
            for rule in policy_rules
            if rule.get("field_class") == "project_trainable"
            and rule.get("action") == "allow"
        }
        if training_scopes != {
            "style",
            "humanization",
            "research_citations",
            "visuals",
        }:
            blockers.append(
                "profile_field_policy_training_scopes_invalid:"
                + ",".join(sorted(training_scopes))
            )
    except Exception as exc:
        blockers.append(f"profile_field_policy_invalid:{type(exc).__name__}:{exc}")

    try:
        commands = yaml.safe_load(
            (system_root / "registry" / "commands.yaml").read_text(encoding="utf-8")
        ).get("commands", {})
        training_commands = {
            command
            for command, step in commands.items()
            if step == "train-system-profile"
        }
        if training_commands != {
            "/train-style",
            "/train-humanization",
            "/train-research",
            "/train-visuals",
        }:
            blockers.append("training_commands_do_not_match_runtime_scopes")
    except Exception as exc:
        blockers.append(f"commands_invalid:{type(exc).__name__}:{exc}")

    skill_paths = sorted((system_root / "skills").glob("*/SKILL.md"))
    if not skill_paths:
        skill_paths = sorted((system_root / "skills").glob("*/instructions.md"))
    skills = []
    for path in skill_paths:
        text = path.read_text(encoding="utf-8")
        match = FRONTMATTER_RE.match(text)
        if not match:
            blockers.append(f"skill_frontmatter_missing:{path.parent.name}")
            continue
        try:
            frontmatter = yaml.safe_load(match.group(1))
        except Exception as exc:
            blockers.append(f"skill_frontmatter_invalid:{path.parent.name}:{exc}")
            continue
        if set(frontmatter) != {"name", "description"}:
            blockers.append(f"skill_frontmatter_fields:{path.parent.name}")
        if frontmatter.get("name") != path.parent.name:
            blockers.append(f"skill_name_mismatch:{path.parent.name}")
        if not (path.parent / "agents/openai.yaml").exists():
            blockers.append(f"openai_metadata_missing:{path.parent.name}")
        else:
            try:
                metadata = yaml.safe_load((path.parent / "agents/openai.yaml").read_text(encoding="utf-8"))
                default_prompt = metadata.get("interface", {}).get("default_prompt", "")
                if f"${path.parent.name}" not in default_prompt:
                    blockers.append(f"openai_default_prompt_skill_missing:{path.parent.name}")
            except Exception as exc:
                blockers.append(f"openai_metadata_invalid:{path.parent.name}:{exc}")
        skills.append(frontmatter.get("name"))

    for skill_id, contract in contracts.items():
        owner = contract.get("owner_skill")
        if owner not in skills:
            blockers.append(f"contract_owner_skill_missing:{skill_id}:{owner}")

    schemas = []
    schema_ids: set[str] = set()
    for path in sorted((system_root / "schemas").glob("*.json")):
        try:
            schema = json.loads(path.read_text(encoding="utf-8"))
            schemas.append(path.name)
            schema_id = schema.get("$id")
            if not schema_id:
                blockers.append(f"schema_id_missing:{path.name}")
            elif schema_id in schema_ids:
                blockers.append(f"schema_id_duplicate:{schema_id}")
            else:
                schema_ids.add(schema_id)
            if schema.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
                blockers.append(f"schema_dialect_invalid:{path.name}")
            blockers.extend(f"schema_structure:{value}" for value in _schema_structure_blockers(schema, path))
        except Exception as exc:
            blockers.append(f"schema_json_invalid:{path.name}:{exc}")

    try:
        standalone_defaults = yaml.safe_load(
            (system_root / "registry" / "standalone-defaults.yaml").read_text(
                encoding="utf-8"
            )
        )
        business_safety = standalone_defaults.get("business_safety", {})
        research_blockers = validate_research_profile(
            standalone_defaults.get("research")
        )
        style_blockers = validate_style_policy(standalone_defaults.get("style"))
        language_defaults = standalone_defaults.get("language", {})
        if not (
            standalone_defaults.get("default_language")
            and standalone_defaults.get("default_audience")
            and standalone_defaults.get("default_register")
            and set(standalone_defaults.get("intent_by_family", {}))
            == {"article", "commercial", "rating"}
            and business_safety.get("brand_claims") == "sourced_only"
            and business_safety.get("business_claims") == "sourced_only"
            and business_safety.get("first_person") is False
        ):
            blockers.append("standalone_defaults_safety_policy_invalid")
        if research_blockers:
            blockers.append(
                "standalone_research_defaults_invalid:"
                + ",".join(research_blockers)
            )
        if style_blockers:
            blockers.append(
                "standalone_style_defaults_invalid:"
                + ",".join(style_blockers)
            )
        if (
            language_defaults.get("typography_policy_id")
            != DEFAULT_RU_POLICY_ID
            or language_defaults.get("punctuation_usage") != {
                "mode": "strict",
                "selection_status": "default_recommended",
            }
            or language_defaults.get("typography_enforcement")
            != "mode_aware"
            or language_defaults.get("typography_target_ratio") is not None
            or language_defaults.get("typography_max_ratio") != 1.0
        ):
            blockers.append("standalone_typography_defaults_invalid")
        language_policies = load_language_policies(system_root / "registry")
        ru_policy = language_policies.get("policies", {}).get(
            DEFAULT_RU_POLICY_ID, {}
        )
        if (
            language_policies.get("default_by_language", {}).get("ru")
            != DEFAULT_RU_POLICY_ID
            or ru_policy.get("policy_version") != 4
            or ru_policy.get("enforcement") != "mode_aware"
            or ru_policy.get("target_ratio") is not None
            or ru_policy.get("max_ratio") != 1.0
            or ru_policy.get("acceptance", {}).get(
                "individual_paired_occurrences_are_nonblocking"
            ) is not True
            or ru_policy.get("acceptance", {}).get(
                "strict_repeated_pattern_density_is_an_acceptance_gate"
            ) is not True
            or ru_policy.get("acceptance", {}).get(
                "independent_exception_review_not_required"
            ) is not True
            or ru_policy.get("acceptance", {}).get(
                "unpaired_restricted_quote_still_blocks_as_malformed_punctuation"
            ) is not True
        ):
            blockers.append("global_ru_typography_policy_invalid")
        punctuation_usage = language_policies.get("punctuation_usage", {})
        punctuation_modes = punctuation_usage.get("modes", {})
        if not (
            punctuation_usage.get("default_by_language", {}).get("ru") == "strict"
            and punctuation_usage.get("setup", {}).get("exact_presets")
            == ["strict", "soft", "free"]
            and set(punctuation_modes) == {"strict", "soft", "free"}
            and all(
                isinstance(punctuation_modes.get(mode, {}).get("writer_instructions"), list)
                and len(punctuation_modes[mode]["writer_instructions"]) == 3
                for mode in ("strict", "soft", "free")
            )
            and punctuation_modes.get("strict", {}).get("enforcement")
            == "hard_overuse_gate"
            and punctuation_modes.get("strict", {}).get("acceptance")
            == {
                "maximum_restricted_unit_ratio": 0.20,
                "maximum_restricted_construction_ratio": 0.30,
                "minimum_allowed_units": 2,
                "minimum_allowed_constructions": 2,
            }
            and all(
                punctuation_modes.get(mode, {}).get("enforcement")
                == "advisory_only"
                for mode in ("soft", "free")
            )
            and punctuation_usage.get("guarantees", {}).get(
                "emphasis_doubt_and_irony_are_allowed"
            ) is True
            and punctuation_usage.get("guarantees", {}).get(
                "emphasis_doubt_and_irony_should_not_be_marked_with_quotes"
            ) is True
            and punctuation_usage.get("guarantees", {}).get(
                "no_per_sign_quota_or_zero_target"
            ) is True
        ):
            blockers.append("punctuation_usage_catalog_invalid")
        heading_style = ru_policy.get("writer_behavior", {}).get(
            "heading_style", {}
        )
        if not (
            set(heading_style.get("applies_to", []))
            == {"h1", "h2", "h3", "h4", "h5", "h6"}
            and heading_style.get("avoid_topic_colon_explanation_template")
            is True
            and heading_style.get("ordinary_prose_colons_allowed") is True
        ):
            blockers.append("global_heading_colon_style_policy_invalid")
    except Exception as exc:
        blockers.append(f"standalone_defaults_invalid:{type(exc).__name__}:{exc}")

    required_adapters = {
        "chatgpt-work", "claude-cowork", "codex", "claude-code", "cursor",
        "antigravity", "generic-agent", "workbook-control",
        "semantic-seo-agent-v2.2", "geo-content-core", "voice-integration",
        "image-generation",
    }
    present_adapters = {path.name for path in (system_root / "adapters").iterdir() if path.is_dir()}
    missing_adapters = sorted(required_adapters - present_adapters)
    if missing_adapters:
        blockers.append(f"adapters_missing:{','.join(missing_adapters)}")

    manifest = json.loads((system_root / "MANIFEST.json").read_text(encoding="utf-8"))
    if manifest.get("audit_mode_available") is not False:
        blockers.append("audit_mode_not_disabled")
    if manifest.get("legacy_runtime_required") is not False:
        blockers.append("legacy_runtime_dependency_present")
    if manifest.get("database_required") is not False:
        blockers.append("database_dependency_present")

    installation_result: dict[str, Any] | None = None
    if validate_active_installation:
        active_root = (
            Path(installation_root).resolve()
            if installation_root is not None
            else discover_installation_root(system_root)
        )
        if active_root is not None:
            installation_result = validate_installation(active_root, system_root)
            blockers.extend(
                f"installation:{value}"
                for value in installation_result.get("blockers", [])
            )

    result = {
        "status": "pass" if not blockers else "fail",
        "skill_count": len(skills),
        "contract_count": len(contracts),
        "schema_count": len(schemas),
        "adapter_count": len(present_adapters),
        "blockers": blockers,
    }
    if installation_result is not None:
        result["installation"] = installation_result
    return result

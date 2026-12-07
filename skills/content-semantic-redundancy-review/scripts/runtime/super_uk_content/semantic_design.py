from __future__ import annotations

from collections import Counter
from pathlib import Path
import math
import re
from typing import Any

from .semantic_optimization import (
    WRITER_CONTROL_ZONES,
    build_phrase_first_lemma_selection,
    compile_semantic_optimization_policy,
)
from .morphology import MorphologyEngine, check_semantic_coverage
from .utils import read_data, stable_hash


NORMALIZED_INTAKE = "normalized_semantic_intake"
SEMANTIC_DESIGN = "semantic_design"
TEXT_REQUIREMENT_TYPES = {"zonal_lemma", "recommended_phrase", "thematic_phrase"}
SEMANTIC_REQUIREMENT_TYPES = TEXT_REQUIREMENT_TYPES | {"zone_directive"}
MODEL_OWNED_SEMANTIC_ITEM_TYPES = frozenset(SEMANTIC_REQUIREMENT_TYPES)
SEMANTIC_FITNESS_ITEM_TYPES = {"recommended_phrase", "thematic_phrase"}
SEMANTIC_FITNESS_VERDICTS = {"KEEP", "REVIEW", "REJECT"}
SEMANTIC_FITNESS_INDEPENDENT_REVIEW_THRESHOLD = 0.0
SEMANTIC_QUERY_COLLECTION_FIELDS = (
    "query_inventory",
    "query_set",
    "queries",
)
SEMANTIC_FITNESS_CONTEXT_ITEM_TYPES = {
    "task_identity",
    "query_context",
    "source_preamble",
}
SEMANTIC_FITNESS_EVALUATION_POLICY = {
    "policy_version": 4,
    "decision_basis": "contextual_semantic_idea_after_free_normalization",
    "evaluate_full_cluster_context": True,
    "bound_material_context_required": True,
    "surface_form_is_fitness_signal": False,
    "morphology_based_rejection_allowed": False,
    "word_order_based_rejection_allowed": False,
    "grammar_based_rejection_allowed": False,
    "syntactic_fragment_rejection_allowed": False,
    "context_recovery_before_reject": True,
    "source_phrase_exact_match_required": False,
    "duplicate_source_items_may_share_realization": True,
    "item_verdicts_frozen_before_review_gate_calculation": True,
    "primary_keep_and_reject_verdicts_are_frozen": True,
    "independent_review_scope": "primary_review_items_only",
    "review_threshold_is_not_a_selection_target": True,
    "verdict_adjustment_to_avoid_independent_review_forbidden": True,
}
PHRASE_REALIZATION_POLICY = {
    "policy_version": 1,
    "source_text_role": "semantic_seed_and_provenance",
    "exact_match_required": False,
    "inflection_allowed": True,
    "word_order_change_allowed": True,
    "function_words_allowed": True,
    "syntactic_integration_allowed": True,
    "paraphrase_allowed": True,
    "semantic_idea_required": True,
    "item_id_and_source_provenance_required": True,
}
ZONAL_LEMMA_REALIZATION_POLICY = {
    "policy_version": 1,
    "source_text_role": "lexical_requirement_and_provenance",
    "exact_match_required": False,
    "inflection_allowed": True,
    "word_order_change_allowed": True,
    "function_words_allowed": True,
    "syntactic_integration_allowed": True,
    "paraphrase_allowed": False,
    "semantic_idea_required": True,
    "item_id_and_source_provenance_required": True,
    "lemma_coverage_required": True,
}
SEMANTIC_FITNESS_REASON_CODES_BY_VERDICT = {
    "KEEP": {
        "semantic_concept_recoverable",
        "contextually_recoverable_concept",
        "topic_relevant",
    },
    "REVIEW": {
        "genuinely_ambiguous_after_full_context",
        "context_insufficient",
        "topic_relevance_uncertain",
    },
    "REJECT": {
        "known_meaningless_phrase",
        "empty_or_symbol_only",
        "unrecoverable_nonsemantic_noise",
        "off_topic",
        "wrong_page",
        "metadata_or_service_text",
    },
}
SEMANTIC_FITNESS_REASON_CODES = set().union(
    *SEMANTIC_FITNESS_REASON_CODES_BY_VERDICT.values()
)
SEMANTIC_FITNESS_REJECT_DISPOSITIONS = {"ignored", "exclude", "not_applicable"}
SEMANTIC_FITNESS_REVIEW_DISPOSITIONS = {"blocked", "defer_user_decision"}
FORBIDDEN_SURFACE_FORM_REASON_CODES = {
    "grammatical_noise",
    "incomplete_fragment",
    "context_dependent_fragment",
    "unnatural_word_order",
    "case_mismatch",
    "agreement_error",
    "morphology_error",
}


def _normalized_semantic_fitness_reason_codes(
    verdict: str,
    value: Any,
) -> list[str]:
    """Keep valid model codes; leave invalid or missing fields for validation."""

    allowed = SEMANTIC_FITNESS_REASON_CODES_BY_VERDICT.get(verdict, set())
    if (
        isinstance(value, list)
        and value
        and all(isinstance(code, str) for code in value)
        and len(value) == len(set(value))
        and not (set(value) - allowed)
        and not (set(value) & FORBIDDEN_SURFACE_FORM_REASON_CODES)
    ):
        return list(value)
    return []
FORBIDDEN_SURFACE_FORM_NOTE_PATTERNS = (
    "падеж",
    "порядок слов",
    "граммат",
    "согласован",
    "неестественн",
    "непригодна в таком виде",
    "word order",
    "grammar",
    "grammatical",
    "case mismatch",
    "agreement error",
    "morphology",
    "syntactic fragment",
    "unnatural phrasing",
)
SEMANTIC_FITNESS_SEQUENCE_MARKER_PATTERN = re.compile(
    r"\b(?:элемент\w*|строк\w*|фраз\w*|пункт\w*|позиц\w*|"
    r"item|row|phrase|entry)\s*(?:номер|№|#)?\s*\d+\b",
    flags=re.IGNORECASE | re.UNICODE,
)
SEMANTIC_FITNESS_SYNTHETIC_UNIQUENESS_PATTERN = re.compile(
    r"\b(?:контекстн\w*|смыслов\w*|уникальн\w*|служебн\w*)\s+"
    r"(?:маркер\w*|идентификатор\w*)\b|"
    r"\b(?:context(?:ual)?|semantic|unique|synthetic)\s+"
    r"(?:marker|identifier|signature|hash)\b",
    flags=re.IGNORECASE | re.UNICODE,
)
SEMANTIC_FITNESS_HEX_MARKER_PATTERN = re.compile(
    r"(?<![\w-])(?=[0-9a-f]{8,64}(?![\w-]))(?=[0-9a-f]*\d)"
    r"[0-9a-f]{8,64}(?![\w-])",
    flags=re.IGNORECASE | re.UNICODE,
)
SEMANTIC_FITNESS_NOTE_REFERENCE_STOPWORDS = {
    "concept",
    "context",
    "element",
    "material",
    "phrase",
    "relevant",
    "topic",
    "блок",
    "единица",
    "идея",
    "категория",
    "концепт",
    "контекст",
    "материал",
    "материала",
    "понятие",
    "релевантна",
    "релевантный",
    "статья",
    "статье",
    "смысл",
    "тема",
    "термин",
    "формулировка",
    "элемент",
}
KNOWN_MEANINGLESS_SEMANTIC_PHRASES = {
    "могли знать",
    "могут быть",
    "могут знать",
    "может быть",
    "может знать",
}
KNOWN_UNRECOVERABLE_SEMANTIC_NOISE = {
    "магазина seo",
    "сайт топе",
}
KNOWN_METADATA_OR_SERVICE_PHRASES = {
    "url",
    "итого",
    "ключевые слова",
    "конкуренты",
    "рекомендации",
    "частотность",
}
IMPLEMENTED_DISPOSITIONS = {"implement", "covered_existing"}
WRITER_STRATEGY_EXCLUSION_CATEGORIES = {
    "duplicate_intent",
    "interface_noise",
    "out_of_scope",
    "rating_noise",
    "sibling_intent",
    "user_excluded",
}
DELIVERY_BUDGET_EXCLUSION_CATEGORY = "delivery_budget"
DELIVERY_SEMANTIC_BUDGET_POLICY = {
    "policy_version": 2,
    "activation": "explicit_max_words_or_short_content_shape",
    "short_content_shape_budget_words": 800,
    "words_per_combined_requirement": 24,
    "minimum_combined_requirement_limit": 12,
    "maximum_combined_requirement_limit": 60,
    "phrase_share_numerator": 2,
    "phrase_share_denominator": 3,
    "minimum_phrase_limit": 8,
    "aspect_coverage_before_global_ranking": True,
    "deduplicate_phrase_concepts_within_aspect": True,
    "residual_lemmas_use_remaining_capacity": True,
    "user_word_limit_is_binding": True,
    "budget_exclusions_are_planning_only": True,
}
WRITER_STRATEGY_REVIEW_LEGACY_POLICY_V3 = {
    "policy_version": 3,
    "review_scope": "bounded_risk_audit_after_complete_semantic_fitness",
    "semantic_fitness_must_cover_every_phrase": True,
    "active_item_limit": 32,
    "include_every_active_phrase_when_within_limit": True,
    "prioritize_contextually_recoverable_phrases": True,
    "prioritize_high_impact_phrases": True,
    "deterministic_priority_hash_sampling": True,
    "review_every_active_phrase": False,
    "review_every_existing_exclusion": False,
    "review_every_restorable_existing_exclusion": True,
    "delivery_budget_exclusions_are_nonrestorable": True,
    "judge_against_full_task_context": True,
    "editorial_instructions_are_binding": True,
    "surface_form_is_not_a_rejection_reason": True,
    "active_verdicts": ["REQUIRED", "EXCLUDE"],
    "existing_exclusion_verdicts": ["APPROVE", "RESTORE"],
}
WRITER_STRATEGY_REVIEW_ACTIVE_ITEM_LIMIT = 60
WRITER_STRATEGY_REVIEW_LEGACY_POLICY_V4 = {
    "policy_version": 4,
    "review_scope": "bounded_risk_audit_after_complete_semantic_fitness",
    "semantic_fitness_must_cover_every_phrase": True,
    "active_item_limit": WRITER_STRATEGY_REVIEW_ACTIVE_ITEM_LIMIT,
    "include_every_active_phrase_when_within_limit": True,
    "prioritize_contextually_recoverable_phrases": True,
    "prioritize_high_impact_phrases": True,
    "deterministic_priority_hash_sampling": True,
    "review_limit_matches_maximum_phrase_budget": True,
    "checker_exclusions_do_not_backfill_budget": True,
    "review_every_active_phrase": False,
    "review_every_existing_exclusion": False,
    "review_every_restorable_existing_exclusion": True,
    "delivery_budget_exclusions_are_nonrestorable": True,
    "judge_against_full_task_context": True,
    "editorial_instructions_are_binding": True,
    "surface_form_is_not_a_rejection_reason": True,
    "active_verdicts": ["REQUIRED", "EXCLUDE"],
    "existing_exclusion_verdicts": ["APPROVE", "RESTORE"],
}
WRITER_STRATEGY_REVIEW_POLICY = {
    **WRITER_STRATEGY_REVIEW_LEGACY_POLICY_V4,
    "policy_version": 5,
    "review_scope": "one_pass_distribution_exception_audit",
    "semantic_relevance_recheck_forbidden": True,
    "point_exclusions_only": True,
    "replacement_phrase_generation_forbidden": True,
    "semantic_fitness_reopen_forbidden": True,
    "second_strategy_review_forbidden": True,
}
WRITER_STRATEGY_REVIEW_SUPPORTED_POLICIES = (
    WRITER_STRATEGY_REVIEW_LEGACY_POLICY_V3,
    WRITER_STRATEGY_REVIEW_LEGACY_POLICY_V4,
    WRITER_STRATEGY_REVIEW_POLICY,
)


def _resolve_writer_strategy_review_policy(value: Any = None) -> dict[str, Any]:
    candidate = WRITER_STRATEGY_REVIEW_POLICY if value is None else value
    for policy in WRITER_STRATEGY_REVIEW_SUPPORTED_POLICIES:
        if candidate == policy:
            return dict(policy)
    raise ValueError("writer_strategy_review_policy_unsupported")


ALLOWED_DISPOSITIONS = {
    "implement",
    "covered_existing",
    "blocked",
    "defer_user_decision",
    "context",
    "ignored",
    "advisory",
    "exclude",
    "not_applicable",
}
AUTO_DISPOSITION_BY_ITEM_TYPE = {
    "source_preamble": ("context", "source_context_auto_disposed"),
    "competitor_evidence": ("context", "competitor_context_auto_disposed"),
    "analyzed_competitor_volume": ("context", "competitor_volume_auto_disposed"),
    "zone_volume_guidance": ("context", "volume_guidance_auto_disposed"),
    "ignored_sheet_row": ("ignored", "ignored_source_row_auto_disposed"),
    "advisory_diagnostic": ("advisory", "advisory_diagnostic_auto_disposed"),
    "unclassified_source_row": ("blocked", "unclassified_source_row_requires_resolution"),
    "symbol_delta": ("context", "volume_delta_auto_disposed"),
    "query_context": ("context", "query_context_auto_disposed"),
    "task_identity": ("context", "task_identity_auto_disposed"),
    "unclassified_cell": ("blocked", "unclassified_cell_requires_resolution"),
}
MODEL_TASK_CONTEXT_FIELDS = (
    "family",
    "operation",
    "topic",
    "primary_intent",
    "reader_job",
    "audience",
    "target_url",
    "content_shape",
    "editorial_instructions",
    "delivery_shape",
    "language",
)
COMPETITOR_GUIDANCE_FIELDS = (
    "summary",
    "intent_summary",
    "content_gaps",
    "semantic_gaps",
    "recommendations",
    "exclusions",
)
FORBIDDEN_MODEL_PROJECTION_KEYS = {
    "raw",
    "raw_value",
    "raw_values",
    "raw_record",
    "raw_payload",
    "payload",
    "source_row_inventory",
    "full_input_inventory",
    "term_disposition_seed",
}
QUERY_PROJECTION_POLICY = {
    "mode": "compact_query_seed_projection",
    "phrase_scope": "all_recommended_and_thematic_phrases",
    "zonal_lemma_scope": "unique_txt_h_importance_strictly_above_40",
    "zone_directive_scope": "aggregated_into_parent_lemma",
    "full_inventory_binding": "source_intake_sha256",
}


def _without_hash(payload: dict[str, Any], field: str) -> dict[str, Any]:
    return {key: value for key, value in payload.items() if key != field}


def _duplicates(values: list[str]) -> list[str]:
    counts = Counter(values)
    return sorted(value for value, count in counts.items() if count > 1)


def _nonempty_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _normalize_semantic_phrase(value: Any) -> str:
    return " ".join(
        re.findall(r"[\w\d]+", str(value or "").lower().replace("ё", "е"), flags=re.UNICODE)
    )


def _semantic_equivalence_key(value: Any) -> tuple[str, ...]:
    """Treat exact/token-order source duplicates as one rationale cluster."""
    return tuple(sorted(_normalize_semantic_phrase(value).split()))


def _morphology_equivalence_key(
    value: Any,
    engine: MorphologyEngine,
) -> tuple[str, ...]:
    """Group only phrases with the same full multiset of normalized lemmas."""

    return tuple(sorted(engine.tokens(str(value or ""))))


def _semantic_fitness_note_template(
    note: Any,
    source_text: Any,
    semantic_concept: Any,
    item_id: Any = None,
) -> str:
    """Remove the reviewed phrase from a note to expose repeated boilerplate."""

    normalized = _normalize_semantic_phrase(note)
    replacements = {
        _normalize_semantic_phrase(source_text),
        _normalize_semantic_phrase(semantic_concept),
        _normalize_semantic_phrase(item_id),
    }
    for value in sorted(
        (value for value in replacements if value),
        key=len,
        reverse=True,
    ):
        normalized = re.sub(
            rf"(?<!\w){re.escape(value)}(?!\w)",
            " reviewed_item ",
            normalized,
        )
    normalized = re.sub(r"\b\d+\b", " sequence_number ", normalized)
    return " ".join(normalized.split())


def _semantic_fitness_note_references_item(
    note: Any,
    source_text: Any,
    semantic_concept: Any,
) -> bool:
    """Require a source-phrase or semantic-concept lexical anchor."""

    normalized_note = _normalize_semantic_phrase(note)
    note_tokens = set(normalized_note.split())
    normalized_candidates = [
        _normalize_semantic_phrase(value)
        for value in (source_text, semantic_concept)
        if _nonempty_text(value)
    ]
    candidate_tokens = [
        token
        for candidate in normalized_candidates
        for token in candidate.split()
        if len(token) >= 3
        and not token.isdigit()
        and token not in SEMANTIC_FITNESS_NOTE_REFERENCE_STOPWORDS
    ]
    if not candidate_tokens:
        candidate_tokens = [
            token
            for candidate in normalized_candidates
            for token in candidate.split()
            if len(token) >= 2
            and not token.isdigit()
            and token not in SEMANTIC_FITNESS_NOTE_REFERENCE_STOPWORDS
        ]
    if not candidate_tokens:
        return any(
            bool(re.search(
                rf"(?<!\w){re.escape(candidate)}(?!\w)",
                normalized_note,
            ))
            for candidate in normalized_candidates
            if candidate
        )
    return any(
        _semantic_anchor_tokens_match(candidate_token, note_token)
        for candidate_token in candidate_tokens
        for note_token in note_tokens
    )


def _semantic_anchor_tokens_match(candidate: str, note: str) -> bool:
    """Accept exact tokens or conservative same-script inflection variants."""

    if candidate == note:
        return True
    shortest = min(len(candidate), len(note))
    if shortest < 6:
        return False
    cyrillic = re.compile(r"^[а-яё]+$")
    latin = re.compile(r"^[a-z]+$")
    if not (
        (cyrillic.fullmatch(candidate) and cyrillic.fullmatch(note))
        or (latin.fullmatch(candidate) and latin.fullmatch(note))
    ):
        return False
    common_prefix = 0
    for left, right in zip(candidate, note):
        if left != right:
            break
        common_prefix += 1
    return common_prefix >= max(5, shortest - 2)


def _semantic_fitness_note_fragments(
    note: Any,
    source_text: Any,
    semantic_concept: Any,
    item_id: Any,
) -> set[str]:
    """Expose reusable clauses hidden inside combinatorial note templates."""

    fragments: set[str] = set()
    for fragment in re.split(r"[.!?;]+", str(note or "")):
        normalized = _semantic_fitness_note_template(
            fragment,
            source_text,
            semantic_concept,
            item_id,
        )
        normalized = SEMANTIC_FITNESS_HEX_MARKER_PATTERN.sub(
            " synthetic_marker ",
            normalized,
        )
        normalized = " ".join(normalized.split())
        if len(normalized.split()) >= 4:
            fragments.add(normalized)
    return fragments


def _reused_semantic_note_fragment_clusters(
    rows: dict[tuple[str, str], list[tuple[str, tuple[str, ...]]]],
    *,
    minimum_cluster_size: int = 4,
) -> list[tuple[int, str]]:
    """Find one canned clause reused for multiple non-equivalent ideas."""

    clusters: list[tuple[int, str]] = []
    for rationale_rows in rows.values():
        if len(rationale_rows) < minimum_cluster_size:
            continue
        token_sets = [set(key) for _, key in rationale_rows]
        equivalent_duplicates = all(
            left <= right or right <= left
            for left_index, left in enumerate(token_sets)
            for right in token_sets[left_index + 1:]
        )
        if not equivalent_duplicates:
            clusters.append((
                len(rationale_rows),
                min(item_id for item_id, _ in rationale_rows),
            ))
    return sorted(clusters)


def _dominant_semantic_verdict_requires_fragment_check(
    verdict_counts: dict[str, int],
) -> bool:
    """Apply the clause gate only to a near-blanket verdict distribution."""

    total = sum(verdict_counts.values())
    return bool(total) and max(verdict_counts.values(), default=0) * 10 >= total * 9


def _blanket_semantic_template_clusters(
    rows: dict[tuple[str, str], list[tuple[str, tuple[str, ...]]]],
    *,
    minimum_cluster_size: int = 4,
    minimum_share_tenths: int = 7,
) -> list[tuple[int, str]]:
    """Summarize one dominant template reused across distinct source ideas."""

    clusters: list[tuple[int, str]] = []
    total_row_count = sum(len(values) for values in rows.values())
    for rationale_rows in rows.values():
        if (
            len(rationale_rows) < minimum_cluster_size
            or len(rationale_rows) * 10
            < total_row_count * minimum_share_tenths
        ):
            continue
        token_sets = [set(key) for _, key in rationale_rows]
        equivalent_duplicates = all(
            left <= right or right <= left
            for left_index, left in enumerate(token_sets)
            for right in token_sets[left_index + 1:]
        )
        if not equivalent_duplicates:
            clusters.append((
                len(rationale_rows),
                min(item_id for item_id, _ in rationale_rows),
            ))
    return sorted(clusters)


def _semantic_template_bank_summary(
    rows: dict[tuple[str, str], list[tuple[str, tuple[str, ...]]]],
    *,
    minimum_total_rows: int = 24,
    minimum_cluster_size: int = 4,
    minimum_coverage_tenths: int = 7,
) -> tuple[int, int, str] | None:
    """Detect multiple canned note templates covering one large review."""

    total_row_count = sum(len(values) for values in rows.values())
    if total_row_count < minimum_total_rows:
        return None
    repeated_clusters: list[list[tuple[str, tuple[str, ...]]]] = []
    for rationale_rows in rows.values():
        if len(rationale_rows) < minimum_cluster_size:
            continue
        token_sets = [set(key) for _, key in rationale_rows]
        equivalent_duplicates = all(
            left <= right or right <= left
            for left_index, left in enumerate(token_sets)
            for right in token_sets[left_index + 1:]
        )
        if not equivalent_duplicates:
            repeated_clusters.append(rationale_rows)
    if len(repeated_clusters) < 2:
        return None
    covered_row_count = sum(len(cluster) for cluster in repeated_clusters)
    if covered_row_count * 10 < total_row_count * minimum_coverage_tenths:
        return None
    return (
        covered_row_count,
        len(repeated_clusters),
        min(item_id for cluster in repeated_clusters for item_id, _ in cluster),
    )


def _semantic_review_method_blockers(
    *,
    verdict_counts: dict[str, int],
    missing_reference_item_ids: list[str],
    note_template_rows: dict[
        tuple[str, str],
        list[tuple[str, tuple[str, ...]]],
    ],
    note_fragment_rows: dict[
        tuple[str, str],
        list[tuple[str, tuple[str, ...]]],
    ],
    sequence_marker_item_ids: list[str],
    identity_marker_item_ids: list[str],
    synthetic_marker_item_ids: list[str],
    prefix: str,
) -> list[str]:
    """Reject only large, demonstrably mass-produced semantic reviews."""

    blockers: list[str] = []
    total = sum(verdict_counts.values())
    if (
        total >= 12
        and len(missing_reference_item_ids) * 10 >= total * 7
    ):
        blockers.append(
            f"{prefix}_ungrounded_note_majority:"
            f"{len(missing_reference_item_ids)}:{total}:"
            f"{min(missing_reference_item_ids)}"
        )
    for label, item_ids in (
        ("sequence_markers", sequence_marker_item_ids),
        ("identity_markers", identity_marker_item_ids),
        ("synthetic_markers", synthetic_marker_item_ids),
    ):
        if total >= 12 and len(item_ids) >= 4:
            blockers.append(
                f"{prefix}_{label}_forbidden:{len(item_ids)}:{min(item_ids)}"
            )
    blanket_clusters = (
        _blanket_semantic_template_clusters(note_template_rows)
        if total >= 12
        else []
    )
    if blanket_clusters:
        count, first_item_id = blanket_clusters[-1]
        blockers.append(
            f"{prefix}_blanket_note_template:{count}:{first_item_id}"
        )
    bank = _semantic_template_bank_summary(note_template_rows)
    if bank is not None:
        covered, cluster_count, first_item_id = bank
        blockers.append(
            f"{prefix}_template_bank:{covered}:{cluster_count}:{first_item_id}"
        )
    if total >= 12 and _dominant_semantic_verdict_requires_fragment_check(verdict_counts):
        fragment_clusters = _reused_semantic_note_fragment_clusters(
            note_fragment_rows
        )
        if fragment_clusters:
            count, first_item_id = fragment_clusters[-1]
            blockers.append(
                f"{prefix}_reused_note_fragment:{count}:{first_item_id}"
            )
    return blockers


def _context_text(context: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = context.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _model_task_context(task_intent: Any) -> dict[str, str]:
    if isinstance(task_intent, str):
        return {"primary_intent": task_intent.strip()}
    if not isinstance(task_intent, dict):
        return {}
    return {
        field: str(task_intent[field]).strip()
        for field in MODEL_TASK_CONTEXT_FIELDS
        if isinstance(task_intent.get(field), str) and task_intent[field].strip()
    }


def _writer_task_context(task_intent: Any) -> dict[str, Any]:
    """Keep compact writer context plus explicit delivery constraints."""

    payload: dict[str, Any] = dict(_model_task_context(task_intent))
    if isinstance(task_intent, dict) and isinstance(
        task_intent.get("constraints"), dict
    ):
        constraints = _safe_guidance_value(task_intent["constraints"])
        if constraints:
            payload["constraints"] = constraints
    return payload


def _model_semantic_item(
    item: dict[str, Any],
    *,
    semantic_concept: Any = None,
) -> dict[str, Any]:
    """Return the closed, model-safe projection of one semantic requirement."""
    projected: dict[str, Any] = {
        "item_id": str(item.get("item_id", "")),
        "item_type": item.get("item_type"),
        "text": str(item.get("text", "")),
        "priority": item.get("priority", "context"),
        "planned_action": item.get("planned_action", "use_as_context"),
        "source_order": item.get("source_order"),
    }
    if _nonempty_text(semantic_concept):
        projected["semantic_concept"] = str(semantic_concept).strip()
    if isinstance(item.get("raw_delta"), (int, float)) and not isinstance(
        item.get("raw_delta"), bool
    ):
        projected["delta"] = item["raw_delta"]
    if isinstance(item.get("importance"), (int, float)) and not isinstance(
        item.get("importance"), bool
    ):
        projected["importance"] = item["importance"]
    for field in ("zone", "metric", "parent_item_id"):
        value = item.get(field)
        if isinstance(value, str) and value.strip():
            projected[field] = value.strip()
    return projected


def _query_model_semantic_item(item: dict[str, Any]) -> dict[str, Any]:
    """Minimal query seed; list order already preserves source order."""

    projected: dict[str, Any] = {
        "item_id": str(item.get("item_id", "")),
        "item_type": item.get("item_type"),
        "text": str(item.get("text", "")),
    }
    importance = item.get("importance")
    if isinstance(importance, (int, float)) and not isinstance(importance, bool):
        projected["importance"] = importance
    concept = item.get("semantic_concept")
    if _nonempty_text(concept):
        projected["semantic_concept"] = str(concept).strip()
    return projected


def _query_projection_zone_targets(
    item: dict[str, Any],
    directives: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Aggregate H/TXT directive rows into a compact per-lemma signal."""

    by_zone: dict[str, dict[str, Any]] = {}
    candidates = list(directives)
    direct_zone = str(item.get("zone") or "").strip().upper()
    if direct_zone:
        candidates.append({
            "zone": direct_zone,
            "raw_delta": item.get("raw_delta"),
            "planned_action": item.get("planned_action"),
        })
    for row in candidates:
        zone = str(row.get("zone") or "").strip().upper()
        if zone not in WRITER_CONTROL_ZONES:
            continue
        target = by_zone.setdefault(zone, {
            "zone": zone,
            "directive_count": 0,
            "planned_actions": set(),
            "numeric_deltas": [],
        })
        target["directive_count"] += 1
        action = str(row.get("planned_action") or "").strip()
        if action:
            target["planned_actions"].add(action)
        delta = row.get("raw_delta", row.get("delta"))
        if isinstance(delta, (int, float)) and not isinstance(delta, bool):
            target["numeric_deltas"].append(float(delta))

    result: list[dict[str, Any]] = []
    for zone in sorted(by_zone):
        aggregate = by_zone[zone]
        row = {
            "zone": zone,
            "directive_count": aggregate["directive_count"],
            "planned_actions": sorted(aggregate["planned_actions"]),
        }
        if aggregate["numeric_deltas"]:
            positive_delta = sum(
                value for value in aggregate["numeric_deltas"] if value > 0
            )
            negative_delta = sum(
                value for value in aggregate["numeric_deltas"] if value < 0
            )
            row["delta"] = positive_delta + negative_delta
            if positive_delta:
                row["positive_delta"] = positive_delta
            if negative_delta:
                row["negative_delta"] = negative_delta
        result.append(row)
    return result


def _compact_query_projection_inventory(
    inventory: list[dict[str, Any]],
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """Partition a full intake into model rows and hash-only summaries.

    Query design receives every source phrase, plus one copy of each relevant
    H/TXT lemma above the writer threshold.  Zone directives are folded into
    their parent lemma.  The lossless inventory remains in Contract v2 and is
    represented here only by counts and stable ID hashes.
    """

    directives_by_parent: dict[str, list[dict[str, Any]]] = {}
    for item in inventory:
        if item.get("item_type") != "zone_directive":
            continue
        parent_id = str(item.get("parent_item_id") or "")
        if parent_id:
            directives_by_parent.setdefault(parent_id, []).append(item)

    lemma_groups: dict[str, list[dict[str, Any]]] = {}
    for item in inventory:
        if item.get("item_type") == "zonal_lemma":
            lemma_groups.setdefault(
                _normalize_semantic_phrase(item.get("text")), []
            ).append(item)

    semantic_items: list[dict[str, Any]] = []
    context_items: list[dict[str, Any]] = []
    selected_ids: set[str] = set()
    context_ids: set[str] = set()
    lemma_keys: set[str] = set()
    context_keys: set[tuple[str, str]] = set()
    summary_reason_by_id: dict[str, str] = {}

    for item in inventory:
        item_id = str(item.get("item_id", ""))
        item_type = item.get("item_type")
        if item_type in SEMANTIC_FITNESS_ITEM_TYPES:
            semantic_items.append(_query_model_semantic_item(item))
            selected_ids.add(item_id)
            continue
        if item_type == "zonal_lemma":
            equivalence_key = _normalize_semantic_phrase(item.get("text"))
            group = lemma_groups[equivalence_key]
            canonical = group[0]
            canonical_id = str(canonical.get("item_id", ""))
            if item_id != canonical_id:
                summary_reason_by_id[item_id] = "query_lemma_duplicate_aggregated"
                continue
            group_ids = [str(row.get("item_id", "")) for row in group]
            for duplicate_id in group_ids[1:]:
                summary_reason_by_id[duplicate_id] = (
                    "query_lemma_duplicate_aggregated"
                )
            importance_values = [
                float(row["importance"])
                for row in group
                if isinstance(row.get("importance"), (int, float))
                and not isinstance(row.get("importance"), bool)
            ]
            importance = max(importance_values) if importance_values else None
            group_directives: list[dict[str, Any]] = []
            for member in group:
                member_id = str(member.get("item_id", ""))
                group_directives.extend(directives_by_parent.get(member_id, []))
                if member_id != canonical_id and str(member.get("zone") or "").strip():
                    group_directives.append({
                        "zone": member.get("zone"),
                        "raw_delta": member.get("raw_delta"),
                        "planned_action": member.get("planned_action"),
                    })
            targets = _query_projection_zone_targets(
                canonical,
                group_directives,
            )
            if (
                not isinstance(importance, (int, float))
                or isinstance(importance, bool)
                or float(importance) <= 40.0
            ):
                summary_reason_by_id[item_id] = (
                    "query_lemma_importance_not_above_40"
                )
                continue
            if not targets:
                summary_reason_by_id[item_id] = "query_lemma_outside_txt_h"
                continue
            lemma_keys.add(equivalence_key)
            projected = _query_model_semantic_item(canonical)
            projected["importance"] = importance
            projected["zone_targets"] = targets
            if len(group_ids) > 1:
                projected["aggregated_lemma_count"] = len(group_ids)
                projected["aggregated_lemma_ids_sha256"] = stable_hash(
                    sorted(group_ids)
                )
            semantic_items.append(projected)
            selected_ids.add(canonical_id)
            continue
        if item_type == "zone_directive":
            summary_reason_by_id[item_id] = "query_zone_directive_aggregated"
            continue
        if item_type in SEMANTIC_FITNESS_CONTEXT_ITEM_TYPES:
            context_key = (
                str(item_type),
                _normalize_semantic_phrase(item.get("text")),
            )
            if context_key in context_keys:
                summary_reason_by_id[item_id] = "query_context_duplicate_aggregated"
                continue
            context_keys.add(context_key)
            context_items.append({
                "item_id": item_id,
                "item_type": item_type,
                "text": str(item.get("text", "")),
                "source_order": item.get("source_order"),
            })
            context_ids.add(item_id)

    automatic_by_id = {
        str(row.get("item_id", "")): row for row in _auto_disposition_rows(inventory)
    }
    blocking_dispositions: list[dict[str, Any]] = []
    summarized_groups: dict[tuple[str, str], list[str]] = {}
    for item in inventory:
        item_id = str(item.get("item_id", ""))
        if item_id in selected_ids or item_id in context_ids:
            continue
        automatic = automatic_by_id.get(item_id, {})
        if automatic.get("disposition") == "blocked":
            blocking_dispositions.append(automatic)
            continue
        reason = summary_reason_by_id.get(item_id) or automatic.get(
            "reason_code", "query_projection_planning_context_summarized"
        )
        key = (str(item.get("item_type") or "unknown"), str(reason))
        summarized_groups.setdefault(key, []).append(item_id)

    summarized_dispositions = [
        {
            "item_type": item_type,
            "reason_code": reason_code,
            "item_count": len(item_ids),
            "item_ids_sha256": stable_hash(sorted(item_ids)),
        }
        for (item_type, reason_code), item_ids in sorted(summarized_groups.items())
    ]
    return (
        semantic_items,
        context_items,
        blocking_dispositions,
        summarized_dispositions,
    )


def _safe_guidance_value(value: Any) -> Any:
    """Project optional competitor guidance without copying source payloads."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, list):
        return [_safe_guidance_value(item) for item in value]
    if isinstance(value, dict):
        return {
            str(key): _safe_guidance_value(nested)
            for key, nested in value.items()
            if not (
                str(key).lower() in FORBIDDEN_MODEL_PROJECTION_KEYS
                or str(key).lower().startswith("raw_")
                or str(key).lower().startswith("payload_")
                or str(key).lower().startswith("source_row")
            )
        }
    return str(value)


def _auto_disposition_rows(
    inventory: list[dict[str, Any]],
    fitness_by_id: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    fitness_by_id = fitness_by_id or {}
    rows: list[dict[str, Any]] = []
    for item in inventory:
        item_id = str(item.get("item_id", ""))
        item_type = item.get("item_type")
        verdict = fitness_by_id.get(item_id, {}).get("verdict")
        if item_type in SEMANTIC_FITNESS_ITEM_TYPES and verdict in {"REJECT", "REVIEW"}:
            review_is_nonblocking = (
                verdict == "REVIEW"
                and fitness_by_id.get(item_id, {}).get("independent_reviewed") is False
            )
            disposition = (
                "exclude"
                if verdict == "REJECT" or review_is_nonblocking
                else "blocked"
            )
            reason_code = (
                "semantic_fitness_reject_auto_disposed"
                if verdict == "REJECT"
                else "semantic_fitness_review_below_threshold_auto_excluded"
                if review_is_nonblocking
                else "semantic_fitness_review_unresolved"
            )
        elif item_type not in MODEL_OWNED_SEMANTIC_ITEM_TYPES:
            disposition, reason_code = AUTO_DISPOSITION_BY_ITEM_TYPE.get(
                str(item_type),
                ("blocked", "nonsemantic_item_type_requires_resolution"),
            )
        else:
            continue
        row = {
            "item_id": item_id,
            "item_type": item_type,
            "disposition": disposition,
            "reason_code": reason_code,
            "source_order": item.get("source_order"),
        }
        if verdict in {"REJECT", "REVIEW"}:
            row["fitness_verdict"] = verdict
            row["fitness_reason_codes"] = list(
                fitness_by_id[item_id].get("reason_codes", [])
            )
        rows.append(row)
    return rows


def _model_owned_item_ids(
    inventory: list[dict[str, Any]],
    fitness_by_id: dict[str, dict[str, Any]] | None = None,
) -> set[str]:
    filter_phrase_verdicts = fitness_by_id is not None
    fitness_by_id = fitness_by_id or {}
    owned: set[str] = set()
    for item in inventory:
        item_id = str(item.get("item_id", ""))
        item_type = item.get("item_type")
        if item_type not in MODEL_OWNED_SEMANTIC_ITEM_TYPES:
            continue
        if item_type in SEMANTIC_FITNESS_ITEM_TYPES:
            verdict = fitness_by_id.get(item_id, {}).get("verdict")
            if filter_phrase_verdicts and verdict != "KEEP":
                continue
        owned.add(item_id)
    return owned


def _architecture_semantic_partition(
    inventory: list[dict[str, Any]],
    fitness_by_id: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Keep model ownership to approved phrases and residual writer lemmas."""

    approved_phrases = [
        item
        for item in inventory
        if item.get("item_type") in SEMANTIC_FITNESS_ITEM_TYPES
        and fitness_by_id.get(str(item.get("item_id", "")), {}).get("verdict")
        == "KEEP"
    ]
    zonal_lemmas = [
        item for item in inventory if item.get("item_type") == "zonal_lemma"
    ]
    zone_directives = [
        item for item in inventory if item.get("item_type") == "zone_directive"
    ]
    lemma_selection = build_phrase_first_lemma_selection(
        zonal_lemmas,
        approved_phrases,
        zone_directives,
    )
    residual_by_id = {
        str(item.get("item_id", "")): item
        for item in lemma_selection["residual_lemmas"]
    }
    selected_ids = {
        str(item.get("item_id", "")) for item in approved_phrases
    } | set(residual_by_id)

    selected_items: list[dict[str, Any]] = []
    for item in inventory:
        item_id = str(item.get("item_id", ""))
        if item_id not in selected_ids:
            continue
        selected_items.append(residual_by_id.get(item_id, item))

    automatic_by_id = {
        str(row.get("item_id", "")): row
        for row in _auto_disposition_rows(inventory, fitness_by_id)
    }
    intersection_ids = {
        str(row.get("lemma_item_id", ""))
        for row in lemma_selection["intersections"]
    }
    residual_ids = set(residual_by_id)
    for item in inventory:
        item_id = str(item.get("item_id", ""))
        if item_id in selected_ids or item_id in automatic_by_id:
            continue
        item_type = item.get("item_type")
        if item_type == "zonal_lemma":
            reason_code = (
                "zonal_lemma_closed_by_approved_phrase"
                if item_id in intersection_ids
                else "zonal_lemma_planning_only"
            )
        elif item_type == "zone_directive":
            parent_id = str(item.get("parent_item_id", ""))
            reason_code = (
                "zone_directive_runtime_derived_from_parent"
                if parent_id in residual_ids
                else "zone_directive_planning_only"
            )
        else:
            reason_code = "architecture_nonmodel_item_auto_disposed"
        automatic_by_id[item_id] = {
            "item_id": item_id,
            "item_type": item_type,
            "disposition": "context",
            "reason_code": reason_code,
            "source_order": item.get("source_order"),
        }

    automatic_rows = [
        automatic_by_id[str(item.get("item_id", ""))]
        for item in inventory
        if str(item.get("item_id", "")) in automatic_by_id
    ]
    return selected_items, automatic_rows, lemma_selection


def _architecture_model_owned_item_ids(
    inventory: list[dict[str, Any]],
    fitness_by_id: dict[str, dict[str, Any]],
) -> set[str]:
    selected, _, _ = _architecture_semantic_partition(inventory, fitness_by_id)
    return {str(item.get("item_id", "")) for item in selected}


def _summarized_disposition_rows(
    rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[str]] = {}
    for row in rows:
        key = (
            str(row.get("item_type") or "unknown"),
            str(row.get("reason_code") or "auto_disposed"),
        )
        groups.setdefault(key, []).append(str(row.get("item_id", "")))
    return [
        {
            "item_type": item_type,
            "reason_code": reason_code,
            "item_count": len(item_ids),
            "item_ids_sha256": stable_hash(sorted(item_ids)),
        }
        for (item_type, reason_code), item_ids in sorted(groups.items())
    ]


def build_semantic_query_projection(
    intake: dict[str, Any],
    task_intent: Any,
) -> dict[str, Any]:
    """Build the compact deterministic input for query-set generation."""
    validation = validate_normalized_intake(intake)
    if validation["status"] != "pass":
        raise ValueError(
            "semantic_query_projection_blocked:" + ",".join(validation["blockers"])
        )
    inventory = [
        item for item in intake.get("full_input_inventory", []) if isinstance(item, dict)
    ]
    (
        semantic_items,
        context_items,
        blocking_dispositions,
        summarized_dispositions,
    ) = _compact_query_projection_inventory(inventory)
    summarized_item_count = sum(
        row["item_count"] for row in summarized_dispositions
    )
    payload: dict[str, Any] = {
        "schema_version": 2,
        "artifact_type": "semantic_query_projection",
        "source_intake_sha256": intake.get("contract_sha256"),
        "task_intent": _model_task_context(task_intent),
        "projection_policy": dict(QUERY_PROJECTION_POLICY),
        "semantic_items": semantic_items,
        "context_items": context_items,
        "blocking_dispositions": blocking_dispositions,
        "summarized_dispositions": summarized_dispositions,
        "reconciliation": {
            "source_item_count": len(inventory),
            "model_item_count": len(semantic_items),
            "context_item_count": len(context_items),
            "blocking_item_count": len(blocking_dispositions),
            "summarized_item_count": summarized_item_count,
            "reconciled_item_count": (
                len(semantic_items)
                + len(context_items)
                + len(blocking_dispositions)
                + summarized_item_count
            ),
        },
    }
    payload["projection_sha256"] = stable_hash(payload)
    return payload


def _semantic_query_alias(
    row: dict[str, Any],
    canonical_field: str,
    alias_field: str,
) -> Any:
    # An explicitly supplied canonical field retains priority, including an
    # empty value that the existing KEEP/pruning stage will intentionally drop.
    return row.get(canonical_field, row.get(alias_field))


def normalize_semantic_query_collection(
    value: Any,
    *,
    allow_empty_source_item_ids: bool = False,
) -> list[dict[str, Any]]:
    """Adapt supported query-set envelopes to one closed canonical shape.

    Article and series producers historically used different container and
    row field names.  The architecture boundary accepts those documented
    aliases, strips route-specific metadata, and rejects unknown or ambiguous
    envelopes instead of silently projecting an empty query collection.
    """

    if isinstance(value, list):
        rows = value
    elif isinstance(value, dict):
        present = [
            field
            for field in SEMANTIC_QUERY_COLLECTION_FIELDS
            if field in value
        ]
        if not present:
            raise ValueError("semantic_query_collection_container_unknown")
        if len(present) != 1:
            raise ValueError(
                "semantic_query_collection_container_ambiguous:"
                + ",".join(present)
            )
        rows = value[present[0]]
        if not isinstance(rows, list):
            raise ValueError(
                f"semantic_query_collection_rows_required:{present[0]}"
            )
    else:
        raise ValueError("semantic_query_collection_list_or_container_required")

    normalized: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(
                f"semantic_query_collection_row_object_required:{index}"
            )
        if "query_id" not in row:
            raise ValueError(
                f"semantic_query_collection_row_query_id_required:{index}"
            )
        if "text" not in row and "query" not in row:
            raise ValueError(
                f"semantic_query_collection_row_text_required:{index}"
            )
        if "intent" not in row and "intent_class" not in row:
            raise ValueError(
                f"semantic_query_collection_row_intent_required:{index}"
            )
        if "source_item_ids" not in row:
            raise ValueError(
                f"semantic_query_collection_row_source_item_ids_required:{index}"
            )
        query_id = row["query_id"]
        text = _semantic_query_alias(row, "text", "query")
        intent = _semantic_query_alias(row, "intent", "intent_class")
        if not _nonempty_text(query_id):
            raise ValueError(
                f"semantic_query_collection_row_query_id_nonempty_required:{index}"
            )
        if not _nonempty_text(text):
            raise ValueError(
                f"semantic_query_collection_row_text_nonempty_required:{index}"
            )
        if not _nonempty_text(intent):
            raise ValueError(
                f"semantic_query_collection_row_intent_nonempty_required:{index}"
            )
        source_ids = row["source_item_ids"]
        if not isinstance(source_ids, list):
            raise ValueError(
                f"semantic_query_collection_row_source_item_ids_list_required:{index}"
            )
        if not source_ids and not allow_empty_source_item_ids:
            raise ValueError(
                f"semantic_query_collection_row_source_item_ids_nonempty_required:{index}"
            )
        if any(not _nonempty_text(value) for value in source_ids):
            raise ValueError(
                "semantic_query_collection_row_source_item_ids_"
                f"nonempty_strings_required:{index}"
            )
        if _duplicates(source_ids):
            raise ValueError(
                f"semantic_query_collection_row_source_item_ids_unique_required:{index}"
            )
        normalized.append({
            "query_id": query_id,
            "text": text,
            "intent": intent,
            "source_item_ids": source_ids,
        })
    return normalized


def _semantic_query_draft_rows(value: Any) -> list[dict[str, Any]]:
    """Flatten a compact model draft without requiring provenance IDs."""

    if isinstance(value, list):
        rows = value
        group_intent = None
        group_reader_job = None
    elif isinstance(value, dict):
        collection_fields = [
            field for field in SEMANTIC_QUERY_COLLECTION_FIELDS if field in value
        ]
        has_groups = "intent_groups" in value
        if has_groups and collection_fields:
            raise ValueError("semantic_query_draft_container_ambiguous")
        if len(collection_fields) > 1:
            raise ValueError(
                "semantic_query_draft_container_ambiguous:"
                + ",".join(collection_fields)
            )
        if has_groups:
            groups = value.get("intent_groups")
            if not isinstance(groups, list) or not groups:
                raise ValueError("semantic_query_draft_intent_groups_required")
            flattened: list[dict[str, Any]] = []
            for group_index, group in enumerate(groups, start=1):
                if not isinstance(group, dict):
                    raise ValueError(
                        f"semantic_query_draft_intent_group_object_required:{group_index}"
                    )
                group_intent = group.get("intent", group.get("intent_class"))
                if not _nonempty_text(group_intent):
                    raise ValueError(
                        f"semantic_query_draft_group_intent_required:{group_index}"
                    )
                group_reader_job = group.get("reader_job")
                queries = group.get("queries")
                if not isinstance(queries, list) or not queries:
                    raise ValueError(
                        f"semantic_query_draft_group_queries_required:{group_index}"
                    )
                for row in queries:
                    if isinstance(row, str):
                        row = {"text": row}
                    if not isinstance(row, dict):
                        raise ValueError(
                            f"semantic_query_draft_query_object_required:{group_index}"
                        )
                    flattened.append({
                        **row,
                        "intent": row.get(
                            "intent",
                            row.get("intent_class", group_intent),
                        ),
                        "reader_job": row.get("reader_job", group_reader_job),
                    })
            rows = flattened
            group_intent = None
            group_reader_job = None
        elif collection_fields:
            rows = value[collection_fields[0]]
            group_intent = value.get("intent", value.get("intent_class"))
            group_reader_job = value.get("reader_job")
        else:
            raise ValueError("semantic_query_draft_container_unknown")
    else:
        raise ValueError("semantic_query_draft_list_or_container_required")

    if not isinstance(rows, list) or not rows:
        raise ValueError("semantic_query_draft_rows_required")
    result: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    normalized_texts: set[str] = set()
    for index, source in enumerate(rows, start=1):
        if isinstance(source, str):
            source = {"text": source}
        if not isinstance(source, dict):
            raise ValueError(
                f"semantic_query_draft_row_object_required:{index}"
            )
        text = source.get("text", source.get("query"))
        intent = source.get(
            "intent",
            source.get("intent_class", group_intent),
        )
        reader_job = source.get("reader_job", group_reader_job)
        if not _nonempty_text(text):
            raise ValueError(f"semantic_query_draft_text_required:{index}")
        if not _nonempty_text(intent):
            raise ValueError(f"semantic_query_draft_intent_required:{index}")
        normalized_text = _normalize_semantic_phrase(text)
        if normalized_text in normalized_texts:
            raise ValueError(f"semantic_query_draft_duplicate_text:{index}")
        normalized_texts.add(normalized_text)

        query_id = source.get("query_id")
        if query_id is None:
            query_id = f"q-{index:03d}"
        if not _nonempty_text(query_id):
            raise ValueError(f"semantic_query_draft_query_id_invalid:{index}")
        query_id = str(query_id).strip()
        if query_id in used_ids:
            raise ValueError(f"semantic_query_draft_query_id_duplicate:{query_id}")
        used_ids.add(query_id)

        explicit_ids = source.get("source_item_ids", [])
        if not isinstance(explicit_ids, list) or any(
            not _nonempty_text(item_id) for item_id in explicit_ids
        ):
            raise ValueError(
                f"semantic_query_draft_source_item_ids_invalid:{index}"
            )
        explicit_ids = [str(item_id).strip() for item_id in explicit_ids]
        if _duplicates(explicit_ids):
            raise ValueError(
                f"semantic_query_draft_source_item_ids_duplicate:{index}"
            )
        result.append({
            "query_id": query_id,
            "text": str(text).strip(),
            "intent": str(intent).strip(),
            "reader_job": (
                str(reader_job).strip() if _nonempty_text(reader_job) else ""
            ),
            "source_item_ids": explicit_ids,
        })
    return result


def _semantic_query_match_score(
    semantic_item: dict[str, Any],
    query: dict[str, Any],
) -> int:
    item_text = _normalize_semantic_phrase(
        semantic_item.get("semantic_concept") or semantic_item.get("text")
    )
    query_text = _normalize_semantic_phrase(
        " ".join(
            str(query.get(field) or "")
            for field in ("text", "intent", "reader_job")
        )
    )
    item_tokens = set(item_text.split())
    query_tokens = set(query_text.split())
    score = 8 * len(item_tokens & query_tokens)
    if item_text and query_text and (
        item_text in query_text or query_text in item_text
    ):
        score += 12
    item_prefixes = {token[:4] for token in item_tokens if len(token) >= 4}
    query_prefixes = {token[:4] for token in query_tokens if len(token) >= 4}
    score += 3 * len(item_prefixes & query_prefixes)
    return score


def validate_bound_semantic_query_set(
    projection: Any,
    query_set: Any,
) -> dict[str, Any]:
    """Validate exact one-query provenance coverage for a query-set artifact."""

    blockers: list[str] = []
    if not isinstance(projection, dict):
        projection = {}
        blockers.append("semantic_query_binding_projection_object_required")
    if projection.get("artifact_type") != "semantic_query_projection":
        blockers.append("semantic_query_binding_projection_type_invalid")
    request_bootstrap = projection.get("source_mode") == "request_bootstrap"
    projection_hash = projection.get("projection_sha256")
    if (
        not isinstance(projection_hash, str)
        or stable_hash(_without_hash(projection, "projection_sha256"))
        != projection_hash
    ):
        blockers.append("semantic_query_binding_projection_hash_invalid")

    if not isinstance(query_set, dict):
        query_set = {}
        blockers.append("semantic_query_set_object_required")
    if query_set.get("schema_version") != 1:
        blockers.append("semantic_query_set_schema_invalid")
    if query_set.get("artifact_type") != "semantic_query_set":
        blockers.append("semantic_query_set_type_invalid")
    if query_set.get("source_projection_sha256") != projection_hash:
        blockers.append("semantic_query_set_projection_hash_mismatch")
    try:
        rows = normalize_semantic_query_collection(
            query_set,
            allow_empty_source_item_ids=request_bootstrap,
        )
    except ValueError as exc:
        rows = []
        blockers.append(str(exc))
    if not rows:
        blockers.append("semantic_query_set_queries_required")

    projection_ids = [
        str(row.get("item_id", ""))
        for row in projection.get("semantic_items", [])
        if isinstance(row, dict)
    ]
    bound_ids = [
        str(item_id)
        for row in rows
        for item_id in row.get("source_item_ids", [])
    ]
    unknown_ids = sorted(set(bound_ids) - set(projection_ids))
    missing_ids = sorted(set(projection_ids) - set(bound_ids))
    duplicate_ids = _duplicates(bound_ids)
    if unknown_ids:
        blockers.append("semantic_query_set_unknown_source_item_ids")
    if missing_ids:
        blockers.append("semantic_query_set_source_item_binding_incomplete")
    if duplicate_ids:
        blockers.append("semantic_query_set_source_item_binding_duplicate")
    if len(bound_ids) != len(projection_ids):
        blockers.append("semantic_query_set_source_item_binding_count_mismatch")
    if request_bootstrap:
        if projection_ids:
            blockers.append("semantic_query_bootstrap_projection_items_forbidden")
        if bound_ids:
            blockers.append("semantic_query_bootstrap_source_item_ids_forbidden")
        if query_set.get("source_mode") != "request_bootstrap":
            blockers.append("semantic_query_bootstrap_source_mode_missing")
        source_request_sha256 = projection.get("source_request_sha256")
        if (
            not isinstance(source_request_sha256, str)
            or not re.fullmatch(r"[a-f0-9]{64}", source_request_sha256)
            or query_set.get("source_request_sha256") != source_request_sha256
        ):
            blockers.append("semantic_query_bootstrap_request_binding_invalid")
        context_binding_sha256 = projection.get("context_binding_file_sha256")
        if context_binding_sha256 is not None and (
            not isinstance(context_binding_sha256, str)
            or not re.fullmatch(r"[a-f0-9]{64}", context_binding_sha256)
            or query_set.get("context_binding_file_sha256")
            != context_binding_sha256
        ):
            blockers.append("semantic_query_bootstrap_context_binding_invalid")
    if query_set.get("query_set_sha256") != stable_hash(rows):
        blockers.append("semantic_query_set_rows_hash_invalid")
    expected_coverage = {
        "projected_item_count": len(projection_ids),
        "bound_item_count": len(bound_ids),
        "unique_bound_item_count": len(set(bound_ids)),
        "query_count": len(rows),
        "all_projected_items_bound_exactly_once": (
            bool(rows)
            and (bool(projection_ids) or request_bootstrap)
            and not unknown_ids
            and not missing_ids
            and not duplicate_ids
            and len(bound_ids) == len(projection_ids)
        ),
    }
    if query_set.get("coverage") != expected_coverage:
        blockers.append("semantic_query_set_coverage_mismatch")
    claimed_hash = query_set.get("artifact_sha256")
    if (
        not isinstance(claimed_hash, str)
        or stable_hash(_without_hash(query_set, "artifact_sha256"))
        != claimed_hash
    ):
        blockers.append("semantic_query_set_artifact_hash_invalid")
    result = {
        "artifact_type": "semantic_query_set_validation",
        "status": "pass" if not blockers else "fail",
        "projected_item_count": len(projection_ids),
        "bound_item_count": len(bound_ids),
        "query_count": len(rows),
        "blockers": sorted(set(blockers)),
    }
    result["validation_sha256"] = stable_hash(result)
    return result


def build_bound_semantic_query_set(
    projection: Any,
    draft: Any,
    *,
    source_intake: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Bind a compact semantic query draft to every projected item once."""

    if not isinstance(projection, dict):
        raise ValueError("semantic_query_binding_projection_object_required")
    if source_intake is not None:
        projection_validation = validate_semantic_stage_projection(
            projection,
            expected_artifact_type="semantic_query_projection",
            source_intake=source_intake,
        )
        if projection_validation.get("status") != "pass":
            raise ValueError(
                "semantic_query_binding_projection_invalid:"
                + ",".join(projection_validation.get("blockers", []))
            )
    else:
        projection_hash = projection.get("projection_sha256")
        if (
            projection.get("artifact_type") != "semantic_query_projection"
            or not isinstance(projection_hash, str)
            or stable_hash(_without_hash(projection, "projection_sha256"))
            != projection_hash
        ):
            raise ValueError("semantic_query_binding_projection_invalid")

    semantic_items = [
        row for row in projection.get("semantic_items", []) if isinstance(row, dict)
    ]
    item_ids = [str(row.get("item_id", "")) for row in semantic_items]
    queries = _semantic_query_draft_rows(draft)
    if projection.get("source_mode") == "request_bootstrap":
        if item_ids:
            raise ValueError("semantic_query_bootstrap_projection_items_forbidden")
        if any(row["source_item_ids"] for row in queries):
            raise ValueError("semantic_query_bootstrap_source_item_ids_forbidden")
        canonical_rows = [
            {
                "query_id": row["query_id"],
                "text": row["text"],
                "intent": row["intent"],
                "source_item_ids": [],
            }
            for row in queries
        ]
        payload: dict[str, Any] = {
            "schema_version": 1,
            "artifact_type": "semantic_query_set",
            "source_mode": "request_bootstrap",
            "source_projection_sha256": projection.get("projection_sha256"),
            "source_request_sha256": projection.get("source_request_sha256"),
            "context_binding_file_sha256": projection.get(
                "context_binding_file_sha256"
            ),
            "binding_policy": {
                "version": 1,
                "method": "request_bound_model_query_bootstrap",
                "semantic_judgment_source": "model_query_draft",
                "deterministic_binding_role": "pre_generated_tz_query_seed",
            },
            "query_set": canonical_rows,
            "coverage": {
                "projected_item_count": 0,
                "bound_item_count": 0,
                "unique_bound_item_count": 0,
                "query_count": len(canonical_rows),
                "all_projected_items_bound_exactly_once": True,
            },
        }
        payload["query_set_sha256"] = stable_hash(canonical_rows)
        payload["artifact_sha256"] = stable_hash(payload)
        validation = validate_bound_semantic_query_set(projection, payload)
        if validation["status"] != "pass":
            raise ValueError(
                "semantic_query_binding_self_validation_failed:"
                + ",".join(validation["blockers"])
            )
        return payload
    if not item_ids or any(not item_id for item_id in item_ids):
        raise ValueError("semantic_query_binding_projected_items_required")
    if _duplicates(item_ids):
        raise ValueError("semantic_query_binding_projected_item_ids_duplicate")
    if len(queries) > len(semantic_items):
        raise ValueError("semantic_query_binding_more_queries_than_items")

    known_ids = set(item_ids)
    explicitly_bound: set[str] = set()
    for query in queries:
        for item_id in query["source_item_ids"]:
            if item_id not in known_ids:
                raise ValueError(
                    f"semantic_query_binding_unknown_explicit_item:{item_id}"
                )
            if item_id in explicitly_bound:
                raise ValueError(
                    f"semantic_query_binding_duplicate_explicit_item:{item_id}"
                )
            explicitly_bound.add(item_id)

    item_by_id = {str(row["item_id"]): row for row in semantic_items}
    remaining = [item_id for item_id in item_ids if item_id not in explicitly_bound]

    # Seed empty queries first so every model-authored intent remains usable.
    for query in queries:
        if query["source_item_ids"]:
            continue
        if not remaining:
            raise ValueError("semantic_query_binding_empty_query_unresolvable")
        best_id = max(
            remaining,
            key=lambda item_id: (
                _semantic_query_match_score(item_by_id[item_id], query),
                -item_ids.index(item_id),
            ),
        )
        query["source_item_ids"].append(best_id)
        remaining.remove(best_id)

    for item_id in remaining:
        best_index = max(
            range(len(queries)),
            key=lambda index: (
                _semantic_query_match_score(item_by_id[item_id], queries[index]),
                -len(queries[index]["source_item_ids"]),
                -index,
            ),
        )
        queries[best_index]["source_item_ids"].append(item_id)

    canonical_rows = [
        {
            "query_id": row["query_id"],
            "text": row["text"],
            "intent": row["intent"],
            "source_item_ids": row["source_item_ids"],
        }
        for row in queries
    ]
    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "semantic_query_set",
        "source_projection_sha256": projection.get("projection_sha256"),
        "binding_policy": {
            "version": 1,
            "method": "explicit_then_token_overlap_balanced",
            "semantic_judgment_source": "model_query_draft",
            "deterministic_binding_role": "provenance_only_not_fitness",
        },
        "query_set": canonical_rows,
        "coverage": {
            "projected_item_count": len(item_ids),
            "bound_item_count": len(item_ids),
            "unique_bound_item_count": len(item_ids),
            "query_count": len(canonical_rows),
            "all_projected_items_bound_exactly_once": True,
        },
    }
    payload["query_set_sha256"] = stable_hash(canonical_rows)
    payload["artifact_sha256"] = stable_hash(payload)
    validation = validate_bound_semantic_query_set(projection, payload)
    if validation["status"] != "pass":
        raise ValueError(
            "semantic_query_binding_self_validation_failed:"
            + ",".join(validation["blockers"])
        )
    return payload


def build_semantic_architecture_projection(
    intake: dict[str, Any],
    semantic_fitness_review: dict[str, Any],
    query_set: Any,
    competitor_semantic_pack: Any = None,
) -> dict[str, Any]:
    """Build a closed architecture input with KEEP-only phrase requirements."""
    request_bootstrap = (
        isinstance(query_set, dict)
        and query_set.get("source_mode") == "request_bootstrap"
    )
    canonical_queries = normalize_semantic_query_collection(
        query_set,
        allow_empty_source_item_ids=request_bootstrap,
    )
    if request_bootstrap and any(
        row.get("source_item_ids") for row in canonical_queries
    ):
        raise ValueError("semantic_architecture_bootstrap_source_ids_forbidden")
    validation = validate_normalized_intake(intake)
    if validation["status"] != "pass":
        raise ValueError(
            "semantic_architecture_projection_blocked:"
            + ",".join(validation["blockers"])
        )
    if not isinstance(semantic_fitness_review, dict):
        raise ValueError("semantic_architecture_projection_review_required")
    inventory = [
        item for item in intake.get("full_input_inventory", []) if isinstance(item, dict)
    ]
    fitness_rows = [
        row
        for row in semantic_fitness_review.get("items", [])
        if isinstance(row, dict)
    ]
    fitness_by_id = {str(row.get("item_id", "")): row for row in fitness_rows}
    phrase_ids = {
        str(item.get("item_id", ""))
        for item in inventory
        if item.get("item_type") in SEMANTIC_FITNESS_ITEM_TYPES
    }
    review_ids = [str(row.get("item_id", "")) for row in fitness_rows]
    review_hash = semantic_fitness_review.get("review_sha256")
    if (
        semantic_fitness_review.get("source_intake_sha256")
        != intake.get("contract_sha256")
        or set(review_ids) != phrase_ids
        or _duplicates(review_ids)
        or not isinstance(review_hash, str)
        or stable_hash(_without_hash(semantic_fitness_review, "review_sha256"))
        != review_hash
    ):
        raise ValueError("semantic_architecture_projection_review_binding_invalid")
    if any(row.get("verdict") not in SEMANTIC_FITNESS_VERDICTS for row in fitness_rows):
        raise ValueError("semantic_architecture_projection_review_verdict_invalid")
    if (
        semantic_fitness_review.get("independent_review_status") == "completed"
        and any(row.get("verdict") == "REVIEW" for row in fitness_rows)
    ):
        raise ValueError("semantic_architecture_projection_review_unresolved")
    (
        selected_items,
        automatic_rows,
        lemma_selection,
    ) = _architecture_semantic_partition(inventory, fitness_by_id)
    if request_bootstrap:
        remaining_ids = [str(item.get("item_id", "")) for item in selected_items]
        item_by_id = {
            str(item.get("item_id", "")): item for item in selected_items
        }
        for row in canonical_queries:
            row["source_item_ids"] = []
            if not remaining_ids:
                continue
            best_id = max(
                remaining_ids,
                key=lambda item_id: (
                    _semantic_query_match_score(item_by_id[item_id], row),
                    -remaining_ids.index(item_id),
                ),
            )
            row["source_item_ids"].append(best_id)
            remaining_ids.remove(best_id)
        for item_id in remaining_ids:
            best_row = max(
                canonical_queries,
                key=lambda row: (
                    _semantic_query_match_score(item_by_id[item_id], row),
                    -len(row["source_item_ids"]),
                ),
            )
            best_row["source_item_ids"].append(item_id)
    model_ids = {str(item.get("item_id", "")) for item in selected_items}
    semantic_items: list[dict[str, Any]] = []
    for item in selected_items:
        projected = _model_semantic_item(
            item,
            semantic_concept=fitness_by_id.get(
                str(item.get("item_id", "")), {}
            ).get("semantic_concept"),
        )
        control_zones = item.get("control_zones")
        if isinstance(control_zones, list) and control_zones:
            projected["control_zones"] = list(control_zones)
        semantic_items.append(projected)
    blocking_dispositions = [
        row for row in automatic_rows if row.get("disposition") == "blocked"
    ]
    summarized_dispositions = _summarized_disposition_rows([
        row for row in automatic_rows if row.get("disposition") != "blocked"
    ])
    summarized_item_count = sum(
        row["item_count"] for row in summarized_dispositions
    )
    projected_queries: list[dict[str, Any]] = []
    for row in canonical_queries:
        retained_source_ids = [
            str(value)
            for value in row.get("source_item_ids", [])
            if str(value) in model_ids
        ]
        if (
            not retained_source_ids
            or not _nonempty_text(row.get("query_id"))
            or not _nonempty_text(row.get("text"))
            or not _nonempty_text(row.get("intent"))
        ):
            continue
        projected_queries.append({
            "query_id": str(row.get("query_id", "")),
            "text": str(row.get("text", "")),
            "intent": str(row.get("intent", "")),
            "source_item_ids": retained_source_ids,
        })
    competitor_guidance: dict[str, Any] = {}
    if isinstance(competitor_semantic_pack, dict):
        competitor_guidance = {
            field: _safe_guidance_value(competitor_semantic_pack[field])
            for field in COMPETITOR_GUIDANCE_FIELDS
            if field in competitor_semantic_pack
        }
    payload: dict[str, Any] = {
        "schema_version": 2,
        "artifact_type": "semantic_architecture_projection",
        "source_intake_sha256": intake.get("contract_sha256"),
        "semantic_fitness_review_sha256": semantic_fitness_review.get(
            "review_sha256"
        ),
        "query_set_sha256": stable_hash(projected_queries),
        "competitor_semantic_pack_sha256": (
            stable_hash(competitor_semantic_pack)
            if isinstance(competitor_semantic_pack, dict)
            else None
        ),
        "semantic_items": semantic_items,
        "query_set": projected_queries,
        "competitor_guidance": competitor_guidance,
        "projection_policy": {
            "query_source_mode": (
                "request_bootstrap_post_fitness_binding"
                if request_bootstrap
                else "normalized_intake_provenance"
            ),
            "semantic_sequence": [
                "approved_phrases",
                "trimmed_literal_intersection",
                "residual_lemmas",
            ],
            "zone_directives_are_runtime_derived": True,
            "source_items_are_provenance_not_occurrence_quotas": True,
            "equivalent_requirements_may_share_one_realization": True,
            "item_count_alone_never_creates_density_blocker": True,
            "source_zonal_lemma_count": lemma_selection[
                "source_zonal_lemma_count"
            ],
            "covered_by_approved_phrase_count": lemma_selection[
                "covered_by_approved_phrase_count"
            ],
            "residual_lemma_count": lemma_selection["residual_lemma_count"],
            "planning_only_lemma_count": lemma_selection[
                "planning_only_lemma_count"
            ],
        },
        "auto_dispositions": blocking_dispositions,
        "summarized_dispositions": summarized_dispositions,
        "reconciliation": {
            "source_item_count": len(inventory),
            "model_item_count": len(semantic_items),
            "blocking_item_count": len(blocking_dispositions),
            "summarized_item_count": summarized_item_count,
            "auto_disposed_item_count": (
                len(blocking_dispositions) + summarized_item_count
            ),
            "reconciled_item_count": (
                len(semantic_items)
                + len(blocking_dispositions)
                + summarized_item_count
            ),
        },
    }
    payload["projection_sha256"] = stable_hash(payload)
    projection_validation = validate_semantic_stage_projection(
        payload,
        expected_artifact_type="semantic_architecture_projection",
        source_intake=intake,
    )
    if projection_validation["status"] != "pass":
        raise ValueError(
            "semantic_architecture_projection_self_validation_failed:"
            + ",".join(projection_validation["blockers"])
        )
    return payload


def _semantic_architecture_draft_aspects(draft: Any) -> list[dict[str, Any]]:
    if not isinstance(draft, dict):
        raise ValueError("semantic_architecture_draft_object_required")
    if draft.get("blockers"):
        raise ValueError("semantic_architecture_draft_declares_blockers")
    rows = draft.get("aspects", draft.get("aspect_map"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("semantic_architecture_draft_aspects_required")

    aspects: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    for index, source in enumerate(rows, start=1):
        if not isinstance(source, dict):
            raise ValueError(f"semantic_architecture_draft_aspect_invalid:{index}")
        aspect_id = str(source.get("aspect_id", "")).strip()
        name = str(source.get("name") or source.get("title") or "").strip()
        values = {
            "aspect_id": aspect_id,
            "name": name,
            "reader_job": str(source.get("reader_job", "")).strip(),
            "main_claim": str(source.get("main_claim", "")).strip(),
            "new_information": str(source.get("new_information", "")).strip(),
            "research_question": str(source.get("research_question", "")).strip(),
        }
        for field, value in values.items():
            if not value:
                raise ValueError(
                    f"semantic_architecture_draft_missing:{index}:{field}"
                )
        if aspect_id in used_ids:
            raise ValueError(
                f"semantic_architecture_draft_aspect_id_duplicate:{aspect_id}"
            )
        used_ids.add(aspect_id)

        query_ids = source.get("query_ids", [])
        source_item_ids = source.get("source_item_ids", [])
        for field, identifiers in (
            ("query_ids", query_ids),
            ("source_item_ids", source_item_ids),
        ):
            if not isinstance(identifiers, list) or any(
                not _nonempty_text(value) for value in identifiers
            ):
                raise ValueError(
                    f"semantic_architecture_draft_{field}_invalid:{index}"
                )
            normalized = list(dict.fromkeys(
                str(value).strip() for value in identifiers
            ))
            values[field] = normalized
        values["block_title"] = str(
            source.get("block_title") or name
        ).strip()
        values["research_unit_id"] = str(
            source.get("research_unit_id") or f"research-{aspect_id}"
        ).strip()
        aspects.append(values)

    research_unit_ids = [row["research_unit_id"] for row in aspects]
    if _duplicates(research_unit_ids):
        raise ValueError("semantic_architecture_draft_research_unit_ids_duplicate")
    return aspects


def _architecture_aspect_match_score(
    item: dict[str, Any],
    aspect: dict[str, Any],
) -> int:
    return _semantic_query_match_score(
        item,
        {
            "text": " ".join((aspect["name"], aspect["new_information"])),
            "intent": aspect["main_claim"],
            "reader_job": aspect["reader_job"],
        },
    )


def build_semantic_design_from_draft(
    intake: dict[str, Any],
    semantic_fitness_review: dict[str, Any],
    architecture_projection: dict[str, Any],
    task_context: dict[str, Any],
    draft: dict[str, Any],
) -> dict[str, Any]:
    """Expand a compact model-authored architecture draft into schema v3."""
    projection_validation = validate_semantic_stage_projection(
        architecture_projection,
        expected_artifact_type="semantic_architecture_projection",
        source_intake=intake,
    )
    if projection_validation["status"] != "pass":
        raise ValueError(
            "semantic_architecture_finalize_projection_invalid:"
            + ",".join(projection_validation["blockers"])
        )
    if architecture_projection.get(
        "semantic_fitness_review_sha256"
    ) != semantic_fitness_review.get("review_sha256"):
        raise ValueError("semantic_architecture_finalize_review_hash_mismatch")

    normalized_context, context_blockers = _semantic_fitness_task_context(
        intake,
        task_context,
    )
    if context_blockers:
        raise ValueError(
            "semantic_architecture_finalize_context_invalid:"
            + ",".join(context_blockers)
        )
    producer_run_id = semantic_fitness_review.get("producer_run_id")
    if not _nonempty_text(producer_run_id):
        raise ValueError("semantic_architecture_finalize_producer_required")

    aspects = _semantic_architecture_draft_aspects(draft)
    projected_items = [
        row
        for row in architecture_projection.get("semantic_items", [])
        if isinstance(row, dict)
    ]
    if len(projected_items) < len(aspects):
        raise ValueError("semantic_architecture_draft_too_many_aspects")
    item_by_id = {
        str(row.get("item_id", "")): row for row in projected_items
    }
    item_ids = list(item_by_id)
    query_rows = [
        row
        for row in architecture_projection.get("query_set", [])
        if isinstance(row, dict)
    ]
    query_by_id = {str(row.get("query_id", "")): row for row in query_rows}

    assignments: dict[str, str] = {}
    query_owners: dict[str, str] = {}
    for aspect in aspects:
        for item_id in aspect["source_item_ids"]:
            if item_id not in item_by_id:
                raise ValueError(
                    f"semantic_architecture_draft_unknown_source_item:{item_id}"
                )
            if item_id in assignments:
                raise ValueError(
                    f"semantic_architecture_draft_source_item_duplicate:{item_id}"
                )
            assignments[item_id] = aspect["aspect_id"]
        for query_id in aspect["query_ids"]:
            if query_id not in query_by_id:
                raise ValueError(
                    f"semantic_architecture_draft_unknown_query:{query_id}"
                )
            if query_id in query_owners:
                raise ValueError(
                    f"semantic_architecture_draft_query_duplicate:{query_id}"
                )
            query_owners[query_id] = aspect["aspect_id"]

    aspect_by_id = {row["aspect_id"]: row for row in aspects}
    aspect_order = {row["aspect_id"]: index for index, row in enumerate(aspects)}
    query_counts = Counter(query_owners.values())
    for query_id, query in query_by_id.items():
        if query_id in query_owners:
            continue
        owner = max(
            aspects,
            key=lambda aspect: (
                _architecture_aspect_match_score(query, aspect),
                -query_counts[aspect["aspect_id"]],
                -aspect_order[aspect["aspect_id"]],
            ),
        )
        query_owners[query_id] = owner["aspect_id"]
        query_counts[owner["aspect_id"]] += 1

    for query_id, query in query_by_id.items():
        owner_id = query_owners[query_id]
        for raw_item_id in query.get("source_item_ids", []):
            item_id = str(raw_item_id)
            if item_id in item_by_id and item_id not in assignments:
                assignments[item_id] = owner_id

    assignment_counts = Counter(assignments.values())
    for item_id in item_ids:
        if item_id in assignments:
            continue
        item = item_by_id[item_id]
        owner = max(
            aspects,
            key=lambda aspect: (
                _architecture_aspect_match_score(item, aspect),
                -assignment_counts[aspect["aspect_id"]],
                -aspect_order[aspect["aspect_id"]],
            ),
        )
        assignments[item_id] = owner["aspect_id"]
        assignment_counts[owner["aspect_id"]] += 1

    assignment_counts = Counter(assignments.values())
    for empty_aspect in aspects:
        empty_id = empty_aspect["aspect_id"]
        if assignment_counts[empty_id]:
            continue
        movable = [
            item_id
            for item_id in item_ids
            if assignment_counts[assignments[item_id]] > 1
        ]
        if not movable:
            raise ValueError(
                f"semantic_architecture_draft_aspect_ungrounded:{empty_id}"
            )
        item_id = max(
            movable,
            key=lambda candidate_id: (
                _architecture_aspect_match_score(
                    item_by_id[candidate_id], empty_aspect
                ),
                -item_ids.index(candidate_id),
            ),
        )
        assignment_counts[assignments[item_id]] -= 1
        assignments[item_id] = empty_id
        assignment_counts[empty_id] += 1

    aspect_source_ids: dict[str, list[str]] = {
        row["aspect_id"]: [] for row in aspects
    }
    for item_id in item_ids:
        aspect_source_ids[assignments[item_id]].append(item_id)

    aspect_map = [
        {
            "aspect_id": aspect["aspect_id"],
            "name": aspect["name"],
            "reader_job": aspect["reader_job"],
            "main_claim": aspect["main_claim"],
            "new_information": aspect["new_information"],
            "source_item_ids": aspect_source_ids[aspect["aspect_id"]],
        }
        for aspect in aspects
    ]
    ownership: list[dict[str, Any]] = []
    coverage: list[dict[str, Any]] = []
    for item_id in item_ids:
        item = item_by_id[item_id]
        aspect = aspect_by_id[assignments[item_id]]
        target_blocks = [aspect["block_title"]]
        ownership.append({
            "item_id": item_id,
            "aspect_id": aspect["aspect_id"],
            "disposition": "implement",
            "reason": "Bound to the model-authored semantic aspect by runtime.",
            "target_blocks": target_blocks,
        })
        item_type = item.get("item_type")
        if item_type in SEMANTIC_FITNESS_ITEM_TYPES:
            realization_policy = dict(PHRASE_REALIZATION_POLICY)
            natural_use_rule = (
                "Express the semantic idea naturally in the assigned block; "
                "exact wording is not required."
            )
        elif item_type == "zonal_lemma":
            realization_policy = dict(ZONAL_LEMMA_REALIZATION_POLICY)
            natural_use_rule = (
                "Use the lemma naturally in the assigned block with allowed "
                "inflection and word-order changes."
            )
        else:
            raise ValueError(
                f"semantic_architecture_finalize_item_type_invalid:{item_id}"
            )
        semantic_concept = str(
            item.get("semantic_concept") or item.get("text") or ""
        ).strip()
        if not semantic_concept:
            raise ValueError(
                f"semantic_architecture_finalize_concept_missing:{item_id}"
            )
        coverage.append({
            "item_id": item_id,
            "text": str(item.get("text", "")),
            "item_type": item_type,
            "planned_action": "implement_or_improve",
            "target_blocks": target_blocks,
            "natural_use_rule": natural_use_rule,
            "semantic_concept": semantic_concept,
            "realization_policy": realization_policy,
        })

    draft_strategy = draft.get("semantic_strategy")
    if not isinstance(draft_strategy, dict):
        draft_strategy = {}
    summary = str(
        draft.get("strategy_summary")
        or draft_strategy.get("summary")
        or "Cover each reader task once through evidence-backed semantic blocks."
    ).strip()
    natural_rules = draft.get(
        "natural_use_rules",
        draft_strategy.get("natural_use_rules"),
    )
    if not isinstance(natural_rules, list) or not any(
        _nonempty_text(value) for value in natural_rules
    ):
        natural_rules = [
            "Group equivalent requirements into one natural realization while "
            "preserving source provenance."
        ]
    sibling_exclusions = draft.get("sibling_exclusions", [])
    if not isinstance(sibling_exclusions, list):
        raise ValueError("semantic_architecture_draft_sibling_exclusions_invalid")
    canonical_exclusions: list[dict[str, str]] = []
    for index, exclusion in enumerate(sibling_exclusions, start=1):
        if not isinstance(exclusion, dict):
            raise ValueError(
                f"semantic_architecture_draft_sibling_exclusion_invalid:{index}"
            )
        scope = str(exclusion.get("scope", "")).strip()
        reason = str(exclusion.get("reason", "")).strip()
        if not scope or not reason:
            raise ValueError(
                f"semantic_architecture_draft_sibling_exclusion_missing:{index}"
            )
        canonical = {"scope": scope, "reason": reason}
        if isinstance(exclusion.get("owner"), str):
            canonical["owner"] = exclusion["owner"].strip()
        canonical_exclusions.append(canonical)

    mode = str(draft.get("mode") or task_context.get("mode") or "standard")
    if mode not in {"standard", "simple"}:
        raise ValueError("semantic_architecture_draft_mode_invalid")
    design: dict[str, Any] = {
        "schema_version": 3,
        "artifact_type": SEMANTIC_DESIGN,
        "source_intake_sha256": intake.get("contract_sha256"),
        "producer_run_id": str(producer_run_id),
        "mode": mode,
        "task_context": normalized_context,
        "semantic_fitness_context": normalized_context,
        "query_set": query_rows,
        "aspect_map": aspect_map,
        "ownership_map": ownership,
        "sibling_exclusions": canonical_exclusions,
        "semantic_strategy": {
            "summary": summary,
            "natural_use_rules": [
                str(value).strip()
                for value in natural_rules
                if _nonempty_text(value)
            ],
            "research_units": [
                {
                    "unit_id": aspect["research_unit_id"],
                    "aspect_id": aspect["aspect_id"],
                    "block_title": aspect["block_title"],
                    "research_question": aspect["research_question"],
                }
                for aspect in aspects
            ],
        },
        "semantic_fitness_review": semantic_fitness_review,
        "coverage_contract": coverage,
        "blockers": [],
    }
    design["design_sha256"] = stable_hash(design)
    validation = validate_semantic_design(intake, design)
    if validation["status"] != "pass":
        raise ValueError(
            "semantic_architecture_finalize_self_validation_failed:"
            + ",".join(validation["blockers"])
        )
    return design


def _forbidden_projection_key_paths(value: Any, path: str = "$") -> list[str]:
    blockers: list[str] = []
    if isinstance(value, dict):
        for key, nested in value.items():
            normalized = str(key).lower()
            current = f"{path}.{key}"
            if (
                normalized in FORBIDDEN_MODEL_PROJECTION_KEYS
                or normalized.startswith("raw_")
                or normalized.startswith("payload_")
                or normalized.startswith("source_row")
            ):
                blockers.append(current)
            blockers.extend(_forbidden_projection_key_paths(nested, current))
    elif isinstance(value, list):
        for index, nested in enumerate(value):
            blockers.extend(_forbidden_projection_key_paths(nested, f"{path}[{index}]"))
    return blockers


def _query_projection_shape_blockers(
    projection: dict[str, Any],
    model_rows: list[Any],
    context_rows: list[Any],
    blocking_rows: list[Any],
    summarized_rows: list[Any],
) -> list[str]:
    """Validate the compact v2 policy before full intake-bound rebuild."""

    blockers: list[str] = []
    expected_top_level = {
        "schema_version",
        "artifact_type",
        "source_intake_sha256",
        "task_intent",
        "projection_policy",
        "semantic_items",
        "context_items",
        "blocking_dispositions",
        "summarized_dispositions",
        "reconciliation",
        "projection_sha256",
    }
    if set(projection) != expected_top_level:
        blockers.append("semantic_query_projection_top_level_fields_invalid")
    if projection.get("projection_policy") != QUERY_PROJECTION_POLICY:
        blockers.append("semantic_query_projection_policy_invalid")
    task_intent = projection.get("task_intent")
    if not isinstance(task_intent, dict) or any(
        key not in MODEL_TASK_CONTEXT_FIELDS or not _nonempty_text(value)
        for key, value in task_intent.items()
    ):
        blockers.append("semantic_query_projection_task_intent_invalid")

    lemma_keys: list[str] = []
    for index, row in enumerate(model_rows, start=1):
        if not isinstance(row, dict):
            blockers.append(f"semantic_query_projection_semantic_item_invalid:{index}")
            continue
        required = {"item_id", "item_type", "text"}
        allowed = required | {
            "semantic_concept",
            "importance",
            "zone_targets",
            "aggregated_lemma_count",
            "aggregated_lemma_ids_sha256",
        }
        item_type = row.get("item_type")
        if (
            not required.issubset(row)
            or set(row) - allowed
            or item_type not in {"recommended_phrase", "thematic_phrase", "zonal_lemma"}
            or not isinstance(row.get("text"), str)
        ):
            blockers.append(f"semantic_query_projection_semantic_item_invalid:{index}")
            continue
        importance = row.get("importance")
        if importance is not None and (
            not isinstance(importance, (int, float))
            or isinstance(importance, bool)
            or not 0 <= float(importance) <= 100
        ):
            blockers.append(f"semantic_query_projection_importance_invalid:{index}")
        if item_type != "zonal_lemma":
            if "zone_targets" in row or "aggregated_lemma_count" in row or "aggregated_lemma_ids_sha256" in row:
                blockers.append(f"semantic_query_projection_phrase_shape_invalid:{index}")
            continue
        if (
            not isinstance(importance, (int, float))
            or isinstance(importance, bool)
            or float(importance) <= 40
        ):
            blockers.append(f"semantic_query_projection_lemma_scope_invalid:{index}")
        lemma_key = _normalize_semantic_phrase(row.get("text"))
        if not lemma_key or lemma_key in lemma_keys:
            blockers.append(f"semantic_query_projection_lemma_uniqueness_invalid:{index}")
        lemma_keys.append(lemma_key)
        targets = row.get("zone_targets")
        if not isinstance(targets, list) or not targets:
            blockers.append(f"semantic_query_projection_zone_targets_invalid:{index}")
            continue
        target_zones: list[str] = []
        for target_index, target in enumerate(targets, start=1):
            if not isinstance(target, dict):
                blockers.append(
                    f"semantic_query_projection_zone_target_invalid:{index}:{target_index}"
                )
                continue
            target_allowed = {
                "zone",
                "directive_count",
                "planned_actions",
                "delta",
                "positive_delta",
                "negative_delta",
            }
            zone = target.get("zone")
            count = target.get("directive_count")
            actions = target.get("planned_actions")
            numeric_fields_valid = all(
                field not in target
                or isinstance(target[field], (int, float))
                and not isinstance(target[field], bool)
                for field in ("delta", "positive_delta", "negative_delta")
            )
            if (
                set(target) - target_allowed
                or zone not in WRITER_CONTROL_ZONES
                or not isinstance(count, int)
                or isinstance(count, bool)
                or count < 1
                or not isinstance(actions, list)
                or any(not _nonempty_text(action) for action in actions)
                or len(set(actions)) != len(actions)
                or not numeric_fields_valid
                or "positive_delta" in target and target["positive_delta"] <= 0
                or "negative_delta" in target and target["negative_delta"] >= 0
            ):
                blockers.append(
                    f"semantic_query_projection_zone_target_invalid:{index}:{target_index}"
                )
            target_zones.append(str(zone))
        if _duplicates(target_zones):
            blockers.append(f"semantic_query_projection_zone_targets_duplicate:{index}")
        aggregated_count = row.get("aggregated_lemma_count")
        aggregated_hash = row.get("aggregated_lemma_ids_sha256")
        if (aggregated_count is None) != (aggregated_hash is None) or (
            aggregated_count is not None
            and (
                not isinstance(aggregated_count, int)
                or isinstance(aggregated_count, bool)
                or aggregated_count < 2
                or not isinstance(aggregated_hash, str)
                or not re.fullmatch(r"[a-f0-9]{64}", aggregated_hash)
            )
        ):
            blockers.append(f"semantic_query_projection_lemma_aggregation_invalid:{index}")

    for index, row in enumerate(context_rows, start=1):
        if (
            not isinstance(row, dict)
            or set(row) != {"item_id", "item_type", "text", "source_order"}
            or row.get("item_type") not in SEMANTIC_FITNESS_CONTEXT_ITEM_TYPES
            or not _nonempty_text(row.get("item_id"))
            or not isinstance(row.get("text"), str)
            or not (
                row.get("source_order") is None
                or isinstance(row.get("source_order"), int)
                and not isinstance(row.get("source_order"), bool)
            )
        ):
            blockers.append(f"semantic_query_projection_context_item_invalid:{index}")
    for index, row in enumerate(blocking_rows, start=1):
        if not isinstance(row, dict) or row.get("disposition") != "blocked":
            blockers.append(f"semantic_query_projection_blocking_item_invalid:{index}")
    summary_keys: list[tuple[str, str]] = []
    for index, row in enumerate(summarized_rows, start=1):
        if isinstance(row, dict):
            summary_keys.append((str(row.get("item_type")), str(row.get("reason_code"))))
            if set(row) != {"item_type", "reason_code", "item_count", "item_ids_sha256"}:
                blockers.append(f"semantic_query_projection_summary_fields_invalid:{index}")
    if len(set(summary_keys)) != len(summary_keys):
        blockers.append("semantic_query_projection_summary_groups_duplicate")
    return blockers


def validate_semantic_stage_projection(
    projection: Any,
    *,
    expected_artifact_type: str | None = None,
    source_intake: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate projection binding, closed reconciliation and raw-data firewall."""
    blockers: list[str] = []
    allowed_types = {
        "semantic_query_projection",
        "semantic_architecture_projection",
    }
    if not isinstance(projection, dict):
        return {
            "artifact_type": "semantic_stage_projection_validation",
            "status": "fail",
            "blockers": ["semantic_stage_projection_object_required"],
        }
    artifact_type = projection.get("artifact_type")
    if artifact_type not in allowed_types:
        blockers.append("semantic_stage_projection_artifact_type_invalid")
    if expected_artifact_type is not None and artifact_type != expected_artifact_type:
        blockers.append("semantic_stage_projection_artifact_type_mismatch")
    expected_schema_version = 2
    if projection.get("schema_version") != expected_schema_version:
        blockers.append("semantic_stage_projection_schema_version_invalid")
    source_hash = projection.get("source_intake_sha256")
    if not isinstance(source_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", source_hash):
        blockers.append("semantic_stage_projection_source_hash_invalid")
    claimed_hash = projection.get("projection_sha256")
    if not isinstance(claimed_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", claimed_hash):
        blockers.append("semantic_stage_projection_hash_invalid")
    elif stable_hash(_without_hash(projection, "projection_sha256")) != claimed_hash:
        blockers.append("semantic_stage_projection_hash_mismatch")
    forbidden_paths = _forbidden_projection_key_paths(projection)
    if forbidden_paths:
        blockers.append("semantic_stage_projection_raw_payload_forbidden")

    model_rows = projection.get("semantic_items")
    if not isinstance(model_rows, list):
        blockers.append("semantic_stage_projection_semantic_items_required")
        model_rows = []
    model_ids = [
        str(row.get("item_id", "")) for row in model_rows if isinstance(row, dict)
    ]
    if len(model_ids) != len(model_rows) or any(not value for value in model_ids):
        blockers.append("semantic_stage_projection_model_item_invalid")
    if _duplicates(model_ids):
        blockers.append("semantic_stage_projection_duplicate_item_ids")
    reconciliation = projection.get("reconciliation")
    if not isinstance(reconciliation, dict):
        blockers.append("semantic_stage_projection_reconciliation_required")
        reconciliation = {}
    automatic_item_count = 0

    if artifact_type == "semantic_query_projection":
        context_rows = projection.get("context_items")
        blocking_rows = projection.get("blocking_dispositions")
        summarized_rows = projection.get("summarized_dispositions")
        if not isinstance(context_rows, list):
            blockers.append("semantic_query_projection_context_items_required")
            context_rows = []
        if not isinstance(blocking_rows, list):
            blockers.append("semantic_query_projection_blocking_dispositions_required")
            blocking_rows = []
        if not isinstance(summarized_rows, list):
            blockers.append("semantic_query_projection_summarized_dispositions_required")
            summarized_rows = []
        blockers.extend(_query_projection_shape_blockers(
            projection,
            model_rows,
            context_rows,
            blocking_rows,
            summarized_rows,
        ))
        context_ids = [
            str(row.get("item_id", ""))
            for row in context_rows
            if isinstance(row, dict)
        ]
        blocking_ids = [
            str(row.get("item_id", ""))
            for row in blocking_rows
            if isinstance(row, dict)
        ]
        if (
            len(context_ids) != len(context_rows)
            or len(blocking_ids) != len(blocking_rows)
            or any(not value for value in [*context_ids, *blocking_ids])
        ):
            blockers.append("semantic_query_projection_partition_item_invalid")
        if _duplicates(context_ids) or _duplicates(blocking_ids):
            blockers.append("semantic_stage_projection_duplicate_item_ids")
        explicit_partitions = [set(model_ids), set(context_ids), set(blocking_ids)]
        if any(
            explicit_partitions[left] & explicit_partitions[right]
            for left in range(len(explicit_partitions))
            for right in range(left + 1, len(explicit_partitions))
        ):
            blockers.append("semantic_stage_projection_item_partition_overlap")
        summarized_item_count = 0
        for index, row in enumerate(summarized_rows, start=1):
            if not isinstance(row, dict):
                blockers.append(
                    f"semantic_query_projection_summary_invalid:{index}"
                )
                continue
            count = row.get("item_count")
            ids_hash = row.get("item_ids_sha256")
            if (
                not _nonempty_text(row.get("item_type"))
                or not _nonempty_text(row.get("reason_code"))
                or not isinstance(count, int)
                or isinstance(count, bool)
                or count < 1
                or not isinstance(ids_hash, str)
                or not re.fullmatch(r"[a-f0-9]{64}", ids_hash)
            ):
                blockers.append(
                    f"semantic_query_projection_summary_invalid:{index}"
                )
                continue
            summarized_item_count += count
        expected_counts = {
            "model_item_count": len(model_ids),
            "context_item_count": len(context_ids),
            "blocking_item_count": len(blocking_ids),
            "summarized_item_count": summarized_item_count,
            "reconciled_item_count": (
                len(model_ids)
                + len(context_ids)
                + len(blocking_ids)
                + summarized_item_count
            ),
        }
        automatic_item_count = len(blocking_ids) + summarized_item_count
        if not isinstance(source_intake, dict):
            blockers.append("semantic_query_projection_source_intake_required")
        else:
            source_validation = validate_normalized_intake(source_intake)
            if source_validation["status"] != "pass":
                blockers.append("semantic_query_projection_source_intake_invalid")
            elif source_intake.get("contract_sha256") != source_hash:
                blockers.append("semantic_query_projection_source_intake_hash_mismatch")
            else:
                rebuilt = build_semantic_query_projection(
                    source_intake,
                    projection.get("task_intent"),
                )
                if projection != rebuilt:
                    blockers.append("semantic_query_projection_deterministic_rebuild_mismatch")
    else:
        automatic_rows = projection.get("auto_dispositions")
        summarized_rows = projection.get("summarized_dispositions")
        if not isinstance(automatic_rows, list):
            blockers.append("semantic_stage_projection_auto_dispositions_required")
            automatic_rows = []
        if not isinstance(summarized_rows, list):
            blockers.append(
                "semantic_architecture_projection_summarized_dispositions_required"
            )
            summarized_rows = []
        automatic_ids = [
            str(row.get("item_id", ""))
            for row in automatic_rows
            if isinstance(row, dict)
        ]
        if len(automatic_ids) != len(automatic_rows) or any(
            not value for value in automatic_ids
        ):
            blockers.append("semantic_stage_projection_auto_disposition_invalid")
        if _duplicates(automatic_ids):
            blockers.append("semantic_stage_projection_duplicate_item_ids")
        if set(model_ids) & set(automatic_ids):
            blockers.append("semantic_stage_projection_item_partition_overlap")
        for index, row in enumerate(automatic_rows, start=1):
            if not isinstance(row, dict) or row.get("disposition") != "blocked":
                blockers.append(
                    "semantic_architecture_projection_blocking_item_invalid:"
                    f"{index}"
                )
        summarized_item_count = 0
        summary_keys: list[tuple[str, str]] = []
        for index, row in enumerate(summarized_rows, start=1):
            if not isinstance(row, dict):
                blockers.append(
                    f"semantic_architecture_projection_summary_invalid:{index}"
                )
                continue
            summary_keys.append((
                str(row.get("item_type", "")),
                str(row.get("reason_code", "")),
            ))
            count = row.get("item_count")
            ids_hash = row.get("item_ids_sha256")
            if (
                set(row)
                != {"item_type", "reason_code", "item_count", "item_ids_sha256"}
                or not _nonempty_text(row.get("item_type"))
                or not _nonempty_text(row.get("reason_code"))
                or not isinstance(count, int)
                or isinstance(count, bool)
                or count < 1
                or not isinstance(ids_hash, str)
                or not re.fullmatch(r"[a-f0-9]{64}", ids_hash)
            ):
                blockers.append(
                    f"semantic_architecture_projection_summary_invalid:{index}"
                )
                continue
            summarized_item_count += count
        if len(set(summary_keys)) != len(summary_keys):
            blockers.append(
                "semantic_architecture_projection_summary_groups_duplicate"
            )
        expected_counts = {
            "model_item_count": len(model_ids),
            "blocking_item_count": len(automatic_ids),
            "summarized_item_count": summarized_item_count,
            "auto_disposed_item_count": (
                len(automatic_ids) + summarized_item_count
            ),
            "reconciled_item_count": (
                len(model_ids) + len(automatic_ids) + summarized_item_count
            ),
        }
        automatic_item_count = len(automatic_ids) + summarized_item_count

    for field, expected in expected_counts.items():
        if reconciliation.get(field) != expected:
            blockers.append(f"semantic_stage_projection_reconciliation_mismatch:{field}")
    if reconciliation.get("source_item_count") != expected_counts["reconciled_item_count"]:
        blockers.append("semantic_stage_projection_source_reconciliation_mismatch")

    if artifact_type == "semantic_architecture_projection":
        if any(
            isinstance(row, dict)
            and row.get("item_type") not in TEXT_REQUIREMENT_TYPES
            for row in model_rows
        ):
            blockers.append(
                "semantic_architecture_projection_nontext_model_item"
            )
        policy = projection.get("projection_policy")
        if (
            not isinstance(policy, dict)
            or policy.get("semantic_sequence")
            != [
                "approved_phrases",
                "trimmed_literal_intersection",
                "residual_lemmas",
            ]
            or policy.get("zone_directives_are_runtime_derived") is not True
            or policy.get(
                "source_items_are_provenance_not_occurrence_quotas"
            ) is not True
            or policy.get(
                "equivalent_requirements_may_share_one_realization"
            ) is not True
            or policy.get(
                "item_count_alone_never_creates_density_blocker"
            ) is not True
        ):
            blockers.append("semantic_architecture_projection_policy_invalid")
        query_rows = projection.get("query_set")
        if not isinstance(query_rows, list):
            blockers.append("semantic_architecture_projection_query_set_required")
            query_rows = []
        elif projection.get("query_set_sha256") != stable_hash(query_rows):
            blockers.append("semantic_architecture_projection_query_hash_mismatch")
        allowed_query_source_ids = set(model_ids)
        for index, query in enumerate(query_rows, start=1):
            if not isinstance(query, dict):
                blockers.append(
                    f"semantic_architecture_projection_query_invalid:{index}"
                )
                continue
            for field in ("query_id", "text", "intent"):
                if not _nonempty_text(query.get(field)):
                    blockers.append(
                        "semantic_architecture_projection_query_empty:"
                        f"{index}:{field}"
                    )
            source_ids = query.get("source_item_ids")
            if not isinstance(source_ids, list) or not source_ids:
                blockers.append(
                    f"semantic_architecture_projection_query_ungrounded:{index}"
                )
                continue
            normalized_source_ids = [str(value) for value in source_ids]
            if (
                any(not value for value in normalized_source_ids)
                or _duplicates(normalized_source_ids)
            ):
                blockers.append(
                    "semantic_architecture_projection_query_source_ids_invalid:"
                    f"{index}"
                )
            if set(normalized_source_ids) - allowed_query_source_ids:
                blockers.append(
                    "semantic_architecture_projection_query_nonkeep_source:"
                    f"{index}"
                )

    result = {
        "artifact_type": "semantic_stage_projection_validation",
        "status": "pass" if not blockers else "fail",
        "projection_type": artifact_type,
        "projection_sha256": claimed_hash,
        "model_item_count": len(model_ids),
        "auto_disposed_item_count": automatic_item_count,
        "forbidden_key_paths": forbidden_paths,
        "blockers": sorted(set(blockers)),
    }
    result["validation_sha256"] = stable_hash(result)
    return result


def _semantic_fitness_task_context(
    intake: dict[str, Any],
    task_context: Any,
) -> tuple[dict[str, Any], list[str]]:
    raw = task_context if isinstance(task_context, dict) else {}
    nested = raw.get("task_context")
    if isinstance(nested, dict):
        raw = {**raw, **nested}

    topic = _context_text(raw, "topic", "primary_topic")
    family = _context_text(raw, "family")
    primary_intent = _context_text(raw, "primary_intent", "intent") or topic
    reader_job = _context_text(raw, "reader_job", "audience_need", "goal") or topic
    context_items: list[dict[str, Any]] = []
    cluster_item_ids: list[str] = []
    for item in intake.get("full_input_inventory", []):
        if not isinstance(item, dict):
            continue
        item_type = item.get("item_type")
        if item_type in SEMANTIC_FITNESS_ITEM_TYPES:
            cluster_item_ids.append(str(item.get("item_id", "")))
        if item_type not in SEMANTIC_FITNESS_CONTEXT_ITEM_TYPES:
            continue
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        context_items.append({
            "item_id": str(item.get("item_id", "")),
            "item_type": item_type,
            "text": text,
            "source_sheet": item.get("source_sheet"),
            "source_row": item.get("source_row"),
            "source_column": item.get("source_column"),
            "source_line": item.get("source_line"),
            "source_order": item.get("source_order"),
        })

    payload = {
        "family": family,
        "operation": _context_text(raw, "operation"),
        "topic": topic,
        "primary_intent": primary_intent,
        "reader_job": reader_job,
        "audience": _context_text(raw, "audience", "target_audience"),
        "target_url": _context_text(raw, "target_url", "url"),
        "content_shape": _context_text(raw, "content_shape"),
        "editorial_instructions": _context_text(raw, "editorial_instructions"),
        "delivery_shape": _context_text(raw, "delivery_shape"),
        "language": _context_text(raw, "language"),
        "constraints": (
            _safe_guidance_value(raw.get("constraints"))
            if isinstance(raw.get("constraints"), dict)
            else {}
        ),
        "context_scope": _context_text(
            raw,
            "resolved_context_scope",
            "context_scope",
        ),
        "context_binding": (
            raw.get("context_binding")
            if isinstance(raw.get("context_binding"), dict)
            else {}
        ),
        "material_context": (
            raw.get("material_context")
            if isinstance(raw.get("material_context"), (dict, list, str))
            else raw.get("task_business_contract")
            if isinstance(raw.get("task_business_contract"), (dict, list, str))
            else raw.get("business_context")
            if isinstance(raw.get("business_context"), (dict, list, str))
            else {}
        ),
        "source_context_items": context_items,
        "semantic_cluster_item_ids": cluster_item_ids,
    }
    blockers: list[str] = []
    for field in ("family", "operation", "topic", "primary_intent", "reader_job"):
        if not payload[field]:
            blockers.append(f"semantic_fitness_task_context_missing:{field}")
    if family and family not in {"article", "commercial", "rating"}:
        blockers.append("semantic_fitness_task_context_family_invalid")
    if payload["context_scope"]:
        if payload["context_scope"] not in {"project", "standalone"}:
            blockers.append("semantic_fitness_task_context_scope_invalid")
        if not payload["context_binding"]:
            blockers.append("semantic_fitness_context_binding_required")
        if payload["material_context"] in ({}, [], ""):
            blockers.append("semantic_fitness_material_context_required")
    return payload, blockers


def _compact_semantic_fitness_material_context(value: Any) -> dict[str, Any]:
    """Keep only material facts useful for a model's phrase-fit decision."""

    if not isinstance(value, dict):
        return {}
    compact: dict[str, Any] = {
        key: value.get(key)
        for key in ("source_step_id", "candidate_sha256")
        if value.get(key) not in (None, "", [], {})
    }
    contract = value.get("contract")
    if not isinstance(contract, dict):
        return compact
    compact["contract_sha256"] = stable_hash(contract)
    allowed_fields = (
        "artifact_type",
        "status",
        "topic",
        "family",
        "language",
        "audience",
        "intent",
        "register",
        "page_function",
        "included_fields",
        "field_statuses",
        "values",
        "business_claim_policy",
        "minimal_context_gaps",
        "context_gap_scope",
        "constraints",
        "restrictions",
        "editorial_intents",
    )
    compact_contract = {
        key: contract.get(key)
        for key in allowed_fields
        if contract.get(key) not in (None, "", [], {})
    }
    if compact_contract:
        compact["contract"] = compact_contract
    return compact


def _semantic_fitness_model_task_context(
    normalized_context: dict[str, Any],
) -> dict[str, Any]:
    """Project task context without style registries or duplicate ID ledgers."""

    payload = {
        key: normalized_context.get(key)
        for key in (
            "family",
            "operation",
            "topic",
            "primary_intent",
            "reader_job",
            "audience",
            "target_url",
            "content_shape",
            "editorial_instructions",
            "delivery_shape",
            "language",
            "context_scope",
        )
    }
    payload["constraints"] = _safe_guidance_value(
        normalized_context.get("constraints", {})
    )
    binding = normalized_context.get("context_binding")
    payload["context_binding"] = dict(binding) if isinstance(binding, dict) else {}
    payload["material_context"] = _compact_semantic_fitness_material_context(
        normalized_context.get("material_context")
    )
    payload["source_context_items"] = [
        {
            "item_id": str(row.get("item_id", "")),
            "item_type": row.get("item_type"),
            "text": str(row.get("text", "")),
        }
        for row in normalized_context.get("source_context_items", [])
        if isinstance(row, dict)
    ]
    return payload


def deterministic_semantic_fitness_reason_codes(text: Any) -> list[str]:
    """Return mandatory REJECT reasons for deterministic semantic noise.

    The allowlist is intentionally exact after case/punctuation normalization:
    meaningful phrases containing these words are not rejected merely because
    they contain the same token sequence.
    """
    normalized = _normalize_semantic_phrase(text)
    if not normalized:
        return ["empty_or_symbol_only"]
    if normalized in KNOWN_MEANINGLESS_SEMANTIC_PHRASES:
        return ["known_meaningless_phrase"]
    if normalized in KNOWN_UNRECOVERABLE_SEMANTIC_NOISE:
        return ["unrecoverable_nonsemantic_noise"]
    if normalized in KNOWN_METADATA_OR_SERVICE_PHRASES:
        return ["metadata_or_service_text"]
    return []


def _deterministic_semantic_fitness_partition(
    items: list[dict[str, Any]],
    *,
    language: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split obvious closures from the only rows a model may adjudicate."""

    model_items: list[dict[str, Any]] = []
    deterministic: list[dict[str, Any]] = []
    canonical_by_exact_text: dict[str, str] = {}
    canonical_by_lemmas: dict[tuple[str, ...], str] = {}
    morphology = MorphologyEngine(language)
    for item in items:
        item_id = str(item.get("item_id", ""))
        reasons = deterministic_semantic_fitness_reason_codes(item.get("text"))
        if reasons:
            deterministic.append({
                "item_id": item_id,
                "action": "REJECT",
                "reason_codes": reasons,
            })
            continue
        exact_key = _normalize_semantic_phrase(item.get("text"))
        canonical_item_id = canonical_by_exact_text.get(exact_key)
        if canonical_item_id is not None:
            deterministic.append({
                "item_id": item_id,
                "action": "DUPLICATE_OF",
                "canonical_item_id": canonical_item_id,
                "reason_codes": ["exact_duplicate_source_item"],
            })
            continue
        lemma_key = _morphology_equivalence_key(item.get("text"), morphology)
        canonical_item_id = canonical_by_lemmas.get(lemma_key)
        if lemma_key and canonical_item_id is not None:
            deterministic.append({
                "item_id": item_id,
                "action": "DUPLICATE_OF",
                "canonical_item_id": canonical_item_id,
                "reason_codes": ["morphology_equivalent_source_item"],
            })
            continue
        canonical_by_exact_text[exact_key] = item_id
        if lemma_key:
            canonical_by_lemmas[lemma_key] = item_id
        model_items.append(dict(item))
    return model_items, deterministic


def semantic_fitness_model_projection(candidate: Any) -> dict[str, Any]:
    """Return the closed shortlist for the primary semantic selector."""

    if not isinstance(candidate, dict):
        raise TypeError("semantic fitness candidate must be an object")
    claimed_hash = candidate.get("candidate_sha256")
    if (
        not isinstance(claimed_hash, str)
        or stable_hash(_without_hash(candidate, "candidate_sha256")) != claimed_hash
    ):
        raise ValueError("semantic_fitness_candidate_hash_mismatch")
    projection = candidate.get("model_review_projection")
    if not isinstance(projection, dict):
        raise ValueError("semantic_fitness_model_projection_required")
    claimed_projection_hash = projection.get("projection_sha256")
    if (
        not isinstance(claimed_projection_hash, str)
        or stable_hash(_without_hash(projection, "projection_sha256"))
        != claimed_projection_hash
    ):
        raise ValueError("semantic_fitness_model_projection_hash_mismatch")
    deterministic_ids = {
        str(row.get("item_id", ""))
        for row in candidate.get("deterministic_dispositions", [])
        if isinstance(row, dict)
    }
    projected_ids = {
        str(row.get("item_id", ""))
        for row in projection.get("items", [])
        if isinstance(row, dict)
    }
    if deterministic_ids & projected_ids:
        raise ValueError("semantic_fitness_model_projection_contains_deterministic_item")
    return dict(projection)


def _semantic_fitness_candidate_payload(
    intake: dict[str, Any],
    producer_run_id: str,
    task_context: Any,
) -> dict[str, Any]:
    items = []
    for item in intake.get("full_input_inventory", []):
        if not isinstance(item, dict) or item.get("item_type") not in SEMANTIC_FITNESS_ITEM_TYPES:
            continue
        items.append({
            "item_id": str(item.get("item_id", "")),
            "text": item.get("text", ""),
            "item_type": item.get("item_type"),
            "source_sheet": item.get("source_sheet"),
            "source_row": item.get("source_row"),
            "source_column": item.get("source_column"),
            "source_line": item.get("source_line"),
            "source_order": item.get("source_order"),
        })
    normalized_context, _ = _semantic_fitness_task_context(intake, task_context)
    model_items, deterministic_dispositions = (
        _deterministic_semantic_fitness_partition(
            items,
            language=str(normalized_context.get("language") or "ru"),
        )
    )
    model_context = _semantic_fitness_model_task_context(normalized_context)
    model_projection_items = [
        {
            "item_id": str(item.get("item_id", "")),
            "text": item.get("text", ""),
            "item_type": item.get("item_type"),
        }
        for item in model_items
    ]
    projection: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_model_projection",
        "source_intake_sha256": intake.get("contract_sha256"),
        "producer_run_id": producer_run_id,
        "task_context": model_context,
        "task_context_sha256": stable_hash(model_context),
        "bound_task_context_sha256": stable_hash(normalized_context),
        "evaluation_policy": dict(SEMANTIC_FITNESS_EVALUATION_POLICY),
        "items": model_projection_items,
        "item_count": len(model_projection_items),
    }
    projection["projection_sha256"] = stable_hash(projection)
    return {
        "schema_version": 2,
        "artifact_type": "semantic_fitness_candidate",
        "source_intake_sha256": intake.get("contract_sha256"),
        "producer_run_id": producer_run_id,
        "task_context": normalized_context,
        "task_context_sha256": stable_hash(normalized_context),
        "evaluation_policy": dict(SEMANTIC_FITNESS_EVALUATION_POLICY),
        "items": items,
        "deterministic_dispositions": deterministic_dispositions,
        "model_review_projection": projection,
        "reconciliation": {
            "source_phrase_count": len(items),
            "deterministic_item_count": len(deterministic_dispositions),
            "model_review_item_count": len(model_items),
            "reconciled_item_count": len(deterministic_dispositions) + len(model_items),
        },
    }


def build_semantic_fitness_candidate(
    intake: dict[str, Any],
    producer_run_id: str,
    task_context: Any,
) -> dict[str, Any]:
    """Build the immutable phrase inventory the primary selector must judge."""
    intake_validation = validate_normalized_intake(intake)
    if intake_validation["status"] != "pass":
        raise ValueError(
            "semantic_fitness_candidate_blocked:"
            + ",".join(intake_validation["blockers"])
        )
    if not _nonempty_text(producer_run_id):
        raise ValueError("semantic_fitness_producer_run_id_required")
    _, context_blockers = _semantic_fitness_task_context(intake, task_context)
    if context_blockers:
        raise ValueError(
            "semantic_fitness_task_context_blocked:"
            + ",".join(context_blockers)
        )
    candidate = _semantic_fitness_candidate_payload(
        intake,
        producer_run_id.strip(),
        task_context,
    )
    candidate["candidate_sha256"] = stable_hash(candidate)
    return candidate


def validate_semantic_fitness_model_review(
    candidate: Any,
    model_review: Any,
) -> dict[str, Any]:
    """Validate the owner's primary selection against the unresolved shortlist."""

    blockers: list[str] = []
    try:
        projection = semantic_fitness_model_projection(candidate)
    except (TypeError, ValueError) as exc:
        projection = {}
        blockers.append(str(exc))
    if not isinstance(candidate, dict):
        candidate = {}
    if not isinstance(model_review, dict):
        model_review = {}
        blockers.append("semantic_fitness_model_review_object_required")
    if model_review.get("schema_version") != 1:
        blockers.append("semantic_fitness_model_review_schema_version_invalid")
    if model_review.get("artifact_type") != "semantic_fitness_model_review":
        blockers.append("semantic_fitness_model_review_artifact_type_required")
    if model_review.get("model_review_projection_sha256") != projection.get(
        "projection_sha256"
    ):
        blockers.append("semantic_fitness_model_review_projection_hash_mismatch")
    reviewer_run_id = model_review.get("reviewer_run_id")
    if not _nonempty_text(reviewer_run_id):
        blockers.append("semantic_fitness_primary_reviewer_run_id_required")
    elif reviewer_run_id != candidate.get("producer_run_id"):
        blockers.append("semantic_fitness_primary_reviewer_not_producer")
    if not _nonempty_text(model_review.get("reviewer_identity")):
        blockers.append("semantic_fitness_primary_reviewer_identity_required")
    if model_review.get("independent") is not False:
        blockers.append("semantic_fitness_primary_review_must_not_be_independent")

    projected_rows = [
        row for row in projection.get("items", []) if isinstance(row, dict)
    ]
    projected_by_id = {str(row.get("item_id", "")): row for row in projected_rows}
    decisions = model_review.get("items")
    if not isinstance(decisions, list):
        decisions = []
        blockers.append("semantic_fitness_model_review_items_required")
    decision_ids = [
        str(row.get("item_id", "")) for row in decisions if isinstance(row, dict)
    ]
    if len(decision_ids) != len(decisions) or _duplicates(decision_ids):
        blockers.append("semantic_fitness_model_review_item_ids_invalid")
    if set(decision_ids) != set(projected_by_id):
        blockers.append("semantic_fitness_model_review_shortlist_binding_incomplete")

    rationale_rows: dict[
        tuple[str, str],
        list[tuple[str, tuple[str, ...]]],
    ] = {}
    note_rows: dict[str, list[tuple[str, tuple[str, ...]]]] = {}
    note_template_rows: dict[
        tuple[str, str],
        list[tuple[str, tuple[str, ...]]],
    ] = {}
    note_fragment_rows: dict[
        tuple[str, str],
        list[tuple[str, tuple[str, ...]]],
    ] = {}
    sequence_marker_item_ids: list[str] = []
    identity_marker_item_ids: list[str] = []
    synthetic_marker_item_ids: list[str] = []
    missing_reference_item_ids: list[str] = []
    verdict_counts = {verdict: 0 for verdict in sorted(SEMANTIC_FITNESS_VERDICTS)}
    for index, row in enumerate(decisions, start=1):
        if not isinstance(row, dict):
            blockers.append(f"semantic_fitness_model_review_item_invalid:{index}")
            continue
        item_id = str(row.get("item_id", ""))
        source = projected_by_id.get(item_id)
        if source is None:
            blockers.append(f"semantic_fitness_model_review_unknown_item:{item_id}")
            continue
        if row.get("text") != source.get("text"):
            blockers.append(f"semantic_fitness_model_review_text_mismatch:{item_id}")
        if row.get("item_type") != source.get("item_type"):
            blockers.append(f"semantic_fitness_model_review_type_mismatch:{item_id}")
        verdict = row.get("verdict")
        if verdict not in SEMANTIC_FITNESS_VERDICTS:
            blockers.append(f"semantic_fitness_model_review_verdict_invalid:{item_id}")
            continue
        verdict_counts[verdict] += 1
        reason_codes = row.get("reason_codes")
        if (
            not isinstance(reason_codes, list)
            or not reason_codes
            or any(not isinstance(code, str) for code in reason_codes)
            or len(reason_codes) != len(set(reason_codes))
        ):
            blockers.append(f"semantic_fitness_model_reason_codes_required:{item_id}")
            reason_codes = []
        if set(reason_codes) - SEMANTIC_FITNESS_REASON_CODES_BY_VERDICT[verdict]:
            blockers.append(f"semantic_fitness_model_reason_code_invalid:{item_id}")
        if set(reason_codes) & FORBIDDEN_SURFACE_FORM_REASON_CODES:
            blockers.append(f"semantic_fitness_model_surface_reason_forbidden:{item_id}")
        semantic_concept = row.get("semantic_concept")
        if verdict == "KEEP" and not _nonempty_text(semantic_concept):
            blockers.append(f"semantic_fitness_model_concept_required:{item_id}")
        if verdict == "REJECT" and _nonempty_text(semantic_concept):
            blockers.append(f"semantic_fitness_model_rejected_concept_present:{item_id}")
        note = row.get("reviewer_note")
        if not _nonempty_text(note):
            blockers.append(f"semantic_fitness_model_reviewer_note_required:{item_id}")
        elif any(
            marker in str(note).lower()
            for marker in FORBIDDEN_SURFACE_FORM_NOTE_PATTERNS
        ):
            blockers.append(f"semantic_fitness_model_surface_note_forbidden:{item_id}")
        if _nonempty_text(note) and SEMANTIC_FITNESS_SEQUENCE_MARKER_PATTERN.search(
            str(note)
        ):
            sequence_marker_item_ids.append(item_id)
        if (
            _nonempty_text(note)
            and item_id
            and item_id.lower() in str(note).lower()
        ):
            identity_marker_item_ids.append(item_id)
        if _nonempty_text(note):
            if (
                SEMANTIC_FITNESS_SYNTHETIC_UNIQUENESS_PATTERN.search(str(note))
                or SEMANTIC_FITNESS_HEX_MARKER_PATTERN.search(str(note))
            ):
                synthetic_marker_item_ids.append(item_id)
            if not _semantic_fitness_note_references_item(
                note,
                source.get("text"),
                semantic_concept,
            ):
                missing_reference_item_ids.append(item_id)
            source_key = _semantic_equivalence_key(source.get("text"))
            note_template_rows.setdefault((
                str(verdict),
                _semantic_fitness_note_template(
                    note,
                    source.get("text"),
                    semantic_concept,
                    item_id,
                ),
            ), []).append((
                item_id,
                source_key,
            ))
            for fragment in _semantic_fitness_note_fragments(
                note,
                source.get("text"),
                semantic_concept,
                item_id,
            ):
                note_fragment_rows.setdefault((
                    str(verdict),
                    fragment,
                ), []).append((item_id, source_key))
        if verdict == "KEEP" and _nonempty_text(semantic_concept) and _nonempty_text(note):
            source_key = _semantic_equivalence_key(source.get("text"))
            rationale_rows.setdefault((
                _normalize_semantic_phrase(semantic_concept),
                _normalize_semantic_phrase(note),
            ), []).append((item_id, source_key))
            note_rows.setdefault(
                _normalize_semantic_phrase(note),
                [],
            ).append((item_id, source_key))

    blockers.extend(_semantic_review_method_blockers(
        verdict_counts=verdict_counts,
        missing_reference_item_ids=missing_reference_item_ids,
        note_template_rows=note_template_rows,
        note_fragment_rows=note_fragment_rows,
        sequence_marker_item_ids=sequence_marker_item_ids,
        identity_marker_item_ids=identity_marker_item_ids,
        synthetic_marker_item_ids=synthetic_marker_item_ids,
        prefix="semantic_fitness_primary_method",
    ))

    expected_summary = {
        "total": len(projected_rows),
        "KEEP": verdict_counts["KEEP"],
        "REVIEW": verdict_counts["REVIEW"],
        "REJECT": verdict_counts["REJECT"],
    }
    if model_review.get("summary") != expected_summary:
        blockers.append("semantic_fitness_model_review_summary_mismatch")
    claimed_hash = model_review.get("model_review_sha256")
    if not isinstance(claimed_hash, str) or len(claimed_hash) != 64:
        blockers.append("semantic_fitness_model_review_hash_invalid")
    elif stable_hash(_without_hash(model_review, "model_review_sha256")) != claimed_hash:
        blockers.append("semantic_fitness_model_review_hash_mismatch")
    result = {
        "artifact_type": "semantic_fitness_primary_review_validation",
        "status": "pass" if not blockers else "fail",
        "model_review_projection_sha256": projection.get("projection_sha256"),
        "primary_reviewer_run_id": model_review.get("reviewer_run_id"),
        "primary_reviewer_identity": model_review.get("reviewer_identity"),
        "reviewed_item_count": len(set(decision_ids) & set(projected_by_id)),
        "summary": expected_summary,
        "blockers": sorted(set(blockers)),
    }
    result["validation_sha256"] = stable_hash(result)
    return result


def build_semantic_fitness_model_review_from_draft(
    candidate: dict[str, Any],
    draft: Any,
    *,
    reviewer_identity: str = "primary_semantic_owner",
) -> dict[str, Any]:
    """Seal model decisions with runtime-owned identity and source fields."""

    projection = semantic_fitness_model_projection(candidate)
    rows = draft.get("items") if isinstance(draft, dict) else draft
    if not isinstance(rows, list):
        raise ValueError("semantic_fitness_primary_draft_items_required")
    supplied: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ValueError(
                f"semantic_fitness_primary_draft_item_object_required:{index}"
            )
        item_id = str(row.get("item_id", "")).strip()
        if not item_id:
            raise ValueError(
                f"semantic_fitness_primary_draft_item_id_required:{index}"
            )
        if item_id in supplied:
            raise ValueError(
                f"semantic_fitness_primary_draft_item_duplicate:{item_id}"
            )
        supplied[item_id] = row

    projected_rows = [
        row for row in projection.get("items", []) if isinstance(row, dict)
    ]
    projected_ids = [str(row.get("item_id", "")) for row in projected_rows]
    if set(supplied) != set(projected_ids):
        raise ValueError("semantic_fitness_primary_draft_binding_incomplete")
    decisions: list[dict[str, Any]] = []
    for source in projected_rows:
        item_id = str(source.get("item_id", ""))
        supplied_row = supplied[item_id]
        verdict = str(supplied_row.get("verdict", "")).strip().upper()
        reason_codes = _normalized_semantic_fitness_reason_codes(
            verdict,
            supplied_row.get("reason_codes"),
        )
        semantic_concept = supplied_row.get("semantic_concept")
        if verdict == "REJECT":
            semantic_concept = None
        reviewer_note = supplied_row.get("reviewer_note")
        decisions.append({
            "item_id": item_id,
            "text": source.get("text"),
            "item_type": source.get("item_type"),
            "verdict": verdict,
            "reason_codes": reason_codes,
            "semantic_concept": semantic_concept,
            "reviewer_note": reviewer_note,
        })
    counts = Counter(row.get("verdict") for row in decisions)
    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_model_review",
        "model_review_projection_sha256": projection.get("projection_sha256"),
        "reviewer_run_id": candidate.get("producer_run_id"),
        "reviewer_identity": reviewer_identity,
        "independent": False,
        "items": decisions,
        "summary": {
            "total": len(decisions),
            "KEEP": counts["KEEP"],
            "REVIEW": counts["REVIEW"],
            "REJECT": counts["REJECT"],
        },
    }
    payload["model_review_sha256"] = stable_hash(payload)
    validation = validate_semantic_fitness_model_review(candidate, payload)
    if validation["status"] != "pass":
        raise ValueError(
            "semantic_fitness_primary_draft_invalid:"
            + ",".join(validation["blockers"])
        )
    return payload


def semantic_fitness_independent_review_gate(
    primary_items: Any,
) -> dict[str, Any]:
    """Open a second pass only for genuinely unresolved primary decisions."""

    if not isinstance(primary_items, list) or any(
        not isinstance(row, dict) for row in primary_items
    ):
        raise TypeError("semantic_fitness_primary_items_array_required")
    total_phrase_count = len(primary_items)
    rejected_phrase_count = sum(
        row.get("primary_verdict", row.get("verdict")) == "REJECT"
        for row in primary_items
    )
    disputed_phrase_count = sum(
        row.get("primary_verdict", row.get("verdict")) == "REVIEW"
        for row in primary_items
    )
    non_keep_phrase_count = rejected_phrase_count + disputed_phrase_count
    independent_review_required = disputed_phrase_count > 0
    return {
        "total_phrase_count": total_phrase_count,
        "rejected_phrase_count": rejected_phrase_count,
        "disputed_phrase_count": disputed_phrase_count,
        "non_keep_phrase_count": non_keep_phrase_count,
        "non_keep_ratio": (
            non_keep_phrase_count / total_phrase_count
            if total_phrase_count
            else 0.0
        ),
        "reviewed_phrase_count": disputed_phrase_count,
        "frozen_reject_phrase_count": rejected_phrase_count,
        "threshold": SEMANTIC_FITNESS_INDEPENDENT_REVIEW_THRESHOLD,
        "comparison": "disputed_phrase_count_strictly_greater_than_zero",
        "independent_review_required": independent_review_required,
    }


def _resolved_primary_semantic_fitness_items(
    candidate: dict[str, Any],
    primary_review: dict[str, Any],
) -> list[dict[str, Any]]:
    validation = validate_semantic_fitness_model_review(candidate, primary_review)
    if validation["status"] != "pass":
        raise ValueError(
            "semantic_fitness_primary_review_blocked:"
            + ",".join(validation["blockers"])
        )
    source_rows = [
        row for row in candidate.get("items", []) if isinstance(row, dict)
    ]
    primary_by_id = {
        str(row.get("item_id", "")): row
        for row in primary_review.get("items", [])
        if isinstance(row, dict)
    }
    deterministic_by_id = {
        str(row.get("item_id", "")): row
        for row in candidate.get("deterministic_dispositions", [])
        if isinstance(row, dict)
    }
    merged_by_id: dict[str, dict[str, Any]] = {}
    merged: list[dict[str, Any]] = []
    for source in source_rows:
        item_id = str(source.get("item_id", ""))
        if item_id in primary_by_id:
            decision = primary_by_id[item_id]
            resolved = {
                key: decision.get(key)
                for key in (
                    "item_id",
                    "text",
                    "item_type",
                    "verdict",
                    "reason_codes",
                    "semantic_concept",
                    "reviewer_note",
                )
            }
        else:
            disposition = deterministic_by_id.get(item_id, {})
            action = disposition.get("action")
            if action == "REJECT":
                resolved = {
                    "item_id": item_id,
                    "text": source.get("text", ""),
                    "item_type": source.get("item_type"),
                    "verdict": "REJECT",
                    "reason_codes": list(disposition.get("reason_codes", [])),
                    "semantic_concept": None,
                    "reviewer_note": (
                        "Closed deterministically during primary selection as "
                        "explicit noise or service metadata."
                    ),
                }
            elif action == "DUPLICATE_OF":
                canonical_id = str(disposition.get("canonical_item_id", ""))
                canonical = merged_by_id.get(canonical_id)
                if canonical is None:
                    raise ValueError(
                        f"semantic_fitness_duplicate_canonical_missing:{item_id}"
                    )
                resolved = {
                    "item_id": item_id,
                    "text": source.get("text", ""),
                    "item_type": source.get("item_type"),
                    "verdict": canonical.get("verdict"),
                    "reason_codes": list(canonical.get("reason_codes", [])),
                    "semantic_concept": canonical.get("semantic_concept"),
                    "reviewer_note": (
                        "Inherited the primary selection from the deterministically "
                        f"equivalent source phrase {canonical_id}."
                    ),
                }
            else:
                raise ValueError(f"semantic_fitness_item_not_reconciled:{item_id}")
        resolved["primary_verdict"] = resolved.get("verdict")
        resolved["independent_reviewed"] = False
        merged.append(resolved)
        merged_by_id[item_id] = resolved
    return merged


def semantic_fitness_independent_review_projection(
    candidate: dict[str, Any],
    primary_review: dict[str, Any],
) -> dict[str, Any]:
    """Build the independent shortlist from REVIEW rows without reopening rejects."""

    primary_items = _resolved_primary_semantic_fitness_items(
        candidate,
        primary_review,
    )
    duplicate_ids = {
        str(row.get("item_id", ""))
        for row in candidate.get("deterministic_dispositions", [])
        if isinstance(row, dict) and row.get("action") == "DUPLICATE_OF"
    }
    independent_primary_items = [
        row
        for row in primary_items
        if str(row.get("item_id", "")) not in duplicate_ids
    ]
    gate = semantic_fitness_independent_review_gate(independent_primary_items)
    if not gate["independent_review_required"]:
        raise ValueError("semantic_fitness_independent_review_not_required")
    projection_items = [
        {
            "item_id": row.get("item_id"),
            "text": row.get("text"),
            "item_type": row.get("item_type"),
            "primary_verdict": row.get("primary_verdict"),
            "primary_reason_codes": list(row.get("reason_codes", [])),
            "primary_semantic_concept": row.get("semantic_concept"),
            "primary_reviewer_note": row.get("reviewer_note"),
        }
        for row in independent_primary_items
        if row.get("primary_verdict") == "REVIEW"
    ]
    primary_projection = semantic_fitness_model_projection(candidate)
    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_independent_review_projection",
        "source_intake_sha256": candidate.get("source_intake_sha256"),
        "producer_run_id": candidate.get("producer_run_id"),
        "candidate_sha256": candidate.get("candidate_sha256"),
        "task_context": primary_projection.get("task_context"),
        "task_context_sha256": primary_projection.get("task_context_sha256"),
        "bound_task_context_sha256": candidate.get("task_context_sha256"),
        "primary_reviewer_run_id": primary_review.get("reviewer_run_id"),
        "primary_reviewer_identity": primary_review.get("reviewer_identity"),
        "primary_review_sha256": primary_review.get("model_review_sha256"),
        "independent_review_gate": gate,
        "frozen_primary_summary": {
            "total": len(primary_items),
            "KEEP": sum(
                row.get("primary_verdict") == "KEEP" for row in primary_items
            ),
            "REJECT": sum(
                row.get("primary_verdict") == "REJECT" for row in primary_items
            ),
            "REVIEW": len(projection_items),
        },
        "frozen_scope": "primary_keep_and_reject_rows_not_reopened",
        "items": projection_items,
        "item_count": len(projection_items),
    }
    payload["projection_sha256"] = stable_hash(payload)
    return payload


def build_semantic_fitness_review_gate(
    candidate: dict[str, Any],
    primary_review: dict[str, Any],
) -> dict[str, Any]:
    """Return a compact branch receipt; projection rows use a separate command."""

    primary_items = _resolved_primary_semantic_fitness_items(
        candidate,
        primary_review,
    )
    duplicate_ids = {
        str(row.get("item_id", ""))
        for row in candidate.get("deterministic_dispositions", [])
        if isinstance(row, dict) and row.get("action") == "DUPLICATE_OF"
    }
    gate = semantic_fitness_independent_review_gate([
        row
        for row in primary_items
        if str(row.get("item_id", "")) not in duplicate_ids
    ])
    projection = (
        semantic_fitness_independent_review_projection(candidate, primary_review)
        if gate["independent_review_required"]
        else None
    )
    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_independent_review_gate",
        "candidate_sha256": candidate.get("candidate_sha256"),
        "primary_review_sha256": primary_review.get("model_review_sha256"),
        "total_phrase_count": gate["total_phrase_count"],
        "non_keep_phrase_count": gate["non_keep_phrase_count"],
        "non_keep_ratio": gate["non_keep_ratio"],
        "threshold": gate["threshold"],
        "comparison": gate["comparison"],
        "integer_rule": "disputed_phrase_count > 0",
        "independent_review_required": gate["independent_review_required"],
        "independent_review_gate": gate,
        "independent_review_projection_sha256": (
            projection.get("projection_sha256")
            if projection is not None
            else None
        ),
        "next_command": (
            "semantic-fitness-independent-project"
            if gate["independent_review_required"]
            else None
        ),
    }
    return payload


def validate_semantic_fitness_independent_review(
    candidate: dict[str, Any],
    primary_review: dict[str, Any],
    independent_review: Any,
) -> dict[str, Any]:
    """Validate the focused adjudication of primary REVIEW rows."""

    blockers: list[str] = []
    try:
        projection = semantic_fitness_independent_review_projection(
            candidate,
            primary_review,
        )
    except (TypeError, ValueError) as exc:
        projection = {}
        blockers.append(str(exc))
    gate = projection.get("independent_review_gate", {})
    if gate.get("independent_review_required") is not True:
        blockers.append("semantic_fitness_independent_review_not_required")
    if not isinstance(independent_review, dict):
        independent_review = {}
        blockers.append("semantic_fitness_independent_review_object_required")
    if independent_review.get("schema_version") != 1:
        blockers.append("semantic_fitness_independent_review_schema_invalid")
    if (
        independent_review.get("artifact_type")
        != "semantic_fitness_independent_review"
    ):
        blockers.append("semantic_fitness_independent_review_type_invalid")
    if independent_review.get("independent_review_projection_sha256") != projection.get(
        "projection_sha256"
    ):
        blockers.append("semantic_fitness_independent_projection_hash_mismatch")
    reviewer_run_id = independent_review.get("reviewer_run_id")
    if not _nonempty_text(reviewer_run_id):
        blockers.append("semantic_fitness_independent_reviewer_run_id_required")
    elif reviewer_run_id in {
        candidate.get("producer_run_id"),
        primary_review.get("reviewer_run_id"),
    }:
        blockers.append("semantic_fitness_independent_reviewer_identity_conflict")
    if not _nonempty_text(independent_review.get("reviewer_identity")):
        blockers.append("semantic_fitness_independent_reviewer_identity_required")
    if independent_review.get("independent") is not True:
        blockers.append("semantic_fitness_independent_review_attestation_required")

    projected_rows = [
        row for row in projection.get("items", []) if isinstance(row, dict)
    ]
    projected_by_id = {str(row.get("item_id", "")): row for row in projected_rows}
    decisions = independent_review.get("items")
    if not isinstance(decisions, list):
        decisions = []
        blockers.append("semantic_fitness_independent_review_items_required")
    decision_ids = [
        str(row.get("item_id", "")) for row in decisions if isinstance(row, dict)
    ]
    if len(decision_ids) != len(decisions) or _duplicates(decision_ids):
        blockers.append("semantic_fitness_independent_review_item_ids_invalid")
    if set(decision_ids) != set(projected_by_id):
        blockers.append("semantic_fitness_independent_review_binding_incomplete")

    verdict_counts = {verdict: 0 for verdict in sorted(SEMANTIC_FITNESS_VERDICTS)}
    note_template_rows: dict[
        tuple[str, str],
        list[tuple[str, tuple[str, ...]]],
    ] = {}
    note_fragment_rows: dict[
        tuple[str, str],
        list[tuple[str, tuple[str, ...]]],
    ] = {}
    sequence_marker_item_ids: list[str] = []
    identity_marker_item_ids: list[str] = []
    synthetic_marker_item_ids: list[str] = []
    missing_reference_item_ids: list[str] = []
    for index, row in enumerate(decisions, start=1):
        if not isinstance(row, dict):
            blockers.append(f"semantic_fitness_independent_item_invalid:{index}")
            continue
        item_id = str(row.get("item_id", ""))
        source = projected_by_id.get(item_id)
        if source is None:
            blockers.append(f"semantic_fitness_independent_unknown_item:{item_id}")
            continue
        for field in ("text", "item_type", "primary_verdict"):
            if row.get(field) != source.get(field):
                blockers.append(
                    f"semantic_fitness_independent_{field}_mismatch:{item_id}"
                )
        verdict = row.get("verdict")
        if verdict not in SEMANTIC_FITNESS_VERDICTS:
            blockers.append(f"semantic_fitness_independent_verdict_invalid:{item_id}")
            continue
        verdict_counts[verdict] += 1
        reason_codes = row.get("reason_codes")
        if (
            not isinstance(reason_codes, list)
            or not reason_codes
            or any(not isinstance(code, str) for code in reason_codes)
            or len(reason_codes) != len(set(reason_codes))
        ):
            blockers.append(f"semantic_fitness_independent_reason_codes_required:{item_id}")
            reason_codes = []
        if set(reason_codes) - SEMANTIC_FITNESS_REASON_CODES_BY_VERDICT[verdict]:
            blockers.append(f"semantic_fitness_independent_reason_code_invalid:{item_id}")
        if set(reason_codes) & FORBIDDEN_SURFACE_FORM_REASON_CODES:
            blockers.append(f"semantic_fitness_independent_surface_reason_forbidden:{item_id}")
        semantic_concept = row.get("semantic_concept")
        if verdict == "KEEP" and not _nonempty_text(semantic_concept):
            blockers.append(f"semantic_fitness_independent_concept_required:{item_id}")
        if verdict == "REJECT" and _nonempty_text(semantic_concept):
            blockers.append(f"semantic_fitness_independent_rejected_concept_present:{item_id}")
        if not _nonempty_text(row.get("reviewer_note")):
            blockers.append(f"semantic_fitness_independent_note_required:{item_id}")
        else:
            note = str(row.get("reviewer_note"))
            if SEMANTIC_FITNESS_SEQUENCE_MARKER_PATTERN.search(
                note
            ):
                sequence_marker_item_ids.append(item_id)
            if item_id and item_id.lower() in note.lower():
                identity_marker_item_ids.append(item_id)
            if (
                SEMANTIC_FITNESS_SYNTHETIC_UNIQUENESS_PATTERN.search(note)
                or SEMANTIC_FITNESS_HEX_MARKER_PATTERN.search(note)
            ):
                synthetic_marker_item_ids.append(item_id)
            if not _semantic_fitness_note_references_item(
                note,
                source.get("text"),
                semantic_concept,
            ):
                missing_reference_item_ids.append(item_id)
            source_key = _semantic_equivalence_key(source.get("text"))
            note_template_rows.setdefault((
                str(verdict),
                _semantic_fitness_note_template(
                    note,
                    source.get("text"),
                    semantic_concept,
                    item_id,
                ),
            ), []).append((
                item_id,
                source_key,
            ))
            for fragment in _semantic_fitness_note_fragments(
                note,
                source.get("text"),
                semantic_concept,
                item_id,
            ):
                note_fragment_rows.setdefault((
                    str(verdict),
                    fragment,
                ), []).append((item_id, source_key))
        if (
            "empty_or_symbol_only"
            in deterministic_semantic_fitness_reason_codes(source.get("text"))
            and verdict != "REJECT"
        ):
            blockers.append(f"semantic_fitness_empty_phrase_must_remain_rejected:{item_id}")

    blockers.extend(_semantic_review_method_blockers(
        verdict_counts=verdict_counts,
        missing_reference_item_ids=missing_reference_item_ids,
        note_template_rows=note_template_rows,
        note_fragment_rows=note_fragment_rows,
        sequence_marker_item_ids=sequence_marker_item_ids,
        identity_marker_item_ids=identity_marker_item_ids,
        synthetic_marker_item_ids=synthetic_marker_item_ids,
        prefix="semantic_fitness_independent_method",
    ))

    expected_summary = {
        "total": len(projected_rows),
        "KEEP": verdict_counts["KEEP"],
        "REVIEW": verdict_counts["REVIEW"],
        "REJECT": verdict_counts["REJECT"],
    }
    if independent_review.get("summary") != expected_summary:
        blockers.append("semantic_fitness_independent_review_summary_mismatch")
    claimed_hash = independent_review.get("independent_review_sha256")
    if not isinstance(claimed_hash, str) or len(claimed_hash) != 64:
        blockers.append("semantic_fitness_independent_review_hash_invalid")
    elif stable_hash(
        _without_hash(independent_review, "independent_review_sha256")
    ) != claimed_hash:
        blockers.append("semantic_fitness_independent_review_hash_mismatch")
    result = {
        "artifact_type": "semantic_fitness_independent_review_validation",
        "status": "pass" if not blockers else "fail",
        "projection_sha256": projection.get("projection_sha256"),
        "independent_review_gate": gate,
        "reviewed_item_count": len(set(decision_ids) & set(projected_by_id)),
        "summary": expected_summary,
        "blockers": sorted(set(blockers)),
    }
    result["validation_sha256"] = stable_hash(result)
    return result


def build_semantic_fitness_independent_review_from_draft(
    candidate: dict[str, Any],
    primary_review: dict[str, Any],
    draft: Any,
    *,
    reviewer_run_id: str,
    reviewer_identity: str = "independent_semantic_reviewer",
) -> dict[str, Any]:
    """Seal threshold-triggered independent decisions against their projection."""

    projection = semantic_fitness_independent_review_projection(
        candidate,
        primary_review,
    )
    rows = draft.get("items") if isinstance(draft, dict) else draft
    if not isinstance(rows, list):
        raise ValueError("semantic_fitness_independent_draft_items_required")
    supplied: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise ValueError(
                "semantic_fitness_independent_draft_item_object_required:"
                f"{index}"
            )
        item_id = str(row.get("item_id", "")).strip()
        if not item_id:
            raise ValueError(
                "semantic_fitness_independent_draft_item_id_required:"
                f"{index}"
            )
        if item_id in supplied:
            raise ValueError(
                f"semantic_fitness_independent_draft_item_duplicate:{item_id}"
            )
        supplied[item_id] = row

    projected_rows = [
        row for row in projection.get("items", []) if isinstance(row, dict)
    ]
    projected_ids = [str(row.get("item_id", "")) for row in projected_rows]
    if set(supplied) != set(projected_ids):
        raise ValueError("semantic_fitness_independent_draft_binding_incomplete")
    decisions: list[dict[str, Any]] = []
    for source in projected_rows:
        item_id = str(source.get("item_id", ""))
        supplied_row = supplied[item_id]
        verdict = str(supplied_row.get("verdict", "")).strip().upper()
        reason_codes = _normalized_semantic_fitness_reason_codes(
            verdict,
            supplied_row.get("reason_codes"),
        )
        semantic_concept = supplied_row.get("semantic_concept")
        if verdict == "REJECT":
            semantic_concept = None
        reviewer_note = supplied_row.get("reviewer_note")
        decisions.append({
            "item_id": item_id,
            "text": source.get("text"),
            "item_type": source.get("item_type"),
            "primary_verdict": source.get("primary_verdict"),
            "verdict": verdict,
            "reason_codes": reason_codes,
            "semantic_concept": semantic_concept,
            "reviewer_note": reviewer_note,
        })
    counts = Counter(row.get("verdict") for row in decisions)
    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_independent_review",
        "independent_review_projection_sha256": projection.get(
            "projection_sha256"
        ),
        "reviewer_run_id": reviewer_run_id,
        "reviewer_identity": reviewer_identity,
        "independent": True,
        "items": decisions,
        "summary": {
            "total": len(decisions),
            "KEEP": counts["KEEP"],
            "REVIEW": counts["REVIEW"],
            "REJECT": counts["REJECT"],
        },
    }
    payload["independent_review_sha256"] = stable_hash(payload)
    validation = validate_semantic_fitness_independent_review(
        candidate,
        primary_review,
        payload,
    )
    if validation["status"] != "pass":
        raise ValueError(
            "semantic_fitness_independent_draft_invalid:"
            + ",".join(validation["blockers"])
        )
    return payload


def build_resolved_semantic_fitness_review(
    candidate: dict[str, Any],
    primary_review: dict[str, Any],
    independent_review: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve primary selection and the optional threshold-triggered review."""

    primary_items = _resolved_primary_semantic_fitness_items(
        candidate,
        primary_review,
    )
    duplicate_to_canonical = {
        str(row.get("item_id", "")): str(row.get("canonical_item_id", ""))
        for row in candidate.get("deterministic_dispositions", [])
        if isinstance(row, dict) and row.get("action") == "DUPLICATE_OF"
    }
    gate = semantic_fitness_independent_review_gate([
        row
        for row in primary_items
        if str(row.get("item_id", "")) not in duplicate_to_canonical
    ])
    independent_by_id: dict[str, dict[str, Any]] = {}
    if gate["independent_review_required"]:
        if independent_review is None:
            raise ValueError("semantic_fitness_independent_review_required")
        validation = validate_semantic_fitness_independent_review(
            candidate,
            primary_review,
            independent_review,
        )
        if validation["status"] != "pass":
            raise ValueError(
                "semantic_fitness_independent_review_blocked:"
                + ",".join(validation["blockers"])
            )
        independent_by_id = {
            str(row.get("item_id", "")): row
            for row in independent_review.get("items", [])
            if isinstance(row, dict)
        }
    elif independent_review is not None:
        raise ValueError("semantic_fitness_independent_review_not_required")

    resolved_items: list[dict[str, Any]] = []
    resolved_by_id: dict[str, dict[str, Any]] = {}
    for primary_row in primary_items:
        item_id = str(primary_row.get("item_id", ""))
        canonical_id = duplicate_to_canonical.get(item_id)
        if canonical_id:
            canonical = resolved_by_id.get(canonical_id)
            if canonical is None:
                raise ValueError(
                    f"semantic_fitness_duplicate_canonical_missing:{item_id}"
                )
            inherited = {
                **canonical,
                "item_id": item_id,
                "text": primary_row.get("text"),
                "item_type": primary_row.get("item_type"),
                "reviewer_note": (
                    "Inherited the final semantic verdict from the "
                    f"deterministically equivalent source phrase {canonical_id}."
                ),
                "inherited_from_item_id": canonical_id,
            }
            resolved_items.append(inherited)
            resolved_by_id[item_id] = inherited
            continue
        independent_row = independent_by_id.get(item_id)
        if independent_row is None:
            resolved = dict(primary_row)
            resolved_items.append(resolved)
            resolved_by_id[item_id] = resolved
            continue
        resolved = {
            "item_id": item_id,
            "text": primary_row.get("text"),
            "item_type": primary_row.get("item_type"),
            "primary_verdict": primary_row.get("primary_verdict"),
            "verdict": independent_row.get("verdict"),
            "reason_codes": list(independent_row.get("reason_codes", [])),
            "semantic_concept": independent_row.get("semantic_concept"),
            "reviewer_note": independent_row.get("reviewer_note"),
            "independent_reviewed": True,
        }
        resolved_items.append(resolved)
        resolved_by_id[item_id] = resolved

    counts = Counter(row.get("verdict") for row in resolved_items)
    completed = gate["independent_review_required"]
    payload = {
        "schema_version": 2,
        "artifact_type": "semantic_fitness_review",
        "source_intake_sha256": candidate.get("source_intake_sha256"),
        "producer_run_id": candidate.get("producer_run_id"),
        "primary_reviewer_run_id": primary_review.get("reviewer_run_id"),
        "primary_reviewer_identity": primary_review.get("reviewer_identity"),
        "primary_independent": False,
        "primary_review_sha256": primary_review.get("model_review_sha256"),
        "primary_selection": dict(primary_review),
        "independent_review_gate": gate,
        "independent_review_status": "completed" if completed else "not_required",
        "independent_reviewer_run_id": (
            independent_review.get("reviewer_run_id") if completed else None
        ),
        "independent_reviewer_identity": (
            independent_review.get("reviewer_identity") if completed else None
        ),
        "independent_review_sha256": (
            independent_review.get("independent_review_sha256") if completed else None
        ),
        "independent_review": dict(independent_review) if completed else None,
        "candidate_sha256": candidate.get("candidate_sha256"),
        "task_context_sha256": candidate.get("task_context_sha256"),
        "evaluation_policy_version": 3,
        "items": resolved_items,
        "summary": {
            "total": len(resolved_items),
            "KEEP": counts["KEEP"],
            "REVIEW": counts["REVIEW"],
            "REJECT": counts["REJECT"],
        },
    }
    payload["review_sha256"] = stable_hash(payload)
    return payload


def validate_semantic_fitness_review(
    intake: dict[str, Any],
    producer_run_id: Any,
    review: Any,
    task_context: Any,
) -> dict[str, Any]:
    """Validate primary selection plus conditional independent adjudication."""
    blockers = list(validate_normalized_intake(intake)["blockers"])
    normalized_producer_run_id = (
        producer_run_id.strip() if isinstance(producer_run_id, str) else ""
    )
    if not normalized_producer_run_id:
        blockers.append("semantic_fitness_producer_run_id_required")
    normalized_context, context_blockers = _semantic_fitness_task_context(
        intake,
        task_context,
    )
    blockers.extend(context_blockers)
    candidate = _semantic_fitness_candidate_payload(
        intake,
        normalized_producer_run_id,
        normalized_context,
    )
    candidate_sha256 = stable_hash(candidate)
    candidate["candidate_sha256"] = candidate_sha256
    candidate_items = candidate["items"]
    candidate_by_id = {row["item_id"]: row for row in candidate_items}
    deterministic_by_id = {
        str(row.get("item_id", "")): row
        for row in candidate.get("deterministic_dispositions", [])
        if isinstance(row, dict)
    }

    if not isinstance(review, dict):
        review = {}
        blockers.append("semantic_fitness_review_object_required")
    if review.get("schema_version") != 2:
        blockers.append("semantic_fitness_review_schema_version_invalid")
    if review.get("artifact_type") != "semantic_fitness_review":
        blockers.append("semantic_fitness_review_artifact_type_required")
    if review.get("source_intake_sha256") != intake.get("contract_sha256"):
        blockers.append("semantic_fitness_review_source_intake_hash_mismatch")
    if review.get("producer_run_id") != normalized_producer_run_id:
        blockers.append("semantic_fitness_review_producer_run_id_mismatch")
    if review.get("candidate_sha256") != candidate_sha256:
        blockers.append("semantic_fitness_review_candidate_hash_mismatch")
    if review.get("task_context_sha256") != candidate.get("task_context_sha256"):
        blockers.append("semantic_fitness_review_task_context_hash_mismatch")
    if review.get("evaluation_policy_version") != 3:
        blockers.append("semantic_fitness_review_policy_version_invalid")

    primary_selection = review.get("primary_selection")
    primary_validation = validate_semantic_fitness_model_review(
        candidate,
        primary_selection,
    )
    blockers.extend(
        f"semantic_fitness_primary_selection:{value}"
        for value in primary_validation.get("blockers", [])
    )
    if not isinstance(primary_selection, dict):
        primary_selection = {}
    embedded_independent_review = review.get("independent_review")

    primary_reviewer_run_id = review.get("primary_reviewer_run_id")
    if not _nonempty_text(primary_reviewer_run_id):
        blockers.append("semantic_fitness_primary_reviewer_run_id_required")
    elif primary_reviewer_run_id != normalized_producer_run_id:
        blockers.append("semantic_fitness_primary_reviewer_not_producer")
    if not _nonempty_text(review.get("primary_reviewer_identity")):
        blockers.append("semantic_fitness_primary_reviewer_identity_required")
    if review.get("primary_independent") is not False:
        blockers.append("semantic_fitness_primary_review_must_not_be_independent")
    primary_review_sha256 = review.get("primary_review_sha256")
    if not isinstance(primary_review_sha256, str) or len(primary_review_sha256) != 64:
        blockers.append("semantic_fitness_primary_review_hash_invalid")
    if primary_reviewer_run_id != primary_selection.get("reviewer_run_id"):
        blockers.append("semantic_fitness_primary_reviewer_binding_mismatch")
    if review.get("primary_reviewer_identity") != primary_selection.get(
        "reviewer_identity"
    ):
        blockers.append("semantic_fitness_primary_identity_binding_mismatch")
    if primary_review_sha256 != primary_selection.get("model_review_sha256"):
        blockers.append("semantic_fitness_primary_review_hash_mismatch")
    claimed_gate = review.get("independent_review_gate")
    if not isinstance(claimed_gate, dict):
        claimed_gate = {}
        blockers.append("semantic_fitness_independent_review_gate_required")
    independent_review_status = review.get("independent_review_status")
    if independent_review_status not in {"not_required", "completed"}:
        blockers.append("semantic_fitness_independent_review_status_invalid")
    independent_reviewer_run_id = review.get("independent_reviewer_run_id")
    independent_reviewer_identity = review.get("independent_reviewer_identity")
    independent_review_sha256 = review.get("independent_review_sha256")

    decisions = review.get("items")
    if not isinstance(decisions, list):
        decisions = []
        blockers.append("semantic_fitness_review_items_required")
    decision_ids = [
        str(row.get("item_id", "")) for row in decisions if isinstance(row, dict)
    ]
    if len(decision_ids) != len(decisions):
        blockers.append("semantic_fitness_review_item_invalid")
    if _duplicates(decision_ids):
        blockers.append("semantic_fitness_review_duplicate_items")
    if set(decision_ids) != set(candidate_by_id):
        blockers.append("semantic_fitness_review_binding_incomplete")

    verdict_counts = {verdict: 0 for verdict in sorted(SEMANTIC_FITNESS_VERDICTS)}
    keep_rationales: dict[
        tuple[str, str],
        list[tuple[str, tuple[str, ...]]],
    ] = {}
    keep_note_rationales: dict[
        str,
        list[tuple[str, tuple[str, ...]]],
    ] = {}
    sequence_marker_item_ids: list[str] = []
    identity_marker_item_ids: list[str] = []
    for index, row in enumerate(decisions, start=1):
        if not isinstance(row, dict):
            blockers.append(f"semantic_fitness_review_item_invalid:{index}")
            continue
        item_id = str(row.get("item_id", ""))
        source_item = candidate_by_id.get(item_id)
        if source_item is None:
            blockers.append(f"semantic_fitness_review_unknown_item:{item_id}")
            continue
        if row.get("text") != source_item.get("text"):
            blockers.append(f"semantic_fitness_review_text_mismatch:{item_id}")
        if row.get("item_type") != source_item.get("item_type"):
            blockers.append(f"semantic_fitness_review_type_mismatch:{item_id}")
        primary_verdict = row.get("primary_verdict")
        if primary_verdict not in SEMANTIC_FITNESS_VERDICTS:
            blockers.append(f"semantic_fitness_primary_verdict_invalid:{item_id}")
        independent_reviewed = row.get("independent_reviewed")
        if not isinstance(independent_reviewed, bool):
            blockers.append(f"semantic_fitness_independent_reviewed_invalid:{item_id}")
        verdict = row.get("verdict")
        if verdict not in SEMANTIC_FITNESS_VERDICTS:
            blockers.append(f"semantic_fitness_review_verdict_invalid:{item_id}")
            continue
        verdict_counts[verdict] += 1
        reason_codes = row.get("reason_codes")
        if (
            not isinstance(reason_codes, list)
            or not reason_codes
            or any(not isinstance(code, str) for code in reason_codes)
        ):
            blockers.append(f"semantic_fitness_reason_codes_required:{item_id}")
            reason_codes = []
        elif len(reason_codes) != len(set(reason_codes)):
            blockers.append(f"semantic_fitness_reason_codes_duplicate:{item_id}")
        forbidden_surface_codes = sorted(
            set(reason_codes) & FORBIDDEN_SURFACE_FORM_REASON_CODES
        )
        if forbidden_surface_codes:
            blockers.append(
                f"semantic_fitness_surface_form_reason_forbidden:{item_id}"
            )
        invalid_codes = sorted(set(reason_codes) - SEMANTIC_FITNESS_REASON_CODES)
        if invalid_codes:
            blockers.append(f"semantic_fitness_reason_code_invalid:{item_id}")
        incompatible_codes = sorted(
            set(reason_codes) - SEMANTIC_FITNESS_REASON_CODES_BY_VERDICT[verdict]
        )
        if incompatible_codes:
            blockers.append(f"semantic_fitness_reason_code_verdict_mismatch:{item_id}")

        semantic_concept = row.get("semantic_concept")
        if verdict == "KEEP" and not _nonempty_text(semantic_concept):
            blockers.append(f"semantic_fitness_semantic_concept_required:{item_id}")
        if verdict == "REJECT" and _nonempty_text(semantic_concept):
            blockers.append(f"semantic_fitness_rejected_concept_present:{item_id}")
        if not _nonempty_text(row.get("reviewer_note")):
            blockers.append(f"semantic_fitness_reviewer_note_required:{item_id}")
        reviewer_note = str(row.get("reviewer_note", "")).lower()
        if any(
            marker in reviewer_note
            for marker in FORBIDDEN_SURFACE_FORM_NOTE_PATTERNS
        ):
            blockers.append(
                f"semantic_fitness_surface_form_justification_forbidden:{item_id}"
            )
        if SEMANTIC_FITNESS_SEQUENCE_MARKER_PATTERN.search(reviewer_note):
            sequence_marker_item_ids.append(item_id)
        if item_id and item_id.lower() in reviewer_note:
            identity_marker_item_ids.append(item_id)
        if (
            verdict == "KEEP"
            and _nonempty_text(semantic_concept)
            and _nonempty_text(row.get("reviewer_note"))
            and reason_codes
        ):
            rationale_key = (
                _normalize_semantic_phrase(semantic_concept),
                _normalize_semantic_phrase(row.get("reviewer_note")),
            )
            keep_rationales.setdefault(rationale_key, []).append((
                item_id,
                _semantic_equivalence_key(source_item.get("text")),
            ))
            keep_note_rationales.setdefault(
                _normalize_semantic_phrase(row.get("reviewer_note")),
                [],
            ).append((
                item_id,
                _semantic_equivalence_key(source_item.get("text")),
            ))

        deterministic_reasons = deterministic_semantic_fitness_reason_codes(
            source_item.get("text")
        )
        if "empty_or_symbol_only" in deterministic_reasons and verdict != "REJECT":
            blockers.append(f"semantic_fitness_empty_phrase_must_remain_rejected:{item_id}")
        if deterministic_reasons and not independent_reviewed and (
            verdict != "REJECT" or not set(deterministic_reasons).issubset(reason_codes)
        ):
            blockers.append(f"semantic_fitness_deterministic_rejection_required:{item_id}")
        if verdict == "REVIEW" and independent_review_status == "completed":
            blockers.append(f"semantic_fitness_review_unresolved:{item_id}")

        deterministic = deterministic_by_id.get(item_id, {})
        if deterministic.get("action") == "REJECT" and not independent_reviewed and (
            verdict != "REJECT"
            or not set(deterministic.get("reason_codes", [])).issubset(reason_codes)
        ):
            blockers.append(
                f"semantic_fitness_deterministic_disposition_mismatch:{item_id}"
            )

    duplicate_item_ids = {
        str(row.get("item_id", ""))
        for row in candidate.get("deterministic_dispositions", [])
        if isinstance(row, dict) and row.get("action") == "DUPLICATE_OF"
    }
    try:
        embedded_primary_items = _resolved_primary_semantic_fitness_items(
            candidate,
            primary_selection,
        )
        computed_gate = semantic_fitness_independent_review_gate(
            [
                row
                for row in embedded_primary_items
                if str(row.get("item_id", "")) not in duplicate_item_ids
            ]
        )
    except (TypeError, ValueError) as exc:
        embedded_primary_items = []
        computed_gate = semantic_fitness_independent_review_gate([])
        blockers.append(f"semantic_fitness_primary_selection_unresolvable:{exc}")
    if claimed_gate != computed_gate:
        blockers.append("semantic_fitness_independent_review_gate_mismatch")
    final_rows_gate = semantic_fitness_independent_review_gate(
        [
            row
            for row in decisions
            if isinstance(row, dict)
            and str(row.get("item_id", "")) not in duplicate_item_ids
        ]
    )
    if final_rows_gate != computed_gate:
        blockers.append("semantic_fitness_primary_verdict_evidence_mismatch")
    independent_required = computed_gate["independent_review_required"]
    if independent_required:
        if independent_review_status != "completed":
            blockers.append("semantic_fitness_independent_review_required")
        independent_validation = validate_semantic_fitness_independent_review(
            candidate,
            primary_selection,
            embedded_independent_review,
        )
        blockers.extend(
            f"semantic_fitness_independent_review:{value}"
            for value in independent_validation.get("blockers", [])
        )
        if not isinstance(embedded_independent_review, dict):
            embedded_independent_review = {}
        if not _nonempty_text(independent_reviewer_run_id):
            blockers.append("semantic_fitness_independent_reviewer_run_id_required")
        elif independent_reviewer_run_id in {
            normalized_producer_run_id,
            primary_reviewer_run_id,
        }:
            blockers.append("semantic_fitness_independent_reviewer_identity_conflict")
        if not _nonempty_text(independent_reviewer_identity):
            blockers.append("semantic_fitness_independent_reviewer_identity_required")
        if (
            not isinstance(independent_review_sha256, str)
            or len(independent_review_sha256) != 64
        ):
            blockers.append("semantic_fitness_independent_review_hash_invalid")
        if independent_reviewer_run_id != embedded_independent_review.get(
            "reviewer_run_id"
        ):
            blockers.append("semantic_fitness_independent_reviewer_binding_mismatch")
        if independent_reviewer_identity != embedded_independent_review.get(
            "reviewer_identity"
        ):
            blockers.append("semantic_fitness_independent_identity_binding_mismatch")
        if independent_review_sha256 != embedded_independent_review.get(
            "independent_review_sha256"
        ):
            blockers.append("semantic_fitness_independent_review_hash_mismatch")
        for row in decisions:
            if not isinstance(row, dict):
                continue
            item_id = str(row.get("item_id", ""))
            if row.get("primary_verdict") == "REVIEW":
                if row.get("independent_reviewed") is not True:
                    blockers.append(
                        f"semantic_fitness_independent_review_missing:{item_id}"
                    )
            elif row.get("primary_verdict") in {"KEEP", "REJECT"}:
                if row.get("independent_reviewed") is not False:
                    blockers.append(
                        f"semantic_fitness_primary_terminal_reopened:{item_id}"
                    )
                if row.get("verdict") != row.get("primary_verdict"):
                    blockers.append(
                        f"semantic_fitness_primary_terminal_changed:{item_id}"
                    )
    else:
        if independent_review_status != "not_required":
            blockers.append("semantic_fitness_independent_review_forbidden")
        if embedded_independent_review is not None:
            blockers.append("semantic_fitness_unneeded_independent_review_embedded")
        if any(
            value is not None
            for value in (
                independent_reviewer_run_id,
                independent_reviewer_identity,
                independent_review_sha256,
            )
        ):
            blockers.append("semantic_fitness_unneeded_independent_review_present")
        for row in decisions:
            if not isinstance(row, dict):
                continue
            item_id = str(row.get("item_id", ""))
            if row.get("independent_reviewed") is not False:
                blockers.append(
                    f"semantic_fitness_unneeded_independent_item_review:{item_id}"
                )
            if row.get("verdict") != row.get("primary_verdict"):
                blockers.append(
                    f"semantic_fitness_primary_verdict_changed_without_review:{item_id}"
                )

    # Model prose is explanatory metadata. Relevance is owned by verdicts,
    # allowed reason codes and concept bindings; repeated note wording must not
    # spend another semantic evaluation.
    if sequence_marker_item_ids:
        blockers.append(
            "semantic_fitness_sequence_marker_forbidden:"
            f"{len(sequence_marker_item_ids)}:{min(sequence_marker_item_ids)}"
        )
    if identity_marker_item_ids:
        blockers.append(
            "semantic_fitness_identity_marker_forbidden:"
            f"{len(identity_marker_item_ids)}:{min(identity_marker_item_ids)}"
        )

    decisions_by_id = {
        str(row.get("item_id", "")): row
        for row in decisions
        if isinstance(row, dict)
    }
    for item_id, deterministic in deterministic_by_id.items():
        if deterministic.get("action") != "DUPLICATE_OF":
            continue
        row = decisions_by_id.get(item_id, {})
        canonical = decisions_by_id.get(
            str(deterministic.get("canonical_item_id", "")),
            {},
        )
        if (
            row.get("verdict") != canonical.get("verdict")
            or row.get("semantic_concept") != canonical.get("semantic_concept")
        ):
            blockers.append(
                f"semantic_fitness_exact_duplicate_disposition_mismatch:{item_id}"
            )
        if row.get("primary_verdict") != canonical.get("primary_verdict"):
            blockers.append(
                f"semantic_fitness_exact_duplicate_primary_verdict_mismatch:{item_id}"
            )

    expected_summary = {
        "total": len(candidate_items),
        "KEEP": verdict_counts["KEEP"],
        "REVIEW": verdict_counts["REVIEW"],
        "REJECT": verdict_counts["REJECT"],
    }
    if review.get("summary") != expected_summary:
        blockers.append("semantic_fitness_review_summary_mismatch")

    try:
        rebuilt_review = build_resolved_semantic_fitness_review(
            candidate,
            primary_selection,
            embedded_independent_review,
        )
    except (TypeError, ValueError) as exc:
        rebuilt_review = None
        blockers.append(f"semantic_fitness_review_rebuild_failed:{exc}")
    if rebuilt_review is not None and review != rebuilt_review:
        blockers.append("semantic_fitness_review_not_runtime_resolved")

    claimed_review_hash = review.get("review_sha256")
    if not isinstance(claimed_review_hash, str) or len(claimed_review_hash) != 64:
        blockers.append("semantic_fitness_review_hash_missing_or_invalid")
    elif stable_hash(_without_hash(review, "review_sha256")) != claimed_review_hash:
        blockers.append("semantic_fitness_review_hash_mismatch")

    result = {
        "artifact_type": "semantic_fitness_review_validation",
        "status": "pass" if not blockers else "fail",
        "source_intake_sha256": intake.get("contract_sha256"),
        "producer_run_id": normalized_producer_run_id,
        "primary_reviewer_run_id": primary_reviewer_run_id,
        "primary_reviewer_identity": review.get("primary_reviewer_identity"),
        "primary_independent": review.get("primary_independent"),
        "primary_review_sha256": primary_review_sha256,
        "independent_review_gate": computed_gate,
        "independent_review_status": independent_review_status,
        "independent_reviewer_run_id": independent_reviewer_run_id,
        "independent_reviewer_identity": independent_reviewer_identity,
        "independent_review_sha256": independent_review_sha256,
        "candidate_sha256": candidate_sha256,
        "task_context_sha256": candidate.get("task_context_sha256"),
        "evaluation_policy_version": 3,
        "review_sha256": review.get("review_sha256"),
        "candidate_item_count": len(candidate_items),
        "reviewed_item_count": len(set(decision_ids) & set(candidate_by_id)),
        "deterministic_item_count": len(deterministic_by_id),
        "model_review_item_count": candidate.get("reconciliation", {}).get(
            "model_review_item_count"
        ),
        "summary": expected_summary,
        "blockers": sorted(set(blockers)),
    }
    result["validation_sha256"] = stable_hash(result)
    return result


def validate_normalized_intake(intake: dict[str, Any]) -> dict[str, Any]:
    blockers: list[str] = []
    if not isinstance(intake, dict):
        return {
            "artifact_type": "normalized_intake_validation",
            "status": "fail",
            "blockers": ["normalized_intake_object_required"],
        }
    if intake.get("artifact_type") != NORMALIZED_INTAKE:
        blockers.append("normalized_intake_artifact_type_required")
    claimed_hash = intake.get("contract_sha256")
    if not isinstance(claimed_hash, str) or len(claimed_hash) != 64:
        blockers.append("normalized_intake_hash_missing_or_invalid")
    elif intake.get("schema_version") == 2:
        from .seo_tz import (
            validate_hydrated_tz_contract,
            validate_tz_contract,
        )

        manifest = {
            key: value
            for key, value in intake.items()
            if key not in {
                "source_row_inventory",
                "full_input_inventory",
                "term_disposition_seed",
                "hydrated_from_ledgers",
            }
        }
        blockers.extend(
            f"normalized_intake_v2_manifest:{value}"
            for value in validate_tz_contract(manifest)
        )
        if intake.get("hydrated_from_ledgers") is not True:
            blockers.append("normalized_intake_v2_hydration_required")
        blockers.extend(
            f"normalized_intake_v2_hydrated:{value}"
            for value in validate_hydrated_tz_contract(intake)
        )
    elif stable_hash(_without_hash(intake, "contract_sha256")) != claimed_hash:
        blockers.append("normalized_intake_hash_mismatch")

    inventory = intake.get("full_input_inventory")
    dispositions = intake.get("term_disposition_seed")
    rows = intake.get("source_row_inventory")
    if not isinstance(inventory, list):
        blockers.append("normalized_intake_inventory_required")
        inventory = []
    if not isinstance(dispositions, list):
        blockers.append("normalized_intake_dispositions_required")
        dispositions = []
    if not isinstance(rows, list):
        blockers.append("normalized_intake_row_inventory_required")
        rows = []

    item_ids = [str(item.get("item_id", "")) for item in inventory if isinstance(item, dict)]
    disposition_ids = [str(item.get("item_id", "")) for item in dispositions if isinstance(item, dict)]
    if any(not item_id for item_id in item_ids):
        blockers.append("normalized_intake_item_id_missing")
    if _duplicates(item_ids):
        blockers.append("normalized_intake_duplicate_item_ids")
    if item_ids != disposition_ids:
        blockers.append("normalized_intake_disposition_binding_mismatch")

    non_header_rows = [
        row for row in rows
        if isinstance(row, dict) and row.get("classification") != "header"
    ]
    if any(not row.get("atom_ids") for row in non_header_rows):
        blockers.append("normalized_intake_unaccounted_source_rows")
    reconciliation = intake.get("reconciliation", {})
    if not isinstance(reconciliation, dict):
        blockers.append("normalized_intake_reconciliation_required")
        reconciliation = {}
    expected_counts = {
        "non_header_source_rows": len(non_header_rows),
        "raw_atoms": len(item_ids),
        "normalized_items": len(item_ids),
        "disposition_rows": len(disposition_ids),
    }
    for field, expected in expected_counts.items():
        if reconciliation.get(field) != expected:
            blockers.append(f"normalized_intake_reconciliation_mismatch:{field}")
    if reconciliation.get("unaccounted_rows"):
        blockers.append("normalized_intake_unaccounted_source_rows")
    if intake.get("inventory_is_truncated") is not False:
        blockers.append("normalized_intake_truncated_or_unknown")
    if intake.get("blockers"):
        blockers.append("normalized_intake_declares_blockers")

    return {
        "artifact_type": "normalized_intake_validation",
        "status": "pass" if not blockers else "fail",
        "inventory_item_count": len(item_ids),
        "physical_row_count": len(non_header_rows),
        "blockers": sorted(set(blockers)),
    }


def _validate_recorded_semantic_fitness(
    design: dict[str, Any],
    run_root: str | Path,
) -> list[str]:
    """Bind workflow acceptance to a persisted, integrity-checked fitness attempt."""
    from .run_pack import verify_run_integrity

    root = Path(run_root).resolve()
    integrity = verify_run_integrity(root)
    blockers = [
        f"semantic_design_run_integrity:{value}"
        for value in integrity.get("blockers", [])
    ]
    attempt_paths = sorted(
        (root / "steps" / "review-semantic-fitness").glob("attempt-*.yaml")
    )
    passed_attempts: list[dict[str, Any]] = []
    for path in attempt_paths:
        try:
            attempt = read_data(path)
        except Exception as exc:
            blockers.append(
                "semantic_design_fitness_attempt_unreadable:"
                f"{path.name}:{type(exc).__name__}"
            )
            continue
        if (
            isinstance(attempt, dict)
            and attempt.get("decision", {}).get("status") == "passed"
        ):
            passed_attempts.append(attempt)
    if not passed_attempts:
        blockers.append("semantic_design_passed_fitness_attempt_required")
        return blockers

    latest = passed_attempts[-1]
    checker = latest.get("checker", {})
    recorded_review = (
        checker.get("semantic_fitness_review")
        if isinstance(checker, dict)
        else None
    )
    attestation = (
        checker.get("semantic_fitness_runtime_attestation")
        if isinstance(checker, dict)
        else None
    )
    if design.get("semantic_fitness_review") != recorded_review:
        blockers.append("semantic_design_review_not_recorded_attempt")
    if not isinstance(attestation, dict) or attestation.get("status") != "pass":
        blockers.append("semantic_design_runtime_attestation_not_passed")
        return blockers
    if attestation.get("review_sha256") != design.get(
        "semantic_fitness_review", {}
    ).get("review_sha256"):
        blockers.append("semantic_design_recorded_review_hash_mismatch")
    if attestation.get("source_intake_sha256") != design.get(
        "source_intake_sha256"
    ):
        blockers.append("semantic_design_recorded_intake_hash_mismatch")
    if attestation.get("producer_run_id") != design.get("producer_run_id"):
        blockers.append("semantic_design_recorded_producer_mismatch")
    if attestation.get("task_context_sha256") != stable_hash(
        design.get("semantic_fitness_context", {})
    ):
        blockers.append("semantic_design_recorded_context_hash_mismatch")
    return blockers


def validate_semantic_design(
    intake: dict[str, Any],
    design: dict[str, Any],
    run_root: str | Path | None = None,
) -> dict[str, Any]:
    blockers = list(validate_normalized_intake(intake)["blockers"])
    if not isinstance(design, dict):
        return {
            "artifact_type": "semantic_design_validation",
            "status": "fail",
            "blockers": sorted(set(blockers + ["semantic_design_object_required"])),
        }
    if design.get("artifact_type") != SEMANTIC_DESIGN:
        blockers.append("semantic_design_artifact_type_required")
    if design.get("schema_version") != 3:
        blockers.append("semantic_design_schema_version_3_required_full_rerun")
    if design.get("mode") not in {"standard", "simple"}:
        blockers.append("semantic_design_mode_invalid")
    if design.get("source_intake_sha256") != intake.get("contract_sha256"):
        blockers.append("semantic_design_source_intake_hash_mismatch")
    producer_run_id = design.get("producer_run_id")
    if not _nonempty_text(producer_run_id):
        blockers.append("semantic_design_producer_run_id_required")
    if "design_sha256" in design:
        claimed_design_hash = design.get("design_sha256")
        if not isinstance(claimed_design_hash, str) or len(claimed_design_hash) != 64:
            blockers.append("semantic_design_hash_invalid")
        elif stable_hash(_without_hash(design, "design_sha256")) != claimed_design_hash:
            blockers.append("semantic_design_hash_mismatch")

    task_context = design.get("task_context")
    if not isinstance(task_context, dict):
        blockers.append("semantic_design_task_context_required")
        task_context = {}
    for field in (
        "family",
        "operation",
        "topic",
        "primary_intent",
        "reader_job",
        "audience",
        "target_url",
    ):
        if field in {"audience", "target_url"}:
            if not isinstance(task_context.get(field), str):
                blockers.append(f"semantic_design_task_context_missing:{field}")
            continue
        if not _nonempty_text(task_context.get(field)):
            blockers.append(f"semantic_design_task_context_missing:{field}")
    if task_context.get("family") not in {"article", "commercial", "rating"}:
        blockers.append("semantic_design_family_invalid")

    inventory = [item for item in intake.get("full_input_inventory", []) if isinstance(item, dict)]
    intake_by_id = {str(item.get("item_id")): item for item in inventory}
    intake_ids = list(intake_by_id)
    semantic_fitness_context = design.get("semantic_fitness_context")
    if not isinstance(semantic_fitness_context, dict):
        blockers.append("semantic_design_fitness_context_required")
        semantic_fitness_context = {}
    fitness_validation = validate_semantic_fitness_review(
        intake,
        producer_run_id,
        design.get("semantic_fitness_review"),
        semantic_fitness_context,
    )
    blockers.extend(fitness_validation["blockers"])
    normalized_fitness_context, _ = _semantic_fitness_task_context(
        intake,
        semantic_fitness_context,
    )
    normalized_design_context, _ = _semantic_fitness_task_context(
        intake,
        task_context,
    )
    for field in (
        "family",
        "operation",
        "topic",
        "primary_intent",
        "reader_job",
        "audience",
        "target_url",
        "content_shape",
        "editorial_instructions",
        "delivery_shape",
        "language",
        "context_scope",
        "context_binding",
        "material_context",
    ):
        if normalized_design_context.get(field) != normalized_fitness_context.get(field):
            blockers.append(f"semantic_design_fitness_context_mismatch:{field}")
    if stable_hash(normalized_design_context) != stable_hash(
        normalized_fitness_context
    ):
        blockers.append("semantic_design_fitness_context_hash_mismatch")
    fitness_review = design.get("semantic_fitness_review")
    fitness_rows = (
        fitness_review.get("items", []) if isinstance(fitness_review, dict) else []
    )
    fitness_by_id = {
        str(row.get("item_id", "")): row
        for row in fitness_rows
        if isinstance(row, dict)
    }
    expected_model_ownership_ids = _architecture_model_owned_item_ids(
        inventory,
        fitness_by_id,
    )
    # Keep accepting explicit legacy closures (for example a model-owned
    # phrase marked ``exclude``) while requiring only the compact architecture
    # partition. Runtime-derived directives never become mandatory model rows.
    allowed_model_ownership_ids = _model_owned_item_ids(inventory)

    queries = design.get("query_set")
    if not isinstance(queries, list) or not queries:
        blockers.append("semantic_design_query_set_required")
        queries = []
    query_ids = [str(query.get("query_id", "")) for query in queries if isinstance(query, dict)]
    if _duplicates(query_ids):
        blockers.append("semantic_design_duplicate_query_ids")
    for index, query in enumerate(queries, start=1):
        if not isinstance(query, dict):
            blockers.append(f"semantic_design_query_invalid:{index}")
            continue
        for field in ("query_id", "text", "intent"):
            if not _nonempty_text(query.get(field)):
                blockers.append(f"semantic_design_query_missing:{index}:{field}")
        source_ids = query.get("source_item_ids")
        if not isinstance(source_ids, list) or not source_ids:
            blockers.append(f"semantic_design_query_ungrounded:{index}")
        else:
            unknown = sorted(set(map(str, source_ids)) - set(intake_ids))
            if unknown:
                blockers.append(f"semantic_design_query_unknown_source:{index}")
            excluded = sorted(
                set(map(str, source_ids)) - expected_model_ownership_ids
            )
            if excluded:
                blockers.append(f"semantic_design_query_nonkeep_source:{index}")

    aspects = design.get("aspect_map")
    if not isinstance(aspects, list) or not aspects:
        blockers.append("semantic_design_aspect_map_required")
        aspects = []
    aspect_ids = [str(aspect.get("aspect_id", "")) for aspect in aspects if isinstance(aspect, dict)]
    if _duplicates(aspect_ids):
        blockers.append("semantic_design_duplicate_aspect_ids")
    for index, aspect in enumerate(aspects, start=1):
        if not isinstance(aspect, dict):
            blockers.append(f"semantic_design_aspect_invalid:{index}")
            continue
        if not _nonempty_text(aspect.get("aspect_id")):
            blockers.append(f"semantic_design_aspect_missing:{index}:aspect_id")
        if not _nonempty_text(aspect.get("name")):
            blockers.append(f"semantic_design_aspect_missing:{index}:name")
        for field in ("reader_job", "main_claim", "new_information"):
            if not _nonempty_text(aspect.get(field)):
                blockers.append(f"semantic_design_aspect_missing:{index}:{field}")
        source_ids = aspect.get("source_item_ids")
        if not isinstance(source_ids, list) or not source_ids:
            blockers.append(f"semantic_design_aspect_ungrounded:{index}")
        elif set(map(str, source_ids)) - set(intake_ids):
            blockers.append(f"semantic_design_aspect_unknown_source:{index}")
        elif set(map(str, source_ids)) - expected_model_ownership_ids:
            blockers.append(f"semantic_design_aspect_nonkeep_source:{index}")

    ownership = design.get("ownership_map")
    if not isinstance(ownership, list):
        blockers.append("semantic_design_ownership_map_required")
        ownership = []
    ownership_ids = [str(row.get("item_id", "")) for row in ownership if isinstance(row, dict)]
    if _duplicates(ownership_ids):
        blockers.append("semantic_design_duplicate_ownership_items")
    _, full_automatic_rows, _ = _architecture_semantic_partition(
        inventory,
        fitness_by_id,
    )
    automatic_rows = [
        row
        for row in full_automatic_rows
        if str(row.get("item_id", "")) not in set(ownership_ids)
    ]
    automatic_ids = {str(row.get("item_id", "")) for row in automatic_rows}
    service_ids = set(intake_ids) - allowed_model_ownership_ids
    missing_ownership = sorted(expected_model_ownership_ids - set(ownership_ids))
    unknown_ownership = sorted(set(ownership_ids) - set(intake_ids))
    if missing_ownership:
        blockers.append("semantic_design_ownership_incomplete")
    if unknown_ownership:
        blockers.append("semantic_design_ownership_unknown_items")
    if set(ownership_ids) & service_ids:
        blockers.append("semantic_design_service_item_entered_model_ownership")
    if (set(ownership_ids) | automatic_ids) != set(intake_ids):
        blockers.append("semantic_design_item_reconciliation_incomplete")

    ownership_by_id: dict[str, dict[str, Any]] = {
        str(row.get("item_id", "")): row
        for row in ownership
        if isinstance(row, dict)
    }
    for index, row in enumerate(ownership, start=1):
        if not isinstance(row, dict):
            blockers.append(f"semantic_design_ownership_invalid:{index}")
            continue
        item_id = str(row.get("item_id", ""))
        disposition = row.get("disposition")
        if disposition not in ALLOWED_DISPOSITIONS:
            blockers.append(f"semantic_design_disposition_invalid:{item_id}")
        if not _nonempty_text(row.get("reason")):
            blockers.append(f"semantic_design_ownership_reason_missing:{item_id}")
        source_item = intake_by_id.get(item_id, {})
        if (
            source_item.get("item_type") == "zone_directive"
            and source_item.get("planned_action") in {
                "implement_or_improve",
                "reduce_or_remove",
            }
            and disposition != "implement"
        ):
            planning_dispositions = {
                "context",
                "ignored",
                "advisory",
                "exclude",
                "not_applicable",
            }
            parent_id = str(source_item.get("parent_item_id", ""))
            parent_item = intake_by_id.get(parent_id, {})
            parent_disposition = ownership_by_id.get(parent_id, {}).get(
                "disposition"
            )
            directive_is_planning_only = (
                disposition in planning_dispositions
                and parent_item.get("item_type") == "zonal_lemma"
                and parent_disposition in planning_dispositions
            )
            if not directive_is_planning_only:
                blockers.append(
                    f"semantic_design_zone_directive_not_implemented:{item_id}"
                )
        fitness_verdict = fitness_by_id.get(item_id, {}).get("verdict")
        fitness_target = source_item.get("item_type") in SEMANTIC_FITNESS_ITEM_TYPES
        if fitness_target and fitness_verdict == "REJECT":
            if disposition not in SEMANTIC_FITNESS_REJECT_DISPOSITIONS:
                blockers.append(f"semantic_design_rejected_item_not_excluded:{item_id}")
        elif fitness_target and fitness_verdict == "REVIEW":
            review_is_nonblocking = (
                fitness_by_id.get(item_id, {}).get("independent_reviewed")
                is False
            )
            allowed_review_dispositions = (
                SEMANTIC_FITNESS_REJECT_DISPOSITIONS
                if review_is_nonblocking
                else SEMANTIC_FITNESS_REVIEW_DISPOSITIONS
            )
            if disposition not in allowed_review_dispositions:
                blockers.append(f"semantic_design_review_item_not_deferred:{item_id}")
        elif source_item.get("item_type") in SEMANTIC_REQUIREMENT_TYPES:
            if row.get("aspect_id") not in aspect_ids:
                blockers.append(f"semantic_design_aspect_owner_missing:{item_id}")
        if disposition in IMPLEMENTED_DISPOSITIONS:
            target_blocks = row.get("target_blocks")
            if (
                not isinstance(target_blocks, list)
                or not target_blocks
                or not all(_nonempty_text(value) for value in target_blocks)
            ):
                blockers.append(f"semantic_design_target_blocks_missing:{item_id}")

    strategy = design.get("semantic_strategy")
    if not isinstance(strategy, dict):
        blockers.append("semantic_design_strategy_required")
        strategy = {}
    if not _nonempty_text(strategy.get("summary")):
        blockers.append("semantic_design_strategy_summary_missing")
    natural_rules = strategy.get("natural_use_rules")
    if not isinstance(natural_rules, list) or not any(_nonempty_text(value) for value in natural_rules):
        blockers.append("semantic_design_natural_use_rules_missing")
    research_units = strategy.get("research_units")
    if not isinstance(research_units, list) or not research_units:
        blockers.append("semantic_design_research_units_required")
        research_units = []
    research_unit_ids: list[str] = []
    research_unit_aspect_ids: list[str] = []
    for index, unit in enumerate(research_units, start=1):
        if not isinstance(unit, dict):
            blockers.append(f"semantic_design_research_unit_invalid:{index}")
            continue
        unit_id = str(unit.get("unit_id", "")).strip()
        aspect_id = str(unit.get("aspect_id", "")).strip()
        if not unit_id:
            blockers.append(f"semantic_design_research_unit_id_required:{index}")
        else:
            research_unit_ids.append(unit_id)
        if not aspect_id:
            blockers.append(
                f"semantic_design_research_unit_aspect_id_required:{index}"
            )
        else:
            research_unit_aspect_ids.append(aspect_id)
        for field in ("block_title", "research_question"):
            if not _nonempty_text(unit.get(field)):
                blockers.append(
                    f"semantic_design_research_unit_{field}_required:{index}"
                )
    if _duplicates(research_unit_ids):
        blockers.append("semantic_design_research_unit_ids_duplicate")
    if set(research_unit_aspect_ids) - set(aspect_ids):
        blockers.append("semantic_design_research_unit_aspect_unknown")
    if set(research_unit_aspect_ids) != set(aspect_ids):
        blockers.append("semantic_design_research_unit_aspect_coverage_incomplete")
    if not isinstance(design.get("sibling_exclusions"), list):
        blockers.append("semantic_design_sibling_exclusions_required")

    expected_coverage_ids = {
        item_id
        for item_id, row in ownership_by_id.items()
        if row.get("disposition") in IMPLEMENTED_DISPOSITIONS
        and intake_by_id.get(item_id, {}).get("item_type") in TEXT_REQUIREMENT_TYPES
        and (
            intake_by_id.get(item_id, {}).get("item_type") not in SEMANTIC_FITNESS_ITEM_TYPES
            or fitness_by_id.get(item_id, {}).get("verdict") == "KEEP"
        )
    }
    coverage = design.get("coverage_contract")
    if not isinstance(coverage, list):
        blockers.append("semantic_design_coverage_contract_required")
        coverage = []
    coverage_ids = [str(row.get("item_id", "")) for row in coverage if isinstance(row, dict)]
    if _duplicates(coverage_ids):
        blockers.append("semantic_design_duplicate_coverage_items")
    if set(coverage_ids) != expected_coverage_ids:
        blockers.append("semantic_design_coverage_binding_mismatch")
    for index, row in enumerate(coverage, start=1):
        if not isinstance(row, dict):
            blockers.append(f"semantic_design_coverage_invalid:{index}")
            continue
        item_id = str(row.get("item_id", ""))
        source_item = intake_by_id.get(item_id)
        if source_item is None:
            blockers.append(f"semantic_design_coverage_unknown_item:{item_id}")
            continue
        if row.get("text") != source_item.get("text"):
            blockers.append(f"semantic_design_coverage_text_mismatch:{item_id}")
        if row.get("item_type") != source_item.get("item_type"):
            blockers.append(f"semantic_design_coverage_type_mismatch:{item_id}")
        if (
            source_item.get("item_type") in SEMANTIC_FITNESS_ITEM_TYPES
            and fitness_by_id.get(item_id, {}).get("verdict") != "KEEP"
        ):
            blockers.append(f"semantic_design_coverage_item_not_keep:{item_id}")
        disposition = ownership_by_id.get(item_id, {}).get("disposition")
        expected_action = (
            "implement_or_improve" if disposition == "implement"
            else "already_sufficient" if disposition == "covered_existing"
            else None
        )
        if row.get("planned_action") != expected_action:
            blockers.append(f"semantic_design_coverage_action_mismatch:{item_id}")
        target_blocks = row.get("target_blocks")
        if (
            not isinstance(target_blocks, list)
            or not target_blocks
            or not all(_nonempty_text(value) for value in target_blocks)
        ):
            blockers.append(f"semantic_design_coverage_target_missing:{item_id}")
        else:
            owner_targets = ownership_by_id.get(item_id, {}).get("target_blocks", [])
            if (
                isinstance(owner_targets, list)
                and all(_nonempty_text(value) for value in owner_targets)
                and set(target_blocks) != set(owner_targets)
            ):
                blockers.append(f"semantic_design_coverage_target_mismatch:{item_id}")
        if not _nonempty_text(row.get("natural_use_rule")):
            blockers.append(f"semantic_design_coverage_natural_rule_missing:{item_id}")
        if not _nonempty_text(row.get("semantic_concept")):
            blockers.append(f"semantic_design_coverage_concept_missing:{item_id}")
        expected_realization_policy = (
            PHRASE_REALIZATION_POLICY
            if source_item.get("item_type") in SEMANTIC_FITNESS_ITEM_TYPES
            else ZONAL_LEMMA_REALIZATION_POLICY
        )
        if row.get("realization_policy") != expected_realization_policy:
            blockers.append(f"semantic_design_realization_policy_invalid:{item_id}")
        if source_item.get("item_type") in SEMANTIC_FITNESS_ITEM_TYPES:
            expected_concept = fitness_by_id.get(item_id, {}).get("semantic_concept")
            if row.get("semantic_concept") != expected_concept:
                blockers.append(f"semantic_design_semantic_concept_mismatch:{item_id}")

    if design.get("blockers"):
        blockers.append("semantic_design_declares_blockers")
    if run_root is not None:
        blockers.extend(_validate_recorded_semantic_fitness(design, run_root))

    return {
        "artifact_type": "semantic_design_validation",
        "status": "pass" if not blockers else "fail",
        "source_intake_sha256": intake.get("contract_sha256"),
        "inventory_item_count": len(intake_ids),
        "owned_item_count": len(set(ownership_ids) & expected_model_ownership_ids),
        "auto_disposed_item_count": len(automatic_ids),
        "reconciled_item_count": len(set(ownership_ids) | automatic_ids),
        "coverage_item_count": len(coverage_ids),
        "research_unit_count": len(research_unit_ids),
        "semantic_fitness_candidate_item_count": fitness_validation["candidate_item_count"],
        "semantic_fitness_reviewed_item_count": fitness_validation["reviewed_item_count"],
        "blockers": sorted(set(blockers)),
    }


def _writer_source_ref(item: dict[str, Any]) -> dict[str, Any]:
    source_ref = {
        "sheet": item.get("source_sheet"),
        "row": item.get("source_row"),
        "column": item.get("source_column"),
        "line": item.get("source_line"),
        "order": item.get("source_order"),
    }
    if _nonempty_text(item.get("source_row_id")):
        source_ref["source_row_id"] = str(item["source_row_id"])
    return source_ref


def _writer_requirement(
    item: dict[str, Any],
    owner: dict[str, Any],
    coverage: dict[str, Any] | None,
    *,
    semantic_concept: Any = None,
    fitness_reason_codes: list[str] | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "item_id": str(item.get("item_id", "")),
        "text": str(item.get("text", "")),
        "item_type": item.get("item_type"),
        "source": _writer_source_ref(item),
        "aspect_id": owner.get("aspect_id"),
        "disposition": owner.get("disposition"),
        "target_blocks": list(owner.get("target_blocks", [])),
        "planned_action": item.get("planned_action"),
    }
    if coverage:
        row["planned_action"] = coverage.get("planned_action")
        row["target_blocks"] = list(coverage.get("target_blocks", []))
        row["natural_use_rule"] = coverage.get("natural_use_rule")
    if _nonempty_text(semantic_concept):
        row["semantic_concept"] = str(semantic_concept).strip()
    if fitness_reason_codes is not None:
        row["fitness_reason_codes"] = list(fitness_reason_codes)
    if isinstance(item.get("raw_delta"), (int, float)) and not isinstance(
        item.get("raw_delta"), bool
    ):
        row["delta"] = item["raw_delta"]
    if isinstance(item.get("importance"), (int, float)) and not isinstance(
        item.get("importance"), bool
    ):
        row["importance"] = item["importance"]
    for field in ("zone", "metric", "parent_item_id"):
        if _nonempty_text(item.get(field)):
            row[field] = str(item[field]).strip()
    return row


def _delivery_semantic_budget_spec(task_context: Any) -> dict[str, Any]:
    """Compile a deterministic semantic obligation budget from explicit length."""

    context = task_context if isinstance(task_context, dict) else {}
    constraints = context.get("constraints")
    word_count = (
        constraints.get("word_count")
        if isinstance(constraints, dict)
        and isinstance(constraints.get("word_count"), dict)
        else {}
    )

    def _positive_int(value: Any) -> int | None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        normalized = int(value)
        return normalized if normalized > 0 and normalized == value else None

    min_words = _positive_int(word_count.get("min_words"))
    max_words = _positive_int(word_count.get("max_words"))
    content_shape = str(context.get("content_shape") or "").casefold().strip()
    short_shape = content_shape == "brief" or content_shape.startswith("short")
    reason = "explicit_max_words"
    if max_words is None and short_shape:
        max_words = DELIVERY_SEMANTIC_BUDGET_POLICY[
            "short_content_shape_budget_words"
        ]
        reason = "short_content_shape_budget"
    if max_words is None:
        return {
            "schema_version": 1,
            "status": "not_applied",
            "policy": dict(DELIVERY_SEMANTIC_BUDGET_POLICY),
            "reason": "explicit_max_words_missing",
            "word_count": {
                "min_words": min_words,
                "max_words": None,
            },
            "phrase_limit": None,
            "residual_lemma_limit": None,
            "combined_obligation_limit": None,
        }

    combined_limit = max(
        DELIVERY_SEMANTIC_BUDGET_POLICY["minimum_combined_requirement_limit"],
        min(
            DELIVERY_SEMANTIC_BUDGET_POLICY["maximum_combined_requirement_limit"],
            max_words
            // DELIVERY_SEMANTIC_BUDGET_POLICY["words_per_combined_requirement"],
        ),
    )
    phrase_limit = max(
        DELIVERY_SEMANTIC_BUDGET_POLICY["minimum_phrase_limit"],
        min(
            combined_limit,
            math.ceil(
                combined_limit
                * DELIVERY_SEMANTIC_BUDGET_POLICY["phrase_share_numerator"]
                / DELIVERY_SEMANTIC_BUDGET_POLICY["phrase_share_denominator"]
            ),
        ),
    )
    return {
        "schema_version": 1,
        "status": "applied",
        "policy": dict(DELIVERY_SEMANTIC_BUDGET_POLICY),
        "reason": reason,
        "word_count": {
            "min_words": min_words,
            "max_words": max_words,
        },
        "combined_obligation_limit": combined_limit,
        "phrase_limit": phrase_limit,
        "residual_lemma_limit": combined_limit - phrase_limit,
    }


def _select_delivery_budget_item_ids(
    candidates: list[dict[str, Any]],
    *,
    limit: int | None,
    ownership_by_id: dict[str, dict[str, Any]],
    fitness_by_id: dict[str, dict[str, Any]],
    main_ids: set[str],
    deduplicate_concepts: bool = False,
) -> set[str]:
    """Select important rows while preserving at least one row per aspect."""

    def _rank(row: dict[str, Any]) -> tuple[int, float, int, float, int, str]:
        item_id = str(row.get("item_id", ""))
        importance = row.get("importance")
        importance_value = (
            float(importance)
            if isinstance(importance, (int, float))
            and not isinstance(importance, bool)
            else 0.0
        )
        raw_delta = row.get("raw_delta")
        delta_value = (
            float(raw_delta)
            if isinstance(raw_delta, (int, float))
            and not isinstance(raw_delta, bool)
            else 0.0
        )
        reason_codes = set(fitness_by_id.get(item_id, {}).get("reason_codes", []))
        fitness_priority = (
            0
            if "topic_relevant" in reason_codes
            else 1
            if "semantic_concept_recoverable" in reason_codes
            else 2
        )
        source_order = row.get("source_order")
        source_order_value = (
            int(source_order)
            if isinstance(source_order, int) and not isinstance(source_order, bool)
            else 10**12
        )
        return (
            0 if item_id in main_ids else 1,
            -importance_value,
            fitness_priority,
            -delta_value,
            source_order_value,
            item_id,
        )

    ranked = sorted(candidates, key=_rank)
    if deduplicate_concepts:
        unique_rows: list[dict[str, Any]] = []
        seen_concepts: set[tuple[str, str]] = set()
        for row in ranked:
            item_id = str(row.get("item_id", ""))
            aspect_id = str(
                ownership_by_id.get(item_id, {}).get("aspect_id") or ""
            )
            concept = str(
                fitness_by_id.get(item_id, {}).get("semantic_concept")
                or row.get("semantic_concept")
                or row.get("text")
                or item_id
            ).casefold()
            concept = " ".join(concept.split())
            key = (aspect_id, concept)
            if key in seen_concepts:
                continue
            seen_concepts.add(key)
            unique_rows.append(row)
        ranked = unique_rows
    if limit is None or len(ranked) <= limit:
        return {str(row.get("item_id", "")) for row in ranked}
    representative_by_aspect: dict[str, dict[str, Any]] = {}
    for row in ranked:
        item_id = str(row.get("item_id", ""))
        aspect_id = ownership_by_id.get(item_id, {}).get("aspect_id")
        if isinstance(aspect_id, str) and aspect_id:
            representative_by_aspect.setdefault(aspect_id, row)
    representatives = sorted(representative_by_aspect.values(), key=_rank)
    selected: list[dict[str, Any]] = representatives[:limit]
    selected_ids = {str(row.get("item_id", "")) for row in selected}
    for row in ranked:
        if len(selected_ids) >= limit:
            break
        item_id = str(row.get("item_id", ""))
        if item_id not in selected_ids:
            selected.append(row)
            selected_ids.add(item_id)
    return selected_ids


def _writer_volume_guidance(item: dict[str, Any]) -> dict[str, Any]:
    attributes = (
        item.get("attributes")
        if isinstance(item.get("attributes"), dict)
        else {}
    )
    row: dict[str, Any] = {
        "item_id": str(item.get("item_id", "")),
        "item_type": item.get("item_type"),
        "zone": str(
            item.get("zone")
            or attributes.get("zone")
            or item.get("text")
            or ""
        ),
        "metric": item.get("metric") or attributes.get("metric"),
        "delta": item.get("raw_delta"),
        "planned_action": item.get("planned_action"),
        "source_order": item.get("source_order"),
    }
    record = item.get("raw_record") if isinstance(item.get("raw_record"), dict) else {}
    for source_field, target_field in (
        ("competitor_value", "competitor_value"),
        ("our_value", "current_value"),
        ("comment", "guidance_note"),
    ):
        value = item.get(source_field, record.get(source_field))
        if value is None or isinstance(value, (str, int, float, bool)):
            if value not in (None, ""):
                row[target_field] = value
    if _nonempty_text(item.get("delta_formula")):
        row["delta_formula"] = item.get("delta_formula")
    return row


def _semantic_design_binding_sha256(design: dict[str, Any]) -> str:
    return str(
        design.get("design_sha256")
        or stable_hash(_without_hash(design, "design_sha256"))
    )


def _normalize_writer_strategy_exclusions(
    exclusions: Any,
    *,
    inventory: list[dict[str, Any]],
    fitness_by_id: dict[str, dict[str, Any]],
    ownership_by_id: dict[str, dict[str, Any]],
    design: dict[str, Any],
) -> list[dict[str, Any]]:
    """Validate explicit checker-driven removals from writer obligations."""

    if exclusions in (None, []):
        return []
    if isinstance(exclusions, dict):
        if exclusions.get("schema_version") != 1:
            raise ValueError("writer_strategy_exclusions_schema_version_invalid")
        if exclusions.get("artifact_type") != "writer_ready_strategy_exclusions":
            raise ValueError("writer_strategy_exclusions_artifact_type_invalid")
        if exclusions.get("semantic_design_sha256") != _semantic_design_binding_sha256(
            design
        ):
            raise ValueError("writer_strategy_exclusions_design_binding_mismatch")
        rows = exclusions.get("items")
    else:
        rows = exclusions
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError("writer_strategy_exclusions_items_invalid")

    inventory_by_id = {
        str(item.get("item_id", "")): item for item in inventory
    }
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, row in enumerate(rows, start=1):
        if row.get("origin") == "semantic_design":
            # Canonical pack validation replays only explicit checker repairs;
            # design-owned planning exclusions are deterministically rebuilt.
            continue
        item_id = str(row.get("item_id", "")).strip()
        category = str(row.get("category", "")).strip()
        reason = str(row.get("reason", "")).strip()
        if not item_id or item_id in seen:
            raise ValueError(
                f"writer_strategy_exclusions_item_id_invalid:{index}"
            )
        seen.add(item_id)
        source = inventory_by_id.get(item_id)
        if source is None or source.get("item_type") not in SEMANTIC_FITNESS_ITEM_TYPES:
            raise ValueError(
                f"writer_strategy_exclusions_item_not_phrase:{item_id}"
            )
        if fitness_by_id.get(item_id, {}).get("verdict") != "KEEP":
            raise ValueError(
                f"writer_strategy_exclusions_item_not_keep:{item_id}"
            )
        if ownership_by_id.get(item_id, {}).get(
            "disposition"
        ) not in IMPLEMENTED_DISPOSITIONS:
            raise ValueError(
                f"writer_strategy_exclusions_item_already_planning_only:{item_id}"
            )
        if category not in WRITER_STRATEGY_EXCLUSION_CATEGORIES:
            raise ValueError(
                f"writer_strategy_exclusions_category_invalid:{item_id}"
            )
        if not reason:
            raise ValueError(
                f"writer_strategy_exclusions_reason_required:{item_id}"
            )
        normalized.append({
            "item_id": item_id,
            "category": category,
            "reason": reason,
            "origin": "checker_repair",
        })
    return sorted(normalized, key=lambda row: row["item_id"])


def _writer_strategy_review_selection(
    phrases: list[dict[str, Any]],
    *,
    semantic_design_sha256: str,
    review_policy: Any = None,
) -> tuple[list[tuple[dict[str, Any], list[str]]], dict[str, Any]]:
    """Select a bounded distribution audit without reopening phrase fitness."""

    resolved_review_policy = _resolve_writer_strategy_review_policy(
        review_policy
    )

    def _selection_reasons(row: dict[str, Any]) -> list[str]:
        reasons: list[str] = []
        fitness_reasons = set(row.get("fitness_reason_codes", []))
        if "contextually_recoverable_concept" in fitness_reasons:
            reasons.append("contextually_recoverable")
        importance = row.get("importance")
        if (
            row.get("optimization_tier") == "high"
            or row.get("semantic_role") == "main"
            or (
                isinstance(importance, (int, float))
                and not isinstance(importance, bool)
                and importance >= 70
            )
        ):
            reasons.append("high_impact")
        if "semantic_concept_recoverable" in fitness_reasons:
            reasons.append("semantic_concept_recoverable")
        return reasons

    annotated = [
        (index, row, _selection_reasons(row))
        for index, row in enumerate(phrases)
    ]
    limit = int(resolved_review_policy["active_item_limit"])
    if len(annotated) <= limit:
        selected_indexes = {index for index, _, _ in annotated}
        selection_mode = "complete_small_set"
    else:
        def _rank(
            value: tuple[int, dict[str, Any], list[str]],
        ) -> tuple[int, str]:
            _, row, reasons = value
            if "contextually_recoverable" in reasons:
                priority = 0
            elif "high_impact" in reasons:
                priority = 1
            elif "semantic_concept_recoverable" in reasons:
                priority = 2
            else:
                priority = 3
            tie_breaker = stable_hash({
                "semantic_design_sha256": semantic_design_sha256,
                "item_id": str(row.get("item_id", "")),
            })
            return priority, tie_breaker

        ranked = sorted(annotated, key=_rank)
        selected_indexes = {index for index, _, _ in ranked[:limit]}
        selection_mode = "bounded_risk_audit"

    selected: list[tuple[dict[str, Any], list[str]]] = []
    reason_counts: Counter[str] = Counter()
    for index, row, reasons in annotated:
        if index not in selected_indexes:
            continue
        selected_reasons = list(reasons)
        if selection_mode == "complete_small_set":
            selected_reasons.insert(0, "complete_small_set")
        elif not selected_reasons:
            selected_reasons.append("deterministic_representative_sample")
        reason_counts.update(selected_reasons)
        selected.append((row, selected_reasons))

    selected_ids = [str(row.get("item_id", "")) for row, _ in selected]
    summary = {
        "schema_version": 1,
        "selection_mode": selection_mode,
        "source_active_item_count": len(phrases),
        "selected_active_item_count": len(selected),
        "omitted_previously_approved_item_count": len(phrases) - len(selected),
        "active_item_limit": limit,
        "selected_reason_counts": dict(sorted(reason_counts.items())),
        "selected_item_ids_sha256": stable_hash(selected_ids),
    }
    return selected, summary


def build_writer_strategy_review_projection(
    *,
    task_context: dict[str, Any],
    semantic_design_sha256: str,
    phrases: list[dict[str, Any]],
    strategy_exclusions: list[dict[str, Any]],
    review_policy: Any = None,
) -> dict[str, Any]:
    """Build the compact risk-audit surface for independent strategy review."""

    resolved_review_policy = _resolve_writer_strategy_review_policy(
        review_policy
    )
    selected, selection_summary = _writer_strategy_review_selection(
        phrases,
        semantic_design_sha256=semantic_design_sha256,
        review_policy=resolved_review_policy,
    )
    reviewable_exclusions = [
        row
        for row in strategy_exclusions
        if row.get("origin") != "delivery_budget"
    ]
    nonreviewable_budget_ids = sorted(
        str(row.get("item_id", ""))
        for row in strategy_exclusions
        if row.get("origin") == "delivery_budget"
    )
    selection_summary = {
        **selection_summary,
        "reviewable_existing_exclusion_count": len(reviewable_exclusions),
        "nonreviewable_delivery_budget_exclusion_count": len(
            nonreviewable_budget_ids
        ),
        "nonreviewable_delivery_budget_ids_sha256": stable_hash(
            nonreviewable_budget_ids
        ),
    }

    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "writer_ready_strategy_review_projection",
        "semantic_design_sha256": semantic_design_sha256,
        "task_context": _writer_task_context(task_context),
        "review_policy": resolved_review_policy,
        "selection_summary": selection_summary,
        "active_items": [
            {
                "review_selection_reasons": selection_reasons,
                **{
                    key: row.get(key)
                    for key in (
                        "item_id",
                        "text",
                        "item_type",
                        "semantic_concept",
                        "aspect_id",
                        "target_blocks",
                        "semantic_role",
                        "importance",
                        "optimization_tier",
                        "fitness_reason_codes",
                    )
                    if row.get(key) is not None
                },
            }
            for row, selection_reasons in selected
        ],
        "existing_exclusions": [
            {
                key: row.get(key)
                for key in (
                    "item_id",
                    "text",
                    "item_type",
                    "category",
                    "reason",
                    "origin",
                )
            }
            for row in reviewable_exclusions
        ],
    }
    payload["projection_sha256"] = stable_hash(payload)
    return payload


def normalize_writer_strategy_review_draft(
    pack: dict[str, Any],
    draft: Any,
    *,
    checker_run_id: str,
) -> dict[str, Any]:
    """Canonicalize a checker draft without changing its semantic decisions."""

    source = draft if isinstance(draft, dict) else {}
    projection = pack.get("strategy_review_projection")
    if not isinstance(projection, dict):
        projection = {}

    def _reason(row: dict[str, Any]) -> str:
        for field in ("reason", "rationale", "reviewer_note", "note"):
            value = row.get(field)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return ""

    active_rows: list[dict[str, Any]] = []
    raw_active = source.get("active_items")
    if not isinstance(raw_active, list):
        raw_active = source.get("active_item_reviews")
    if not isinstance(raw_active, list):
        raw_active = source.get("active_reviews")
    if isinstance(raw_active, list):
        for row in raw_active:
            if not isinstance(row, dict):
                continue
            normalized = {
                "item_id": str(row.get("item_id", "")),
                "verdict": str(row.get("verdict", "")).strip().upper(),
                "reason": _reason(row),
            }
            category = row.get("category")
            if not isinstance(category, str) or not category.strip():
                category = row.get("exclusion_category")
            if isinstance(category, str) and category.strip():
                normalized["category"] = category.strip().lower()
            active_rows.append(normalized)

    exclusion_rows: list[dict[str, Any]] = []
    raw_exclusions = source.get("existing_exclusions")
    if not isinstance(raw_exclusions, list):
        raw_exclusions = source.get("existing_exclusion_reviews")
    if isinstance(raw_exclusions, list):
        for row in raw_exclusions:
            if not isinstance(row, dict):
                continue
            exclusion_rows.append({
                "item_id": str(row.get("item_id", "")),
                "verdict": str(row.get("verdict", "")).strip().upper(),
                "reason": _reason(row),
            })

    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "writer_ready_strategy_review",
        "projection_sha256": projection.get("projection_sha256"),
        "reviewer_run_id": checker_run_id.strip(),
        "independent": True,
        "active_items": active_rows,
        "existing_exclusions": exclusion_rows,
    }
    payload["review_sha256"] = stable_hash(payload)
    return payload


def validate_writer_strategy_review(
    pack: dict[str, Any],
    review: Any,
    *,
    checker_run_id: str | None = None,
) -> dict[str, Any]:
    """Validate complete independent task-scope review of writer semantics."""

    blockers: list[str] = []
    projection = pack.get("strategy_review_projection")
    if not isinstance(projection, dict):
        projection = {}
        blockers.append("writer_strategy_review_projection_missing")
    claimed_projection_hash = projection.get("projection_sha256")
    if (
        not isinstance(claimed_projection_hash, str)
        or len(claimed_projection_hash) != 64
        or stable_hash(_without_hash(projection, "projection_sha256"))
        != claimed_projection_hash
    ):
        blockers.append("writer_strategy_review_projection_hash_invalid")
    try:
        if not isinstance(projection.get("review_policy"), dict):
            raise ValueError("writer_strategy_review_policy_unsupported")
        resolved_review_policy = _resolve_writer_strategy_review_policy(
            projection.get("review_policy")
        )
    except ValueError:
        resolved_review_policy = dict(WRITER_STRATEGY_REVIEW_POLICY)
        blockers.append("writer_strategy_review_projection_policy_invalid")
    selection_summary = projection.get("selection_summary")
    raw_projected_active_rows = projection.get("active_items")
    if not isinstance(raw_projected_active_rows, list):
        raw_projected_active_rows = []
    projected_active_rows = [
        row
        for row in raw_projected_active_rows
        if isinstance(row, dict)
    ]
    projected_active_ids = [
        str(row.get("item_id", "")) for row in projected_active_rows
    ]
    if (
        not isinstance(selection_summary, dict)
        or selection_summary.get("schema_version") != 1
        or selection_summary.get("selected_active_item_count")
        != len(projected_active_rows)
        or selection_summary.get("selected_item_ids_sha256")
        != stable_hash(projected_active_ids)
        or len(projected_active_rows)
        > int(resolved_review_policy["active_item_limit"])
    ):
        blockers.append("writer_strategy_review_projection_selection_invalid")

    if not isinstance(review, dict):
        review = {}
        blockers.append("writer_strategy_review_required")
    if review.get("schema_version") != 1:
        blockers.append("writer_strategy_review_schema_version_invalid")
    if review.get("artifact_type") != "writer_ready_strategy_review":
        blockers.append("writer_strategy_review_artifact_type_invalid")
    if review.get("projection_sha256") != claimed_projection_hash:
        blockers.append("writer_strategy_review_projection_binding_mismatch")
    reviewer_run_id = review.get("reviewer_run_id")
    if not _nonempty_text(reviewer_run_id) or review.get("independent") is not True:
        blockers.append("writer_strategy_review_independence_invalid")
    if checker_run_id is not None and reviewer_run_id != checker_run_id:
        blockers.append("writer_strategy_review_checker_identity_mismatch")
    if reviewer_run_id == pack.get("producer_run_id"):
        blockers.append("writer_strategy_review_producer_reuse_forbidden")

    active_rows = review.get("active_items")
    if not isinstance(active_rows, list) or any(
        not isinstance(row, dict) for row in active_rows
    ):
        active_rows = []
        blockers.append("writer_strategy_review_active_items_invalid")
    expected_active_ids = projected_active_ids
    reviewed_active_ids = [str(row.get("item_id", "")) for row in active_rows]
    if (
        reviewed_active_ids != expected_active_ids
        or _duplicates(reviewed_active_ids)
    ):
        blockers.append("writer_strategy_review_active_coverage_incomplete")
    requested_exclusions: list[dict[str, str]] = []
    for row in active_rows:
        item_id = str(row.get("item_id", ""))
        verdict = row.get("verdict")
        reason = str(row.get("reason", "")).strip()
        if verdict not in {"REQUIRED", "EXCLUDE"} or not reason:
            blockers.append(f"writer_strategy_review_active_verdict_invalid:{item_id}")
            continue
        if verdict == "EXCLUDE":
            category = str(row.get("category", "")).strip()
            if category not in WRITER_STRATEGY_EXCLUSION_CATEGORIES:
                blockers.append(
                    f"writer_strategy_review_exclusion_category_invalid:{item_id}"
                )
                continue
            requested_exclusions.append({
                "item_id": item_id,
                "category": category,
                "reason": reason,
            })
            blockers.append(f"writer_strategy_review_exclusion_required:{item_id}")

    exclusion_rows = review.get("existing_exclusions")
    if not isinstance(exclusion_rows, list) or any(
        not isinstance(row, dict) for row in exclusion_rows
    ):
        exclusion_rows = []
        blockers.append("writer_strategy_review_existing_exclusions_invalid")
    expected_exclusion_ids = [
        str(row.get("item_id", ""))
        for row in projection.get("existing_exclusions", [])
        if isinstance(row, dict)
    ]
    reviewed_exclusion_ids = [
        str(row.get("item_id", "")) for row in exclusion_rows
    ]
    if (
        reviewed_exclusion_ids != expected_exclusion_ids
        or _duplicates(reviewed_exclusion_ids)
    ):
        blockers.append("writer_strategy_review_exclusion_coverage_incomplete")
    restore_item_ids: list[str] = []
    for row in exclusion_rows:
        item_id = str(row.get("item_id", ""))
        verdict = row.get("verdict")
        if verdict not in {"APPROVE", "RESTORE"} or not _nonempty_text(
            row.get("reason")
        ):
            blockers.append(
                f"writer_strategy_review_existing_verdict_invalid:{item_id}"
            )
        elif verdict == "RESTORE":
            restore_item_ids.append(item_id)
            blockers.append(f"writer_strategy_review_restore_required:{item_id}")

    claimed_review_hash = review.get("review_sha256")
    if (
        not isinstance(claimed_review_hash, str)
        or len(claimed_review_hash) != 64
        or stable_hash(_without_hash(review, "review_sha256"))
        != claimed_review_hash
    ):
        blockers.append("writer_strategy_review_hash_invalid")

    result: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "writer_ready_strategy_review_validation",
        "status": "pass" if not blockers else "fail",
        "projection_sha256": claimed_projection_hash,
        "active_item_count": len(expected_active_ids),
        "existing_exclusion_count": len(expected_exclusion_ids),
        "requested_exclusions": requested_exclusions,
        "restore_item_ids": restore_item_ids,
        "blockers": sorted(set(blockers)),
    }
    result["validation_sha256"] = stable_hash(result)
    return result


def build_writer_strategy_exclusions_from_review(
    pack: dict[str, Any],
    review: dict[str, Any],
) -> dict[str, Any]:
    """Compile the exact next exclusion contract from a validated review."""

    reviewer_run_id = review.get("reviewer_run_id")
    validation = validate_writer_strategy_review(
        pack,
        review,
        checker_run_id=(
            str(reviewer_run_id).strip()
            if _nonempty_text(reviewer_run_id)
            else None
        ),
    )
    repair_prefixes = (
        "writer_strategy_review_exclusion_required:",
        "writer_strategy_review_restore_required:",
    )
    unexpected = [
        blocker
        for blocker in validation.get("blockers", [])
        if not str(blocker).startswith(repair_prefixes)
    ]
    if unexpected:
        raise ValueError(
            "writer_strategy_review_repair_invalid:" + ",".join(unexpected)
        )

    requested = validation.get("requested_exclusions", [])
    restore_ids = {
        str(value)
        for value in validation.get("restore_item_ids", [])
        if str(value)
    }
    if not requested and not restore_ids:
        raise ValueError("writer_strategy_review_repair_not_required")

    repaired_by_id: dict[str, dict[str, str]] = {}
    for row in pack.get("strategy_exclusions", []):
        if (
            not isinstance(row, dict)
            or row.get("origin") != "checker_repair"
        ):
            continue
        item_id = str(row.get("item_id", "")).strip()
        if not item_id or item_id in restore_ids:
            continue
        repaired_by_id[item_id] = {
            "item_id": item_id,
            "category": str(row.get("category", "")).strip(),
            "reason": str(row.get("reason", "")).strip(),
        }
    for row in requested:
        if not isinstance(row, dict):
            continue
        item_id = str(row.get("item_id", "")).strip()
        if not item_id:
            continue
        repaired_by_id[item_id] = {
            "item_id": item_id,
            "category": str(row.get("category", "")).strip(),
            "reason": str(row.get("reason", "")).strip(),
        }

    semantic_design_sha256 = str(pack.get("semantic_design_sha256", "")).strip()
    if len(semantic_design_sha256) != 64:
        raise ValueError("writer_strategy_review_design_binding_missing")
    return {
        "schema_version": 1,
        "artifact_type": "writer_ready_strategy_exclusions",
        "semantic_design_sha256": semantic_design_sha256,
        "items": [
            repaired_by_id[item_id]
            for item_id in sorted(repaired_by_id)
        ],
    }


def build_writer_ready_semantic_pack(
    intake: dict[str, Any],
    design: dict[str, Any],
    run_root: str | Path | None = None,
    strategy_exclusions: Any = None,
    strategy_review_policy: Any = None,
) -> dict[str, Any]:
    """Build the complete compact semantic handoff for blueprint and writer."""
    resolved_strategy_review_policy = _resolve_writer_strategy_review_policy(
        strategy_review_policy
    )
    validation = validate_semantic_design(intake, design, run_root=run_root)
    if validation["status"] != "pass":
        raise ValueError(
            "writer_ready_semantic_pack_blocked:"
            + ",".join(validation["blockers"])
        )

    inventory = [
        item for item in intake.get("full_input_inventory", []) if isinstance(item, dict)
    ]
    ownership_by_id = {
        str(row.get("item_id")): row
        for row in design.get("ownership_map", [])
        if isinstance(row, dict)
    }
    coverage_by_id = {
        str(row.get("item_id")): row
        for row in design.get("coverage_contract", [])
        if isinstance(row, dict)
    }
    fitness_review = design["semantic_fitness_review"]
    fitness_rows = fitness_review["items"]
    fitness_by_id = {str(row.get("item_id")): row for row in fitness_rows}
    explicit_exclusions = _normalize_writer_strategy_exclusions(
        strategy_exclusions,
        inventory=inventory,
        fitness_by_id=fitness_by_id,
        ownership_by_id=ownership_by_id,
        design=design,
    )
    explicit_exclusion_by_id = {
        row["item_id"]: row for row in explicit_exclusions
    }
    strategy_exclusion_by_id: dict[str, dict[str, Any]] = {}
    inventory_by_id = {
        str(item.get("item_id", "")): item for item in inventory
    }
    for item_id, fitness_row in fitness_by_id.items():
        if fitness_row.get("verdict") != "KEEP":
            continue
        owner = ownership_by_id.get(item_id, {})
        if owner.get("disposition") in IMPLEMENTED_DISPOSITIONS:
            continue
        strategy_exclusion_by_id[item_id] = {
            "item_id": item_id,
            "category": "semantic_design_planning_only",
            "reason": str(
                owner.get("reason")
                or "Semantic Design kept this item for planning provenance only."
            ),
            "origin": "semantic_design",
        }
    strategy_exclusion_by_id.update(explicit_exclusion_by_id)
    delivery_budget = _delivery_semantic_budget_spec(design.get("task_context"))
    main_ids = {
        str(value)
        for value in design.get("semantic_strategy", {}).get(
            "main_semantic_item_ids", []
        )
        if str(value).strip()
    }
    checker_repair_ids = {
        item_id
        for item_id, row in strategy_exclusion_by_id.items()
        if row.get("origin") == "checker_repair"
    }
    checker_exclusions_do_not_backfill = (
        resolved_strategy_review_policy.get(
            "checker_exclusions_do_not_backfill_budget"
        )
        is True
    )
    phrase_budget_candidates = [
        item
        for item in inventory
        if item.get("item_type") in SEMANTIC_FITNESS_ITEM_TYPES
        and fitness_by_id.get(str(item.get("item_id", "")), {}).get("verdict")
        == "KEEP"
        and (
            str(item.get("item_id", "")) not in strategy_exclusion_by_id
            or (
                checker_exclusions_do_not_backfill
                and str(item.get("item_id", "")) in checker_repair_ids
            )
        )
    ]
    selected_phrase_ids = _select_delivery_budget_item_ids(
        phrase_budget_candidates,
        limit=delivery_budget.get("phrase_limit"),
        ownership_by_id=ownership_by_id,
        fitness_by_id=fitness_by_id,
        main_ids=main_ids,
        deduplicate_concepts=True,
    )
    budget_excluded_phrase_ids: set[str] = set()
    for item in phrase_budget_candidates:
        item_id = str(item.get("item_id", ""))
        if (
            item_id in selected_phrase_ids
            or item_id in strategy_exclusion_by_id
        ):
            continue
        budget_excluded_phrase_ids.add(item_id)
        strategy_exclusion_by_id[item_id] = {
            "item_id": item_id,
            "category": DELIVERY_BUDGET_EXCLUSION_CATEGORY,
            "reason": (
                "Planning-only because the explicit delivery word limit allows "
                "a smaller semantic obligation set."
            ),
            "origin": "delivery_budget",
        }
    strategy_exclusion_ids = set(strategy_exclusion_by_id)
    writer_items: list[dict[str, Any]] = []
    phrases: list[dict[str, Any]] = []
    semantic_concepts: list[dict[str, str]] = []
    for source_item in inventory:
        item_id = str(source_item.get("item_id", ""))
        item_type = source_item.get("item_type")
        if (
            item_type not in SEMANTIC_FITNESS_ITEM_TYPES
            or fitness_by_id.get(item_id, {}).get("verdict") != "KEEP"
        ):
            continue
        if item_id in strategy_exclusion_ids:
            continue
        fitness_row = fitness_by_id.get(item_id)
        coverage_row = coverage_by_id.get(item_id)
        owner = ownership_by_id.get(item_id, {})
        concept = fitness_row.get("semantic_concept")
        row = _writer_requirement(
            source_item,
            owner,
            coverage_row,
            semantic_concept=concept,
            fitness_reason_codes=(
                list(fitness_row.get("reason_codes", []))
                if isinstance(fitness_row, dict)
                else None
            ),
        )
        phrases.append(row)
        semantic_concepts.append({
            "item_id": item_id,
            "semantic_concept": str(concept),
        })
        # ``items`` remains the legacy phrase-only compatibility view.  The v2
        # handoff uses the typed arrays above, so zonal data is not duplicated.
        if coverage_row:
            writer_items.append(row)

    source_lemmas = [
        item for item in inventory if item.get("item_type") == "zonal_lemma"
    ]
    source_directives = [
        item for item in inventory if item.get("item_type") == "zone_directive"
    ]
    lemma_selection = build_phrase_first_lemma_selection(
        source_lemmas,
        phrases,
        source_directives,
    )
    raw_residual_sources = list(lemma_selection["residual_lemmas"])
    raw_residual_lemmas = [
        _writer_requirement(
            source_item,
            ownership_by_id.get(str(source_item.get("item_id", "")), {}),
            coverage_by_id.get(str(source_item.get("item_id", ""))),
            semantic_concept=source_item.get("text"),
        )
        for source_item in raw_residual_sources
    ]
    unresolved_zonal_ids = sorted(
        str(row.get("item_id", ""))
        for row in raw_residual_lemmas
        if ownership_by_id.get(str(row.get("item_id", "")), {}).get(
            "disposition"
        ) in {"blocked", "defer_user_decision"}
    )
    if unresolved_zonal_ids:
        raise ValueError(
            "writer_ready_semantic_pack_unresolved_zonal_disposition:"
            + ",".join(unresolved_zonal_ids)
        )
    architecture_selected_residual_ids = {
        str(row.get("item_id", ""))
        for row in raw_residual_lemmas
        if ownership_by_id.get(str(row.get("item_id", "")), {}).get(
            "disposition"
        ) in IMPLEMENTED_DISPOSITIONS
        and str(row.get("item_id", "")) in coverage_by_id
    }
    residual_budget_candidates = [
        row
        for row in raw_residual_sources
        if str(row.get("item_id", "")) in architecture_selected_residual_ids
    ]
    residual_capacity = (
        max(
            0,
            int(delivery_budget["combined_obligation_limit"])
            - len(selected_phrase_ids),
        )
        if delivery_budget.get("status") == "applied"
        else delivery_budget.get("residual_lemma_limit")
    )
    delivery_budget["effective_residual_lemma_limit"] = residual_capacity
    selected_residual_ids = _select_delivery_budget_item_ids(
        residual_budget_candidates,
        limit=residual_capacity,
        ownership_by_id=ownership_by_id,
        fitness_by_id=fitness_by_id,
        main_ids=main_ids,
    )
    budget_excluded_lemma_ids = (
        architecture_selected_residual_ids - selected_residual_ids
    )
    for item_id in budget_excluded_lemma_ids:
        strategy_exclusion_by_id[item_id] = {
            "item_id": item_id,
            "category": DELIVERY_BUDGET_EXCLUSION_CATEGORY,
            "reason": (
                "Planning-only because the explicit delivery word limit caps "
                "residual zonal-lemma obligations."
            ),
            "origin": "delivery_budget",
        }
        strategy_exclusion_ids.add(item_id)
    architecture_planning_only_count = (
        len(raw_residual_lemmas) - len(selected_residual_ids)
    )
    zonal_lemmas = [
        row
        for row in raw_residual_lemmas
        if str(row.get("item_id", "")) in selected_residual_ids
    ]
    zone_directives = [
        _writer_requirement(
            row,
            ownership_by_id.get(str(row.get("parent_item_id", "")), {}),
            None,
            semantic_concept=row.get("text"),
        )
        for row in lemma_selection["residual_zone_directives"]
        if str(row.get("parent_item_id", "")) in selected_residual_ids
    ]
    lemma_selection["residual_lemmas"] = zonal_lemmas
    lemma_selection["residual_zone_directives"] = zone_directives
    lemma_selection["residual_lemma_count"] = len(zonal_lemmas)
    lemma_selection["controlled_candidate_count"] -= (
        architecture_planning_only_count
    )
    lemma_selection["planning_only_lemma_count"] += (
        architecture_planning_only_count
    )
    writer_semantic_ids = {
        str(row.get("item_id", ""))
        for row in [*zonal_lemmas, *zone_directives, *phrases]
    }

    projected_ownership = [
        {
            "item_id": str(row.get("item_id", "")),
            "aspect_id": row.get("aspect_id"),
            "disposition": row.get("disposition"),
            "reason": row.get("reason"),
            "target_blocks": list(row.get("target_blocks", [])),
        }
        for row in design.get("ownership_map", [])
        if isinstance(row, dict) and str(row.get("item_id", "")) in writer_semantic_ids
    ]
    projected_ownership_ids = {
        str(row.get("item_id", "")) for row in projected_ownership
    }
    for directive in zone_directives:
        item_id = str(directive.get("item_id", ""))
        if item_id in projected_ownership_ids:
            continue
        parent_id = str(directive.get("parent_item_id", ""))
        parent_owner = ownership_by_id.get(parent_id, {})
        projected_ownership.append({
            "item_id": item_id,
            "aspect_id": parent_owner.get("aspect_id"),
            "disposition": parent_owner.get("disposition"),
            "reason": "Runtime-derived zone constraint from its parent lemma.",
            "target_blocks": list(parent_owner.get("target_blocks", [])),
        })
        projected_ownership_ids.add(item_id)
    projected_coverage = [
        {
            "item_id": str(row.get("item_id", "")),
            "planned_action": row.get("planned_action"),
            "target_blocks": list(row.get("target_blocks", [])),
            "natural_use_rule": row.get("natural_use_rule"),
            "semantic_concept": row.get("semantic_concept"),
        }
        for row in design.get("coverage_contract", [])
        if isinstance(row, dict) and str(row.get("item_id", "")) in writer_semantic_ids
    ]
    projected_aspects: list[dict[str, Any]] = []
    for row in design.get("aspect_map", []):
        if not isinstance(row, dict):
            continue
        retained_source_ids = [
            str(value)
            for value in row.get("source_item_ids", [])
            if str(value) in writer_semantic_ids
        ]
        if (
            not _nonempty_text(row.get("aspect_id"))
            or not _nonempty_text(row.get("name"))
            or not _nonempty_text(row.get("reader_job"))
            or not _nonempty_text(row.get("main_claim"))
            or not _nonempty_text(row.get("new_information"))
        ):
            continue
        projected_aspects.append({
            "aspect_id": row.get("aspect_id"),
            "name": row.get("name"),
            "reader_job": row.get("reader_job"),
            "main_claim": row.get("main_claim"),
            "new_information": row.get("new_information"),
            "source_item_ids": retained_source_ids,
            "planning_source_item_count": len(row.get("source_item_ids", [])),
        })
    projected_queries: list[dict[str, Any]] = []
    for row in design.get("query_set", []):
        if not isinstance(row, dict):
            continue
        retained_source_ids = [
            str(value)
            for value in row.get("source_item_ids", [])
            if str(value) in writer_semantic_ids
        ]
        if (
            not _nonempty_text(row.get("query_id"))
            or not _nonempty_text(row.get("text"))
            or not _nonempty_text(row.get("intent"))
        ):
            continue
        projected_queries.append({
            "query_id": row.get("query_id"),
            "text": row.get("text"),
            "intent": row.get("intent"),
            "source_item_ids": retained_source_ids,
            "planning_source_item_count": len(row.get("source_item_ids", [])),
        })
    volume_guidance = [
        _writer_volume_guidance(item)
        for item in inventory
        if item.get("item_type") in {"zone_volume_guidance", "symbol_delta"}
    ]

    main_ids = {
        str(value)
        for value in design.get("semantic_strategy", {}).get(
            "main_semantic_item_ids", []
        )
        if str(value).strip()
    }
    for row in [*zonal_lemmas, *phrases]:
        row["semantic_role"] = "main" if row["item_id"] in main_ids else "supporting"
    for row in zone_directives:
        row["copywriting_scope"] = (
            "reduction_only"
            if row.get("planned_action") == "reduce_or_remove"
            else "required"
        )
    optimization_policy = compile_semantic_optimization_policy(
        zonal_lemmas,
        phrases,
        zone_directives,
        design.get("semantic_strategy", {}),
    )
    policy_by_id = {
        row["item_id"]: row for row in optimization_policy["items"]
    }
    for row in [*zonal_lemmas, *phrases]:
        requirement = policy_by_id[row["item_id"]]
        row["copywriting_scope"] = requirement["copywriting_scope"]
        row["optimization_tier"] = requirement["tier"]
        row["coverage_group"] = requirement["coverage_group"]
        row["density_group"] = requirement["density_group"]
        row["coverage_target_ratio"] = requirement["coverage_target_ratio"]
        row["density_target_ratio"] = requirement["density_target_ratio"]
        row["recommended_occurrences"] = requirement["recommended_occurrences"]

    keep_count = sum(row.get("verdict") == "KEEP" for row in fitness_rows)
    reject_count = sum(row.get("verdict") == "REJECT" for row in fitness_rows)
    review_count = sum(row.get("verdict") == "REVIEW" for row in fitness_rows)
    budget_excluded_item_ids = sorted(
        budget_excluded_phrase_ids | budget_excluded_lemma_ids
    )
    delivery_budget = {
        **delivery_budget,
        "source_phrase_candidate_count": len(phrase_budget_candidates),
        "selected_phrase_count": len(phrases),
        "budget_excluded_phrase_count": len(budget_excluded_phrase_ids),
        "source_residual_lemma_candidate_count": len(
            residual_budget_candidates
        ),
        "selected_residual_lemma_count": len(zonal_lemmas),
        "budget_excluded_residual_lemma_count": len(
            budget_excluded_lemma_ids
        ),
        "budget_excluded_item_count": len(budget_excluded_item_ids),
        "budget_excluded_item_ids_sha256": stable_hash(
            budget_excluded_item_ids
        ),
    }
    semantic_design_sha256 = _semantic_design_binding_sha256(design)
    strategy_exclusion_rows = [
        {
            **strategy_exclusion_by_id[item_id],
            "text": str(inventory_by_id.get(item_id, {}).get("text", "")),
            "item_type": inventory_by_id.get(item_id, {}).get("item_type"),
            "source": _writer_source_ref(inventory_by_id.get(item_id, {})),
        }
        for item_id in sorted(strategy_exclusion_ids)
    ]
    task_context = _writer_task_context(design.get("task_context", {}))
    strategy_review_projection = build_writer_strategy_review_projection(
        task_context=task_context,
        semantic_design_sha256=semantic_design_sha256,
        phrases=phrases,
        strategy_exclusions=strategy_exclusion_rows,
        review_policy=resolved_strategy_review_policy,
    )
    payload: dict[str, Any] = {
        "schema_version": 2,
        "artifact_type": "writer_ready_semantic_pack",
        "status": "ready",
        "source_intake_sha256": intake.get("contract_sha256"),
        "semantic_design_sha256": semantic_design_sha256,
        "semantic_fitness_review_sha256": fitness_review.get("review_sha256"),
        "semantic_fitness_task_context_sha256": fitness_review.get(
            "task_context_sha256"
        ),
        "phrase_realization_policy": dict(PHRASE_REALIZATION_POLICY),
        "zonal_lemma_realization_policy": dict(ZONAL_LEMMA_REALIZATION_POLICY),
        "producer_run_id": design.get("producer_run_id"),
        "primary_reviewer_run_id": fitness_review.get("primary_reviewer_run_id"),
        "independent_review_gate": fitness_review.get("independent_review_gate"),
        "independent_review_status": fitness_review.get(
            "independent_review_status"
        ),
        "independent_reviewer_run_id": fitness_review.get(
            "independent_reviewer_run_id"
        ),
        "query_set_sha256": stable_hash(design.get("query_set", [])),
        "aspect_map_sha256": stable_hash(design.get("aspect_map", [])),
        "coverage_contract_sha256": stable_hash(design.get("coverage_contract", [])),
        "semantic_strategy_sha256": stable_hash(design.get("semantic_strategy", {})),
        "semantic_strategy": _safe_guidance_value(design.get("semantic_strategy", {})),
        "task_context": task_context,
        "delivery_semantic_budget": delivery_budget,
        "strategy_exclusions": strategy_exclusion_rows,
        "strategy_review_projection": strategy_review_projection,
        "semantic_sequence": ["approved_phrases", "trimmed_literal_intersection", "residual_zonal_lemmas"],
        "lemma_selection_summary": {
            key: lemma_selection[key]
            for key in (
                "selection_policy",
                "source_zonal_lemma_count",
                "controlled_candidate_count",
                "covered_by_approved_phrase_count",
                "residual_lemma_count",
                "planning_only_lemma_count",
            )
        },
        "lemma_phrase_intersections": lemma_selection["intersections"],
        "optimization_policy": optimization_policy,
        "queries": projected_queries,
        "aspects": projected_aspects,
        "ownership": projected_ownership,
        "coverage": projected_coverage,
        "sibling_exclusions": _safe_guidance_value(
            design.get("sibling_exclusions", [])
        ),
        "zonal_lemmas": zonal_lemmas,
        "zone_directives": zone_directives,
        "phrases": phrases,
        "semantic_concepts": semantic_concepts,
        "volume_guidance": volume_guidance,
        "reviewed_item_count": len(fitness_rows),
        "keep_item_count": keep_count,
        "rejected_item_count": reject_count,
        "excluded_review_item_count": review_count,
        "unresolved_review_item_count": 0,
        "writer_ready_item_count": len(writer_items),
        "items": writer_items,
    }
    payload["export_sha256"] = stable_hash(payload)
    return payload


def validate_writer_ready_semantic_pack(
    pack: Any,
    *,
    intake: dict[str, Any] | None = None,
    design: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate internal shape and, when supplied, canonical source equality."""
    blockers: list[str] = []
    if not isinstance(pack, dict):
        return {
            "artifact_type": "writer_ready_semantic_pack_validation",
            "status": "fail",
            "blockers": ["writer_ready_semantic_pack_object_required"],
        }
    if pack.get("schema_version") != 2:
        blockers.append("writer_ready_semantic_pack_schema_version_invalid")
    if pack.get("artifact_type") != "writer_ready_semantic_pack":
        blockers.append("writer_ready_semantic_pack_artifact_type_invalid")
    if pack.get("status") != "ready":
        blockers.append("writer_ready_semantic_pack_not_ready")
    for field in (
        "source_intake_sha256",
        "semantic_design_sha256",
        "semantic_fitness_review_sha256",
        "semantic_fitness_task_context_sha256",
        "query_set_sha256",
        "aspect_map_sha256",
        "coverage_contract_sha256",
        "semantic_strategy_sha256",
    ):
        value = pack.get(field)
        if not isinstance(value, str) or len(value) != 64:
            blockers.append(f"writer_ready_semantic_pack_binding_invalid:{field}")
    if pack.get("phrase_realization_policy") != PHRASE_REALIZATION_POLICY:
        blockers.append("writer_ready_semantic_pack_phrase_policy_invalid")
    if pack.get("zonal_lemma_realization_policy") != ZONAL_LEMMA_REALIZATION_POLICY:
        blockers.append("writer_ready_semantic_pack_zonal_policy_invalid")
    if pack.get("semantic_sequence") != [
        "approved_phrases",
        "trimmed_literal_intersection",
        "residual_zonal_lemmas",
    ]:
        blockers.append("writer_ready_semantic_pack_sequence_invalid")
    task_context = pack.get("task_context")
    task_context_invalid = not isinstance(task_context, dict)
    if isinstance(task_context, dict):
        for key, value in task_context.items():
            if key == "constraints":
                if not isinstance(value, dict):
                    task_context_invalid = True
            elif key not in MODEL_TASK_CONTEXT_FIELDS or not _nonempty_text(value):
                task_context_invalid = True
    if task_context_invalid:
        blockers.append("writer_ready_semantic_pack_task_context_invalid")
        task_context = {}
    delivery_budget = pack.get("delivery_semantic_budget")
    if (
        not isinstance(delivery_budget, dict)
        or delivery_budget.get("schema_version") != 1
        or delivery_budget.get("status") not in {"applied", "not_applied"}
        or delivery_budget.get("policy") != DELIVERY_SEMANTIC_BUDGET_POLICY
    ):
        blockers.append("writer_ready_semantic_pack_delivery_budget_invalid")
        delivery_budget = {}
    strategy_exclusions = pack.get("strategy_exclusions", [])
    if not isinstance(strategy_exclusions, list) or any(
        not isinstance(row, dict) for row in strategy_exclusions
    ):
        blockers.append("writer_ready_semantic_pack_strategy_exclusions_invalid")
        strategy_exclusions = []
    strategy_exclusion_ids = [
        str(row.get("item_id", "")) for row in strategy_exclusions
    ]
    if (
        any(not value for value in strategy_exclusion_ids)
        or _duplicates(strategy_exclusion_ids)
    ):
        blockers.append("writer_ready_semantic_pack_strategy_exclusion_ids_invalid")
    for row in strategy_exclusions:
        origin = row.get("origin")
        item_type = row.get("item_type")
        if (
            origin not in {"semantic_design", "checker_repair", "delivery_budget"}
            or not _nonempty_text(row.get("reason"))
            or not _nonempty_text(row.get("text"))
            or (
                item_type not in SEMANTIC_FITNESS_ITEM_TYPES
                and not (origin == "delivery_budget" and item_type == "zonal_lemma")
            )
            or not isinstance(row.get("source"), dict)
        ):
            blockers.append(
                "writer_ready_semantic_pack_strategy_exclusion_invalid:"
                + str(row.get("item_id", ""))
            )
        category = row.get("category")
        if origin == "semantic_design":
            if category != "semantic_design_planning_only":
                blockers.append(
                    "writer_ready_semantic_pack_strategy_exclusion_category_invalid:"
                    + str(row.get("item_id", ""))
                )
        elif origin == "delivery_budget":
            if category != DELIVERY_BUDGET_EXCLUSION_CATEGORY:
                blockers.append(
                    "writer_ready_semantic_pack_strategy_exclusion_category_invalid:"
                    + str(row.get("item_id", ""))
                )
        elif category not in WRITER_STRATEGY_EXCLUSION_CATEGORIES:
            blockers.append(
                "writer_ready_semantic_pack_strategy_exclusion_category_invalid:"
                + str(row.get("item_id", ""))
            )
    strategy_review_projection = pack.get("strategy_review_projection")
    if not isinstance(strategy_review_projection, dict):
        blockers.append("writer_ready_semantic_pack_strategy_projection_invalid")
        strategy_review_projection = {}
    try:
        resolved_strategy_review_policy = (
            _resolve_writer_strategy_review_policy(
                strategy_review_projection.get("review_policy")
            )
        )
    except ValueError:
        blockers.append(
            "writer_ready_semantic_pack_strategy_projection_policy_unsupported"
        )
        resolved_strategy_review_policy = dict(
            WRITER_STRATEGY_REVIEW_POLICY
        )
    projection_hash = strategy_review_projection.get("projection_sha256")
    if (
        not isinstance(projection_hash, str)
        or len(projection_hash) != 64
        or stable_hash(
            _without_hash(strategy_review_projection, "projection_sha256")
        )
        != projection_hash
        or strategy_review_projection.get("review_policy")
        != resolved_strategy_review_policy
        or strategy_review_projection.get("task_context") != task_context
        or strategy_review_projection.get("semantic_design_sha256")
        != pack.get("semantic_design_sha256")
    ):
        blockers.append("writer_ready_semantic_pack_strategy_projection_invalid")
    if not _nonempty_text(pack.get("primary_reviewer_run_id")):
        blockers.append("writer_ready_semantic_pack_primary_reviewer_missing")
    gate = pack.get("independent_review_gate")
    if not isinstance(gate, dict):
        blockers.append("writer_ready_semantic_pack_review_gate_missing")
        gate = {}
    review_status = pack.get("independent_review_status")
    if review_status not in {"not_required", "completed"}:
        blockers.append("writer_ready_semantic_pack_review_status_invalid")
    if gate.get("independent_review_required") is True:
        if review_status != "completed" or not _nonempty_text(
            pack.get("independent_reviewer_run_id")
        ):
            blockers.append("writer_ready_semantic_pack_independent_review_missing")
    elif pack.get("independent_reviewer_run_id") is not None:
        blockers.append("writer_ready_semantic_pack_unneeded_reviewer_present")

    typed_rows: dict[str, list[dict[str, Any]]] = {}
    for field in ("zonal_lemmas", "zone_directives", "phrases", "ownership", "coverage"):
        value = pack.get(field)
        if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
            blockers.append(f"writer_ready_semantic_pack_array_invalid:{field}")
            value = []
        typed_rows[field] = value
    zonal_ids = [str(row.get("item_id", "")) for row in typed_rows["zonal_lemmas"]]
    directive_ids = [str(row.get("item_id", "")) for row in typed_rows["zone_directives"]]
    phrase_ids = [str(row.get("item_id", "")) for row in typed_rows["phrases"]]
    semantic_ids = zonal_ids + directive_ids + phrase_ids
    if any(not value for value in semantic_ids) or _duplicates(semantic_ids):
        blockers.append("writer_ready_semantic_pack_semantic_item_ids_invalid")
    if set(strategy_exclusion_ids) & set(semantic_ids):
        blockers.append("writer_ready_semantic_pack_strategy_exclusion_leaked")

    expected_delivery_budget = _delivery_semantic_budget_spec(task_context)
    delivery_budget_required_fields = {
        "source_phrase_candidate_count",
        "selected_phrase_count",
        "budget_excluded_phrase_count",
        "source_residual_lemma_candidate_count",
        "selected_residual_lemma_count",
        "budget_excluded_residual_lemma_count",
        "budget_excluded_item_count",
    }
    if any(
        delivery_budget.get(key) != expected_delivery_budget.get(key)
        for key in expected_delivery_budget
    ) or any(
        not isinstance(delivery_budget.get(key), int)
        or isinstance(delivery_budget.get(key), bool)
        or delivery_budget.get(key, -1) < 0
        for key in delivery_budget_required_fields
    ):
        blockers.append("writer_ready_semantic_pack_delivery_budget_invalid")
    if delivery_budget.get("status") == "applied" and (
        not isinstance(
            delivery_budget.get("effective_residual_lemma_limit"), int
        )
        or isinstance(
            delivery_budget.get("effective_residual_lemma_limit"), bool
        )
        or delivery_budget.get("effective_residual_lemma_limit", -1) < 0
    ):
        blockers.append("writer_ready_semantic_pack_delivery_budget_invalid")
    budget_exclusion_rows = [
        row
        for row in strategy_exclusions
        if row.get("origin") == "delivery_budget"
    ]
    budget_phrase_rows = [
        row
        for row in budget_exclusion_rows
        if row.get("item_type") in SEMANTIC_FITNESS_ITEM_TYPES
    ]
    budget_lemma_rows = [
        row
        for row in budget_exclusion_rows
        if row.get("item_type") == "zonal_lemma"
    ]
    budget_exclusion_ids = sorted(
        str(row.get("item_id", "")) for row in budget_exclusion_rows
    )
    checker_phrase_rows = [
        row
        for row in strategy_exclusions
        if row.get("origin") == "checker_repair"
        and row.get("item_type") in SEMANTIC_FITNESS_ITEM_TYPES
    ]
    checker_exclusions_do_not_backfill = (
        resolved_strategy_review_policy.get(
            "checker_exclusions_do_not_backfill_budget"
        )
        is True
    )
    budget_count_mismatch = (
        len(budget_exclusion_rows)
        != len(budget_phrase_rows) + len(budget_lemma_rows)
        or delivery_budget.get("selected_phrase_count") != len(phrase_ids)
        or delivery_budget.get("budget_excluded_phrase_count")
        != len(budget_phrase_rows)
        or delivery_budget.get("source_phrase_candidate_count")
        != (
            len(phrase_ids)
            + len(budget_phrase_rows)
            + (
                len(checker_phrase_rows)
                if checker_exclusions_do_not_backfill
                else 0
            )
        )
        or delivery_budget.get("selected_residual_lemma_count")
        != len(zonal_ids)
        or delivery_budget.get("budget_excluded_residual_lemma_count")
        != len(budget_lemma_rows)
        or delivery_budget.get("source_residual_lemma_candidate_count")
        != len(zonal_ids) + len(budget_lemma_rows)
        or delivery_budget.get("budget_excluded_item_count")
        != len(budget_exclusion_rows)
        or delivery_budget.get("budget_excluded_item_ids_sha256")
        != stable_hash(budget_exclusion_ids)
    )
    if budget_count_mismatch:
        blockers.append("writer_ready_semantic_pack_delivery_budget_counts_invalid")
    if delivery_budget.get("status") == "not_applied" and budget_exclusion_rows:
        blockers.append("writer_ready_semantic_pack_unexpected_budget_exclusion")
    if delivery_budget.get("status") == "applied" and (
        len(phrase_ids) > int(delivery_budget.get("phrase_limit") or 0)
        or len(zonal_ids)
        > int(delivery_budget.get("effective_residual_lemma_limit") or 0)
        or len(phrase_ids) + len(zonal_ids)
        > int(delivery_budget.get("combined_obligation_limit") or 0)
    ):
        blockers.append("writer_ready_semantic_pack_delivery_budget_limit_exceeded")
    projected_active_ids = [
        str(row.get("item_id", ""))
        for row in strategy_review_projection.get("active_items", [])
        if isinstance(row, dict)
    ]
    projected_exclusion_ids = [
        str(row.get("item_id", ""))
        for row in strategy_review_projection.get("existing_exclusions", [])
        if isinstance(row, dict)
    ]
    expected_strategy_review_projection = build_writer_strategy_review_projection(
        task_context=task_context,
        semantic_design_sha256=str(pack.get("semantic_design_sha256", "")),
        phrases=typed_rows["phrases"],
        strategy_exclusions=strategy_exclusions,
        review_policy=resolved_strategy_review_policy,
    )
    expected_projected_active_ids = [
        str(row.get("item_id", ""))
        for row in expected_strategy_review_projection.get("active_items", [])
        if isinstance(row, dict)
    ]
    if (
        strategy_review_projection != expected_strategy_review_projection
        or projected_active_ids != expected_projected_active_ids
    ):
        blockers.append(
            "writer_ready_semantic_pack_strategy_projection_active_mismatch"
        )
    expected_projected_exclusion_ids = [
        str(row.get("item_id", ""))
        for row in strategy_exclusions
        if row.get("origin") != "delivery_budget"
    ]
    if projected_exclusion_ids != expected_projected_exclusion_ids:
        blockers.append(
            "writer_ready_semantic_pack_strategy_projection_exclusion_mismatch"
        )
    selection_summary = pack.get("lemma_selection_summary")
    intersections = pack.get("lemma_phrase_intersections")
    if not isinstance(selection_summary, dict):
        blockers.append("writer_ready_semantic_pack_lemma_selection_summary_missing")
        selection_summary = {}
    if not isinstance(intersections, list) or any(
        not isinstance(row, dict) for row in intersections
    ):
        blockers.append("writer_ready_semantic_pack_lemma_intersections_invalid")
        intersections = []
    intersection_lemma_ids = [str(row.get("lemma_item_id", "")) for row in intersections]
    if any(not value for value in intersection_lemma_ids) or _duplicates(intersection_lemma_ids):
        blockers.append("writer_ready_semantic_pack_intersection_lemma_ids_invalid")
    if set(intersection_lemma_ids) & set(zonal_ids):
        blockers.append("writer_ready_semantic_pack_intersection_residual_overlap")
    for row in intersections:
        phrase_refs = [str(value) for value in row.get("phrase_item_ids", [])]
        if (
            row.get("method") != "trimmed_literal_contiguous_tokens"
            or not phrase_refs
            or set(phrase_refs) - set(phrase_ids)
        ):
            blockers.append("writer_ready_semantic_pack_intersection_binding_invalid")
    source_count = selection_summary.get("source_zonal_lemma_count")
    controlled_count = selection_summary.get("controlled_candidate_count")
    covered_count = selection_summary.get("covered_by_approved_phrase_count")
    residual_count = selection_summary.get("residual_lemma_count")
    planning_count = selection_summary.get("planning_only_lemma_count")
    if (
        not all(isinstance(value, int) and not isinstance(value, bool) and value >= 0 for value in (
            source_count, controlled_count, covered_count, residual_count, planning_count
        ))
        or residual_count != len(zonal_ids)
        or covered_count != len(intersections)
        or controlled_count != residual_count + covered_count
        or source_count != controlled_count + planning_count
    ):
        blockers.append("writer_ready_semantic_pack_lemma_selection_counts_invalid")
    for row in typed_rows["zone_directives"]:
        if (
            str(row.get("parent_item_id", "")) not in set(zonal_ids)
            or str(row.get("zone", "")).upper() not in WRITER_CONTROL_ZONES
        ):
            blockers.append("writer_ready_semantic_pack_residual_directive_invalid")
    optimization_policy = pack.get("optimization_policy")
    if not isinstance(optimization_policy, dict):
        blockers.append("writer_ready_semantic_pack_optimization_policy_missing")
    else:
        expected_policy = compile_semantic_optimization_policy(
            typed_rows["zonal_lemmas"],
            typed_rows["phrases"],
            typed_rows["zone_directives"],
            pack.get("semantic_strategy", {}),
        )
        if optimization_policy != expected_policy:
            blockers.append("writer_ready_semantic_pack_optimization_policy_mismatch")
        policy_ids = [
            str(row.get("item_id", ""))
            for row in optimization_policy.get("items", [])
            if isinstance(row, dict)
        ]
        if policy_ids != zonal_ids + phrase_ids:
            blockers.append("writer_ready_semantic_pack_optimization_inventory_mismatch")
    for field in ("queries", "aspects"):
        rows = pack.get(field)
        if not isinstance(rows, list) or any(
            not isinstance(row, dict) for row in rows
        ):
            blockers.append(f"writer_ready_semantic_pack_array_invalid:{field}")
            continue
        for index, row in enumerate(rows, start=1):
            required_text_fields = (
                ("query_id", "text", "intent")
                if field == "queries"
                else (
                    "aspect_id",
                    "name",
                    "reader_job",
                    "main_claim",
                    "new_information",
                )
            )
            for required_field in required_text_fields:
                if not _nonempty_text(row.get(required_field)):
                    blockers.append(
                        f"writer_ready_semantic_pack_{field}_empty:"
                        f"{index}:{required_field}"
                    )
            source_ids = row.get("source_item_ids")
            planning_source_count = row.get("planning_source_item_count")
            if not isinstance(source_ids, list) or (
                not source_ids
                and not (
                    isinstance(planning_source_count, int)
                    and not isinstance(planning_source_count, bool)
                    and planning_source_count > 0
                )
            ):
                blockers.append(
                    f"writer_ready_semantic_pack_{field}_ungrounded:{index}"
                )
            else:
                normalized_source_ids = [str(value) for value in source_ids]
                if (
                    any(not value for value in normalized_source_ids)
                    or _duplicates(normalized_source_ids)
                ):
                    blockers.append(
                        f"writer_ready_semantic_pack_{field}_source_ids_invalid:"
                        f"{index}"
                    )
                if set(normalized_source_ids) - set(semantic_ids):
                    blockers.append(
                        f"writer_ready_semantic_pack_{field}_nonkeep_source:{index}"
                    )
    for row in typed_rows["phrases"]:
        if row.get("item_type") not in SEMANTIC_FITNESS_ITEM_TYPES:
            blockers.append("writer_ready_semantic_pack_phrase_type_invalid")
        if row.get("fitness_verdict") in {"REVIEW", "REJECT"} or row.get(
            "verdict"
        ) in {"REVIEW", "REJECT"}:
            blockers.append("writer_ready_semantic_pack_nonkeep_phrase_present")
    ownership_ids = [
        str(row.get("item_id", "")) for row in typed_rows["ownership"]
    ]
    if set(ownership_ids) != set(semantic_ids) or _duplicates(ownership_ids):
        blockers.append("writer_ready_semantic_pack_ownership_binding_mismatch")
    coverage_ids = [str(row.get("item_id", "")) for row in typed_rows["coverage"]]
    if set(coverage_ids) - set(semantic_ids) or _duplicates(coverage_ids):
        blockers.append("writer_ready_semantic_pack_coverage_binding_mismatch")
    if set(strategy_exclusion_ids) & set(coverage_ids):
        blockers.append("writer_ready_semantic_pack_strategy_exclusion_covered")

    concepts = pack.get("semantic_concepts")
    if not isinstance(concepts, list) or any(not isinstance(row, dict) for row in concepts):
        blockers.append("writer_ready_semantic_pack_concepts_invalid")
        concepts = []
    concept_ids = [str(row.get("item_id", "")) for row in concepts]
    if set(concept_ids) != set(phrase_ids) or _duplicates(concept_ids):
        blockers.append("writer_ready_semantic_pack_concept_binding_mismatch")
    fitness_strategy_exclusion_ids = {
        str(row.get("item_id", ""))
        for row in strategy_exclusions
        if row.get("item_type") in SEMANTIC_FITNESS_ITEM_TYPES
    }
    if pack.get("keep_item_count") != len(phrase_ids) + len(
        fitness_strategy_exclusion_ids
    ):
        blockers.append("writer_ready_semantic_pack_keep_count_mismatch")
    reviewed_count = pack.get("reviewed_item_count")
    rejected_count = pack.get("rejected_item_count")
    excluded_review_count = pack.get("excluded_review_item_count")
    unresolved_review_count = pack.get("unresolved_review_item_count")
    if (
        not isinstance(reviewed_count, int)
        or not isinstance(rejected_count, int)
        or not isinstance(excluded_review_count, int)
        or not isinstance(unresolved_review_count, int)
    ):
        blockers.append("writer_ready_semantic_pack_review_counts_invalid")
    elif reviewed_count != (
        pack.get("keep_item_count") + rejected_count + excluded_review_count
    ):
        blockers.append("writer_ready_semantic_pack_review_count_mismatch")
    if unresolved_review_count != 0:
        blockers.append("writer_ready_semantic_pack_unresolved_review_present")
    if (
        excluded_review_count
        and pack.get("independent_review_status") != "not_required"
    ):
        blockers.append("writer_ready_semantic_pack_excluded_review_status_invalid")
    compatibility_items = pack.get("items")
    if not isinstance(compatibility_items, list) or any(
        not isinstance(row, dict) for row in compatibility_items
    ):
        blockers.append("writer_ready_semantic_pack_compatibility_items_invalid")
        compatibility_items = []
    if pack.get("writer_ready_item_count") != len(compatibility_items):
        blockers.append("writer_ready_semantic_pack_writer_count_mismatch")
    if any(
        str(row.get("item_id", "")) not in set(phrase_ids)
        for row in compatibility_items
    ):
        blockers.append("writer_ready_semantic_pack_compatibility_item_not_phrase")
    if set(strategy_exclusion_ids) & {
        str(row.get("item_id", "")) for row in compatibility_items
    }:
        blockers.append("writer_ready_semantic_pack_strategy_exclusion_in_items")

    claimed_hash = pack.get("export_sha256")
    if not isinstance(claimed_hash, str) or len(claimed_hash) != 64:
        blockers.append("writer_ready_semantic_pack_hash_invalid")
    elif stable_hash(_without_hash(pack, "export_sha256")) != claimed_hash:
        blockers.append("writer_ready_semantic_pack_hash_mismatch")
    if (intake is None) != (design is None):
        blockers.append("writer_ready_semantic_pack_canonical_dependencies_incomplete")
    elif isinstance(intake, dict) and isinstance(design, dict):
        try:
            expected_pack = build_writer_ready_semantic_pack(
                intake,
                design,
                strategy_exclusions=[
                    row
                    for row in strategy_exclusions
                    if row.get("origin") == "checker_repair"
                ],
                strategy_review_policy=resolved_strategy_review_policy,
            )
        except (TypeError, ValueError) as exc:
            blockers.append(
                "writer_ready_semantic_pack_canonical_rebuild_failed:"
                + str(exc).split(":", 1)[0]
            )
        else:
            if pack != expected_pack:
                blockers.append("writer_ready_semantic_pack_canonical_rebuild_mismatch")
    result = {
        "artifact_type": "writer_ready_semantic_pack_validation",
        "status": "pass" if not blockers else "fail",
        "source_intake_sha256": pack.get("source_intake_sha256"),
        "semantic_design_sha256": pack.get("semantic_design_sha256"),
        "semantic_fitness_review_sha256": pack.get(
            "semantic_fitness_review_sha256"
        ),
        "semantic_item_count": len(semantic_ids),
        "blockers": sorted(set(blockers)),
    }
    result["validation_sha256"] = stable_hash(result)
    return result


def build_writer_ready_semantic_export(
    intake: dict[str, Any],
    design: dict[str, Any],
    run_root: str | Path | None = None,
    strategy_exclusions: Any = None,
    strategy_review_policy: Any = None,
) -> dict[str, Any]:
    """Backward-compatible entry point returning writer-ready pack v2."""
    return build_writer_ready_semantic_pack(
        intake,
        design,
        run_root=run_root,
        strategy_exclusions=strategy_exclusions,
        strategy_review_policy=strategy_review_policy,
    )


def writer_pack_coverage_requirements(
    pack: dict[str, Any],
) -> list[dict[str, Any]]:
    """Return the deterministic coverage projection for a writer-ready pack."""

    coverage_by_id = {
        str(row.get("item_id", "")): row
        for row in pack.get("coverage", [])
        if isinstance(row, dict)
    }
    typed_rows = [
        row
        for field in ("zonal_lemmas", "phrases")
        for row in pack.get(field, [])
        if isinstance(row, dict)
        and row.get("copywriting_scope") != "ignored_noncopy_zone"
    ]
    requirements: list[dict[str, Any]] = []
    for row in typed_rows:
        merged = {
            **coverage_by_id.get(str(row.get("item_id", "")), {}),
            **row,
        }
        if row.get("copywriting_scope") == "reduction_only":
            merged["planned_action"] = "reduce_or_remove"
        requirements.append(merged)
    return requirements


def rebuild_final_coverage_from_text(
    text: str,
    writer_pack: dict[str, Any],
    submitted: dict[str, Any],
    final_content_sha256: str,
) -> dict[str, Any]:
    """Recompute lexical evidence while preserving independent review fields."""

    if not isinstance(submitted, dict):
        raise ValueError("semantic_coverage_report_object_required")
    language = str(submitted.get("language") or "ru")
    rebuilt = check_semantic_coverage(
        text,
        writer_pack_coverage_requirements(writer_pack),
        language,
    )
    submitted_rows = submitted.get("rows", [])
    submitted_by_id = {
        str(row.get("item_id", "")): row
        for row in submitted_rows
        if isinstance(row, dict)
    }
    allowed_review_fields = (
        "semantic_review",
        "semantic_review_verdict",
        "semantic_review_independent",
        "semantic_reviewer_run_id",
        "semantic_evidence_quote",
        "semantic_evidence_section_id",
        "semantic_evidence_occurrence",
        "semantic_review_representative_item_id",
        "review_reused_after_content_revision",
        "deterministic_phrase_closure",
    )
    for row in rebuilt.get("rows", []):
        review_source = submitted_by_id.get(str(row.get("item_id", "")), {})
        for field in allowed_review_fields:
            if field in review_source:
                row[field] = review_source[field]
    rebuilt.update({
        "artifact_type": "semantic_coverage_report",
        "final_content_sha256": final_content_sha256,
        "writer_ready_semantic_pack_sha256": writer_pack.get("export_sha256"),
        "deterministic_evidence_recomputed": True,
    })
    rebuilt.pop("report_sha256", None)
    rebuilt["report_sha256"] = stable_hash(rebuilt)
    return rebuilt


def _compact_deterministic_coverage(
    coverage_row: dict[str, Any] | None,
    item_type: Any,
) -> dict[str, Any]:
    row = coverage_row or {}
    role = row.get("deterministic_role")
    if not _nonempty_text(role):
        role = (
            "diagnostic"
            if item_type in SEMANTIC_FITNESS_ITEM_TYPES
            else "hard_gate"
            if item_type == "zonal_lemma"
            else "not_applicable"
        )
    return {
        "status": str(row.get("status") or "not_evaluated"),
        "covered": row.get("covered") if isinstance(row.get("covered"), bool) else None,
        "method": str(row.get("method")) if row.get("method") is not None else None,
        "role": role,
        "diagnostic_match": (
            row.get("diagnostic_match")
            if isinstance(row.get("diagnostic_match"), bool)
            else None
        ),
    }


def _independent_semantic_coverage_review(
    coverage_row: dict[str, Any] | None,
    *,
    producer_run_id: Any,
) -> dict[str, Any] | None:
    if not isinstance(coverage_row, dict):
        return None
    nested = coverage_row.get("semantic_review")
    nested = nested if isinstance(nested, dict) else {}
    verdict = coverage_row.get(
        "semantic_review_verdict",
        nested.get("verdict"),
    )
    independent = coverage_row.get(
        "semantic_review_independent",
        nested.get("independent"),
    )
    reviewer_run_id = coverage_row.get(
        "semantic_reviewer_run_id",
        nested.get("reviewer_run_id"),
    )
    if (
        verdict not in {"COVERED", "MISSING"}
        or independent is not True
        or not _nonempty_text(reviewer_run_id)
        or reviewer_run_id == producer_run_id
    ):
        return None
    result: dict[str, Any] = {
        "verdict": verdict,
        "independent": True,
        "reviewer_run_id": str(reviewer_run_id),
    }
    evidence_quote = coverage_row.get(
        "semantic_evidence_quote",
        nested.get("evidence_quote"),
    )
    evidence_section_id = coverage_row.get(
        "semantic_evidence_section_id",
        nested.get("evidence_section_id"),
    )
    evidence_occurrence = coverage_row.get(
        "semantic_evidence_occurrence",
        nested.get("evidence_occurrence"),
    )
    if _nonempty_text(evidence_quote):
        result["evidence_quote"] = str(evidence_quote).strip()
    if _nonempty_text(evidence_section_id):
        result["evidence_section_id"] = str(evidence_section_id).strip()
    if (
        isinstance(evidence_occurrence, int)
        and not isinstance(evidence_occurrence, bool)
        and evidence_occurrence >= 1
    ):
        result["evidence_occurrence"] = evidence_occurrence
    return result


def _raw_payload_key_paths(value: Any, path: str = "$") -> list[str]:
    blockers: list[str] = []
    if isinstance(value, dict):
        for key, nested in value.items():
            normalized = str(key).lower()
            current = f"{path}.{key}"
            if (
                normalized in {
                    "raw",
                    "raw_value",
                    "raw_values",
                    "raw_record",
                    "raw_payload",
                    "payload",
                    "source_row_inventory",
                    "full_input_inventory",
                    "term_disposition_seed",
                }
                or normalized.startswith("raw_")
                or normalized.startswith("payload_")
            ):
                blockers.append(current)
            blockers.extend(_raw_payload_key_paths(nested, current))
    elif isinstance(value, list):
        for index, nested in enumerate(value):
            blockers.extend(_raw_payload_key_paths(nested, f"{path}[{index}]"))
    return blockers


def build_final_semantic_reconciliation(
    intake: dict[str, Any],
    design: dict[str, Any],
    writer_pack: dict[str, Any],
    coverage_report: dict[str, Any],
    final_content_sha256: str,
) -> dict[str, Any]:
    """Close every source semantic item without loading raw rows into a model."""
    intake_validation = validate_normalized_intake(intake)
    if intake_validation["status"] != "pass":
        raise ValueError(
            "final_semantic_reconciliation_intake_blocked:"
            + ",".join(intake_validation["blockers"])
        )
    design_validation = validate_semantic_design(intake, design)
    if design_validation["status"] != "pass":
        raise ValueError(
            "final_semantic_reconciliation_design_blocked:"
            + ",".join(design_validation["blockers"])
        )
    pack_validation = validate_writer_ready_semantic_pack(
        writer_pack,
        intake=intake,
        design=design,
    )
    if pack_validation["status"] != "pass":
        raise ValueError(
            "final_semantic_reconciliation_writer_pack_blocked:"
            + ",".join(pack_validation["blockers"])
        )
    if not re.fullmatch(r"[a-f0-9]{64}", str(final_content_sha256 or "")):
        raise ValueError("final_semantic_reconciliation_content_hash_invalid")
    if not isinstance(coverage_report, dict):
        raise ValueError("final_semantic_reconciliation_coverage_report_required")

    design_sha256 = design.get("design_sha256") or stable_hash(
        _without_hash(design, "design_sha256")
    )
    if writer_pack.get("source_intake_sha256") != intake.get("contract_sha256"):
        raise ValueError("final_semantic_reconciliation_pack_intake_mismatch")
    if writer_pack.get("semantic_design_sha256") != design_sha256:
        raise ValueError("final_semantic_reconciliation_pack_design_mismatch")
    if writer_pack.get("semantic_fitness_review_sha256") != design.get(
        "semantic_fitness_review", {}
    ).get("review_sha256"):
        raise ValueError("final_semantic_reconciliation_pack_review_mismatch")

    inventory = sorted(
        (
            item
            for item in intake.get("full_input_inventory", [])
            if isinstance(item, dict)
        ),
        key=lambda item: (item.get("source_order") or 0, str(item.get("item_id", ""))),
    )
    intake_ids = {str(item.get("item_id", "")) for item in inventory}
    fitness_rows = design.get("semantic_fitness_review", {}).get("items", [])
    fitness_by_id = {
        str(row.get("item_id", "")): row
        for row in fitness_rows
        if isinstance(row, dict)
    }
    ownership_by_id = {
        str(row.get("item_id", "")): row
        for row in design.get("ownership_map", [])
        if isinstance(row, dict)
    }
    strategy_exclusion_by_id = {
        str(row.get("item_id", "")): row
        for row in writer_pack.get("strategy_exclusions", [])
        if isinstance(row, dict) and _nonempty_text(row.get("item_id"))
    }
    for row in writer_pack.get("ownership", []):
        if not isinstance(row, dict):
            continue
        ownership_by_id[str(row.get("item_id", ""))] = row
    for item_id, exclusion in strategy_exclusion_by_id.items():
        original_owner = ownership_by_id.get(item_id, {})
        ownership_by_id[item_id] = {
            "item_id": item_id,
            "aspect_id": original_owner.get("aspect_id"),
            "disposition": "exclude",
            "reason": exclusion.get("reason"),
            "target_blocks": [],
        }
    for item in inventory:
        if item.get("item_type") != "zone_directive":
            continue
        item_id = str(item.get("item_id", ""))
        parent_id = str(item.get("parent_item_id", ""))
        parent_owner = ownership_by_id.get(parent_id)
        if item_id in ownership_by_id or not isinstance(parent_owner, dict):
            continue
        ownership_by_id[item_id] = {
            "item_id": item_id,
            "aspect_id": parent_owner.get("aspect_id"),
            "disposition": parent_owner.get("disposition"),
            "reason": "Runtime-derived zone constraint from its parent lemma.",
            "target_blocks": list(parent_owner.get("target_blocks", [])),
        }
    _, full_automatic_rows, _ = _architecture_semantic_partition(
        inventory,
        fitness_by_id,
    )
    automatic_by_id = {
        str(row.get("item_id", "")): row
        for row in full_automatic_rows
        if str(row.get("item_id", "")) not in ownership_by_id
    }
    coverage_rows = coverage_report.get("rows")
    if not isinstance(coverage_rows, list) or any(
        not isinstance(row, dict) for row in coverage_rows
    ):
        raise ValueError("final_semantic_reconciliation_coverage_rows_required")
    coverage_ids = [str(row.get("item_id", "")) for row in coverage_rows]
    if _duplicates(coverage_ids):
        raise ValueError("final_semantic_reconciliation_duplicate_coverage_items")
    if set(coverage_ids) - intake_ids:
        raise ValueError("final_semantic_reconciliation_unknown_coverage_items")
    coverage_by_id = {
        str(row.get("item_id", "")): row for row in coverage_rows
    }
    pack_concepts = {
        str(row.get("item_id", "")): str(row.get("semantic_concept", ""))
        for row in writer_pack.get("semantic_concepts", [])
        if isinstance(row, dict)
    }
    source_lemmas = [row for row in inventory if row.get("item_type") == "zonal_lemma"]
    source_directives = [row for row in inventory if row.get("item_type") == "zone_directive"]
    lemma_selection = build_phrase_first_lemma_selection(
        source_lemmas,
        [row for row in writer_pack.get("phrases", []) if isinstance(row, dict)],
        source_directives,
    )
    expected_intersections = {
        row["lemma_item_id"]: tuple(row["phrase_item_ids"])
        for row in lemma_selection["intersections"]
    }
    supplied_intersections = {
        str(row.get("lemma_item_id", "")): tuple(str(value) for value in row.get("phrase_item_ids", []))
        for row in writer_pack.get("lemma_phrase_intersections", [])
        if isinstance(row, dict)
    }
    if supplied_intersections != expected_intersections:
        raise ValueError("final_semantic_reconciliation_lemma_intersections_mismatch")
    raw_residual_lemma_ids = {
        str(row.get("item_id", "")) for row in lemma_selection["residual_lemmas"]
    }
    design_coverage_ids = {
        str(row.get("item_id", ""))
        for row in design.get("coverage_contract", [])
        if isinstance(row, dict)
    }
    selected_residual_lemma_ids = {
        item_id
        for item_id in raw_residual_lemma_ids
        if ownership_by_id.get(item_id, {}).get("disposition")
        in IMPLEMENTED_DISPOSITIONS
        and item_id in design_coverage_ids
    }
    supplied_residual_lemma_ids = {
        str(row.get("item_id", ""))
        for row in writer_pack.get("zonal_lemmas", [])
        if isinstance(row, dict)
    }
    if supplied_residual_lemma_ids != selected_residual_lemma_ids:
        raise ValueError(
            "final_semantic_reconciliation_residual_lemmas_mismatch"
        )
    expected_residual_directive_ids = {
        str(row.get("item_id", ""))
        for row in lemma_selection["residual_zone_directives"]
        if str(row.get("parent_item_id", "")) in selected_residual_lemma_ids
    }
    supplied_residual_directive_ids = {
        str(row.get("item_id", ""))
        for row in writer_pack.get("zone_directives", [])
        if isinstance(row, dict)
    }
    if supplied_residual_directive_ids != expected_residual_directive_ids:
        raise ValueError(
            "final_semantic_reconciliation_residual_directives_mismatch"
        )
    optimization_by_id = {
        str(row.get("item_id", "")): row
        for row in writer_pack.get("optimization_policy", {}).get("items", [])
        if isinstance(row, dict)
    }

    rows: list[dict[str, Any]] = []
    blockers: list[str] = []
    unresolved_items: list[dict[str, Any]] = []
    row_by_id: dict[str, dict[str, Any]] = {}
    producer_run_id = design.get("producer_run_id")
    deferred_directives: list[tuple[dict[str, Any], dict[str, Any]]] = []

    for item in inventory:
        item_id = str(item.get("item_id", ""))
        item_type = item.get("item_type")
        fitness_row = fitness_by_id.get(item_id, {})
        fitness_verdict = fitness_row.get("verdict")
        owner = ownership_by_id.get(item_id, {})
        automatic = automatic_by_id.get(item_id, {})
        disposition = (
            owner.get("disposition")
            if owner
            else automatic.get("disposition")
        )
        target_blocks = list(owner.get("target_blocks", []))
        coverage_row = coverage_by_id.get(item_id)
        deterministic_coverage = _compact_deterministic_coverage(
            coverage_row,
            item_type,
        )
        semantic_review = None
        final_status = "auto_disposed"
        reason = automatic.get("reason_code") or "non_text_item_closed_deterministically"

        if item_type in SEMANTIC_FITNESS_ITEM_TYPES and fitness_verdict == "REJECT":
            final_status = "rejected"
            reason = "semantic_fitness_reject"
        elif (
            item_type in SEMANTIC_FITNESS_ITEM_TYPES
            and fitness_verdict == "KEEP"
            and item_id in strategy_exclusion_by_id
        ):
            final_status = "planning_only"
            reason = "writer_strategy_excluded"
            deterministic_coverage = {
                "status": "planning_only",
                "covered": None,
                "method": None,
                "role": "not_applicable",
                "diagnostic_match": None,
            }
        elif item_type in SEMANTIC_FITNESS_ITEM_TYPES and fitness_verdict == "KEEP":
            deterministic_closure = (
                coverage_row.get("deterministic_phrase_closure")
                if isinstance(coverage_row, dict)
                else None
            )
            if (
                isinstance(deterministic_closure, dict)
                and deterministic_closure.get("status") == "covered"
            ):
                final_status = "covered"
                reason = "deterministic_phrase_covered"
                deterministic_coverage = {
                    **deterministic_coverage,
                    "status": "covered",
                    "covered": True,
                    "method": deterministic_closure.get("method")
                    or deterministic_coverage.get("method"),
                    "role": "hard_gate",
                }
            else:
                semantic_review = _independent_semantic_coverage_review(
                    coverage_row,
                    producer_run_id=producer_run_id,
                )
                if semantic_review is None:
                    final_status = "unresolved_semantic_review"
                    reason = "independent_semantic_coverage_verdict_required"
                    blockers.append(f"final_semantic_review_required:{item_id}")
                elif semantic_review["verdict"] == "COVERED":
                    final_status = "covered"
                    reason = "independent_semantic_review_covered"
                else:
                    final_status = "missing"
                    reason = "independent_semantic_review_missing"
        elif item_type == "zonal_lemma" and item_id in expected_intersections:
            final_status = "covered_by_phrase"
            reason = "zonal_lemma_closed_by_approved_phrase_literal_intersection"
            deterministic_coverage = {
                "status": "covered_by_phrase",
                "covered": None,
                "method": "trimmed_literal_contiguous_tokens",
                "role": "not_applicable",
                "diagnostic_match": None,
            }
        elif item_type == "zonal_lemma" and item_id not in raw_residual_lemma_ids:
            final_status = "planning_only"
            reason = "zonal_lemma_outside_writer_txt_h_importance_gt_40_scope"
            deterministic_coverage = {
                "status": "planning_only",
                "covered": None,
                "method": None,
                "role": "not_applicable",
                "diagnostic_match": None,
            }
        elif (
            item_type == "zonal_lemma"
            and item_id not in selected_residual_lemma_ids
            and owner.get("disposition") in {"blocked", "defer_user_decision"}
        ):
            final_status = "blocked"
            reason = "zonal_lemma_semantic_design_unresolved"
            blockers.append(f"final_semantic_item_blocked:{item_id}")
            deterministic_coverage = {
                "status": "blocked",
                "covered": None,
                "method": None,
                "role": "not_applicable",
                "diagnostic_match": None,
            }
        elif item_type == "zonal_lemma" and item_id not in selected_residual_lemma_ids:
            final_status = "planning_only"
            reason = "zonal_lemma_not_selected_by_semantic_design"
            deterministic_coverage = {
                "status": "planning_only",
                "covered": None,
                "method": None,
                "role": "not_applicable",
                "diagnostic_match": None,
            }
        elif item_type == "zonal_lemma":
            if optimization_by_id.get(item_id, {}).get("copywriting_scope") == "reduction_only":
                final_status = "reduction_only"
                reason = "negative_delta_reduction_is_non_add_guidance"
            elif deterministic_coverage["covered"] is True:
                final_status = "covered"
                reason = "zonal_lemma_hard_gate_covered"
            else:
                final_status = "missing"
                reason = "zonal_lemma_hard_gate_missing"
        elif item_type == "zone_directive":
            deferred_directives.append((item, owner))
            final_status = "pending_parent_zonal_gate"
            reason = "zone_directive_waits_for_parent_zonal_lemma"
        elif automatic.get("disposition") == "blocked":
            final_status = "blocked"
            reason = automatic.get("reason_code") or "automatic_disposition_blocked"
            blockers.append(f"final_semantic_item_blocked:{item_id}")

        row: dict[str, Any] = {
            "item_id": item_id,
            "source_row_id": (
                str(item.get("source_row_id"))
                if _nonempty_text(item.get("source_row_id"))
                else None
            ),
            "coordinates": {
                "sheet": item.get("source_sheet"),
                "row": item.get("source_row"),
                "column": item.get("source_column"),
                "line": item.get("source_line"),
                "order": item.get("source_order"),
            },
            "item_type": item_type,
            "fitness_verdict": fitness_verdict,
            "aspect_id": owner.get("aspect_id"),
            "disposition": disposition,
            "target_blocks": target_blocks,
            "deterministic_coverage": deterministic_coverage,
            "semantic_review": semantic_review,
            "final_status": final_status,
            "reason": reason,
        }
        if item_id in strategy_exclusion_by_id:
            row["strategy_exclusion"] = {
                "category": strategy_exclusion_by_id[item_id].get("category"),
                "origin": strategy_exclusion_by_id[item_id].get("origin"),
                "reason": strategy_exclusion_by_id[item_id].get("reason"),
            }
        if item_id in expected_intersections:
            row["closed_by_phrase_item_ids"] = list(expected_intersections[item_id])
            if item_type == "zonal_lemma":
                row["semantic_text"] = str(item.get("text") or "")
        rows.append(row)
        row_by_id[item_id] = row

    for item, owner in deferred_directives:
        item_id = str(item.get("item_id", ""))
        row = row_by_id[item_id]
        parent_id = str(item.get("parent_item_id", ""))
        parent = row_by_id.get(parent_id)
        parent_status = parent.get("final_status") if isinstance(parent, dict) else None
        if parent_status == "covered_by_phrase":
            row["final_status"] = "covered_by_phrase"
            row["reason"] = "zone_directive_closed_by_parent_phrase_intersection"
            row["closed_by_phrase_item_ids"] = list(parent.get("closed_by_phrase_item_ids", []))
            row["deterministic_coverage"] = {
                "status": "covered_by_phrase",
                "covered": None,
                "method": "trimmed_literal_contiguous_tokens",
                "role": "not_applicable",
                "diagnostic_match": None,
            }
        elif parent_status == "planning_only" or str(item.get("zone") or "").upper() not in WRITER_CONTROL_ZONES:
            row["final_status"] = "planning_only"
            row["reason"] = "zone_directive_used_for_planning_not_writer_control"
            row["deterministic_coverage"] = {
                "status": "planning_only",
                "covered": None,
                "method": None,
                "role": "not_applicable",
                "diagnostic_match": None,
            }
        elif parent_status == "blocked":
            row["final_status"] = "blocked"
            row["reason"] = "zone_directive_parent_zonal_semantic_design_unresolved"
            blockers.append(f"final_semantic_item_blocked:{item_id}")
        elif item.get("planned_action") == "defer_reduction_ask_user":
            row["final_status"] = "blocked"
            row["reason"] = "zone_directive_requires_user_decision"
            blockers.append(f"final_semantic_item_blocked:{item_id}")
        elif item.get("planned_action") == "reduce_or_remove":
            row["final_status"] = "reduction_only"
            row["reason"] = "zone_reduction_is_non_add_guidance"
        elif parent and parent.get("final_status") == "covered":
            row["final_status"] = "covered"
            row["reason"] = "zone_directive_closed_by_parent_zonal_hard_gate"
        else:
            row["final_status"] = "missing"
            row["reason"] = "zone_directive_parent_zonal_hard_gate_missing"

    for row in rows:
        if row["final_status"] != "unresolved_semantic_review":
            continue
        item_id = row["item_id"]
        unresolved_items.append({
            "item_id": item_id,
            "item_type": row["item_type"],
            "semantic_concept": pack_concepts.get(item_id, ""),
            "aspect_id": row.get("aspect_id"),
            "target_blocks": list(row.get("target_blocks", [])),
            "deterministic_coverage": dict(row["deterministic_coverage"]),
            "requested_verdicts": ["COVERED", "MISSING"],
            "evidence_requirements": {
                "covered_requires_quote_from_final_content": True,
                "quote_must_identify_actual_semantic_span": True,
                "section_id_required_when_quote_is_ambiguous": True,
            },
            "reason": row["reason"],
        })

    coverage_report_sha256 = stable_hash(coverage_report)
    projection: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "final_semantic_model_review_projection",
        "source_intake_sha256": intake.get("contract_sha256"),
        "writer_ready_semantic_pack_sha256": writer_pack.get("export_sha256"),
        "coverage_report_sha256": coverage_report_sha256,
        "final_content_sha256": final_content_sha256,
        "items": unresolved_items,
    }
    projection["projection_sha256"] = stable_hash(projection)
    status_counts = dict(sorted(Counter(row["final_status"] for row in rows).items()))
    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "final_semantic_reconciliation",
        "status": "pass" if not blockers else "fail",
        "source_intake_sha256": intake.get("contract_sha256"),
        "semantic_design_sha256": design_sha256,
        "semantic_fitness_review_sha256": design.get(
            "semantic_fitness_review", {}
        ).get("review_sha256"),
        "writer_ready_semantic_pack_sha256": writer_pack.get("export_sha256"),
        "coverage_report_sha256": coverage_report_sha256,
        "final_content_sha256": final_content_sha256,
        "source_item_count": len(inventory),
        "closed_item_count": len(rows),
        "status_counts": status_counts,
        "rows": rows,
        "unresolved_exceptions": [row["item_id"] for row in unresolved_items],
        "model_review_projection": projection,
        "blockers": sorted(set(blockers)),
    }
    payload["reconciliation_sha256"] = stable_hash(payload)
    return payload


def validate_final_semantic_reconciliation(
    report: Any,
    *,
    intake: dict[str, Any] | None = None,
    design: dict[str, Any] | None = None,
    writer_pack: dict[str, Any] | None = None,
    coverage_report: dict[str, Any] | None = None,
    final_content_sha256: str | None = None,
) -> dict[str, Any]:
    """Validate exhaustive closure, hashes and unresolved-only model projection."""
    blockers: list[str] = []
    if not isinstance(report, dict):
        return {
            "artifact_type": "final_semantic_reconciliation_validation",
            "status": "fail",
            "blockers": ["final_semantic_reconciliation_object_required"],
        }
    if report.get("schema_version") != 1:
        blockers.append("final_semantic_reconciliation_schema_version_invalid")
    if report.get("artifact_type") != "final_semantic_reconciliation":
        blockers.append("final_semantic_reconciliation_artifact_type_invalid")
    for field in (
        "source_intake_sha256",
        "semantic_design_sha256",
        "semantic_fitness_review_sha256",
        "writer_ready_semantic_pack_sha256",
        "coverage_report_sha256",
        "final_content_sha256",
    ):
        if not re.fullmatch(r"[a-f0-9]{64}", str(report.get(field) or "")):
            blockers.append(f"final_semantic_reconciliation_binding_invalid:{field}")
    claimed_hash = report.get("reconciliation_sha256")
    if not re.fullmatch(r"[a-f0-9]{64}", str(claimed_hash or "")):
        blockers.append("final_semantic_reconciliation_hash_invalid")
    elif stable_hash(_without_hash(report, "reconciliation_sha256")) != claimed_hash:
        blockers.append("final_semantic_reconciliation_hash_mismatch")
    raw_paths = _raw_payload_key_paths(report)
    if raw_paths:
        blockers.append("final_semantic_reconciliation_raw_payload_forbidden")

    rows = report.get("rows")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        blockers.append("final_semantic_reconciliation_rows_required")
        rows = []
    row_ids = [str(row.get("item_id", "")) for row in rows]
    if any(not value for value in row_ids) or _duplicates(row_ids):
        blockers.append("final_semantic_reconciliation_item_ids_invalid")
    if report.get("source_item_count") != len(rows):
        blockers.append("final_semantic_reconciliation_source_count_mismatch")
    if report.get("closed_item_count") != len(rows):
        blockers.append("final_semantic_reconciliation_closed_count_mismatch")
    allowed_statuses = {
        "covered",
        "covered_by_phrase",
        "planning_only",
        "reduction_only",
        "missing",
        "rejected",
        "auto_disposed",
        "blocked",
        "unresolved_semantic_review",
    }
    expected_operational_blockers: set[str] = set()
    for row in rows:
        if row.get("final_status") not in allowed_statuses:
            blockers.append(
                f"final_semantic_reconciliation_status_invalid:{row.get('item_id')}"
            )
        elif row.get("final_status") == "blocked":
            expected_operational_blockers.add(
                f"final_semantic_item_blocked:{row.get('item_id')}"
            )
        elif row.get("final_status") == "unresolved_semantic_review":
            expected_operational_blockers.add(
                f"final_semantic_review_required:{row.get('item_id')}"
            )
        if row.get("final_status") == "covered_by_phrase":
            phrase_refs = row.get("closed_by_phrase_item_ids")
            if (
                not isinstance(phrase_refs, list)
                or not phrase_refs
                or any(not _nonempty_text(value) for value in phrase_refs)
                or _duplicates([str(value) for value in phrase_refs])
            ):
                blockers.append(
                    f"final_semantic_reconciliation_phrase_intersection_missing:{row.get('item_id')}"
                )
        elif "closed_by_phrase_item_ids" in row:
            blockers.append(
                f"final_semantic_reconciliation_unexpected_phrase_intersection:{row.get('item_id')}"
            )
        if row.get("item_type") == "zonal_lemma" and row.get("final_status") == "reduction_only":
            deterministic = row.get("deterministic_coverage", {})
            if (
                deterministic.get("role") != "reduction_guidance"
                or deterministic.get("status") != "reduction_required"
                or row.get("reason") != "negative_delta_reduction_is_non_add_guidance"
            ):
                blockers.append(
                    f"final_semantic_reconciliation_reduction_scope_mismatch:{row.get('item_id')}"
                )
        elif row.get("item_type") == "zonal_lemma" and row.get("final_status") not in {
            "covered_by_phrase", "planning_only"
        }:
            deterministic = row.get("deterministic_coverage", {})
            expected = "covered" if deterministic.get("covered") is True else "missing"
            if row.get("final_status") != expected:
                blockers.append(
                    f"final_semantic_reconciliation_zonal_gate_mismatch:{row.get('item_id')}"
                )
        if (
            row.get("item_type") in SEMANTIC_FITNESS_ITEM_TYPES
            and row.get("fitness_verdict") == "KEEP"
        ):
            semantic_review = row.get("semantic_review")
            strategy_exclusion = row.get("strategy_exclusion")
            strategy_exclusion_origin = (
                strategy_exclusion.get("origin")
                if isinstance(strategy_exclusion, dict)
                else None
            )
            strategy_exclusion_category = (
                strategy_exclusion.get("category")
                if isinstance(strategy_exclusion, dict)
                else None
            )
            valid_strategy_exclusion = (
                row.get("final_status") == "planning_only"
                and row.get("reason") == "writer_strategy_excluded"
                and isinstance(strategy_exclusion, dict)
                and strategy_exclusion_origin
                in {"semantic_design", "checker_repair", "delivery_budget"}
                and _nonempty_text(strategy_exclusion.get("reason"))
                and (
                    (
                        strategy_exclusion_origin == "semantic_design"
                        and strategy_exclusion_category
                        == "semantic_design_planning_only"
                    )
                    or (
                        strategy_exclusion_origin == "delivery_budget"
                        and strategy_exclusion_category
                        == DELIVERY_BUDGET_EXCLUSION_CATEGORY
                    )
                    or (
                        strategy_exclusion_origin == "checker_repair"
                        and strategy_exclusion_category
                        in WRITER_STRATEGY_EXCLUSION_CATEGORIES
                    )
                )
            )
            if (
                row.get("final_status") == "planning_only"
                and row.get("reason") == "writer_strategy_excluded"
                and not valid_strategy_exclusion
            ):
                blockers.append(
                    "final_semantic_reconciliation_strategy_exclusion_invalid:"
                    f"{row.get('item_id')}"
                )
            valid_review = (
                isinstance(semantic_review, dict)
                and semantic_review.get("verdict") in {"COVERED", "MISSING"}
                and semantic_review.get("independent") is True
                and _nonempty_text(semantic_review.get("reviewer_run_id"))
            )
            deterministic_coverage = row.get("deterministic_coverage")
            valid_deterministic_closure = (
                row.get("final_status") == "covered"
                and row.get("reason") == "deterministic_phrase_covered"
                and isinstance(deterministic_coverage, dict)
                and deterministic_coverage.get("status") == "covered"
            )
            if (
                not valid_review
                and not valid_strategy_exclusion
                and not valid_deterministic_closure
                and row.get("final_status") != "unresolved_semantic_review"
            ):
                blockers.append(
                    f"final_semantic_reconciliation_phrase_review_missing:{row.get('item_id')}"
                )
            if (
                valid_review
                and not valid_strategy_exclusion
                and not valid_deterministic_closure
            ):
                expected = (
                    "covered"
                    if semantic_review.get("verdict") == "COVERED"
                    else "missing"
                )
                if row.get("final_status") != expected:
                    blockers.append(
                        f"final_semantic_reconciliation_phrase_review_mismatch:{row.get('item_id')}"
                    )

    unresolved_ids = report.get("unresolved_exceptions")
    if not isinstance(unresolved_ids, list) or any(
        not isinstance(value, str) for value in unresolved_ids
    ):
        blockers.append("final_semantic_reconciliation_unresolved_ids_invalid")
        unresolved_ids = []
    expected_unresolved_ids = [
        str(row.get("item_id", ""))
        for row in rows
        if row.get("final_status") == "unresolved_semantic_review"
    ]
    if unresolved_ids != expected_unresolved_ids or _duplicates(unresolved_ids):
        blockers.append("final_semantic_reconciliation_unresolved_binding_mismatch")
    expected_status_counts = dict(
        sorted(Counter(row.get("final_status") for row in rows).items())
    )
    if report.get("status_counts") != expected_status_counts:
        blockers.append("final_semantic_reconciliation_status_counts_mismatch")
    projection = report.get("model_review_projection")
    if not isinstance(projection, dict):
        blockers.append("final_semantic_reconciliation_model_projection_required")
        projection = {}
    if projection.get("schema_version") != 1:
        blockers.append(
            "final_semantic_reconciliation_projection_schema_version_mismatch"
        )
    if projection.get("artifact_type") != "final_semantic_model_review_projection":
        blockers.append(
            "final_semantic_reconciliation_projection_artifact_type_mismatch"
        )
    for field in (
        "source_intake_sha256",
        "writer_ready_semantic_pack_sha256",
        "coverage_report_sha256",
        "final_content_sha256",
    ):
        if projection.get(field) != report.get(field):
            blockers.append(
                f"final_semantic_reconciliation_projection_binding_mismatch:{field}"
            )
    projection_items = projection.get("items")
    if not isinstance(projection_items, list) or any(
        not isinstance(row, dict) for row in projection_items
    ):
        blockers.append("final_semantic_reconciliation_projection_items_invalid")
        projection_items = []
    if [str(row.get("item_id", "")) for row in projection_items] != unresolved_ids:
        blockers.append("final_semantic_reconciliation_projection_not_unresolved_only")
    projection_hash = projection.get("projection_sha256")
    if not re.fullmatch(r"[a-f0-9]{64}", str(projection_hash or "")):
        blockers.append("final_semantic_reconciliation_projection_hash_invalid")
    elif stable_hash(_without_hash(projection, "projection_sha256")) != projection_hash:
        blockers.append("final_semantic_reconciliation_projection_hash_mismatch")

    if intake is not None:
        intake_by_id = {
            str(item.get("item_id", "")): item
            for item in intake.get("full_input_inventory", [])
            if isinstance(item, dict)
        }
        expected_ids = [
            str(item.get("item_id", ""))
            for item in intake.get("full_input_inventory", [])
            if isinstance(item, dict)
        ]
        if set(row_ids) != set(expected_ids) or len(row_ids) != len(expected_ids):
            blockers.append("final_semantic_reconciliation_intake_items_mismatch")
        if report.get("source_intake_sha256") != intake.get("contract_sha256"):
            blockers.append("final_semantic_reconciliation_intake_hash_mismatch")
        for row in rows:
            item_id = str(row.get("item_id", ""))
            source_item = intake_by_id.get(item_id)
            if source_item is None:
                continue
            expected_source_row_id = (
                str(source_item.get("source_row_id"))
                if _nonempty_text(source_item.get("source_row_id"))
                else None
            )
            if row.get("source_row_id") != expected_source_row_id:
                blockers.append(
                    f"final_semantic_reconciliation_source_row_id_mismatch:{item_id}"
                )
            expected_coordinates = {
                "sheet": source_item.get("source_sheet"),
                "row": source_item.get("source_row"),
                "column": source_item.get("source_column"),
                "line": source_item.get("source_line"),
                "order": source_item.get("source_order"),
            }
            if row.get("coordinates") != expected_coordinates:
                blockers.append(
                    f"final_semantic_reconciliation_coordinates_mismatch:{item_id}"
                )
            if row.get("item_type") != source_item.get("item_type"):
                blockers.append(
                    f"final_semantic_reconciliation_item_type_mismatch:{item_id}"
                )
    if design is not None:
        expected_design_hash = design.get("design_sha256") or stable_hash(
            _without_hash(design, "design_sha256")
        )
        if report.get("semantic_design_sha256") != expected_design_hash:
            blockers.append("final_semantic_reconciliation_design_hash_mismatch")
        if report.get("semantic_fitness_review_sha256") != design.get(
            "semantic_fitness_review", {}
        ).get("review_sha256"):
            blockers.append("final_semantic_reconciliation_review_hash_mismatch")
    if writer_pack is not None:
        if report.get(
            "writer_ready_semantic_pack_sha256"
        ) != writer_pack.get("export_sha256"):
            blockers.append("final_semantic_reconciliation_writer_pack_hash_mismatch")
        expected_strategy_exclusions = {
            str(item.get("item_id", "")): {
                "category": item.get("category"),
                "origin": item.get("origin"),
                "reason": item.get("reason"),
            }
            for item in writer_pack.get("strategy_exclusions", [])
            if isinstance(item, dict) and _nonempty_text(item.get("item_id"))
        }
        for row in rows:
            item_id = str(row.get("item_id", ""))
            expected_exclusion = expected_strategy_exclusions.get(item_id)
            actual_exclusion = row.get("strategy_exclusion")
            if actual_exclusion != expected_exclusion:
                blockers.append(
                    "final_semantic_reconciliation_strategy_exclusion_mismatch:"
                    f"{item_id}"
                )
    if coverage_report is not None and report.get(
        "coverage_report_sha256"
    ) != stable_hash(coverage_report):
        blockers.append("final_semantic_reconciliation_coverage_hash_mismatch")
    if final_content_sha256 is not None and report.get(
        "final_content_sha256"
    ) != final_content_sha256:
        blockers.append("final_semantic_reconciliation_content_hash_mismatch")

    if (
        intake is not None
        and design is not None
        and writer_pack is not None
        and coverage_report is not None
        and final_content_sha256 is not None
    ):
        try:
            expected_report = build_final_semantic_reconciliation(
                intake,
                design,
                writer_pack,
                coverage_report,
                final_content_sha256,
            )
        except (TypeError, ValueError) as exc:
            blockers.append(
                "final_semantic_reconciliation_rebuild_failed:"
                + str(exc).split(":", 1)[0]
            )
        else:
            if report != expected_report:
                blockers.append(
                    "final_semantic_reconciliation_deterministic_rebuild_mismatch"
                )

    declared_blockers = report.get("blockers")
    if not isinstance(declared_blockers, list):
        blockers.append("final_semantic_reconciliation_blockers_invalid")
        declared_blockers = []
    if set(declared_blockers) != expected_operational_blockers or len(
        declared_blockers
    ) != len(set(declared_blockers)):
        blockers.append("final_semantic_reconciliation_declared_blockers_mismatch")
    expected_status = "fail" if declared_blockers else "pass"
    if report.get("status") != expected_status:
        blockers.append("final_semantic_reconciliation_status_mismatch")
    result = {
        "artifact_type": "final_semantic_reconciliation_validation",
        "status": "pass" if not blockers else "fail",
        "source_item_count": len(rows),
        "unresolved_exception_count": len(unresolved_ids),
        "blockers": sorted(set(blockers)),
    }
    result["validation_sha256"] = stable_hash(result)
    return result

from __future__ import annotations

"""Deterministic SEO coverage targets that stop before keyword stuffing."""

import math
import re
import unicodedata
from typing import Any


POLICY_VERSION = "seo-phrase-first-residual-lemmas-v4"
WRITER_CONTROL_ZONES = {"H", "TXT"}
WRITER_LEMMA_IMPORTANCE_THRESHOLD = 40.0
NON_MAIN_OCCURRENCE_CAP = 3
MAIN_OCCURRENCE_CAP = 5
PHRASE_TYPES = {"recommended_phrase", "thematic_phrase"}
_LITERAL_PART_RE = re.compile(r"[^\w]+", re.UNICODE)


def trimmed_literal_tokens(value: Any) -> tuple[str, ...]:
    """Normalize only surface spelling for conservative literal intersection.

    This deliberately performs no stemming or morphology.  It trims, applies
    Unicode compatibility normalization and case folding, treats punctuation
    as a separator, and requires a contiguous whole-token sequence.
    """

    text = unicodedata.normalize("NFKC", str(value or "")).casefold().replace("ё", "е")
    return tuple(part for part in _LITERAL_PART_RE.split(text.strip()) if part)


def _contains_contiguous_tokens(container: tuple[str, ...], needle: tuple[str, ...]) -> bool:
    if not needle or len(needle) > len(container):
        return False
    width = len(needle)
    return any(container[index:index + width] == needle for index in range(len(container) - width + 1))


def build_phrase_first_lemma_selection(
    zonal_lemmas: list[dict[str, Any]],
    approved_phrases: list[dict[str, Any]],
    zone_directives: list[dict[str, Any]],
) -> dict[str, Any]:
    """Select only residual TXT/H lemmas after approved phrase coverage."""

    phrase_tokens = {
        str(row.get("item_id") or ""): trimmed_literal_tokens(row.get("text"))
        for row in approved_phrases
        if str(row.get("item_id") or "")
    }
    directives_by_parent: dict[str, list[dict[str, Any]]] = {}
    for row in zone_directives:
        parent_id = str(row.get("parent_item_id") or "")
        if parent_id:
            directives_by_parent.setdefault(parent_id, []).append(row)

    residual_lemmas: list[dict[str, Any]] = []
    intersections: list[dict[str, Any]] = []
    planning_only_count = 0
    controlled_candidate_count = 0
    residual_ids: set[str] = set()
    for lemma in zonal_lemmas:
        lemma_id = str(lemma.get("item_id") or "")
        importance = _number(lemma.get("importance"))
        child_rows = directives_by_parent.get(lemma_id, [])
        zones = {
            str(row.get("zone") or "").upper()
            for row in child_rows
            if str(row.get("zone") or "").strip()
        }
        direct_zone = str(lemma.get("zone") or "").upper()
        if direct_zone:
            zones.add(direct_zone)
        control_zones = sorted(zones & WRITER_CONTROL_ZONES)
        controlled = (
            importance is not None
            and importance > WRITER_LEMMA_IMPORTANCE_THRESHOLD
            and bool(control_zones)
        )
        if not controlled:
            planning_only_count += 1
            continue
        controlled_candidate_count += 1
        lemma_tokens = trimmed_literal_tokens(lemma.get("text"))
        matched_phrase_ids = sorted(
            phrase_id
            for phrase_id, tokens in phrase_tokens.items()
            if _contains_contiguous_tokens(tokens, lemma_tokens)
        )
        if matched_phrase_ids:
            intersections.append({
                "lemma_item_id": lemma_id,
                "phrase_item_ids": matched_phrase_ids,
                "method": "trimmed_literal_contiguous_tokens",
                "importance": importance,
                "control_zones": control_zones,
            })
            continue
        residual = dict(lemma)
        residual["control_zones"] = control_zones
        residual_lemmas.append(residual)
        residual_ids.add(lemma_id)

    residual_directives = [
        dict(row)
        for row in zone_directives
        if str(row.get("parent_item_id") or "") in residual_ids
        and str(row.get("zone") or "").upper() in WRITER_CONTROL_ZONES
    ]
    return {
        "selection_policy": {
            "sequence": ["approved_phrases", "trimmed_literal_intersection", "residual_lemmas"],
            "writer_control_zones": sorted(WRITER_CONTROL_ZONES),
            "importance_comparison": "strictly_greater_than",
            "importance_threshold": WRITER_LEMMA_IMPORTANCE_THRESHOLD,
            "intersection_method": "trimmed_literal_contiguous_tokens",
            "morphology_used_for_intersection": False,
        },
        "source_zonal_lemma_count": len(zonal_lemmas),
        "controlled_candidate_count": controlled_candidate_count,
        "covered_by_approved_phrase_count": len(intersections),
        "residual_lemma_count": len(residual_lemmas),
        "planning_only_lemma_count": planning_only_count,
        "intersections": intersections,
        "residual_lemmas": residual_lemmas,
        "residual_zone_directives": residual_directives,
    }


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return max(0.0, min(100.0, float(value)))


def _positive_target(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return 1
    return max(1, math.ceil(float(value)))


def _density_equivalence_key(item: dict[str, Any]) -> str:
    concept = str(item.get("semantic_concept") or "").casefold().strip()
    if concept:
        return "concept:" + re.sub(r"\s+", " ", concept)
    tokens = re.findall(r"[a-zа-яё0-9]+", str(item.get("text") or "").casefold())
    return "tokens:" + "|".join(sorted(set(tokens)))


def compile_semantic_optimization_policy(
    zonal_lemmas: list[dict[str, Any]],
    phrases: list[dict[str, Any]],
    zone_directives: list[dict[str, Any]],
    semantic_strategy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    strategy = semantic_strategy if isinstance(semantic_strategy, dict) else {}
    main_ids = {
        str(value)
        for value in strategy.get("main_semantic_item_ids", [])
        if str(value).strip()
    }
    directives_by_parent: dict[str, list[dict[str, Any]]] = {}
    for directive in zone_directives:
        parent_id = str(directive.get("parent_item_id") or "")
        if parent_id:
            directives_by_parent.setdefault(parent_id, []).append(directive)

    policy_items: list[dict[str, Any]] = []
    for item in [*zonal_lemmas, *phrases]:
        item_id = str(item.get("item_id") or "")
        item_type = str(item.get("item_type") or "")
        importance = _number(item.get("importance"))
        is_main = item_id in main_ids or item.get("semantic_role") == "main"
        copy_scope = str(item.get("copywriting_scope") or "required")
        target = _positive_target(item.get("delta"))

        if item_type == "zonal_lemma":
            zone = str(item.get("zone") or "").upper()
            children = directives_by_parent.get(item_id, [])
            content_children = [
                row for row in children
                if str(row.get("zone") or "").upper() in WRITER_CONTROL_ZONES
            ]
            positive_children = [
                row for row in content_children
                if isinstance(row.get("delta"), (int, float))
                and not isinstance(row.get("delta"), bool)
                and row["delta"] > 0
            ]
            negative_children = [
                row for row in content_children
                if isinstance(row.get("delta"), (int, float))
                and not isinstance(row.get("delta"), bool)
                and row["delta"] < 0
            ]
            if zone and zone not in WRITER_CONTROL_ZONES or (children and not content_children):
                copy_scope = "ignored_noncopy_zone"
            elif children and negative_children and not positive_children:
                copy_scope = "reduction_only"
            elif positive_children:
                target = max(
                    1,
                    sum(_positive_target(row.get("delta")) for row in positive_children),
                )
            elif item.get("planned_action") == "reduce_or_remove":
                copy_scope = "reduction_only"

        if item_type == "zonal_lemma" and not is_main:
            target = 1
        else:
            target = min(
                target,
                MAIN_OCCURRENCE_CAP if is_main else NON_MAIN_OCCURRENCE_CAP,
            )

        if copy_scope != "required":
            tier = "excluded"
            coverage_group = "excluded"
            density_group = "excluded"
            coverage_target = 0.0
            density_target = 0.0
        elif importance is None:
            tier = "unscored"
            coverage_group = (
                "unscored_phrases" if item_type in PHRASE_TYPES else "unscored_lemmas"
            )
            density_group = "unscored_all"
            coverage_target = 0.7 if item_type in PHRASE_TYPES else 0.8
            density_target = 0.5
        elif importance >= 80:
            tier = "high"
            coverage_group = "high"
            density_group = "high"
            coverage_target = 1.0
            density_target = 0.8
        elif (
            item_type in PHRASE_TYPES and importance >= WRITER_LEMMA_IMPORTANCE_THRESHOLD
        ) or (
            item_type not in PHRASE_TYPES and importance > WRITER_LEMMA_IMPORTANCE_THRESHOLD
        ):
            tier = "medium"
            coverage_group = "medium"
            density_group = "medium"
            coverage_target = 0.8
            density_target = 0.5
        else:
            tier = "low"
            coverage_group = "low"
            density_group = "low"
            coverage_target = 0.0
            density_target = 0.0
        if is_main and copy_scope == "required":
            density_target = 1.0
        elif item_type == "zonal_lemma" and copy_scope == "required":
            density_group = "advisory_lemmas"
            density_target = 0.0

        policy_items.append({
            "item_id": item_id,
            "item_type": item_type,
            "text": item.get("text"),
            "semantic_concept": item.get("semantic_concept"),
            "density_equivalence_key": _density_equivalence_key(item),
            "importance": importance,
            "tier": tier,
            "coverage_group": coverage_group,
            "density_group": density_group,
            "coverage_target_ratio": coverage_target,
            "density_target_ratio": density_target,
            "recommended_occurrences": target,
            "is_main": is_main,
            "copywriting_scope": copy_scope,
        })

    payload = {
        "policy_version": POLICY_VERSION,
        "writer_control_zones": sorted(WRITER_CONTROL_ZONES),
        "writer_lemma_importance_threshold": WRITER_LEMMA_IMPORTANCE_THRESHOLD,
        "non_main_occurrence_cap": NON_MAIN_OCCURRENCE_CAP,
        "main_occurrence_cap": MAIN_OCCURRENCE_CAP,
        "writer_lemma_importance_comparison": "strictly_greater_than",
        "principle": (
            "approved phrases first; residual TXT/H lemmas above 40 require "
            "coverage but do not impose density unless explicitly main"
        ),
        "items": policy_items,
    }
    return payload


def evaluate_semantic_optimization(
    policy: dict[str, Any],
    report_items: list[dict[str, Any]],
    *,
    text_word_count: int | None = None,
) -> dict[str, Any]:
    report_by_id = {str(row.get("item_id") or ""): row for row in report_items}
    coverage_groups: dict[str, dict[str, Any]] = {}
    density_groups: dict[str, dict[str, Any]] = {}
    blockers: list[str] = []
    main_rows: list[dict[str, Any]] = []

    for requirement in policy.get("items", []):
        coverage_group_name = str(requirement.get("coverage_group") or "excluded")
        density_group_name = str(requirement.get("density_group") or "excluded")
        if requirement.get("copywriting_scope") != "required":
            continue
        row = report_by_id.get(str(requirement.get("item_id") or ""), {})
        lexical_count = int(row.get("lexical_evidence", {}).get("count") or 0)
        effective_count = (
            0
            if requirement.get("item_type") in PHRASE_TYPES
            and row.get("closure_proven") is not True
            else max(lexical_count, 1 if row.get("closure_proven") is True else 0)
        )
        target = max(1, int(requirement.get("recommended_occurrences") or 1))
        if coverage_group_name not in {"excluded", "low"}:
            coverage_group = coverage_groups.setdefault(coverage_group_name, {
                "group": coverage_group_name,
                "item_count": 0,
                "covered_item_count": 0,
                "coverage_target_ratio": float(requirement.get("coverage_target_ratio") or 0),
            })
            coverage_group["item_count"] += 1
            coverage_group["covered_item_count"] += int(effective_count >= 1)
        if float(requirement.get("density_target_ratio") or 0) > 0:
            density_group = density_groups.setdefault(density_group_name, {
                "group": density_group_name,
                "concepts": {},
                "density_target_ratio": float(requirement.get("density_target_ratio") or 0),
            })
            concept_key = str(
                requirement.get("density_equivalence_key")
                or requirement.get("item_id")
            )
            concept = density_group["concepts"].setdefault(concept_key, {
                "recommended_occurrences": 0,
                "credited_occurrences": 0,
                "item_ids": [],
            })
            concept["recommended_occurrences"] = max(
                concept["recommended_occurrences"], target
            )
            concept["credited_occurrences"] = max(
                concept["credited_occurrences"], min(effective_count, target)
            )
            concept["item_ids"].append(requirement.get("item_id"))
        if requirement.get("is_main") is True:
            main_rows.append({
                "item_id": requirement["item_id"],
                "required_occurrences": target,
                "actual_occurrences": effective_count,
                "passed": effective_count >= target,
            })

    coverage_rows: list[dict[str, Any]] = []
    for name in sorted(coverage_groups):
        group = coverage_groups[name]
        item_count = group["item_count"]
        required_covered = math.ceil(item_count * group["coverage_target_ratio"])
        group["required_covered_item_count"] = required_covered
        group["coverage_ratio"] = (
            group["covered_item_count"] / item_count if item_count else 1.0
        )
        group["coverage_passed"] = group["covered_item_count"] >= required_covered
        if not group["coverage_passed"]:
            blockers.append(f"seo_coverage_target_not_met:{name}")
        coverage_rows.append(group)

    raw_density_requirements: dict[str, int] = {}
    for name, group in density_groups.items():
        concepts = group["concepts"]
        recommended = sum(
            row["recommended_occurrences"] for row in concepts.values()
        )
        raw_density_requirements[name] = math.ceil(
            recommended * group["density_target_ratio"]
        )
    raw_density_total = sum(raw_density_requirements.values())
    density_capacity = None
    density_scale = 1.0
    if isinstance(text_word_count, int) and text_word_count > 0:
        density_capacity = max(1, math.ceil(text_word_count * 0.12))
        if raw_density_total > density_capacity:
            density_scale = density_capacity / raw_density_total

    density_rows: list[dict[str, Any]] = []
    for name in sorted(density_groups):
        group = density_groups[name]
        concepts = group.pop("concepts")
        recommended = sum(
            row["recommended_occurrences"] for row in concepts.values()
        )
        credited = sum(
            row["credited_occurrences"] for row in concepts.values()
        )
        raw_required = raw_density_requirements[name]
        required_occurrences = (
            max(1, math.floor(raw_required * density_scale))
            if raw_required
            else 0
        )
        group["concept_count"] = len(concepts)
        group["recommended_occurrences"] = recommended
        group["credited_occurrences"] = credited
        group["raw_required_occurrence_count"] = raw_required
        group["required_occurrence_count"] = required_occurrences
        group["density_ratio"] = (
            credited / recommended if recommended else 1.0
        )
        group["density_passed"] = credited >= required_occurrences
        if not group["density_passed"]:
            blockers.append(f"seo_density_target_not_met:{name}")
        density_rows.append(group)

    for row in main_rows:
        if not row["passed"]:
            blockers.append(f"seo_main_density_not_met:{row['item_id']}")

    return {
        "policy_version": POLICY_VERSION,
        "status": "pass" if not blockers else "fail",
        "coverage_groups": coverage_rows,
        "density_groups": density_rows,
        "density_capacity": {
            "text_word_count": text_word_count,
            "max_required_occurrences": density_capacity,
            "raw_required_occurrences": raw_density_total,
            "applied_scale": density_scale,
            "overlap_deduplicated": True,
        },
        "main_items": main_rows,
        "blockers": sorted(set(blockers)),
    }


__all__ = [
    "POLICY_VERSION",
    "WRITER_CONTROL_ZONES",
    "WRITER_LEMMA_IMPORTANCE_THRESHOLD",
    "build_phrase_first_lemma_selection",
    "compile_semantic_optimization_policy",
    "evaluate_semantic_optimization",
    "trimmed_literal_tokens",
]

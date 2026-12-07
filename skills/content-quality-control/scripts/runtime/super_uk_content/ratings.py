from __future__ import annotations

from collections import defaultdict
import math
from typing import Any

from .utils import stable_hash


def _number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _rank_rows(
    totals: dict[str, float],
    contributions: dict[str, list[dict[str, Any]]],
    *,
    tie_epsilon_points: float,
) -> list[dict[str, Any]]:
    rows = sorted(
        (
            {
                "candidate_id": candidate_id,
                "score": round(score * 100, 4),
                "contributions": contributions.get(candidate_id, []),
            }
            for candidate_id, score in totals.items()
        ),
        key=lambda row: (-row["score"], row["candidate_id"]),
    )
    group_anchor_score: float | None = None
    group_rank = 0
    for position, row in enumerate(rows, start=1):
        tied = (
            group_anchor_score is not None
            and abs(group_anchor_score - row["score"]) <= tie_epsilon_points
        )
        if tied:
            row["rank"] = group_rank
        else:
            group_anchor_score = row["score"]
            group_rank = position
            row["rank"] = group_rank
    return rows


def _calculate_totals(
    eligible_ids: list[str],
    criterion_ids: list[str],
    criteria_by_id: dict[str, dict[str, Any]],
    scores_by_pair: dict[tuple[str, str], dict[str, Any]],
    normalized_weights: dict[str, float],
) -> tuple[dict[str, float], dict[str, list[dict[str, Any]]], list[str]]:
    blockers: list[str] = []
    totals: dict[str, float] = defaultdict(float)
    contributions: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for candidate_id in eligible_ids:
        for criterion_id in criterion_ids:
            score = scores_by_pair.get((candidate_id, criterion_id))
            if score is None:
                blockers.append(f"score_missing:{candidate_id}:{criterion_id}")
                continue
            criterion = criteria_by_id[criterion_id]
            direction = criterion.get("direction")
            if direction not in {"higher_better", "lower_better"}:
                blockers.append(f"criterion_direction_invalid:{criterion_id}")
                continue
            minimum = _number(criterion.get("min"))
            maximum = _number(criterion.get("max"))
            value = _number(score.get("value"))
            if minimum is None or maximum is None or value is None:
                blockers.append(f"score_not_numeric:{candidate_id}:{criterion_id}")
                continue
            span = maximum - minimum
            if span <= 0 or value < minimum or value > maximum:
                blockers.append(f"score_out_of_range:{candidate_id}:{criterion_id}")
                continue
            normalized = (value - minimum) / span
            if direction == "lower_better":
                normalized = 1 - normalized
            contribution = normalized * normalized_weights.get(criterion_id, 0.0)
            totals[candidate_id] += contribution
            contributions[candidate_id].append({
                "criterion_id": criterion_id,
                "raw_value": value,
                "normalized": round(normalized, 6),
                "weight": round(normalized_weights.get(criterion_id, 0.0), 6),
                "contribution": round(contribution, 6),
                "source_ids": list(score.get("source_ids") or []),
                "rationale": score.get("rationale"),
            })
    return dict(totals), dict(contributions), blockers


def _rubric_blockers(criterion: dict[str, Any]) -> list[str]:
    criterion_id = criterion.get("id")
    blockers: list[str] = []
    minimum = _number(criterion.get("min"))
    maximum = _number(criterion.get("max"))
    rubric = criterion.get("rubric")
    if not isinstance(rubric, list) or len(rubric) < 2:
        return [f"criterion_rubric_incomplete:{criterion_id}"]
    values: list[float] = []
    for index, anchor in enumerate(rubric, start=1):
        if not isinstance(anchor, dict):
            blockers.append(f"criterion_rubric_anchor_invalid:{criterion_id}:{index}")
            continue
        value = _number(anchor.get("value"))
        if value is None or not str(anchor.get("description") or "").strip():
            blockers.append(f"criterion_rubric_anchor_invalid:{criterion_id}:{index}")
            continue
        values.append(value)
    if len(values) != len(set(values)):
        blockers.append(f"criterion_rubric_anchor_duplicate:{criterion_id}")
    if minimum is not None and minimum not in values:
        blockers.append(f"criterion_rubric_min_anchor_missing:{criterion_id}")
    if maximum is not None and maximum not in values:
        blockers.append(f"criterion_rubric_max_anchor_missing:{criterion_id}")
    if minimum is not None and maximum is not None and any(
        value < minimum or value > maximum for value in values
    ):
        blockers.append(f"criterion_rubric_anchor_out_of_range:{criterion_id}")
    return blockers


def calculate_rating(payload: dict[str, Any]) -> dict[str, Any]:
    """Recalculate a frozen, source-traceable rating as diagnostic evidence."""

    blockers: list[str] = []
    warnings: list[str] = []
    if payload.get("schema_version") != 2:
        blockers.append("rating_input_schema_version_invalid")
    if payload.get("artifact_type") != "rating_input":
        blockers.append("rating_input_artifact_type_invalid")
    if not str(payload.get("methodology_id") or "").strip():
        blockers.append("methodology_id_missing")

    methodology = payload.get("methodology")
    if not isinstance(methodology, dict):
        methodology = {}
        blockers.append("methodology_contract_missing")
    for field in (
        "universe_definition",
        "eligibility_rule",
        "universe_frozen_at",
        "criteria_selection_rationale",
    ):
        if not str(methodology.get(field) or "").strip():
            blockers.append(f"methodology_{field}_missing")
    if methodology.get("frozen_before_scoring") is not True:
        blockers.append("methodology_not_frozen_before_scoring")
    tie_epsilon = _number(methodology.get("tie_epsilon_points"))
    if tie_epsilon is None or tie_epsilon < 0 or tie_epsilon > 100:
        blockers.append("methodology_tie_epsilon_invalid")
        tie_epsilon = 0.0
    sensitivity_delta = _number(
        methodology.get("sensitivity_weight_delta_fraction")
    )
    if sensitivity_delta is None or sensitivity_delta <= 0 or sensitivity_delta > 0.5:
        blockers.append("methodology_sensitivity_delta_invalid")
        sensitivity_delta = 0.1

    candidates = payload.get("candidates")
    criteria = payload.get("criteria")
    evidence = payload.get("evidence")
    score_rows = payload.get("scores")
    if not isinstance(candidates, list):
        candidates = []
        blockers.append("candidate_universe_invalid")
    if not isinstance(criteria, list):
        criteria = []
        blockers.append("criteria_invalid")
    if not isinstance(evidence, list):
        evidence = []
        blockers.append("evidence_catalog_invalid")
    if not isinstance(score_rows, list):
        score_rows = []
        blockers.append("score_inventory_invalid")

    candidate_ids = [row.get("id") for row in candidates if isinstance(row, dict)]
    if len(candidate_ids) != len(candidates) or any(not value for value in candidate_ids):
        blockers.append("candidate_id_missing")
    if len(candidate_ids) != len(set(candidate_ids)):
        blockers.append("duplicate_candidate_id")
    if len(candidates) < 2:
        blockers.append("candidate_universe_too_small")
    eligible = [
        row for row in candidates
        if isinstance(row, dict) and row.get("eligible") is True
    ]
    excluded = [
        row for row in candidates
        if isinstance(row, dict) and row.get("eligible") is False
    ]
    if len(eligible) < 2:
        blockers.append("eligible_candidate_universe_too_small")
    for candidate in candidates:
        if not isinstance(candidate, dict) or not isinstance(
            candidate.get("eligible"), bool
        ):
            blockers.append(f"candidate_eligibility_missing:{getattr(candidate, 'get', lambda *_: None)('id')}")
    for candidate in excluded:
        if not str(candidate.get("exclusion_reason") or "").strip():
            blockers.append(f"excluded_candidate_reason_missing:{candidate.get('id')}")

    evidence_ids = [row.get("id") for row in evidence if isinstance(row, dict)]
    if len(evidence_ids) != len(evidence) or any(not value for value in evidence_ids):
        blockers.append("evidence_id_missing")
    if len(evidence_ids) != len(set(evidence_ids)):
        blockers.append("duplicate_evidence_id")
    for row in evidence:
        if not isinstance(row, dict):
            continue
        if not str(row.get("claim") or "").strip() or not str(
            row.get("source_ref") or ""
        ).strip():
            blockers.append(f"evidence_trace_incomplete:{row.get('id')}")
    evidence_id_set = set(evidence_ids)

    criterion_ids = [row.get("id") for row in criteria if isinstance(row, dict)]
    if len(criterion_ids) != len(criteria) or any(not value for value in criterion_ids):
        blockers.append("criterion_id_missing")
    if len(criterion_ids) != len(set(criterion_ids)):
        blockers.append("duplicate_criterion_id")
    weights: list[float] = []
    criteria_by_id: dict[str, dict[str, Any]] = {}
    for criterion in criteria:
        if not isinstance(criterion, dict):
            continue
        criterion_id = criterion.get("id")
        if criterion_id:
            criteria_by_id[str(criterion_id)] = criterion
        weight = _number(criterion.get("weight"))
        if weight is None or weight <= 0:
            blockers.append(f"criterion_weight_invalid:{criterion_id}")
            weight = 0.0
        weights.append(weight)
        if criterion.get("applies_to") != "all":
            blockers.append(f"candidate_specific_criterion:{criterion_id}")
        if criterion.get("direction") not in {"higher_better", "lower_better"}:
            blockers.append(f"criterion_direction_invalid:{criterion_id}")
        if not str(criterion.get("name") or "").strip() or not str(
            criterion.get("definition") or ""
        ).strip():
            blockers.append(f"criterion_definition_missing:{criterion_id}")
        blockers.extend(_rubric_blockers(criterion))
    total_weight = sum(weights)
    if not criteria or total_weight <= 0:
        blockers.append("criterion_weights_invalid")
    elif not math.isclose(total_weight, 1.0, abs_tol=1e-9):
        blockers.append("criterion_weights_must_sum_to_one")
    normalized_weights = {
        str(row.get("id")): weights[index] / total_weight
        for index, row in enumerate(criteria)
        if isinstance(row, dict) and row.get("id") and total_weight > 0
    }

    scores_by_pair: dict[tuple[str, str], dict[str, Any]] = {}
    eligible_ids = [str(row.get("id")) for row in eligible if row.get("id")]
    for score in score_rows:
        if not isinstance(score, dict):
            blockers.append("score_row_invalid")
            continue
        pair = (str(score.get("candidate_id") or ""), str(score.get("criterion_id") or ""))
        if pair in scores_by_pair:
            blockers.append(f"duplicate_score:{pair[0]}:{pair[1]}")
        scores_by_pair[pair] = score
        if pair[0] not in candidate_ids:
            blockers.append(f"score_candidate_unknown:{pair[0]}")
        if pair[0] in {str(row.get('id')) for row in excluded}:
            blockers.append(f"score_for_ineligible_candidate:{pair[0]}")
        if pair[1] not in criterion_ids:
            blockers.append(f"score_criterion_unknown:{pair[1]}")
        source_ids = score.get("source_ids")
        if not isinstance(source_ids, list) or not source_ids:
            blockers.append(f"score_evidence_missing:{pair[0]}:{pair[1]}")
        else:
            for source_id in source_ids:
                if source_id not in evidence_id_set:
                    blockers.append(
                        f"score_evidence_unknown:{pair[0]}:{pair[1]}:{source_id}"
                    )
        if not str(score.get("rationale") or "").strip():
            blockers.append(f"score_rationale_missing:{pair[0]}:{pair[1]}")

    totals, contributions, calculation_blockers = _calculate_totals(
        eligible_ids,
        [str(value) for value in criterion_ids if value],
        criteria_by_id,
        scores_by_pair,
        normalized_weights,
    )
    blockers.extend(calculation_blockers)
    ranking = _rank_rows(
        totals,
        contributions,
        tie_epsilon_points=tie_epsilon,
    )
    top_ids = [row["candidate_id"] for row in ranking if row.get("rank") == 1]
    tie_check = {
        "epsilon_points": tie_epsilon,
        "top_candidate_ids": top_ids,
        "tie_detected": len(top_ids) > 1,
    }

    sensitivity_scenarios: list[dict[str, Any]] = []
    baseline_winners = set(top_ids)
    for criterion_id in [str(value) for value in criterion_ids if value]:
        for direction, factor in (
            ("decrease", 1.0 - sensitivity_delta),
            ("increase", 1.0 + sensitivity_delta),
        ):
            raw = dict(normalized_weights)
            raw[criterion_id] = raw.get(criterion_id, 0.0) * factor
            scenario_total = sum(raw.values())
            scenario_weights = {
                key: value / scenario_total for key, value in raw.items()
            } if scenario_total > 0 else raw
            scenario_totals, _, scenario_blockers = _calculate_totals(
                eligible_ids,
                [str(value) for value in criterion_ids if value],
                criteria_by_id,
                scores_by_pair,
                scenario_weights,
            )
            blockers.extend(scenario_blockers)
            scenario_ranking = _rank_rows(
                scenario_totals,
                {},
                tie_epsilon_points=tie_epsilon,
            )
            winners = [
                row["candidate_id"]
                for row in scenario_ranking
                if row.get("rank") == 1
            ]
            sensitivity_scenarios.append({
                "criterion_id": criterion_id,
                "direction": direction,
                "winner_candidate_ids": winners,
            })
    winner_stable = all(
        set(row["winner_candidate_ids"]) == baseline_winners
        for row in sensitivity_scenarios
    )
    sensitivity_disclosures: list[str] = []
    if ranking and sensitivity_scenarios and not winner_stable:
        instability = "rating_winner_unstable_under_weight_sensitivity"
        warnings.append(instability)
        sensitivity_disclosures.append(instability)
    sensitivity_check = {
        "weight_delta_fraction": sensitivity_delta,
        "scenario_count": len(sensitivity_scenarios),
        "winner_stable": winner_stable,
        "disclosure_required": bool(sensitivity_disclosures),
        "disclosures": sensitivity_disclosures,
        "scenarios": sensitivity_scenarios,
    }

    universe_projection = [
        {
            "id": row.get("id"),
            "name": row.get("name"),
            "eligible": row.get("eligible"),
            "exclusion_reason": row.get("exclusion_reason"),
        }
        for row in candidates
        if isinstance(row, dict)
    ]
    methodology_report = {
        "methodology_id": payload.get("methodology_id"),
        "candidate_universe_sha256": stable_hash(universe_projection),
        "criteria_contract_sha256": stable_hash(criteria),
        "methodology_contract_sha256": stable_hash({
            "methodology": methodology,
            "candidate_universe": universe_projection,
            "criteria": criteria,
        }),
        "score_evidence_trace_sha256": stable_hash(score_rows),
        "frozen_before_scoring": methodology.get("frozen_before_scoring") is True,
        "tie_check": tie_check,
        "sensitivity_check": sensitivity_check,
    }
    result = {
        "schema_version": 2,
        "artifact_type": "rating_calculation",
        "acceptance_scope": "diagnostic_only",
        "methodology_id": payload.get("methodology_id"),
        "candidate_universe_count": len(candidates),
        "eligible_count": len(eligible),
        "excluded_count": len(excluded),
        "ranking": ranking,
        "methodology_report": methodology_report,
        "tie_check": tie_check,
        "sensitivity_check": sensitivity_check,
        "independent_methodology_review_required": True,
        "preselected_winner": False,
        "blockers": sorted(set(blockers)),
        "warnings": sorted(set(warnings)),
        "status": "pass" if not blockers else "fail",
    }
    result["calculation_sha256"] = stable_hash(result)
    return result

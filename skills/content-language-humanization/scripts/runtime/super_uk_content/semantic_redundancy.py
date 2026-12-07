from __future__ import annotations

import re
from itertools import combinations
from pathlib import Path
from typing import Any

from .utils import sha256_bytes, sha256_file, stable_hash


STRUCTURE_PHASES = {"blueprint"}
TEXT_PHASES = {"final"}
PHASES = STRUCTURE_PHASES | TEXT_PHASES
PASSING_CLASSIFICATIONS = {"distinct", "useful_progression", "allowed_recap"}
BLOCKING_CLASSIFICATIONS = {"harmful_duplicate", "partial_overlap", "contradiction"}
CLASSIFICATIONS = PASSING_CLASSIFICATIONS | BLOCKING_CLASSIFICATIONS
PREFERRED_EMBEDDING_MODELS = {
    "Xenova/paraphrase-multilingual-MiniLM-L12-v2",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
}
REPAIR_RESOLUTIONS = {"removed", "merged", "differentiated", "corrected"}
TASK_SCHEMA_VERSION = 2
REVIEWER_EXECUTION_MODE = "dedicated_host_subagent"
REVIEWER_ROLE = "semantic_redundancy_reviewer"
PAIR_GENERATION_POLICY = "complete_unordered_combinations"


def build_repair_lineage_scaffold(previous_report: Any) -> list[dict[str, Any]]:
    """Prefill one editable lineage row for every prior blocking judgment."""

    if not isinstance(previous_report, dict):
        return []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for judgment in previous_report.get("judgments", []):
        if (
            not isinstance(judgment, dict)
            or judgment.get("classification") not in BLOCKING_CLASSIFICATIONS
        ):
            continue
        pair_id = judgment.get("pair_id")
        if not isinstance(pair_id, str) or not pair_id or pair_id in seen:
            continue
        seen.add(pair_id)
        rows.append({
            "previous_pair_id": pair_id,
            "resolution": None,
            "explanation": None,
            "current_unit_ids": [],
        })
    return rows


def _without_hash(payload: dict[str, Any], field: str) -> dict[str, Any]:
    return {key: value for key, value in payload.items() if key != field}


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _normalized_text(value: str) -> str:
    return " ".join(re.findall(r"[\w\d]+", value.lower(), flags=re.UNICODE))


def _pair_id(left_id: str, right_id: str) -> str:
    left, right = sorted((left_id, right_id))
    digest = sha256_bytes(f"{left}\0{right}".encode("utf-8"))[:20]
    return f"pair-{digest}"


def _pair_key(left_id: str, right_id: str) -> tuple[str, str]:
    return tuple(sorted((left_id, right_id)))


def _normalize_unit(raw: dict[str, Any], position: int, *, structure: bool) -> dict[str, Any]:
    raw_unit_id = raw.get("unit_id")
    raw_text = raw.get("text")
    unit_id = str(raw_unit_id).strip() if raw_unit_id is not None else ""
    text = str(raw_text).strip() if raw_text is not None else ""
    if not unit_id:
        raise ValueError(f"unit_id is required at position {position}")
    if not text:
        raise ValueError(f"unit text is required for {unit_id}")
    unit: dict[str, Any] = {
        "unit_id": unit_id,
        "position": position,
        "kind": str(raw.get("kind", "block" if structure else "paragraph")),
        "text": text,
        "text_sha256": sha256_bytes(text.encode("utf-8")),
        "recap_allowed": raw.get("recap_allowed") is True,
    }
    if raw.get("recap_reason") is not None:
        unit["recap_reason"] = str(raw["recap_reason"]).strip()
    if unit["recap_allowed"] and not _nonempty(unit.get("recap_reason")):
        raise ValueError(f"recap_reason is required for {unit_id}")
    if structure:
        for field in ("reader_job", "main_claim", "new_information"):
            value = raw.get(field)
            if not _nonempty(value):
                raise ValueError(f"{field} is required for structural unit {unit_id}")
            unit[field] = str(value).strip()
    for field in ("heading", "source_span"):
        if field in raw:
            unit[field] = raw[field]
    return unit


def normalize_units(raw_units: Any, *, structure: bool) -> list[dict[str, Any]]:
    if isinstance(raw_units, dict):
        raw_units = raw_units.get("units")
    if not isinstance(raw_units, list) or not raw_units:
        raise ValueError("non-empty units array is required")
    units: list[dict[str, Any]] = []
    seen: set[str] = set()
    for position, raw in enumerate(raw_units, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f"unit object required at position {position}")
        unit = _normalize_unit(raw, position, structure=structure)
        if unit["unit_id"] in seen:
            raise ValueError(f"duplicate unit_id: {unit['unit_id']}")
        seen.add(unit["unit_id"])
        units.append(unit)
    return units


def blueprint_units(blocks: Any) -> list[dict[str, Any]]:
    if not isinstance(blocks, list) or not blocks:
        raise ValueError("non-empty blueprint blocks are required")
    raw_units: list[dict[str, Any]] = []
    for block in blocks:
        if not isinstance(block, dict):
            raise ValueError("blueprint blocks must be objects")
        block_id = block.get("block_id") or block.get("unit_id") or block.get("id")
        heading = block.get("title") or block.get("heading")
        raw_units.append({
            "unit_id": block_id,
            "kind": "blueprint_block",
            "text": " | ".join(str(value or "").strip() for value in (
                heading,
                block.get("reader_job"),
                block.get("main_claim"),
                block.get("new_information"),
            )),
            "reader_job": block.get("reader_job"),
            "main_claim": block.get("main_claim"),
            "new_information": block.get("new_information"),
            "recap_allowed": block.get("recap_allowed") is True,
            "recap_reason": block.get("recap_reason"),
            "heading": heading,
        })
    return normalize_units(raw_units, structure=True)


def _markdown_h2_headings(text: str) -> list[tuple[int, str]]:
    headings: list[tuple[int, str]] = []
    offset = 0
    fence: tuple[str, int] | None = None
    for line in text.splitlines(keepends=True):
        fence_match = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence_match:
            marker = fence_match.group(1)
            marker_key = (marker[0], len(marker))
            if fence is None:
                fence = marker_key
            elif fence[0] == marker_key[0] and marker_key[1] >= fence[1]:
                fence = None
            offset += len(line)
            continue
        if fence is None:
            heading_match = re.match(
                r"^ {0,3}##(?!#)[ \t]+(.+?)[ \t]*#*[ \t]*(?:\r?\n)?$",
                line,
            )
            if heading_match:
                headings.append((offset, heading_match.group(1).strip()))
        offset += len(line)
    return headings


def segment_markdown(text: str, recap_policy: Any = None) -> list[dict[str, Any]]:
    """Build major units from each H2 and everything below it.

    A substantive preamble before the first H2 is retained as its own unit.
    H3-H6 headings, paragraphs, lists, tables, and fenced code remain inside
    their parent H2 unit.
    """
    recap_by_position: dict[int, str] = {}
    if recap_policy is not None:
        rows = recap_policy.get("allowed_recaps", []) if isinstance(recap_policy, dict) else recap_policy
        if not isinstance(rows, list):
            raise ValueError("recap policy must contain an allowed_recaps array")
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("position"), int):
                raise ValueError("each recap policy row requires integer position")
            if not _nonempty(row.get("reason")):
                raise ValueError("each recap policy row requires reason")
            recap_by_position[row["position"]] = str(row["reason"]).strip()

    headings = _markdown_h2_headings(text)
    if not headings:
        short_document = re.sub(
            r"(?m)^ {0,3}#(?!#)[ \t]+.*(?:\r?\n|$)",
            "",
            text,
        ).strip()
        if not short_document:
            raise ValueError("candidate contains no reviewable text")
        recap_reason = recap_by_position.get(1)
        return normalize_units([{
            "unit_id": "document-001",
            "kind": "single_major_unit",
            "text": short_document,
            "heading": "Whole short document",
            "source_span": {"start": 0, "end": len(text)},
            "recap_allowed": recap_reason is not None,
            "recap_reason": recap_reason,
        }], structure=False)

    raw_units: list[dict[str, Any]] = []
    preamble = text[:headings[0][0]]
    preamble_content = re.sub(
        r"(?m)^ {0,3}#(?!#)[ \t]+.*(?:\r?\n|$)",
        "",
        preamble,
    ).strip()
    if preamble_content:
        position = len(raw_units) + 1
        recap_reason = recap_by_position.get(position)
        raw_units.append({
            "unit_id": "intro",
            "kind": "document_preamble",
            "text": preamble_content,
            "heading": "Introduction",
            "source_span": {"start": 0, "end": headings[0][0]},
            "recap_allowed": recap_reason is not None,
            "recap_reason": recap_reason,
        })

    for index, (start, heading) in enumerate(headings, start=1):
        end = headings[index][0] if index < len(headings) else len(text)
        section = text[start:end].strip()
        position = len(raw_units) + 1
        recap_reason = recap_by_position.get(position)
        raw_units.append({
            "unit_id": f"h2-{index:03d}",
            "kind": "h2_section",
            "text": section,
            "heading": heading,
            "source_span": {"start": start, "end": end},
            "recap_allowed": recap_reason is not None,
            "recap_reason": recap_reason,
        })
    return normalize_units(raw_units, structure=False)


def _unit_policy(phase: str, units: list[dict[str, Any]]) -> dict[str, Any]:
    if phase == "blueprint":
        strategy = "explicit_blueprint_blocks"
        primary_heading_level = 2
        descendants_included = True
    elif len(units) == 1 and units[0].get("kind") == "single_major_unit":
        strategy = "single_major_unit"
        primary_heading_level = None
        descendants_included = False
    else:
        strategy = "markdown_h2_sections"
        primary_heading_level = 2
        descendants_included = True
    return {
        "unit_level": "major_block",
        "segmentation_strategy": strategy,
        "primary_heading_level": primary_heading_level,
        "descendants_included": descendants_included,
        "preamble_included_when_substantive": phase == "final",
        "pair_generation": PAIR_GENERATION_POLICY,
        "expected_pair_count": len(units) * (len(units) - 1) // 2,
    }


def _reviewer_requirements() -> dict[str, Any]:
    return {
        "execution_mode": REVIEWER_EXECUTION_MODE,
        "reviewer_role": REVIEWER_ROLE,
        "fresh_context_per_candidate": True,
        "full_candidate_required": True,
        "all_required_pairs_required": True,
        "single_subagent_for_all_pairs": True,
        "pair_level_dispatch_forbidden": True,
        "units_embedded_once": True,
        "producer_may_not_adjudicate": True,
    }


def _all_pairs(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pairs: list[dict[str, Any]] = []
    for left, right in combinations(units, 2):
        exact_match = _normalized_text(left["text"]) == _normalized_text(right["text"])
        pairs.append({
            "pair_id": _pair_id(left["unit_id"], right["unit_id"]),
            "left_id": left["unit_id"],
            "right_id": right["unit_id"],
            "left_position": left["position"],
            "right_position": right["position"],
            "exact_normalized_match": exact_match,
        })
    return pairs


def _validate_embedding_scores(
    evidence: Any,
    *,
    candidate_sha256: str,
    unit_set_sha256: str,
    all_pairs: list[dict[str, Any]],
) -> tuple[dict[tuple[str, str], float], dict[str, Any]]:
    if not isinstance(evidence, dict):
        raise ValueError("embedding evidence must be an object")
    if evidence.get("candidate_sha256") != candidate_sha256:
        raise ValueError("embedding candidate hash mismatch")
    if evidence.get("unit_set_sha256") != unit_set_sha256:
        raise ValueError("embedding unit-set hash mismatch")
    model_id = evidence.get("model_id")
    if model_id not in PREFERRED_EMBEDDING_MODELS:
        raise ValueError("unsupported embedding model")
    if not _nonempty(evidence.get("model_revision")):
        raise ValueError("embedding model_revision is required")
    if evidence.get("dimension") != 384:
        raise ValueError("embedding dimension must be 384 for multilingual MiniLM")
    rows = evidence.get("scores")
    if not isinstance(rows, list):
        raise ValueError("embedding scores array is required")
    expected = {_pair_key(pair["left_id"], pair["right_id"]) for pair in all_pairs}
    scores: dict[tuple[str, str], float] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("embedding score rows must be objects")
        key = _pair_key(str(row.get("left_id", "")), str(row.get("right_id", "")))
        if key not in expected:
            raise ValueError(f"unknown embedding pair: {key}")
        if key in scores:
            raise ValueError(f"duplicate embedding pair: {key}")
        score = row.get("cosine")
        if not isinstance(score, (int, float)) or isinstance(score, bool) or not -1 <= score <= 1:
            raise ValueError(f"invalid cosine score for pair: {key}")
        scores[key] = float(score)
    if set(scores) != expected:
        raise ValueError("embedding evidence must score every unit pair")
    matrix_payload = [
        {"left_id": key[0], "right_id": key[1], "cosine": scores[key]}
        for key in sorted(scores)
    ]
    return scores, {
        "model_id": model_id,
        "model_revision": evidence["model_revision"],
        "dimension": 384,
        "score_count": len(scores),
        "score_matrix_sha256": stable_hash(matrix_payload),
    }


def prepare_redundancy_task(
    *,
    phase: str,
    producer_run_id: str,
    text_path: str | Path | None = None,
    raw_units: Any = None,
    embedding_evidence: Any = None,
    recap_policy: Any = None,
    top_k: int = 3,
) -> dict[str, Any]:
    if phase not in PHASES:
        raise ValueError(f"unsupported phase: {phase}")
    if not _nonempty(producer_run_id):
        raise ValueError("producer_run_id is required")
    if (text_path is None) == (raw_units is None):
        raise ValueError("provide exactly one of text_path or raw_units")
    if phase in STRUCTURE_PHASES and raw_units is None:
        raise ValueError("structural phases require units")
    if phase in TEXT_PHASES and text_path is None:
        raise ValueError("text phases require a candidate text file")
    if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 3:
        raise ValueError("top_k must be an integer of at least 3")

    if text_path is not None:
        candidate = Path(text_path)
        text = candidate.read_text(encoding="utf-8")
        units = segment_markdown(text, recap_policy)
        candidate_sha256 = sha256_file(candidate)
        candidate_binding = "file_sha256"
    else:
        if isinstance(raw_units, dict) and "blocks" in raw_units:
            units = blueprint_units(raw_units.get("blocks"))
        else:
            units = normalize_units(raw_units, structure=True)
        candidate_sha256 = stable_hash(units)
        candidate_binding = "normalized_units_sha256"
    unit_set_sha256 = stable_hash(units)
    pairs = _all_pairs(units)

    if not units:
        raise ValueError("at least one unit is required for repetition review")

    required: dict[str, dict[str, Any]] = {}
    embedding_summary: dict[str, Any] | None = None
    if embedding_evidence is not None:
        _, embedding_summary = _validate_embedding_scores(
            embedding_evidence,
            candidate_sha256=candidate_sha256,
            unit_set_sha256=unit_set_sha256,
            all_pairs=pairs,
        )
    for pair in pairs:
        reasons = ["complete_unordered_pair_inventory"]
        if pair["exact_normalized_match"]:
            reasons.append("exact_normalized_match")
        required[pair["pair_id"]] = {**pair, "selection_reasons": reasons}

    task: dict[str, Any] = {
        "schema_version": TASK_SCHEMA_VERSION,
        "artifact_type": "semantic_redundancy_task",
        "phase": phase,
        "producer_run_id": producer_run_id.strip(),
        "candidate_sha256": candidate_sha256,
        "candidate_binding": candidate_binding,
        "unit_set_sha256": unit_set_sha256,
        "units": units,
        "unit_policy": _unit_policy(phase, units),
        "pair_inventory_count": len(pairs),
        "shortlist_policy": {
            "mode": "exhaustive",
            "top_k": None,
            "adjacency_window": None,
            "global_agent_review_required": True,
            "fixed_similarity_threshold_is_verdict": False,
            "embedding_can_filter_pairs": False,
        },
        "reviewer_requirements": _reviewer_requirements(),
        "required_pairs": sorted(required.values(), key=lambda row: row["pair_id"]),
    }
    if embedding_summary is not None:
        task["embedding_evidence"] = embedding_summary
    task["task_sha256"] = stable_hash(task)
    return task


def _validate_task_hash(task: Any) -> list[str]:
    blockers: list[str] = []
    if not isinstance(task, dict):
        return ["semantic_redundancy_task_object_required"]
    if task.get("schema_version") != TASK_SCHEMA_VERSION:
        blockers.append("semantic_redundancy_task_schema_version_invalid")
    claimed = task.get("task_sha256")
    if not isinstance(claimed, str) or len(claimed) != 64:
        blockers.append("semantic_redundancy_task_hash_missing_or_invalid")
    elif stable_hash(_without_hash(task, "task_sha256")) != claimed:
        blockers.append("semantic_redundancy_task_hash_mismatch")

    units = task.get("units")
    if not isinstance(units, list) or len(units) < 1:
        blockers.append("semantic_redundancy_major_units_insufficient")
        units = []
    if units and task.get("unit_set_sha256") != stable_hash(units):
        blockers.append("semantic_redundancy_task_unit_set_hash_mismatch")
    expected_pairs = _all_pairs(units) if units else []
    expected_by_id = {row["pair_id"]: row for row in expected_pairs}
    required_pairs = task.get("required_pairs")
    if not isinstance(required_pairs, list):
        blockers.append("semantic_redundancy_required_pair_inventory_missing")
        required_pairs = []
    required_by_id = {
        row.get("pair_id"): row for row in required_pairs if isinstance(row, dict)
    }
    if len(required_by_id) != len(required_pairs):
        blockers.append("semantic_redundancy_required_pair_inventory_duplicate_or_invalid")
    if set(required_by_id) != set(expected_by_id):
        blockers.append("semantic_redundancy_required_pair_inventory_incomplete")
    for pair_id in set(required_by_id) & set(expected_by_id):
        required = required_by_id[pair_id]
        expected = expected_by_id[pair_id]
        if {
            required.get("left_id"), required.get("right_id")
        } != {expected["left_id"], expected["right_id"]}:
            blockers.append(f"semantic_redundancy_required_pair_binding_mismatch:{pair_id}")
        for field in (
            "left_position",
            "right_position",
            "exact_normalized_match",
        ):
            if required.get(field) != expected.get(field):
                blockers.append(
                    f"semantic_redundancy_required_pair_metadata_mismatch:{pair_id}:{field}"
                )
    expected_count = len(expected_pairs)
    if task.get("pair_inventory_count") != expected_count:
        blockers.append("semantic_redundancy_pair_inventory_count_invalid")
    policy = task.get("shortlist_policy")
    if not isinstance(policy, dict) or not (
        policy.get("mode") == "exhaustive"
        and policy.get("embedding_can_filter_pairs") is False
    ):
        blockers.append("semantic_redundancy_exhaustive_pair_policy_required")
    unit_policy = task.get("unit_policy")
    if not isinstance(unit_policy, dict) or not (
        unit_policy.get("unit_level") == "major_block"
        and unit_policy.get("pair_generation") == PAIR_GENERATION_POLICY
        and unit_policy.get("expected_pair_count") == expected_count
    ):
        blockers.append("semantic_redundancy_major_block_policy_invalid")
    if task.get("phase") in TEXT_PHASES:
        expected_strategy = (
            "single_major_unit"
            if len(units) == 1 and units[0].get("kind") == "single_major_unit"
            else "markdown_h2_sections"
        )
        if not isinstance(unit_policy, dict) or (
            unit_policy.get("segmentation_strategy") != expected_strategy
            or (
                expected_strategy == "markdown_h2_sections"
                and unit_policy.get("descendants_included") is not True
            )
        ):
            blockers.append("semantic_redundancy_text_unit_policy_required")
    reviewer_requirements = task.get("reviewer_requirements")
    if not isinstance(reviewer_requirements, dict) or not (
        reviewer_requirements.get("execution_mode") == REVIEWER_EXECUTION_MODE
        and reviewer_requirements.get("reviewer_role") == REVIEWER_ROLE
        and reviewer_requirements.get("fresh_context_per_candidate") is True
        and reviewer_requirements.get("full_candidate_required") is True
        and reviewer_requirements.get("all_required_pairs_required") is True
        and reviewer_requirements.get("single_subagent_for_all_pairs") is True
        and reviewer_requirements.get("pair_level_dispatch_forbidden") is True
        and reviewer_requirements.get("units_embedded_once") is True
        and reviewer_requirements.get("producer_may_not_adjudicate") is True
    ):
        blockers.append("semantic_redundancy_subagent_requirements_invalid")
    return blockers


def _validate_repair_lineage(previous: Any, current_candidate_sha256: str, lineage: Any) -> list[str]:
    blockers: list[str] = []
    if not isinstance(previous, dict):
        return ["semantic_redundancy_previous_report_object_required"]
    claimed = previous.get("report_sha256")
    if not isinstance(claimed, str) or stable_hash(_without_hash(previous, "report_sha256")) != claimed:
        blockers.append("semantic_redundancy_previous_report_hash_mismatch")
        return blockers
    previous_findings = [
        row for row in previous.get("judgments", [])
        if isinstance(row, dict) and row.get("classification") in BLOCKING_CLASSIFICATIONS
    ]
    if not previous_findings:
        return blockers
    if previous.get("candidate_sha256") == current_candidate_sha256:
        blockers.append("semantic_redundancy_repair_candidate_unchanged")
    if not isinstance(lineage, list):
        blockers.append("semantic_redundancy_repair_lineage_required")
        return blockers
    expected = {row.get("pair_id") for row in previous_findings}
    found: set[str] = set()
    for row in lineage:
        if not isinstance(row, dict):
            blockers.append("semantic_redundancy_repair_lineage_row_invalid")
            continue
        pair_id = row.get("previous_pair_id")
        if pair_id in found:
            blockers.append(f"semantic_redundancy_repair_lineage_duplicate:{pair_id}")
        found.add(pair_id)
        if row.get("resolution") not in REPAIR_RESOLUTIONS:
            blockers.append(f"semantic_redundancy_repair_resolution_invalid:{pair_id}")
        if not _nonempty(row.get("explanation")):
            blockers.append(f"semantic_redundancy_repair_explanation_missing:{pair_id}")
    if found != expected:
        blockers.append("semantic_redundancy_repair_lineage_incomplete")
    return blockers


def verify_redundancy_review(
    task: Any,
    review: Any,
    *,
    previous_report: Any = None,
) -> dict[str, Any]:
    blockers = _validate_task_hash(task)
    if not isinstance(task, dict):
        task = {}
    if not isinstance(review, dict):
        review = {}
        blockers.append("semantic_redundancy_review_object_required")
    if review.get("artifact_type") != "semantic_redundancy_review":
        blockers.append("semantic_redundancy_review_artifact_type_required")
    if review.get("task_sha256") != task.get("task_sha256"):
        blockers.append("semantic_redundancy_review_task_hash_mismatch")
    if review.get("candidate_sha256") != task.get("candidate_sha256"):
        blockers.append("semantic_redundancy_review_candidate_hash_mismatch")
    if review.get("execution_mode") != REVIEWER_EXECUTION_MODE:
        blockers.append("semantic_redundancy_dedicated_subagent_execution_required")
    if review.get("reviewer_role") != REVIEWER_ROLE:
        blockers.append("semantic_redundancy_reviewer_role_invalid")
    if review.get("fresh_context") is not True:
        blockers.append("semantic_redundancy_fresh_subagent_context_required")
    if review.get("full_candidate_received") is not True:
        blockers.append("semantic_redundancy_full_candidate_not_attested")
    reviewer_run_id = review.get("reviewer_run_id")
    if not _nonempty(reviewer_run_id):
        blockers.append("semantic_redundancy_reviewer_run_id_required")
    if reviewer_run_id == task.get("producer_run_id"):
        blockers.append("semantic_redundancy_reviewer_not_independent")
    if review.get("independent") is not True:
        blockers.append("semantic_redundancy_independent_review_required")
    global_review = review.get("global_review")
    if not isinstance(global_review, dict):
        blockers.append("semantic_redundancy_global_review_required")
        global_review = {}
    for field in ("all_units_reviewed", "shortlist_only", "missed_pair_scan_performed"):
        expected = False if field == "shortlist_only" else True
        if global_review.get(field) is not expected:
            blockers.append(f"semantic_redundancy_global_review_invalid:{field}")

    units = task.get("units", []) if isinstance(task, dict) else []
    unit_by_id = {
        str(unit.get("unit_id")): unit for unit in units if isinstance(unit, dict)
    }
    valid_pairs = {
        _pair_id(left, right): (left, right)
        for left, right in combinations(sorted(unit_by_id), 2)
    }
    required_ids = {
        row.get("pair_id") for row in task.get("required_pairs", []) if isinstance(row, dict)
    }
    if required_ids != set(valid_pairs):
        blockers.append("semantic_redundancy_required_pairs_not_exhaustive")
    judgments = review.get("judgments")
    if not isinstance(judgments, list):
        blockers.append("semantic_redundancy_judgments_required")
        judgments = []
    seen: set[str] = set()
    normalized_judgments: list[dict[str, Any]] = []
    for index, row in enumerate(judgments, start=1):
        if not isinstance(row, dict):
            blockers.append(f"semantic_redundancy_judgment_invalid:{index}")
            continue
        pair_id = row.get("pair_id")
        if pair_id not in valid_pairs:
            blockers.append(f"semantic_redundancy_judgment_unknown_pair:{pair_id}")
            continue
        if pair_id in seen:
            blockers.append(f"semantic_redundancy_judgment_duplicate:{pair_id}")
            continue
        seen.add(pair_id)
        expected_pair = set(valid_pairs[pair_id])
        if {row.get("left_id"), row.get("right_id")} != expected_pair:
            blockers.append(f"semantic_redundancy_judgment_pair_binding_mismatch:{pair_id}")
        classification = row.get("classification")
        if classification not in CLASSIFICATIONS:
            blockers.append(f"semantic_redundancy_classification_invalid:{pair_id}")
        if not _nonempty(row.get("rationale")):
            blockers.append(f"semantic_redundancy_rationale_missing:{pair_id}")
        if classification == "useful_progression" and not _nonempty(row.get("semantic_delta")):
            blockers.append(f"semantic_redundancy_progression_delta_missing:{pair_id}")
        if classification == "allowed_recap":
            left, right = valid_pairs[pair_id]
            if not (unit_by_id[left].get("recap_allowed") or unit_by_id[right].get("recap_allowed")):
                blockers.append(f"semantic_redundancy_recap_not_preapproved:{pair_id}")
            if not _nonempty(row.get("recap_policy_ref")):
                blockers.append(f"semantic_redundancy_recap_policy_missing:{pair_id}")
        if classification in BLOCKING_CLASSIFICATIONS and not _nonempty(row.get("repair_action")):
            blockers.append(f"semantic_redundancy_repair_action_missing:{pair_id}")
        normalized_judgments.append(dict(row))
    if not required_ids.issubset(seen):
        blockers.append("semantic_redundancy_required_pairs_unreviewed")

    exact_pairs = {
        row.get("pair_id") for row in task.get("required_pairs", [])
        if isinstance(row, dict) and row.get("exact_normalized_match") is True
    }
    by_pair = {row.get("pair_id"): row for row in normalized_judgments}
    for pair_id in exact_pairs:
        if by_pair.get(pair_id, {}).get("classification") != "harmful_duplicate":
            blockers.append(f"semantic_redundancy_exact_duplicate_misclassified:{pair_id}")

    if previous_report is not None:
        blockers.extend(_validate_repair_lineage(
            previous_report,
            str(task.get("candidate_sha256", "")),
            review.get("repair_lineage"),
        ))

    semantic_findings = [
        row for row in normalized_judgments
        if row.get("classification") in BLOCKING_CLASSIFICATIONS
    ]
    for row in semantic_findings:
        blockers.append(
            f"semantic_redundancy_unresolved:{row.get('classification')}:{row.get('pair_id')}"
        )

    review_payload = dict(review)
    claimed_review_hash = review_payload.pop("review_sha256", None)
    computed_review_hash = stable_hash(review_payload)
    if claimed_review_hash is not None and claimed_review_hash != computed_review_hash:
        blockers.append("semantic_redundancy_review_hash_mismatch")

    report: dict[str, Any] = {
        "schema_version": 2,
        "artifact_type": "semantic_redundancy_report",
        "phase": task.get("phase"),
        "status": "pass" if not blockers else "fail",
        "candidate_sha256": task.get("candidate_sha256"),
        "unit_set_sha256": task.get("unit_set_sha256"),
        "task_sha256": task.get("task_sha256"),
        "review_sha256": computed_review_hash,
        "producer_run_id": task.get("producer_run_id"),
        "reviewer_run_id": reviewer_run_id,
        "independent": review.get("independent") is True,
        "execution_mode": review.get("execution_mode"),
        "reviewer_role": review.get("reviewer_role"),
        "fresh_context": review.get("fresh_context") is True,
        "full_candidate_received": review.get("full_candidate_received") is True,
        "unit_policy": task.get("unit_policy"),
        "reviewer_requirements": task.get("reviewer_requirements"),
        "shortlist_policy": task.get("shortlist_policy"),
        "embedding_evidence": task.get("embedding_evidence"),
        "global_review": global_review,
        "unit_count": len(units),
        "pair_inventory_count": task.get("pair_inventory_count"),
        "required_pair_count": len(required_ids),
        "reviewed_pair_count": len(seen),
        "judgments": normalized_judgments,
        "repair_lineage": review.get("repair_lineage", []),
        "blockers": sorted(set(blockers)),
    }
    report["report_sha256"] = stable_hash(report)
    return report


def validate_redundancy_report(
    report: Any,
    *,
    expected_phase: str | None = None,
    expected_candidate_sha256: str | None = None,
    expected_units: list[dict[str, Any]] | None = None,
    require_pass: bool = True,
) -> list[str]:
    blockers: list[str] = []
    if not isinstance(report, dict):
        return ["semantic_redundancy_report_object_required"]
    if report.get("artifact_type") != "semantic_redundancy_report":
        blockers.append("semantic_redundancy_report_artifact_type_required")
    if report.get("schema_version") != 2:
        blockers.append("semantic_redundancy_report_schema_version_invalid")
    claimed = report.get("report_sha256")
    if not isinstance(claimed, str) or len(claimed) != 64:
        blockers.append("semantic_redundancy_report_hash_missing_or_invalid")
    elif stable_hash(_without_hash(report, "report_sha256")) != claimed:
        blockers.append("semantic_redundancy_report_hash_mismatch")
    if expected_phase is not None and report.get("phase") != expected_phase:
        blockers.append("semantic_redundancy_report_phase_mismatch")
    if expected_candidate_sha256 is not None and report.get("candidate_sha256") != expected_candidate_sha256:
        blockers.append("semantic_redundancy_report_candidate_hash_mismatch")
    if report.get("independent") is not True or report.get("producer_run_id") == report.get("reviewer_run_id"):
        blockers.append("semantic_redundancy_report_independence_invalid")
    if not _nonempty(report.get("producer_run_id")) or not _nonempty(report.get("reviewer_run_id")):
        blockers.append("semantic_redundancy_report_run_identity_missing")
    if not (
        report.get("execution_mode") == REVIEWER_EXECUTION_MODE
        and report.get("reviewer_role") == REVIEWER_ROLE
        and report.get("fresh_context") is True
        and report.get("full_candidate_received") is True
    ):
        blockers.append("semantic_redundancy_report_dedicated_subagent_invalid")
    global_review = report.get("global_review")
    if not isinstance(global_review, dict) or not (
        global_review.get("all_units_reviewed") is True
        and global_review.get("shortlist_only") is False
        and global_review.get("missed_pair_scan_performed") is True
    ):
        blockers.append("semantic_redundancy_report_global_review_invalid")
    if require_pass and report.get("status") != "pass":
        blockers.append("semantic_redundancy_report_not_passed")
    if report.get("blockers"):
        blockers.append("semantic_redundancy_report_declares_blockers")

    judgments = report.get("judgments")
    if not isinstance(judgments, list):
        blockers.append("semantic_redundancy_report_judgments_required")
        judgments = []
    if any(
        isinstance(row, dict) and row.get("classification") in BLOCKING_CLASSIFICATIONS
        for row in judgments
    ):
        blockers.append("semantic_redundancy_report_unresolved_semantic_finding")
    judgment_ids = [row.get("pair_id") for row in judgments if isinstance(row, dict)]
    if len(judgment_ids) != len(set(judgment_ids)):
        blockers.append("semantic_redundancy_report_duplicate_judgment_pairs")
    if report.get("reviewed_pair_count") != len(set(judgment_ids)):
        blockers.append("semantic_redundancy_report_reviewed_pair_count_mismatch")
    if expected_units is not None:
        expected_hash = stable_hash(expected_units)
        if report.get("unit_set_sha256") != expected_hash:
            blockers.append("semantic_redundancy_report_unit_set_hash_mismatch")
        expected_pair_count = len(expected_units) * (len(expected_units) - 1) // 2
        unit_by_id = {str(unit.get("unit_id")): unit for unit in expected_units}
        expected_pairs = {
            _pair_id(left, right): (left, right)
            for left, right in combinations(sorted(unit_by_id), 2)
        }
        for row in judgments:
            if not isinstance(row, dict):
                blockers.append("semantic_redundancy_report_judgment_invalid")
                continue
            pair_id = row.get("pair_id")
            if pair_id not in expected_pairs:
                blockers.append(f"semantic_redundancy_report_unknown_pair:{pair_id}")
                continue
            if {row.get("left_id"), row.get("right_id")} != set(expected_pairs[pair_id]):
                blockers.append(f"semantic_redundancy_report_pair_binding_mismatch:{pair_id}")
            classification = row.get("classification")
            if classification not in CLASSIFICATIONS:
                blockers.append(f"semantic_redundancy_report_classification_invalid:{pair_id}")
            if not _nonempty(row.get("rationale")):
                blockers.append(f"semantic_redundancy_report_rationale_missing:{pair_id}")
            if classification == "useful_progression" and not _nonempty(row.get("semantic_delta")):
                blockers.append(f"semantic_redundancy_report_progression_delta_missing:{pair_id}")
            left, right = expected_pairs[pair_id]
            if classification == "allowed_recap" and not (
                unit_by_id[left].get("recap_allowed") or unit_by_id[right].get("recap_allowed")
            ):
                blockers.append(f"semantic_redundancy_report_recap_not_preapproved:{pair_id}")
            if (
                _normalized_text(unit_by_id[left]["text"])
                == _normalized_text(unit_by_id[right]["text"])
                and classification != "harmful_duplicate"
            ):
                blockers.append(f"semantic_redundancy_report_exact_duplicate_misclassified:{pair_id}")
        if expected_phase in PHASES:
            policy = report.get("shortlist_policy", {})
            if not isinstance(policy, dict) or not (
                policy.get("mode") == "exhaustive"
                and policy.get("embedding_can_filter_pairs") is False
            ):
                blockers.append("semantic_redundancy_requires_exhaustive_review")
            if report.get("pair_inventory_count") != expected_pair_count:
                blockers.append("semantic_redundancy_pair_inventory_incomplete")
            if report.get("required_pair_count") != expected_pair_count:
                blockers.append("semantic_redundancy_required_pairs_incomplete")
            if report.get("reviewed_pair_count") != expected_pair_count:
                blockers.append("semantic_redundancy_reviewed_pairs_incomplete")
            if set(judgment_ids) != set(expected_pairs):
                blockers.append("semantic_redundancy_judgment_inventory_incomplete")
            unit_policy = report.get("unit_policy")
            if not isinstance(unit_policy, dict) or not (
                unit_policy.get("unit_level") == "major_block"
                and unit_policy.get("pair_generation") == PAIR_GENERATION_POLICY
                and unit_policy.get("expected_pair_count") == expected_pair_count
            ):
                blockers.append("semantic_redundancy_report_major_block_policy_invalid")
            if expected_phase in TEXT_PHASES:
                expected_strategy = (
                    "single_major_unit"
                    if len(expected_units) == 1
                    and expected_units[0].get("kind") == "single_major_unit"
                    else "markdown_h2_sections"
                )
                text_policy_valid = (
                    unit_policy.get("segmentation_strategy") == expected_strategy
                    and (
                        (
                            unit_policy.get("primary_heading_level") == 2
                            and unit_policy.get("descendants_included") is True
                        )
                        if expected_strategy == "markdown_h2_sections"
                        else (
                            unit_policy.get("primary_heading_level") is None
                            and unit_policy.get("descendants_included") is False
                        )
                    )
                )
                if not text_policy_valid:
                    blockers.append("semantic_redundancy_report_text_unit_policy_invalid")
    return sorted(set(blockers))

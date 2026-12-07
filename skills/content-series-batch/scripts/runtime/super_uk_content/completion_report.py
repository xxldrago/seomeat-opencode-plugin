from __future__ import annotations

"""Compact, deterministic proof of SEO-TZ completion for a final text.

The report deliberately does not make phrase inclusion a lexical hard gate.
Selected phrases are closed either by a hash-bound deterministic phrase match
or by the final semantic reconciliation. Selected zonal lemmas remain a
deterministic hard gate.

``explicit_volume_requirements`` accepts either a list of requirement rows or
an object with ``requirements`` and ``zone_mappings`` arrays.  A requirement
row uses ``requirement_id``, ``scope`` (``overall`` or ``zone``), ``zone``,
``metric`` (``words``, ``characters`` or ``characters_without_whitespace``),
and optional ``minimum``, ``maximum`` and ``target`` values.  Zone mappings
use ``zone``, ``start`` and ``end`` character offsets.  Zone counts are never
derived without such an explicit mapping.
"""

import re
from collections import Counter
from copy import deepcopy
from typing import Any, Iterable

from .morphology import (
    MorphologyEngine,
    WORD_RE,
    check_term,
    visible_markdown_projection,
)
from .semantic_design import (
    validate_final_semantic_reconciliation,
    validate_writer_ready_semantic_pack,
)
from .semantic_optimization import (
    compile_semantic_optimization_policy,
    evaluate_semantic_optimization,
)
from .utils import sha256_bytes, stable_hash


REPORT_SCHEMA_VERSION = 3
REPORT_ARTIFACT_TYPE = "tz_completion_report"
PHRASE_ITEM_TYPES = {"recommended_phrase", "thematic_phrase"}
SELECTED_ITEM_TYPES = {"zonal_lemma", *PHRASE_ITEM_TYPES}
HASH_RE = re.compile(r"^[a-f0-9]{64}$")
OVERALL_ZONE_NAMES = {
    "",
    "all",
    "article",
    "document",
    "full",
    "overall",
    "text",
    "весь материал",
    "весь текст",
    "итого",
    "статья",
    "текст",
}
METRIC_ALIASES = {
    "word": "words",
    "words": "words",
    "word_count": "words",
    "слова": "words",
    "слов": "words",
    "character": "characters",
    "characters": "characters",
    "character_count": "characters",
    "char": "characters",
    "chars": "characters",
    "symbol": "characters",
    "symbols": "characters",
    "символ": "characters",
    "символы": "characters",
    "символов": "characters",
    "characters_without_whitespace": "characters_without_whitespace",
    "characters_without_spaces": "characters_without_whitespace",
    "characters_no_spaces": "characters_without_whitespace",
    "chars_no_spaces": "characters_without_whitespace",
    "symbols_without_spaces": "characters_without_whitespace",
    "символов без пробелов": "characters_without_whitespace",
}
FINAL_STATUSES = {
    "covered",
    "reduction_only",
    "missing",
    "rejected",
    "auto_disposed",
    "blocked",
    "unresolved_semantic_review",
}
VOLUME_STATUSES = {
    "within_guidance",
    "below_guidance",
    "above_guidance",
    "advisory",
    "not_measured_without_explicit_zone_mapping",
}


def _without_hash(value: dict[str, Any], field: str) -> dict[str, Any]:
    payload = deepcopy(value)
    payload.pop(field, None)
    return payload


def _nonempty_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _duplicates(values: Iterable[str]) -> set[str]:
    counts = Counter(values)
    return {value for value, count in counts.items() if count > 1}


def _number(value: Any) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _actual_volume(text: str) -> dict[str, int]:
    visible_text = visible_markdown_projection(text, include_code_content=True)
    return {
        "word_count": len(WORD_RE.findall(visible_text)),
        "character_count": len(text),
        "character_count_without_whitespace": sum(
            1 for character in text if not character.isspace()
        ),
    }


def _metric_name(value: Any) -> str | None:
    if not _nonempty_text(value):
        return None
    normalized = re.sub(r"\s+", " ", str(value).strip().lower())
    return METRIC_ALIASES.get(normalized, normalized)


def _metric_actual(volume: dict[str, int], metric: str | None) -> int | None:
    if metric == "words":
        return volume["word_count"]
    if metric == "characters":
        return volume["character_count"]
    if metric == "characters_without_whitespace":
        return volume["character_count_without_whitespace"]
    return None


def _is_overall_zone(value: Any) -> bool:
    if value is None:
        return True
    return str(value).strip().casefold() in OVERALL_ZONE_NAMES


def _normalize_explicit_volume_requirements(
    value: Any,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, int]], dict[str, Any] | None]:
    if value is None:
        return [], {}, None
    if isinstance(value, list):
        raw_requirements = value
        raw_mappings: list[Any] = []
    elif isinstance(value, dict):
        if "requirements" in value or "zone_mappings" in value:
            raw_requirements = value.get("requirements", [])
            raw_mappings = value.get("zone_mappings", [])
        else:
            raw_requirements = [value]
            raw_mappings = []
    else:
        raise ValueError("tz_completion_volume_requirements_invalid")
    if not isinstance(raw_requirements, list) or any(
        not isinstance(row, dict) for row in raw_requirements
    ):
        raise ValueError("tz_completion_volume_requirement_rows_invalid")
    if not isinstance(raw_mappings, list) or any(
        not isinstance(row, dict) for row in raw_mappings
    ):
        raise ValueError("tz_completion_volume_zone_mappings_invalid")

    mappings: dict[str, dict[str, int]] = {}
    normalized_mappings: list[dict[str, Any]] = []
    for index, row in enumerate(raw_mappings, start=1):
        zone = str(row.get("zone", "")).strip()
        start = row.get("start", row.get("character_start"))
        end = row.get("end", row.get("character_end"))
        if (
            not zone
            or zone in mappings
            or not isinstance(start, int)
            or isinstance(start, bool)
            or not isinstance(end, int)
            or isinstance(end, bool)
            or start < 0
            or end <= start
        ):
            raise ValueError(f"tz_completion_volume_zone_mapping_invalid:{index}")
        mappings[zone] = {"start": start, "end": end}
        normalized_mappings.append({"zone": zone, "start": start, "end": end})

    requirements: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, row in enumerate(raw_requirements, start=1):
        requirement_id = str(
            row.get("requirement_id") or row.get("item_id") or f"explicit-volume-{index:04d}"
        ).strip()
        zone_value = row.get("zone")
        zone = str(zone_value).strip() if zone_value is not None else None
        scope = str(row.get("scope") or ("zone" if zone else "overall")).strip().lower()
        if not requirement_id or requirement_id in seen_ids:
            raise ValueError(
                f"tz_completion_volume_requirement_id_invalid:{requirement_id or index}"
            )
        if scope not in {"overall", "zone"} or (scope == "zone" and not zone):
            raise ValueError(f"tz_completion_volume_requirement_scope_invalid:{requirement_id}")
        minimum = _number(row.get("minimum", row.get("min")))
        maximum = _number(row.get("maximum", row.get("max")))
        target = _number(row.get("target"))
        if minimum is not None and maximum is not None and minimum > maximum:
            raise ValueError(f"tz_completion_volume_requirement_range_invalid:{requirement_id}")
        seen_ids.add(requirement_id)
        requirements.append({
            "requirement_id": requirement_id,
            "scope": scope,
            "zone": zone if scope == "zone" else None,
            "metric": _metric_name(row.get("metric")),
            "minimum": minimum,
            "maximum": maximum,
            "target": target,
            "note": (
                str(row.get("note")).strip()
                if _nonempty_text(row.get("note"))
                else None
            ),
        })
    normalized = {
        "requirements": requirements,
        "zone_mappings": normalized_mappings,
    }
    return requirements, mappings, normalized


def _mapped_text(
    final_text: str,
    scope: str,
    zone: str | None,
    mappings: dict[str, dict[str, int]],
) -> tuple[str | None, dict[str, int] | None]:
    if scope == "overall":
        return final_text, None
    mapping = mappings.get(str(zone))
    if mapping is None:
        return None, None
    start = mapping["start"]
    end = mapping["end"]
    if end > len(final_text):
        raise ValueError(f"tz_completion_volume_zone_mapping_out_of_bounds:{zone}")
    return final_text[start:end], dict(mapping)


def _volume_status(
    actual: int | None,
    minimum: int | float | None,
    maximum: int | float | None,
    target: int | float | None,
    *,
    measured: bool,
    zone_requires_mapping: bool,
) -> str:
    if not measured:
        return (
            "not_measured_without_explicit_zone_mapping"
            if zone_requires_mapping
            else "advisory"
        )
    if actual is None or (minimum is None and maximum is None and target is None):
        return "advisory"
    lower = minimum if minimum is not None else target
    upper = maximum if maximum is not None else target
    if lower is not None and actual < lower:
        return "below_guidance"
    if upper is not None and actual > upper:
        return "above_guidance"
    return "within_guidance"


def _volume_results(
    final_text: str,
    pack: dict[str, Any] | None,
    explicit_requirements: list[dict[str, Any]],
    mappings: dict[str, dict[str, int]],
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for row in (pack or {}).get("volume_guidance", []):
        zone_value = row.get("zone")
        zone = str(zone_value).strip() if zone_value is not None else ""
        scope = "overall" if _is_overall_zone(zone) else "zone"
        measured_text, character_range = _mapped_text(
            final_text,
            scope,
            zone if scope == "zone" else None,
            mappings,
        )
        metric = _metric_name(row.get("metric"))
        measured_volume = _actual_volume(measured_text) if measured_text is not None else None
        actual = _metric_actual(measured_volume, metric) if measured_volume is not None else None
        current_value = _number(row.get("current_value"))
        delta = _number(row.get("delta"))
        target = (
            current_value + delta
            if current_value is not None and delta is not None
            else None
        )
        results.append({
            "requirement_id": str(row.get("item_id", "")),
            "source": "writer_ready_semantic_pack",
            "scope": scope,
            "zone": zone if scope == "zone" else None,
            "metric": metric,
            "minimum": None,
            "maximum": None,
            "target": target,
            "competitor_value": _number(row.get("competitor_value")),
            "current_value": current_value,
            "delta": delta,
            "actual": actual,
            "measured": measured_text is not None and actual is not None,
            "status": _volume_status(
                actual,
                target,
                None,
                None,
                measured=measured_text is not None and actual is not None,
                zone_requires_mapping=scope == "zone" and measured_text is None,
            ),
            "note": next(
                (
                    str(row.get(field)).strip()
                    for field in ("guidance_note", "planned_action")
                    if _nonempty_text(row.get(field))
                ),
                None,
            ),
            "character_range": character_range,
        })
    for row in explicit_requirements:
        measured_text, character_range = _mapped_text(
            final_text,
            row["scope"],
            row.get("zone"),
            mappings,
        )
        measured_volume = _actual_volume(measured_text) if measured_text is not None else None
        actual = (
            _metric_actual(measured_volume, row.get("metric"))
            if measured_volume is not None
            else None
        )
        measured = measured_text is not None and actual is not None
        results.append({
            "requirement_id": row["requirement_id"],
            "source": "explicit",
            "scope": row["scope"],
            "zone": row.get("zone"),
            "metric": row.get("metric"),
            "minimum": row.get("minimum"),
            "maximum": row.get("maximum"),
            "target": row.get("target"),
            "competitor_value": None,
            "current_value": None,
            "delta": None,
            "actual": actual,
            "measured": measured,
            "status": _volume_status(
                actual,
                row.get("minimum"),
                row.get("maximum"),
                row.get("target"),
                measured=measured,
                zone_requires_mapping=(
                    row["scope"] == "zone" and measured_text is None
                ),
            ),
            "note": row.get("note"),
            "character_range": character_range,
        })
    return results


def _paragraph_spans(text: str) -> list[tuple[int, int, int]]:
    spans: list[tuple[int, int, int]] = []
    start: int | None = None
    end = 0
    offset = 0
    paragraph = 0
    for raw_line in text.splitlines(keepends=True):
        content = raw_line.rstrip("\r\n")
        if content.strip():
            if start is None:
                start = offset
            end = offset + len(content)
        elif start is not None:
            paragraph += 1
            spans.append((start, end, paragraph))
            start = None
        offset += len(raw_line)
    if start is not None:
        paragraph += 1
        spans.append((start, end, paragraph))
    if not spans and text:
        spans.append((0, len(text), 1))
    return spans


def _section_for_offset(text: str, offset: int) -> str | None:
    section: str | None = None
    for match in re.finditer(r"(?m)^#{1,6}[ \t]+(.+?)[ \t]*$", text):
        if match.start() > offset:
            break
        section = match.group(1).strip()
    return section


def _slug(value: str) -> str:
    normalized = re.sub(r"[^\w\s-]", "", value.casefold(), flags=re.UNICODE)
    return re.sub(r"[-\s]+", "-", normalized).strip("-")


def _excerpt(text: str, start: int, end: int, limit: int = 120) -> str:
    left = max(0, start - 45)
    right = min(len(text), max(end + 45, start + 1))
    value = re.sub(r"\s+", " ", text[left:right]).strip()
    if len(value) <= limit:
        return value
    return value[: limit - 1].rstrip() + "…"


def _location(
    text: str,
    start: int,
    end: int,
    *,
    kind: str,
) -> dict[str, Any]:
    paragraph = 1
    for span_start, span_end, span_number in _paragraph_spans(text):
        if span_start <= start <= span_end:
            paragraph = span_number
            break
    return {
        "kind": kind,
        "paragraph": paragraph,
        "section": _section_for_offset(text, start),
        "character_start": start,
        "character_end": end,
        "line_start": text.count("\n", 0, start) + 1,
        "line_end": text.count("\n", 0, max(start, end - 1)) + 1,
        "excerpt": _excerpt(text, start, end),
    }


def _lexical_locations(
    text: str,
    term: str,
    evidence: dict[str, Any],
    engine: MorphologyEngine,
) -> list[dict[str, Any]]:
    if evidence.get("covered") is not True:
        return []
    rich_evidence = evidence.get("evidence")
    if isinstance(rich_evidence, list) and all(
        isinstance(row, dict) for row in rich_evidence
    ):
        locations: list[dict[str, Any]] = []
        for row in rich_evidence:
            start = row.get("char_start")
            end = row.get("char_end")
            if (
                not isinstance(start, int)
                or isinstance(start, bool)
                or not isinstance(end, int)
                or isinstance(end, bool)
                or start < 0
                or end <= start
                or end > len(text)
            ):
                continue
            location = _location(text, start, end, kind="lexical")
            if _nonempty_text(row.get("section_h2")):
                location["section"] = str(row.get("section_h2")).strip()
            if isinstance(row.get("line_start"), int):
                location["line_start"] = row["line_start"]
            if isinstance(row.get("line_end"), int):
                location["line_end"] = row["line_end"]
            if _nonempty_text(row.get("snippet")):
                snippet = str(row.get("snippet")).strip()
                location["excerpt"] = (
                    snippet if len(snippet) <= 180 else snippet[:179].rstrip() + "…"
                )
            locations.append(location)
        return locations
    if evidence.get("method") == "exact_phrase":
        pattern = re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", re.IGNORECASE)
        return [
            _location(text, match.start(), match.end(), kind="lexical")
            for match in pattern.finditer(text)
        ]
    locations: list[dict[str, Any]] = []
    expected_count = max(1, int(evidence.get("count") or 1))
    for start, end, _paragraph in _paragraph_spans(text):
        if check_term(text[start:end], term, engine).get("covered") is True:
            locations.append(_location(text, start, end, kind="lexical"))
            if len(locations) >= expected_count:
                break
    return locations


def _quote_occurrences(text: str, quote: str) -> list[tuple[int, int]]:
    result: list[tuple[int, int]] = []
    position = 0
    while True:
        start = text.find(quote, position)
        if start < 0:
            break
        result.append((start, start + len(quote)))
        position = start + max(1, len(quote))
    return result


def _verify_semantic_evidence(
    text: str,
    review: dict[str, Any],
) -> tuple[dict[str, Any] | None, str | None]:
    quote = review.get("evidence_quote")
    if not _nonempty_text(quote):
        return None, "semantic_evidence_location_missing"
    quote = str(quote).strip()
    if len(quote) > 500:
        return None, "semantic_evidence_quote_too_long"
    # The projection retains source offsets while masking frontmatter, code,
    # comments, HTML and link destinations.  Reviewer evidence therefore
    # cannot be laundered from text that a reader never sees.
    visible_text = visible_markdown_projection(text)
    occurrences = _quote_occurrences(visible_text, quote)
    if not occurrences:
        return None, "semantic_evidence_quote_not_found"
    occurrence = review.get("evidence_occurrence")
    section_id = review.get("evidence_section_id")
    selected: tuple[int, int] | None = None
    if isinstance(occurrence, int) and not isinstance(occurrence, bool):
        if occurrence < 1 or occurrence > len(occurrences):
            return None, "semantic_evidence_occurrence_invalid"
        selected = occurrences[occurrence - 1]
    elif len(occurrences) == 1:
        selected = occurrences[0]
    elif _nonempty_text(section_id):
        normalized_section = str(section_id).strip().casefold()
        section_matches = [
            span
            for span in occurrences
            if (
                (section := _section_for_offset(visible_text, span[0])) is not None
                and (
                    section.casefold() == normalized_section
                    or _slug(section) == _slug(normalized_section)
                )
            )
        ]
        if len(section_matches) == 1:
            selected = section_matches[0]
    if selected is None:
        return None, "semantic_evidence_quote_ambiguous"
    if _nonempty_text(section_id):
        actual_section = _section_for_offset(visible_text, selected[0])
        normalized_section = str(section_id).strip().casefold()
        if actual_section is None or not (
            actual_section.casefold() == normalized_section
            or _slug(actual_section) == _slug(normalized_section)
        ):
            return None, "semantic_evidence_section_mismatch"
    location = _location(text, selected[0], selected[1], kind="semantic_evidence")
    location["section"] = _section_for_offset(visible_text, selected[0])
    return location, None


def _selected_inventory(pack: dict[str, Any] | None) -> list[dict[str, Any]]:
    if pack is None:
        return []
    result: list[dict[str, Any]] = []
    for field in ("zonal_lemmas", "phrases"):
        for row in pack.get(field, []):
            result.append(row)
    return result


def _validate_dependencies(
    final_content_sha256: str,
    pack: dict[str, Any] | None,
    reconciliation: dict[str, Any] | None,
    intake: dict[str, Any] | None,
    design: dict[str, Any] | None,
    coverage_report: dict[str, Any] | None,
) -> None:
    if pack is None:
        if any(
            value is not None
            for value in (reconciliation, intake, design, coverage_report)
        ):
            raise ValueError("tz_completion_tz_dependencies_without_writer_pack")
        return
    if not all(
        isinstance(value, dict)
        for value in (reconciliation, intake, design, coverage_report)
    ):
        raise ValueError(
            "tz_completion_full_semantic_dependencies_required:"
            "intake,design,coverage_report,reconciliation"
        )
    pack_validation = validate_writer_ready_semantic_pack(
        pack,
        intake=intake,
        design=design,
    )
    if pack_validation.get("status") != "pass":
        raise ValueError(
            "tz_completion_writer_pack_blocked:"
            + ",".join(pack_validation.get("blockers", []))
        )
    for field in ("zonal_lemmas", "phrases", "volume_guidance"):
        rows = pack.get(field)
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError(f"tz_completion_writer_pack_array_invalid:{field}")
    for row in pack.get("phrases", []):
        if row.get("item_type") not in PHRASE_ITEM_TYPES or row.get(
            "fitness_verdict"
        ) in {"REVIEW", "REJECT"} or row.get("verdict") in {"REVIEW", "REJECT"}:
            raise ValueError("tz_completion_nonkeep_phrase_present")
    reconciliation_validation = validate_final_semantic_reconciliation(
        reconciliation,
        intake=intake,
        design=design,
        writer_pack=pack,
        coverage_report=coverage_report,
        final_content_sha256=final_content_sha256,
    )
    if reconciliation_validation.get("status") != "pass":
        raise ValueError(
            "tz_completion_reconciliation_blocked:"
            + ",".join(reconciliation_validation.get("blockers", []))
        )


def _lemma_row(
    item: dict[str, Any],
    final_text: str,
    engine: MorphologyEngine,
) -> tuple[dict[str, Any], list[str]]:
    item_id = str(item.get("item_id", ""))
    text = str(item.get("text", ""))
    lexical = check_term(final_text, text, engine)
    locations = _lexical_locations(final_text, text, lexical, engine)
    covered = lexical.get("covered") is True
    reduction_only = item.get("copywriting_scope") == "reduction_only"
    blockers: list[str] = []
    if covered and not locations and not reduction_only:
        blockers.append(f"tz_completion_zonal_lemma_location_missing:{item_id}")
    row = {
        "item_id": item_id,
        "text": text,
        "item_type": "zonal_lemma",
        "final_status": (
            "reduction_only" if reduction_only else "covered" if covered else "missing"
        ),
        "closure_proven": True if reduction_only else covered and bool(locations),
        "closure_method": (
            "reduction_only_non_add_diagnostic"
            if reduction_only
            else "deterministic_lexical_hit"
            if covered
            else "deterministic_lexical_missing"
        ),
        "lexical_evidence": {
            "covered": bool(lexical.get("covered")),
            "method": str(lexical.get("method", "missing")),
            "match_method": str(
                lexical.get("match_method", lexical.get("method", "missing"))
            ),
            "count": int(lexical.get("count") or 0),
            "role": "reduction_guidance" if reduction_only else "hard_gate",
        },
        "locations": locations,
        "target_blocks": list(item.get("target_blocks", [])),
        "semantic_review": None,
    }
    return row, blockers


def _phrase_row(
    item: dict[str, Any],
    final_text: str,
    engine: MorphologyEngine,
    reconciliation_by_id: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], list[str]]:
    item_id = str(item.get("item_id", ""))
    text = str(item.get("text", ""))
    lexical = check_term(final_text, text, engine)
    lexical_locations = _lexical_locations(final_text, text, lexical, engine)
    blockers: list[str] = []
    reconciliation_row = reconciliation_by_id.get(item_id)
    final_status = "unresolved_semantic_review"
    closure_method = "semantic_reconciliation_missing"
    closure_proven = False
    semantic_review_output: dict[str, Any] | None = None
    locations = list(lexical_locations)

    if reconciliation_row is None:
        blockers.append(f"tz_completion_phrase_reconciliation_missing:{item_id}")
    else:
        final_status = str(reconciliation_row.get("final_status", ""))
        if final_status not in FINAL_STATUSES:
            final_status = "blocked"
            blockers.append(f"tz_completion_phrase_status_invalid:{item_id}")
        if reconciliation_row.get("fitness_verdict") != "KEEP":
            blockers.append(f"tz_completion_phrase_not_keep:{item_id}")
        if reconciliation_row.get("item_type") != item.get("item_type"):
            blockers.append(f"tz_completion_phrase_type_mismatch:{item_id}")
        review = reconciliation_row.get("semantic_review")
        deterministic = reconciliation_row.get("deterministic_coverage")
        deterministic_closure = (
            final_status == "covered"
            and reconciliation_row.get("reason") == "deterministic_phrase_covered"
            and isinstance(deterministic, dict)
            and deterministic.get("status") == "covered"
            and deterministic.get("covered") is True
            and deterministic.get("role") == "hard_gate"
        )
        review_valid = (
            isinstance(review, dict)
            and review.get("verdict") in {"COVERED", "MISSING"}
            and review.get("independent") is True
            and _nonempty_text(review.get("reviewer_run_id"))
        )
        expected_status = None
        if deterministic_closure:
            closure_proven = lexical.get("covered") is True
            if not closure_proven:
                blockers.append(
                    f"tz_completion_deterministic_phrase_evidence_missing:{item_id}"
                )
        else:
            if review_valid:
                expected_status = (
                    "covered" if review.get("verdict") == "COVERED" else "missing"
                )
            if not review_valid or expected_status != final_status:
                blockers.append(f"tz_completion_semantic_review_invalid:{item_id}")
            else:
                closure_proven = expected_status == "covered"
        evidence_location: dict[str, Any] | None = None
        evidence_error: str | None = None
        if isinstance(review, dict) and _nonempty_text(review.get("evidence_quote")):
            evidence_location, evidence_error = _verify_semantic_evidence(final_text, review)
            if evidence_location is not None and not any(
                location.get("character_start") == evidence_location["character_start"]
                and location.get("character_end") == evidence_location["character_end"]
                for location in locations
            ):
                locations.append(evidence_location)
        semantic_review_output = (
            {
                "verdict": review.get("verdict"),
                "independent": review.get("independent") is True,
                "reviewer_run_id": (
                    str(review.get("reviewer_run_id"))
                    if _nonempty_text(review.get("reviewer_run_id"))
                    else None
                ),
                "evidence_quote": (
                    str(review.get("evidence_quote")).strip()
                    if _nonempty_text(review.get("evidence_quote"))
                    else None
                ),
                "evidence_section_id": (
                    str(review.get("evidence_section_id")).strip()
                    if _nonempty_text(review.get("evidence_section_id"))
                    else None
                ),
                "evidence_occurrence": (
                    review.get("evidence_occurrence")
                    if isinstance(review.get("evidence_occurrence"), int)
                    and not isinstance(review.get("evidence_occurrence"), bool)
                    else None
                ),
                "evidence_verified": evidence_location is not None,
                "evidence_location": evidence_location,
            }
            if isinstance(review, dict)
            else None
        )
        if deterministic_closure:
            closure_method = "deterministic_phrase_closure"
        elif final_status == "covered":
            if lexical.get("covered") is True:
                closure_method = "semantic_reconciliation_with_lexical_support"
            elif evidence_location is not None:
                closure_method = "semantic_reconciliation_with_verified_span"
            else:
                closure_method = "semantic_reconciliation_without_verified_span"
                closure_proven = False
                blockers.append(f"{evidence_error or 'semantic_evidence_location_missing'}:{item_id}")
        elif final_status not in {"covered", "missing"}:
            closure_method = f"semantic_reconciliation_{final_status}"
            blockers.append(f"tz_completion_phrase_not_covered:{item_id}:{final_status}")
        else:
            closure_method = f"semantic_reconciliation_{final_status}"

    row = {
        "item_id": item_id,
        "text": text,
        "item_type": str(item.get("item_type", "")),
        "final_status": final_status,
        "closure_proven": closure_proven,
        "closure_method": closure_method,
        "lexical_evidence": {
            "covered": bool(lexical.get("covered")),
            "method": str(lexical.get("method", "missing")),
            "match_method": str(
                lexical.get("match_method", lexical.get("method", "missing"))
            ),
            "count": int(lexical.get("count") or 0),
            "role": "diagnostic",
        },
        "locations": locations,
        "target_blocks": list(item.get("target_blocks", [])),
        "semantic_review": semantic_review_output,
    }
    return row, blockers


def build_tz_completion_report(
    final_text: str,
    *,
    writer_ready_semantic_pack: dict[str, Any] | None = None,
    final_semantic_reconciliation: dict[str, Any] | None = None,
    normalized_intake: dict[str, Any] | None = None,
    semantic_design: dict[str, Any] | None = None,
    semantic_coverage_report: dict[str, Any] | None = None,
    explicit_volume_requirements: Any = None,
    language: str = "ru",
) -> dict[str, Any]:
    """Build a hash-bound compact completion report for one final text."""
    if not isinstance(final_text, str):
        raise TypeError("tz_completion_final_text_must_be_string")
    if not _nonempty_text(language):
        raise ValueError("tz_completion_language_required")
    final_content_sha256 = sha256_bytes(final_text.encode("utf-8"))
    _validate_dependencies(
        final_content_sha256,
        writer_ready_semantic_pack,
        final_semantic_reconciliation,
        normalized_intake,
        semantic_design,
        semantic_coverage_report,
    )
    explicit_requirements, zone_mappings, normalized_volume_requirements = (
        _normalize_explicit_volume_requirements(explicit_volume_requirements)
    )
    for zone, mapping in zone_mappings.items():
        if mapping["end"] > len(final_text):
            raise ValueError(f"tz_completion_volume_zone_mapping_out_of_bounds:{zone}")
    selected = _selected_inventory(writer_ready_semantic_pack)
    selected_ids = [str(row.get("item_id", "")) for row in selected]
    if any(not item_id for item_id in selected_ids) or _duplicates(selected_ids):
        raise ValueError("tz_completion_selected_item_ids_invalid")
    if any(row.get("item_type") not in SELECTED_ITEM_TYPES for row in selected):
        raise ValueError("tz_completion_selected_item_type_invalid")
    for row in selected:
        item_id = str(row.get("item_id", ""))
        if not isinstance(row.get("text"), str):
            raise ValueError(f"tz_completion_selected_item_text_invalid:{item_id}")
        target_blocks = row.get("target_blocks")
        if not isinstance(target_blocks, list) or any(
            not isinstance(value, str) for value in target_blocks
        ):
            raise ValueError(f"tz_completion_selected_item_targets_invalid:{item_id}")

    reconciliation_rows = (
        final_semantic_reconciliation.get("rows", [])
        if final_semantic_reconciliation is not None
        else []
    )
    reconciliation_by_id = {
        str(row.get("item_id", "")): row
        for row in reconciliation_rows
        if isinstance(row, dict)
    }
    engine = MorphologyEngine(str(language))
    items: list[dict[str, Any]] = []
    blockers: list[str] = []
    for item in selected:
        if item.get("item_type") == "zonal_lemma":
            row, row_blockers = _lemma_row(item, final_text, engine)
        else:
            row, row_blockers = _phrase_row(
                item,
                final_text,
                engine,
                reconciliation_by_id,
            )
        items.append(row)
        blockers.extend(row_blockers)
    optimization_policy = (
        writer_ready_semantic_pack.get("optimization_policy")
        if writer_ready_semantic_pack is not None
        else compile_semantic_optimization_policy([], [], [], {})
    )
    optimization_summary = evaluate_semantic_optimization(
        optimization_policy,
        items,
        text_word_count=_actual_volume(final_text)["word_count"],
    )
    blockers.extend(optimization_summary["blockers"])
    if final_semantic_reconciliation is not None:
        blockers.extend(
            f"final_semantic_reconciliation:{blocker}"
            for blocker in final_semantic_reconciliation.get("blockers", [])
        )

    volume_guidance = _volume_results(
        final_text,
        writer_ready_semantic_pack,
        explicit_requirements,
        zone_mappings,
    )
    volume_guidance_ids = [row["requirement_id"] for row in volume_guidance]
    if any(not value for value in volume_guidance_ids) or _duplicates(
        volume_guidance_ids
    ):
        raise ValueError("tz_completion_volume_guidance_ids_invalid")
    satisfied_count = sum(
        row["final_status"] in {"covered", "reduction_only"}
        and row["closure_proven"] is True
        for row in items
    )
    item_by_id = {row["item_id"]: row for row in items}
    lemma_phrase_coverage: list[dict[str, Any]] = []
    if final_semantic_reconciliation is not None:
        for reconciliation_row in reconciliation_rows:
            if (
                reconciliation_row.get("item_type") != "zonal_lemma"
                or reconciliation_row.get("final_status") != "covered_by_phrase"
            ):
                continue
            phrase_ids = list(reconciliation_row.get("closed_by_phrase_item_ids", []))
            phrase_closures = []
            for phrase_id in phrase_ids:
                phrase_row = item_by_id.get(str(phrase_id))
                if phrase_row is None:
                    raise ValueError(
                        f"tz_completion_intersection_phrase_missing:{phrase_id}"
                    )
                phrase_closures.append({
                    "phrase_item_id": str(phrase_id),
                    "final_status": phrase_row["final_status"],
                    "closure_proven": phrase_row["closure_proven"],
                    "locations": deepcopy(phrase_row["locations"]),
                })
            lemma_phrase_coverage.append({
                "lemma_item_id": str(reconciliation_row.get("item_id", "")),
                "lemma_text": str(reconciliation_row.get("semantic_text", "")),
                "phrase_item_ids": [str(value) for value in phrase_ids],
                "method": "trimmed_literal_contiguous_tokens",
                "phrase_closures": phrase_closures,
            })
    summary = {
        "selected_item_count": len(items),
        "zonal_lemma_count": sum(row["item_type"] == "zonal_lemma" for row in items),
        "phrase_count": sum(row["item_type"] in PHRASE_ITEM_TYPES for row in items),
        "satisfied_item_count": satisfied_count,
        "unsatisfied_item_count": len(items) - satisfied_count,
        "lexical_hit_item_count": sum(
            row["lexical_evidence"]["covered"] is True for row in items
        ),
        "semantic_only_covered_count": sum(
            row["item_type"] in PHRASE_ITEM_TYPES
            and row["final_status"] == "covered"
            and row["lexical_evidence"]["covered"] is False
            and row["closure_proven"] is True
            for row in items
        ),
        "lemma_covered_by_phrase_count": len(lemma_phrase_coverage),
        "volume_guidance_count": len(volume_guidance),
        "volume_outside_guidance_count": sum(
            row["status"] in {"below_guidance", "above_guidance"}
            for row in volume_guidance
        ),
        "volume_unverified_count": sum(
            row["status"] == "not_measured_without_explicit_zone_mapping"
            for row in volume_guidance
        ),
    }
    unique_blockers = sorted(set(blockers))
    payload: dict[str, Any] = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "artifact_type": REPORT_ARTIFACT_TYPE,
        "mode": "tz" if writer_ready_semantic_pack is not None else "no_tz",
        "status": "pass" if not unique_blockers else "fail",
        "language": str(language).strip().lower(),
        "final_content_sha256": final_content_sha256,
        "writer_ready_semantic_pack_sha256": (
            writer_ready_semantic_pack.get("export_sha256")
            if writer_ready_semantic_pack is not None
            else None
        ),
        "final_semantic_reconciliation_sha256": (
            final_semantic_reconciliation.get("reconciliation_sha256")
            if final_semantic_reconciliation is not None
            else None
        ),
        "volume_requirements_sha256": (
            stable_hash(normalized_volume_requirements)
            if normalized_volume_requirements is not None
            else None
        ),
        "actual_volume": _actual_volume(final_text),
        "volume_guidance": volume_guidance,
        "optimization_policy": optimization_policy,
        "optimization_summary": optimization_summary,
        "items": items,
        "lemma_phrase_coverage": lemma_phrase_coverage,
        "summary": summary,
        "blockers": unique_blockers,
    }
    payload["report_sha256"] = stable_hash(payload)
    return payload


def _report_structure_blockers(report: Any) -> list[str]:
    if not isinstance(report, dict):
        return ["tz_completion_report_object_required"]
    blockers: list[str] = []
    required = {
        "schema_version",
        "artifact_type",
        "mode",
        "status",
        "language",
        "final_content_sha256",
        "writer_ready_semantic_pack_sha256",
        "final_semantic_reconciliation_sha256",
        "volume_requirements_sha256",
        "actual_volume",
        "volume_guidance",
        "optimization_policy",
        "optimization_summary",
        "items",
        "lemma_phrase_coverage",
        "summary",
        "blockers",
        "report_sha256",
    }
    if set(report) != required:
        blockers.append("tz_completion_report_fields_invalid")
    if report.get("schema_version") != REPORT_SCHEMA_VERSION:
        blockers.append("tz_completion_report_schema_version_invalid")
    if report.get("artifact_type") != REPORT_ARTIFACT_TYPE:
        blockers.append("tz_completion_report_artifact_type_invalid")
    if report.get("mode") not in {"tz", "no_tz"}:
        blockers.append("tz_completion_report_mode_invalid")
    if report.get("status") not in {"pass", "fail"}:
        blockers.append("tz_completion_report_status_invalid")
    if not _nonempty_text(report.get("language")):
        blockers.append("tz_completion_report_language_invalid")
    if not HASH_RE.fullmatch(str(report.get("final_content_sha256") or "")):
        blockers.append("tz_completion_report_content_hash_invalid")
    for field in (
        "writer_ready_semantic_pack_sha256",
        "final_semantic_reconciliation_sha256",
        "volume_requirements_sha256",
    ):
        value = report.get(field)
        if value is not None and not HASH_RE.fullmatch(str(value)):
            blockers.append(f"tz_completion_report_binding_invalid:{field}")
    claimed_hash = report.get("report_sha256")
    if not HASH_RE.fullmatch(str(claimed_hash or "")):
        blockers.append("tz_completion_report_hash_invalid")
    elif stable_hash(_without_hash(report, "report_sha256")) != claimed_hash:
        blockers.append("tz_completion_report_hash_mismatch")

    actual = report.get("actual_volume")
    if not isinstance(actual, dict) or set(actual) != {
        "word_count",
        "character_count",
        "character_count_without_whitespace",
    } or any(not isinstance(value, int) or isinstance(value, bool) or value < 0 for value in (actual or {}).values()):
        blockers.append("tz_completion_report_actual_volume_invalid")
    items = report.get("items")
    if not isinstance(items, list) or any(not isinstance(row, dict) for row in items):
        blockers.append("tz_completion_report_items_invalid")
        items = []
    item_ids = [str(row.get("item_id", "")) for row in items]
    if any(not item_id for item_id in item_ids) or _duplicates(item_ids):
        blockers.append("tz_completion_report_item_ids_invalid")
    for row in items:
        if row.get("item_type") not in SELECTED_ITEM_TYPES:
            blockers.append(f"tz_completion_report_item_type_invalid:{row.get('item_id')}")
        if row.get("final_status") not in FINAL_STATUSES:
            blockers.append(f"tz_completion_report_item_status_invalid:{row.get('item_id')}")
        lexical = row.get("lexical_evidence")
        expected_role = (
            "reduction_guidance"
            if row.get("item_type") == "zonal_lemma"
            and row.get("final_status") == "reduction_only"
            else "hard_gate"
            if row.get("item_type") == "zonal_lemma"
            else "diagnostic"
        )
        if (
            not isinstance(lexical, dict)
            or lexical.get("role") != expected_role
            or not isinstance(lexical.get("covered"), bool)
            or not isinstance(lexical.get("count"), int)
            or isinstance(lexical.get("count"), bool)
            or lexical.get("count", -1) < 0
        ):
            blockers.append(f"tz_completion_report_lexical_evidence_invalid:{row.get('item_id')}")
        locations = row.get("locations")
        if not isinstance(locations, list) or any(
            not isinstance(location, dict) for location in locations
        ):
            blockers.append(f"tz_completion_report_locations_invalid:{row.get('item_id')}")
    lemma_phrase_coverage = report.get("lemma_phrase_coverage")
    if not isinstance(lemma_phrase_coverage, list) or any(
        not isinstance(row, dict) for row in lemma_phrase_coverage
    ):
        blockers.append("tz_completion_report_lemma_phrase_coverage_invalid")
        lemma_phrase_coverage = []
    seen_lemmas: set[str] = set()
    for row in lemma_phrase_coverage:
        lemma_id = str(row.get("lemma_item_id", ""))
        phrase_ids = row.get("phrase_item_ids")
        closures = row.get("phrase_closures")
        if not lemma_id or lemma_id in seen_lemmas:
            blockers.append("tz_completion_report_lemma_phrase_ids_invalid")
        seen_lemmas.add(lemma_id)
        if (
            not _nonempty_text(row.get("lemma_text"))
            or row.get("method") != "trimmed_literal_contiguous_tokens"
            or not isinstance(phrase_ids, list)
            or not phrase_ids
            or any(not _nonempty_text(value) for value in phrase_ids)
            or len(phrase_ids) != len(set(phrase_ids))
            or not isinstance(closures, list)
            or any(not isinstance(entry, dict) for entry in closures)
            or [entry.get("phrase_item_id") for entry in closures if isinstance(entry, dict)]
            != phrase_ids
        ):
            blockers.append(f"tz_completion_report_lemma_phrase_row_invalid:{lemma_id}")
    guidance = report.get("volume_guidance")
    if not isinstance(guidance, list) or any(not isinstance(row, dict) for row in guidance):
        blockers.append("tz_completion_report_volume_guidance_invalid")
    else:
        guidance_ids = [str(row.get("requirement_id", "")) for row in guidance]
        if any(not value for value in guidance_ids) or _duplicates(guidance_ids):
            blockers.append("tz_completion_report_volume_guidance_ids_invalid")
        if any(row.get("status") not in VOLUME_STATUSES for row in guidance):
            blockers.append("tz_completion_report_volume_guidance_status_invalid")
    optimization_policy = report.get("optimization_policy")
    optimization_summary = report.get("optimization_summary")
    if not isinstance(optimization_policy, dict):
        blockers.append("tz_completion_report_optimization_policy_invalid")
    if not isinstance(optimization_summary, dict):
        blockers.append("tz_completion_report_optimization_summary_invalid")
    elif optimization_summary.get("status") not in {"pass", "fail"}:
        blockers.append("tz_completion_report_optimization_status_invalid")
    declared_blockers = report.get("blockers")
    if not isinstance(declared_blockers, list) or any(
        not _nonempty_text(value) for value in declared_blockers
    ) or len(declared_blockers) != len(set(declared_blockers)):
        blockers.append("tz_completion_report_blockers_invalid")
    elif report.get("status") != ("fail" if declared_blockers else "pass"):
        blockers.append("tz_completion_report_status_mismatch")
    return sorted(set(blockers))


def validate_tz_completion_report(
    report: Any,
    final_text: str,
    *,
    writer_ready_semantic_pack: dict[str, Any] | None = None,
    final_semantic_reconciliation: dict[str, Any] | None = None,
    normalized_intake: dict[str, Any] | None = None,
    semantic_design: dict[str, Any] | None = None,
    semantic_coverage_report: dict[str, Any] | None = None,
    explicit_volume_requirements: Any = None,
    language: str = "ru",
) -> dict[str, Any]:
    """Validate structure, all bindings, inventory completeness and rebuild."""
    blockers = _report_structure_blockers(report)
    if not isinstance(final_text, str):
        blockers.append("tz_completion_validation_final_text_required")
    else:
        expected_content_hash = sha256_bytes(final_text.encode("utf-8"))
        if isinstance(report, dict) and report.get("final_content_sha256") != expected_content_hash:
            blockers.append("tz_completion_report_content_hash_mismatch")
        try:
            expected = build_tz_completion_report(
                final_text,
                writer_ready_semantic_pack=writer_ready_semantic_pack,
                final_semantic_reconciliation=final_semantic_reconciliation,
                normalized_intake=normalized_intake,
                semantic_design=semantic_design,
                semantic_coverage_report=semantic_coverage_report,
                explicit_volume_requirements=explicit_volume_requirements,
                language=language,
            )
        except (TypeError, ValueError) as exc:
            blockers.append(
                "tz_completion_report_rebuild_failed:" + str(exc).split(":", 1)[0]
            )
        else:
            if isinstance(report, dict):
                expected_ids = [row["item_id"] for row in expected["items"]]
                actual_rows = report.get("items")
                actual_ids = (
                    [str(row.get("item_id", "")) for row in actual_rows]
                    if isinstance(actual_rows, list)
                    and all(isinstance(row, dict) for row in actual_rows)
                    else []
                )
                if actual_ids != expected_ids:
                    blockers.append("tz_completion_report_inventory_mismatch")
                if report.get("actual_volume") != expected["actual_volume"]:
                    blockers.append("tz_completion_report_actual_volume_mismatch")
                if report.get("writer_ready_semantic_pack_sha256") != expected[
                    "writer_ready_semantic_pack_sha256"
                ]:
                    blockers.append("tz_completion_report_writer_pack_hash_mismatch")
                if report.get("final_semantic_reconciliation_sha256") != expected[
                    "final_semantic_reconciliation_sha256"
                ]:
                    blockers.append("tz_completion_report_reconciliation_hash_mismatch")
                if report.get("volume_requirements_sha256") != expected[
                    "volume_requirements_sha256"
                ]:
                    blockers.append("tz_completion_report_volume_requirements_hash_mismatch")
                if report != expected:
                    blockers.append("tz_completion_report_deterministic_rebuild_mismatch")
    result: dict[str, Any] = {
        "artifact_type": "tz_completion_report_validation",
        "status": "pass" if not blockers else "fail",
        "report_sha256": report.get("report_sha256") if isinstance(report, dict) else None,
        "blockers": sorted(set(blockers)),
    }
    result["validation_sha256"] = stable_hash(result)
    return result


def _markdown_escape(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).replace("|", "\\|").strip()


def _closure_label(row: dict[str, Any]) -> str:
    method = row.get("closure_method")
    labels = {
        "deterministic_lexical_hit": "Лемма найдена детерминированно",
        "deterministic_lexical_missing": "Лемма не найдена",
        "reduction_only_non_add_diagnostic": "Только рекомендация сократить; добавление не требуется",
        "semantic_reconciliation_with_lexical_support": "Смысл закрыт; есть лексическое совпадение",
        "semantic_reconciliation_with_verified_span": "Смысл закрыт; span ревьюера проверен",
        "semantic_reconciliation_without_verified_span": "COVERED без проверяемого span",
        "semantic_reconciliation_missing": "Смысл не закрыт",
        "semantic_reconciliation_rejected": "Отклонено reconciliation",
        "semantic_reconciliation_blocked": "Заблокировано reconciliation",
        "semantic_reconciliation_unresolved_semantic_review": "Нужно semantic review",
    }
    return labels.get(str(method), str(method or "Не подтверждено"))


def _where_label(row: dict[str, Any]) -> str:
    locations = row.get("locations") if isinstance(row.get("locations"), list) else []
    if locations:
        first = locations[0]
        section = first.get("section")
        base = f"§ {section}, абз. {first.get('paragraph')}" if section else f"абз. {first.get('paragraph')}"
        remaining = max(
            len(locations),
            int(row.get("lexical_evidence", {}).get("count") or 0),
        ) - 1
        return base + (f" +{remaining}" if remaining > 0 else "")
    targets = [str(value) for value in row.get("target_blocks", []) if str(value).strip()]
    review = row.get("semantic_review")
    reviewer = review.get("reviewer_run_id") if isinstance(review, dict) else None
    parts = ["нет подтверждённой позиции"]
    if targets:
        parts.append("цели: " + ", ".join(targets[:2]) + ("…" if len(targets) > 2 else ""))
    if reviewer:
        parts.append("reviewer: " + str(reviewer))
    return "; ".join(parts)


def render_tz_completion_report_markdown(report: dict[str, Any]) -> str:
    """Render the compact Russian handoff table (exactly one row per item)."""
    structure_blockers = _report_structure_blockers(report)
    if structure_blockers:
        raise ValueError(
            "tz_completion_report_markdown_invalid:" + ",".join(structure_blockers)
        )
    summary = report["summary"]
    lines = [
        "# Выполнение ТЗ",
        "",
        f"Статус: **{'выполнено' if report['status'] == 'pass' else 'есть блокеры'}**.",
        (
            f"Проверено требований: {summary['selected_item_count']}; "
            f"подтверждено: {summary['satisfied_item_count']}."
        ),
        (
            f"Объём: {report['actual_volume']['word_count']} слов, "
            f"{report['actual_volume']['character_count']} символов."
        ),
        "",
        "## SEO-охват без переспама",
        "",
        "### Охват",
        "",
        "| Группа | Покрыто | Требуется |",
        "|---|---:|---:|",
    ]
    for group in report["optimization_summary"].get("coverage_groups", []):
        lines.append(
            "| "
            + " | ".join((
                _markdown_escape(group["group"]),
                f"{group['covered_item_count']}/{group['item_count']}",
                str(group["required_covered_item_count"]),
            ))
            + " |"
        )
    lines.extend(["", "### Плотность", "", "| Группа | Закрыто | Требуется |", "|---|---:|---:|"])
    for group in report["optimization_summary"].get("density_groups", []):
        lines.append(
            "| "
            + " | ".join((
                _markdown_escape(group["group"]),
                f"{group['credited_occurrences']}/{group['recommended_occurrences']}",
                str(group["required_occurrence_count"]),
            ))
            + " |"
        )
    lines.extend([
        "",
        "| ID | Фраза/лемма | Как закрыто | Вхождения | Где |",
        "|---|---|---|---:|---|",
    ])
    for row in report["items"]:
        lines.append(
            "| "
            + " | ".join(
                (
                    _markdown_escape(row["item_id"]),
                    _markdown_escape(row["text"]),
                    _markdown_escape(_closure_label(row)),
                    str(row["lexical_evidence"]["count"]),
                    _markdown_escape(_where_label(row)),
                )
            )
            + " |"
        )
    if report["lemma_phrase_coverage"]:
        lines.extend([
            "",
            "### Леммы, уже закрытые одобренными фразами",
            "",
            "| Лемма | Фраза | Подтверждение |",
            "|---|---|---|",
        ])
        phrase_by_id = {row["item_id"]: row for row in report["items"]}
        for row in report["lemma_phrase_coverage"]:
            for closure in row["phrase_closures"]:
                phrase = phrase_by_id[closure["phrase_item_id"]]
                lines.append(
                    "| "
                    + " | ".join((
                        _markdown_escape(row["lemma_text"]),
                        _markdown_escape(phrase["text"]),
                        _markdown_escape(_where_label(phrase)),
                    ))
                    + " |"
                )
    if report["blockers"]:
        lines.extend(["", "Блокеры:"])
        lines.extend(f"- `{_markdown_escape(blocker)}`" for blocker in report["blockers"])
    return "\n".join(lines) + "\n"


__all__ = [
    "build_tz_completion_report",
    "render_tz_completion_report_markdown",
    "validate_tz_completion_report",
]

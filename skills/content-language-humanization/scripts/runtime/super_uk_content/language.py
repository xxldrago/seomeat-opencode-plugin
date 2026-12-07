from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from .paths import system_root as default_system_root
from .utils import read_static_data, sha256_bytes, stable_hash


LATIN_WORD_RE = re.compile(r"(?<![\w-])[A-Za-z][A-Za-z0-9.+_-]*(?![\w-])")
FENCED_CODE_RE = re.compile(r"```.*?```|~~~.*?~~~", re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
YAML_FRONTMATTER_RE = re.compile(r"\A---\s*\n.*?\n---\s*(?:\n|\Z)", re.DOTALL)
HTML_TAG_RE = re.compile(r"<[^>]+>")
MARKDOWN_DESTINATION_RE = re.compile(r"(?<=\]\()https?://[^)]+(?=\))", re.IGNORECASE)
URL_RE = re.compile(r"https?://[^\s)>]+", re.IGNORECASE)
ELIGIBLE_TEXT_RE = re.compile(r"[A-Za-zА-Яа-яЁёІіЇїЄє0-9]")
LEXICAL_TOKEN_RE = re.compile(r"[A-Za-zА-Яа-яЁёІіЇїЄє0-9]+")
SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[.!?])\s+")
POLICY_REGISTRY_FILE = "language-policies.yaml"
DEFAULT_RU_POLICY_ID = "ru-minimal-dash-quotes-v1"
DEFAULT_RU_PUNCTUATION_USAGE_MODE = "strict"
PUNCTUATION_USAGE_SELECTION_STATUSES = {
    "default_recommended",
    "explicit_user_choice",
}

QUOTE_STYLES = (
    ("guillemet_pair", "«", "»"),
    ("low_high_double_quote_pair", "„", "“"),
    ("curly_double_quote_pair", "“", "”"),
    ("straight_double_quote_pair", '"', '"'),
)
ALLOWED_EXCEPTION_REASONS = {
    "official_or_legal_name",
    "protected_exact_span",
    "verbatim_quote_required_by_brief",
    "dialogue_or_transcript_required_by_genre",
    "required_visible_source_title",
}


def _configured_phrase_hits(text: str, phrases: set[str] | list[str]) -> list[str]:
    hits: list[str] = []
    for phrase in phrases:
        value = str(phrase).strip()
        if value and re.search(rf"(?<!\w){re.escape(value)}(?!\w)", text, re.IGNORECASE):
            hits.append(value)
    return sorted(set(hits), key=str.casefold)


def load_language_policies(
    registry_root: str | Path | None = None,
) -> dict[str, Any]:
    root = (
        Path(registry_root)
        if registry_root is not None
        else default_system_root() / "registry"
    )
    payload = read_static_data(root / POLICY_REGISTRY_FILE)
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("language policy registry is invalid")
    if not isinstance(payload.get("policies"), dict):
        raise ValueError("language policy registry has no policies")
    return payload


def default_punctuation_usage(language: str = "ru") -> dict[str, str] | None:
    """Return the non-blocking punctuation preset for a language.

    The preset controls editorial use, not grammatical correctness.  Keeping
    it separate from ``typography_policy_id`` preserves the global owner for
    quote pairing, protected spans and the malformed-punctuation blocker.
    """

    normalized = str(language).lower().split("-")[0]
    if normalized != "ru":
        return None
    return {
        "mode": DEFAULT_RU_PUNCTUATION_USAGE_MODE,
        "selection_status": "default_recommended",
    }


def resolve_punctuation_usage(
    profile: dict[str, Any],
    registry_root: str | Path | None = None,
) -> dict[str, Any] | None:
    """Resolve one trusted strict/soft/free editorial punctuation preset."""

    language = str(profile.get("language", "ru")).lower().split("-")[0]
    registry = load_language_policies(registry_root)
    catalog = registry.get("punctuation_usage")
    if not isinstance(catalog, dict):
        raise ValueError("punctuation usage registry is invalid")
    default_by_language = catalog.get("default_by_language", {})
    default_mode = default_by_language.get(language)
    configured = profile.get("punctuation_usage")
    if configured is None:
        if not default_mode:
            return None
        configured = {
            "mode": default_mode,
            "selection_status": "default_recommended",
        }
    if not isinstance(configured, dict) or set(configured) != {
        "mode",
        "selection_status",
    }:
        raise ValueError("punctuation_usage must contain mode and selection_status")
    mode = str(configured.get("mode", "")).strip().lower()
    selection_status = str(configured.get("selection_status", "")).strip()
    if selection_status not in PUNCTUATION_USAGE_SELECTION_STATUSES:
        raise ValueError("punctuation_usage selection_status is invalid")
    if selection_status == "default_recommended" and mode != default_mode:
        raise ValueError("a non-default punctuation mode requires explicit user choice")
    modes = catalog.get("modes", {})
    definition = modes.get(mode) if isinstance(modes, dict) else None
    if not isinstance(definition, dict):
        raise ValueError(f"unknown punctuation usage mode: {mode}")
    languages = definition.get("languages", [])
    if language not in languages:
        raise ValueError(
            f"punctuation usage mode {mode} does not support language {language}"
        )
    instructions = definition.get("writer_instructions")
    if (
        not isinstance(instructions, list)
        or not instructions
        or any(not isinstance(item, str) or not item.strip() for item in instructions)
    ):
        raise ValueError(f"punctuation usage mode {mode} has invalid instructions")
    return {
        "mode": mode,
        "selection_status": selection_status,
        "definition": definition,
        "mode_sha256": stable_hash(definition),
    }


def punctuation_usage_editorial_rows(
    payload: Any,
    registry_root: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Compile trusted preset text for writer without accepting free-form rules."""

    if not isinstance(payload, dict):
        return []
    language = str(payload.get("language", "")).lower().split("-")[0]
    if not language and payload.get("policy_id") == DEFAULT_RU_POLICY_ID:
        language = "ru"
    if not language:
        return []
    configured = payload.get("punctuation_usage")
    if isinstance(configured, dict) and "definition" in configured:
        configured = {
            "mode": configured.get("mode"),
            "selection_status": configured.get("selection_status"),
        }
    profile: dict[str, Any] = {"language": language}
    if configured is not None:
        profile["punctuation_usage"] = configured
    resolved = resolve_punctuation_usage(profile, registry_root)
    if resolved is None:
        return []
    source = f"language:punctuation-usage:{resolved['mode']}"
    return [
        {
            "text": instruction,
            "source": source,
            "exact": False,
        }
        for instruction in resolved["definition"]["writer_instructions"]
    ]


def resolve_typography_policy(
    profile: dict[str, Any],
    registry_root: str | Path | None = None,
) -> dict[str, Any] | None:
    language = str(profile.get("language", "ru")).lower().split("-")[0]
    registry = load_language_policies(registry_root)
    default_by_language = registry.get("default_by_language", {})
    policy_id = profile.get("typography_policy_id") or default_by_language.get(language)
    if not policy_id:
        return None
    policy = registry["policies"].get(policy_id)
    if not isinstance(policy, dict):
        raise ValueError(f"unknown typography policy: {policy_id}")
    punctuation_usage = resolve_punctuation_usage(profile, registry_root)
    return {
        "language": language,
        "policy_id": str(policy_id),
        "policy": policy,
        "punctuation_usage": punctuation_usage,
        "registry_sha256": stable_hash(registry),
        "policy_sha256": stable_hash(policy),
    }


def validate_language_profile(
    profile: Any,
    registry_root: str | Path | None = None,
) -> list[str]:
    if not isinstance(profile, dict):
        return ["language_profile_object_required"]
    blockers: list[str] = []
    if profile.get("schema_version") != 1:
        blockers.append("language_profile_schema_version_invalid")
    version = profile.get("profile_version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        blockers.append("language_profile_version_invalid")
    language = str(profile.get("language", "")).lower().split("-")[0]
    if not language:
        blockers.append("language_profile_language_required")
    for field in (
        "approved_foreign_terms",
        "approved_brands",
        "unwanted_anglicisms",
        "calque_watchlist",
    ):
        value = profile.get(field)
        if not isinstance(value, list) or not all(
            isinstance(item, str) and item.strip() for item in value
        ):
            blockers.append(f"language_profile_field_invalid:{field}")
    if profile.get("agent_native_review_required") is not True:
        blockers.append("language_native_review_must_remain_required")
    if "register" in profile:
        blockers.append("language_register_has_style_profile_owner")
    try:
        resolve_punctuation_usage(profile, registry_root)
    except (FileNotFoundError, KeyError, TypeError, ValueError):
        blockers.append("language_punctuation_usage_invalid")
    try:
        resolved = resolve_typography_policy(profile, registry_root)
    except (FileNotFoundError, KeyError, TypeError, ValueError):
        resolved = None
        blockers.append("language_typography_policy_unresolvable")
    if language == "ru" and (
        not resolved or resolved.get("policy_id") != DEFAULT_RU_POLICY_ID
    ):
        blockers.append("language_ru_global_typography_policy_required")
    return sorted(set(blockers))


def _blank_matches(text: str, pattern: re.Pattern[str]) -> str:
    characters = list(text)
    for match in pattern.finditer(text):
        for index in range(match.start(), match.end()):
            if characters[index] != "\n":
                characters[index] = " "
    return "".join(characters)


def _authored_view(text: str) -> str:
    view = _blank_matches(text, YAML_FRONTMATTER_RE)
    view = _blank_matches(view, FENCED_CODE_RE)
    view = _blank_matches(view, INLINE_CODE_RE)
    view = _blank_matches(view, MARKDOWN_DESTINATION_RE)
    view = _blank_matches(view, HTML_TAG_RE)
    return _blank_matches(view, URL_RE)


def _eligible_units(view: str) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    offset = 0
    for line_index, raw_line in enumerate(view.splitlines(keepends=True), start=1):
        line = raw_line.rstrip("\r\n")
        content_start = 0
        marker = re.match(r"^\s*(?:#{1,6}\s+|[-*+]\s+|\d+[.)]\s+|>\s+)", line)
        if marker:
            content_start = marker.end()
        content = line[content_start:]
        segment_cursor = 0
        for segment in SENTENCE_BOUNDARY_RE.split(content):
            relative = content.find(segment, segment_cursor)
            if relative < 0:
                relative = segment_cursor
            segment_cursor = relative + len(segment)
            if (
                not ELIGIBLE_TEXT_RE.search(segment)
                or len(LEXICAL_TOKEN_RE.findall(segment)) < 3
            ):
                continue
            leading = len(segment) - len(segment.lstrip())
            trailing = len(segment.rstrip())
            start = offset + content_start + relative + leading
            end = offset + content_start + relative + trailing
            if start >= end:
                continue
            units.append({
                "unit_id": f"unit-{len(units) + 1:04d}",
                "line": line_index,
                "start": start,
                "end": end,
            })
        offset += len(raw_line)
    return units


def _unit_for_offset(units: list[dict[str, Any]], offset: int) -> str:
    for unit in units:
        if unit["start"] <= offset < unit["end"]:
            return str(unit["unit_id"])
    return "unassigned"


def _quote_occurrences(view: str) -> tuple[list[tuple[str, int, int]], list[str]]:
    occurrences: list[tuple[str, int, int]] = []
    blockers: list[str] = []
    consumed: set[int] = set()
    for occurrence_type, opener, closer in QUOTE_STYLES:
        if opener == closer:
            positions = [
                match.start()
                for match in re.finditer(re.escape(opener), view)
                if match.start() not in consumed
            ]
            if len(positions) % 2:
                blockers.append("typography_unpaired_quotes")
            for index in range(0, len(positions) - 1, 2):
                start, end = positions[index], positions[index + 1] + 1
                occurrences.append((occurrence_type, start, end))
                consumed.update({start, end - 1})
            continue
        stack: list[int] = []
        for index, character in enumerate(view):
            if index in consumed:
                continue
            if character == opener:
                stack.append(index)
            elif character == closer:
                if stack:
                    start = stack.pop()
                    occurrences.append((occurrence_type, start, index + 1))
                    consumed.update({start, index})
    quote_glyphs = {character for _, opener, closer in QUOTE_STYLES for character in (opener, closer)}
    leftovers = [
        index
        for index, character in enumerate(view)
        if character in quote_glyphs and index not in consumed
    ]
    if leftovers:
        blockers.append("typography_unpaired_quotes")
        occurrences.extend(
            ("unpaired_restricted_quote", index, index + 1)
            for index in leftovers
        )
    return occurrences, blockers


def _colon_opens_markdown_list(view: str, offset: int) -> bool:
    """Return true for a line-final colon that introduces a real list."""

    line_end = view.find("\n", offset)
    if line_end < 0 or view[offset + 1:line_end].strip():
        return False
    cursor = line_end + 1
    while cursor < len(view):
        next_end = view.find("\n", cursor)
        if next_end < 0:
            next_end = len(view)
        line = view[cursor:next_end]
        if line.strip():
            return bool(re.match(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)", line))
        cursor = next_end + 1
    return False


def _restricted_occurrences(
    original: str,
    view: str,
    units: list[dict[str, Any]],
    candidate_sha256: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    raw: list[tuple[str, int, int]] = []
    for match in re.finditer("—", view):
        raw.append(("em_dash", match.start(), match.end()))
    for match in re.finditer("–", view):
        start = match.start()
        previous = view[start - 1] if start else ""
        following = view[start + 1] if start + 1 < len(view) else ""
        if previous.isdigit() and following.isdigit():
            continue
        raw.append(("spaced_en_dash", match.start(), match.end()))
    for match in re.finditer(r"(?<=\S)[ \t]+-[ \t]+(?=\S)", view):
        dash = view.find("-", match.start(), match.end())
        raw.append(("spaced_hyphen_as_dash", dash, dash + 1))
    for match in re.finditer(":", view):
        start = match.start()
        previous = view[start - 1] if start else ""
        following = view[start + 1] if start + 1 < len(view) else ""
        if previous.isdigit() and following.isdigit():
            continue
        if _colon_opens_markdown_list(view, start):
            continue
        raw.append(("colon", start, start + 1))
    quote_occurrences, blockers = _quote_occurrences(view)
    raw.extend(quote_occurrences)
    raw.sort(key=lambda item: (item[1], item[2], item[0]))

    inventory: list[dict[str, Any]] = []
    for occurrence_type, start, end in raw:
        excerpt_start = max(0, start - 60)
        excerpt_end = min(len(original), end + 60)
        excerpt = original[excerpt_start:excerpt_end]
        unit_id = _unit_for_offset(units, start)
        unit = next(
            (item for item in units if item["unit_id"] == unit_id),
            None,
        )
        unit_text = (
            original[unit["start"]:unit["end"]]
            if unit is not None
            else ""
        )
        inventory.append({
            "occurrence_id": stable_hash({
                "candidate_sha256": candidate_sha256,
                "type": occurrence_type,
                "start_offset": start,
                "end_offset": end,
            }),
            "type": occurrence_type,
            "unit_id": unit_id,
            "unit_sha256": sha256_bytes(unit_text.encode("utf-8")),
            "start_offset": start,
            "end_offset": end,
            "excerpt_sha256": sha256_bytes(excerpt.encode("utf-8")),
            "protected": False,
            "protected_reason": None,
        })
    return inventory, blockers


def _validate_exception_review(
    review: Any,
    *,
    policy_id: str,
    candidate_sha256: str,
    inventory: list[dict[str, Any]],
    typography_report_sha256: str,
    budget_within_limit: bool,
) -> list[str]:
    if not inventory:
        return []
    if not isinstance(review, dict):
        return ["typography_exception_review_required"]
    blockers: list[str] = []
    if review.get("schema_version") != 1:
        blockers.append("typography_exception_review_schema_invalid")
    if review.get("artifact_type") != "typography_exception_review":
        blockers.append("typography_exception_review_artifact_type_invalid")
    if review.get("policy_id") != policy_id:
        blockers.append("typography_exception_review_policy_mismatch")
    if review.get("policy_version") != 1:
        blockers.append("typography_exception_review_policy_version_invalid")
    if review.get("candidate_sha256") != candidate_sha256:
        blockers.append("typography_exception_review_candidate_mismatch")
    if review.get("occurrence_inventory_sha256") != stable_hash(inventory):
        blockers.append("typography_exception_review_inventory_mismatch")
    if review.get("typography_report_sha256") != typography_report_sha256:
        blockers.append("typography_exception_review_report_mismatch")
    if review.get("independent") is not True:
        blockers.append("typography_exception_review_not_independent")
    if review.get("blind_first") is not True:
        blockers.append("typography_exception_review_not_blind_first")
    reviewer_run_id = str(review.get("reviewer_run_id", "")).strip()
    producer_run_id = str(review.get("producer_run_id", "")).strip()
    if not producer_run_id:
        blockers.append("typography_exception_producer_identity_invalid")
    if not reviewer_run_id or reviewer_run_id == producer_run_id:
        blockers.append("typography_exception_reviewer_identity_invalid")
    items = review.get("items")
    if not isinstance(items, list):
        items = []
        blockers.append("typography_exception_review_items_invalid")
    expected_ids = {item["occurrence_id"] for item in inventory}
    received_ids: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            blockers.append("typography_exception_review_item_invalid")
            continue
        occurrence_id = str(item.get("occurrence_id", ""))
        if occurrence_id in received_ids:
            blockers.append(f"typography_exception_review_duplicate:{occurrence_id}")
        received_ids.add(occurrence_id)
        if item.get("verdict") != "ESSENTIAL":
            blockers.append(f"typography_exception_not_essential:{occurrence_id}")
        if item.get("reason_code") not in ALLOWED_EXCEPTION_REASONS:
            blockers.append(f"typography_exception_reason_invalid:{occurrence_id}")
        if not isinstance(item.get("reviewer_note"), str) or not item[
            "reviewer_note"
        ].strip():
            blockers.append(f"typography_exception_note_required:{occurrence_id}")
        if item.get("protected_content_preserved") is not True:
            blockers.append(f"typography_exception_protected_content_unverified:{occurrence_id}")
    for missing in sorted(expected_ids - received_ids):
        blockers.append(f"typography_exception_unreviewed:{missing}")
    for unknown in sorted(received_ids - expected_ids):
        blockers.append(f"typography_exception_unknown:{unknown}")
    verdict_counts = {
        "ESSENTIAL": sum(
            isinstance(item, dict) and item.get("verdict") == "ESSENTIAL"
            for item in items
        ),
        "REWRITE": sum(
            isinstance(item, dict) and item.get("verdict") == "REWRITE"
            for item in items
        ),
        "USER_DECISION": sum(
            isinstance(item, dict) and item.get("verdict") == "USER_DECISION"
            for item in items
        ),
    }
    summary = review.get("summary")
    expected_summary = {
        "total": len(inventory),
        "essential": verdict_counts["ESSENTIAL"],
        "rewrite": verdict_counts["REWRITE"],
        "user_decision": verdict_counts["USER_DECISION"],
        "all_occurrences_reviewed": received_ids == expected_ids,
        "budget_within_limit": budget_within_limit,
        "no_rewriteable_occurrences": (
            verdict_counts["REWRITE"] == 0
            and verdict_counts["USER_DECISION"] == 0
        ),
    }
    if summary != expected_summary:
        blockers.append("typography_exception_review_summary_mismatch")
    if review.get("unresolved_blockers") not in ([], None):
        blockers.append("typography_exception_review_has_blockers")
    if review.get("final_status") != "PASS":
        blockers.append("typography_exception_review_not_passed")
    claimed_hash = review.get("review_sha256")
    unhashed = {key: value for key, value in review.items() if key != "review_sha256"}
    if not isinstance(claimed_hash, str) or claimed_hash != stable_hash(unhashed):
        blockers.append("typography_exception_review_hash_mismatch")
    return blockers


def typography_check(
    text: str,
    profile: dict[str, Any],
    exception_review: dict[str, Any] | None = None,
    registry_root: str | Path | None = None,
) -> dict[str, Any]:
    language = str(profile.get("language", "ru")).lower().split("-")[0]
    resolved = resolve_typography_policy(profile, registry_root)
    candidate_sha256 = sha256_bytes(text.encode("utf-8"))
    if resolved is None:
        return {
            "schema_version": 1,
            "status": "not_applicable",
            "language": language,
            "candidate_sha256": candidate_sha256,
            "blockers": [],
        }
    policy = resolved["policy"]
    punctuation_usage = resolved.get("punctuation_usage") or {}
    usage_definition = punctuation_usage.get("definition") or {}
    strict_gate = usage_definition.get("enforcement") == "hard_overuse_gate"
    acceptance = usage_definition.get("acceptance") or {}
    view = _authored_view(text)
    units = _eligible_units(view)
    inventory, blockers = _restricted_occurrences(
        text,
        view,
        units,
        candidate_sha256,
    )
    eligible_count = len(units)
    max_unit_ratio = (
        float(acceptance.get("maximum_restricted_unit_ratio", 1.0))
        if strict_gate
        else 1.0
    )
    max_construction_ratio = (
        float(acceptance.get("maximum_restricted_construction_ratio", 1.0))
        if strict_gate
        else 1.0
    )
    minimum_allowed_units = int(acceptance.get("minimum_allowed_units", 0))
    minimum_allowed_constructions = int(
        acceptance.get("minimum_allowed_constructions", 0)
    )
    allowed_unit_count = max(
        minimum_allowed_units,
        math.floor(eligible_count * max_unit_ratio),
    )
    allowed_count = max(
        minimum_allowed_constructions,
        math.floor(eligible_count * max_construction_ratio),
    )
    restricted_units = {
        item["unit_id"] for item in inventory if item["unit_id"] != "unassigned"
    }
    if strict_gate and len(inventory) > allowed_count:
        blockers.append("typography_strict_construction_overuse")
    ratio = len(restricted_units) / eligible_count if eligible_count else 0.0
    if strict_gate and len(restricted_units) > allowed_unit_count:
        blockers.append("typography_strict_unit_overuse")
    counts_by_type: dict[str, int] = {
        "em_dash": 0,
        "spaced_en_dash": 0,
        "spaced_hyphen_as_dash": 0,
        "colon": 0,
        "guillemet_pair": 0,
        "curly_double_quote_pair": 0,
        "low_high_double_quote_pair": 0,
        "straight_double_quote_pair": 0,
        "unpaired_restricted_quote": 0,
    }
    for item in inventory:
        counts_by_type[item["type"]] = counts_by_type.get(item["type"], 0) + 1
    core = {
        "schema_version": 1,
        "artifact_type": "typography_report",
        "policy_id": resolved["policy_id"],
        "policy_version": int(policy.get("policy_version", 1)),
        "policy_sha256": resolved["policy_sha256"],
        "policy_registry_sha256": resolved["registry_sha256"],
        "punctuation_usage": {
            "mode": resolved["punctuation_usage"]["mode"],
            "selection_status": resolved["punctuation_usage"][
                "selection_status"
            ],
            "mode_sha256": resolved["punctuation_usage"]["mode_sha256"],
            "enforcement": usage_definition.get("enforcement", "advisory_only"),
        } if resolved.get("punctuation_usage") else None,
        "language": language,
        "candidate_sha256": candidate_sha256,
        "content_format": "markdown",
        "eligible_unit_count": eligible_count,
        "allowed_exception_count": allowed_count,
        "restricted_unit_count": len(restricted_units),
        "restricted_construction_count": len(inventory),
        "restricted_unit_ratio": ratio,
        "counts_by_type": counts_by_type,
        "excluded_zone_counts": {},
        "occurrence_inventory": inventory,
        "occurrence_inventory_sha256": stable_hash(inventory),
        "budget": {
            "maximum_combined_share": max_unit_ratio,
            "maximum_construction_share": max_construction_ratio,
            "allowed_restricted_unit_count": allowed_unit_count,
            "rounding": "floor",
            "measured_unit_share": ratio,
            "construction_count_within_limit": len(inventory) <= allowed_count,
            "unit_share_within_limit": len(restricted_units) <= allowed_unit_count,
            "zero_target_achieved": not inventory,
        },
        "advisory": {
            "enforcement": (
                "strict_obvious_overuse_gate" if strict_gate else "editorial_advisory"
            ),
            "paired_occurrences_are_nonblocking": not strict_gate,
            "independent_exception_review_required": False,
            "numeric_style_target": max_unit_ratio if strict_gate else None,
            "human_review_focus": (
                "rebuild syntax in the affected sentences when a repeated punctuation pattern is obvious"
                if strict_gate
                else "obvious repetitive or ornamental overuse in context"
            ),
            "punctuation_usage_mode_is_nonblocking": not strict_gate,
            "repair_contract": (
                "Rebuild affected sentences while preserving facts, semantic terms, citations, protected spans and rhetorical intent; never pass by deleting or swapping punctuation glyphs."
                if strict_gate
                else "Repair only independently justified clarity or naturalness defects; never delete or swap punctuation mechanically."
            ),
        },
    }
    review_target_sha256 = stable_hash(core)
    all_blockers = sorted(set(blockers))
    status = "pass" if not all_blockers else "fail"
    report = {
        **core,
        "review_target_sha256": review_target_sha256,
        "status": status,
        "blockers": all_blockers,
    }
    report["report_sha256"] = stable_hash(report)
    return report


def deterministic_language_check(
    text: str,
    profile: dict[str, Any],
    exception_review: dict[str, Any] | None = None,
    registry_root: str | Path | None = None,
) -> dict[str, Any]:
    language = str(profile.get("language", "ru")).lower().split("-")[0]
    allowed = {
        str(value).lower()
        for value in profile.get("approved_foreign_terms", []) + profile.get("approved_brands", [])
    }
    unwanted = {str(value).lower() for value in profile.get("unwanted_anglicisms", [])}
    calques = [str(value) for value in profile.get("calque_watchlist", [])]
    latin_tokens = LATIN_WORD_RE.findall(text) if language in {"ru", "uk"} else []
    unexpected_latin = sorted({token for token in latin_tokens if token.lower() not in allowed})
    unwanted_hits = _configured_phrase_hits(text, unwanted)
    calque_hits = _configured_phrase_hits(text, calques)
    blockers: list[str] = []
    if unwanted_hits:
        blockers.append("unwanted_anglicisms")
    if calque_hits:
        blockers.append("configured_calques")
    typography = typography_check(
        text,
        profile,
        exception_review=exception_review,
        registry_root=registry_root,
    )
    blockers.extend(typography.get("blockers", []))
    return {
        "schema_version": 2,
        "language": language,
        "unexpected_latin_tokens": unexpected_latin,
        "unwanted_anglicism_hits": unwanted_hits,
        "calque_watchlist_hits": calque_hits,
        "typography_report": typography,
        "agent_native_review_required": bool(profile.get("agent_native_review_required", True)),
        "deterministic_status": "fail" if blockers else "pass_with_review",
        "blockers": sorted(set(blockers)),
        "note": "Code checks configured dictionaries and malformed punctuation. Strict mode also blocks only obvious repeated dash, colon or quote patterns and requires syntactic rebuilding; soft and free remain editorial guidance. A native-language agent judges naturalness without fitting prose to a target.",
    }

from __future__ import annotations

import itertools
import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

from .morphology import MorphologyEngine
from .semantic_redundancy import BLOCKING_CLASSIFICATIONS, CLASSIFICATIONS, segment_markdown
from .utils import atomic_write_text, read_data, sha256_bytes, stable_hash


HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)
HEADING_WITH_LEVEL_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)
TITLE_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
MONEY_VALUE_RE = re.compile(
    r"(?iu)(?:\b(?:от\s+)?\d[\d\s]*(?:[.,]\d+)?\s*(?:₽|руб(?:\.|лей)?|тыс\.?\s*руб|млн\s*руб)\b)"
)
BUSINESS_SIGNAL_RE = re.compile(
    r"(?iu)\b(?:бренд|цена|стоимость|срок|гаранти(?:я|и|ю)|cta|заявк(?:а|у|и)|заказ(?:ать)?)\b"
)
ITEM_STRUCTURE_FIELDS = {"blocks", "block_types", "structure", "page_structure"}
SERIES_PLAN_QUERY_OVERLAP_LIMIT = 0.70


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left and not right:
        return 0.0
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _ngrams(tokens: list[str], size: int = 3) -> set[str]:
    if len(tokens) < size:
        return {" ".join(tokens)} if tokens else set()
    return {" ".join(tokens[index : index + size]) for index in range(len(tokens) - size + 1)}


def _first_paragraph(text: str) -> str:
    without_title = TITLE_RE.sub("", text, count=1)
    for part in re.split(r"\n\s*\n", without_title):
        cleaned = part.strip()
        if cleaned and not cleaned.startswith("#"):
            return cleaned
    return ""


def _last_paragraph(text: str) -> str:
    parts = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip() and not part.lstrip().startswith("#")]
    return parts[-1] if parts else ""


def _surface(text: str, engine: MorphologyEngine) -> dict[str, Any]:
    title_match = TITLE_RE.search(text)
    title = title_match.group(1).strip() if title_match else ""
    heading_records = [
        {"level": len(marker), "heading": heading.strip()}
        for marker, heading in HEADING_WITH_LEVEL_RE.findall(text)
        if len(marker) > 1
    ]
    headings = [record["heading"] for record in heading_records]
    full_tokens = engine.tokens(text, remove_stopwords=True)
    return {
        "title": title,
        "title_tokens": set(engine.tokens(title, remove_stopwords=True)),
        "intro": _first_paragraph(text),
        "intro_ngrams": _ngrams(engine.tokens(_first_paragraph(text), remove_stopwords=True)),
        "headings": headings,
        "heading_records": heading_records,
        "heading_levels": [record["level"] for record in heading_records],
        "heading_tokens": set(engine.tokens(" ".join(headings), remove_stopwords=True)),
        "architecture_phrases": [title, *headings],
        "cta": _last_paragraph(text),
        "cta_ngrams": _ngrams(engine.tokens(_last_paragraph(text), remove_stopwords=True)),
        "full_ngrams": _ngrams(full_tokens),
    }


def _normalized_text(value: Any, engine: MorphologyEngine) -> str:
    return " ".join(engine.tokens(str(value), remove_stopwords=False))


def _requested_shared_headings(series_pack: dict[str, Any]) -> bool:
    policy = series_pack.get("reuse_policy")
    return (isinstance(policy, dict) and policy.get("headings") == "shared_by_request"
            and isinstance(policy.get("heading_request_ref"), str)
            and bool(policy["heading_request_ref"].strip()))


def _shared_structure_payload(series_pack: dict[str, Any]) -> dict[str, Any]:
    structure = series_pack.get("shared_structure")
    if not isinstance(structure, dict):
        structure = {}
    return {
        "structure_id": structure.get("structure_id"),
        "version": structure.get("version"),
        "blocks": structure.get("blocks"),
    }


def shared_structure_sha256(series_pack: dict[str, Any]) -> str:
    """Hash the one canonical block sequence used by every page in a series."""

    return stable_hash(_shared_structure_payload(series_pack))


def _structure_approval_payload(series_pack: dict[str, Any]) -> dict[str, Any]:
    items = [item for item in series_pack.get("items", []) if isinstance(item, dict)]
    blocks = series_pack.get("shared_structure", {}).get("blocks", [])
    return {
        "series_intent": series_pack.get("series_intent"),
        "series_promise": series_pack.get("series_promise"),
        "series_cta": series_pack.get("series_cta"),
        "item_intent": [
            {
                "id": item.get("id"),
                "intent": item.get("intent"),
                "reader_job": item.get("reader_job"),
                "angle": item.get("angle"),
            }
            for item in items
        ],
        "item_promise": [
            {"id": item.get("id"), "promise": item.get("promise")}
            for item in items
        ],
        "item_cta": [
            {"id": item.get("id"), "cta": item.get("cta")}
            for item in items
        ],
        "major_structure": [
            {
                "block_id": block.get("block_id"),
                "block_type": block.get("block_type"),
                "level": block.get("level"),
            }
            for block in blocks
            if isinstance(block, dict)
        ],
    }


def shared_structure_approval_sha256(series_pack: dict[str, Any]) -> str:
    """Hash only changes that require explicit structure reapproval."""

    return stable_hash(_structure_approval_payload(series_pack))


def diff_series_structure(previous: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    previous_payload = _structure_approval_payload(previous)
    current_payload = _structure_approval_payload(current)
    reasons: list[str] = []
    for field, reason in (
        ("series_intent", "intent_changed"),
        ("item_intent", "intent_changed"),
        ("series_promise", "promise_changed"),
        ("item_promise", "promise_changed"),
        ("series_cta", "cta_changed"),
        ("item_cta", "cta_changed"),
        ("major_structure", "major_structure_changed"),
    ):
        if previous_payload.get(field) != current_payload.get(field):
            reasons.append(reason)
    full_changed = shared_structure_sha256(previous) != shared_structure_sha256(current)
    return {
        "schema_version": 1,
        "artifact_type": "series_structure_diff",
        "previous_structure_sha256": shared_structure_sha256(previous),
        "current_structure_sha256": shared_structure_sha256(current),
        "previous_approval_sha256": shared_structure_approval_sha256(previous),
        "current_approval_sha256": shared_structure_approval_sha256(current),
        "human_structure_changed": full_changed,
        "reapproval_required": bool(reasons),
        "reapproval_reasons": sorted(set(reasons)),
        "editorial_only_change": full_changed and not reasons,
    }


def _series_structure_blockers(series_pack: dict[str, Any]) -> list[str]:
    blockers: list[str] = []
    structure = series_pack.get("shared_structure")
    if not isinstance(structure, dict):
        return ["shared_structure_required"]
    if not isinstance(structure.get("structure_id"), str) or not structure.get(
        "structure_id", ""
    ).strip():
        blockers.append("shared_structure_id_invalid")
    version = structure.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        blockers.append("shared_structure_version_invalid")
    blocks = structure.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        blockers.append("shared_structure_blocks_required")
        blocks = []
    block_ids: list[str] = []
    for position, block in enumerate(blocks, start=1):
        if not isinstance(block, dict):
            blockers.append(f"shared_structure_block_invalid:{position}")
            continue
        block_id = block.get("block_id")
        if not isinstance(block_id, str) or not block_id.strip():
            blockers.append(f"shared_structure_block_id_invalid:{position}")
            continue
        block_ids.append(block_id)
        for field in ("block_type", "purpose"):
            if not isinstance(block.get(field), str) or not block.get(field, "").strip():
                blockers.append(f"shared_structure_block_field_invalid:{block_id}:{field}")
        level = block.get("level")
        if isinstance(level, bool) or not isinstance(level, int) or level < 2 or level > 6:
            blockers.append(f"shared_structure_block_level_invalid:{block_id}")
    if len(block_ids) != len(set(block_ids)):
        blockers.append("shared_structure_duplicate_block_ids")

    current_sha256 = shared_structure_sha256(series_pack)
    approved_sha256 = series_pack.get("approved_structure_sha256")
    if not isinstance(approved_sha256, str) or not SHA256_RE.fullmatch(approved_sha256):
        blockers.append("approved_structure_sha256_required")
    elif approved_sha256 != current_sha256:
        if "approved_structure_approval_sha256" not in series_pack:
            blockers.append("shared_structure_changed_after_approval")
    approved_basis_sha256 = series_pack.get("approved_structure_approval_sha256")
    if approved_basis_sha256 is not None:
        if not isinstance(approved_basis_sha256, str) or not SHA256_RE.fullmatch(approved_basis_sha256):
            blockers.append("approved_structure_approval_sha256_invalid")
        elif approved_basis_sha256 != shared_structure_approval_sha256(series_pack):
            blockers.append("series_structure_reapproval_required")

    engine = MorphologyEngine(str(series_pack.get("language", "ru")))
    seen_titles: dict[str, str] = {}
    headings_by_block: dict[str, dict[str, str]] = {block_id: {} for block_id in block_ids}
    for position, item in enumerate(series_pack.get("items", []), start=1):
        if not isinstance(item, dict):
            continue
        item_id = str(item.get("id") or f"position-{position}")
        forbidden = sorted(ITEM_STRUCTURE_FIELDS & set(item))
        if forbidden:
            blockers.append(f"item_specific_structure_forbidden:{item_id}:{','.join(forbidden)}")
        title = item.get("title")
        if not isinstance(title, str) or not title.strip():
            blockers.append(f"series_item_title_required:{item_id}")
        else:
            normalized_title = _normalized_text(title, engine)
            prior = seen_titles.get(normalized_title)
            if prior:
                blockers.append(f"duplicate_series_title:{prior}:{item_id}")
            else:
                seen_titles[normalized_title] = item_id
        heading_plan = item.get("heading_plan")
        if not isinstance(heading_plan, list):
            blockers.append(f"heading_plan_required:{item_id}")
            continue
        planned_ids: list[str] = []
        for heading_position, heading in enumerate(heading_plan, start=1):
            if not isinstance(heading, dict):
                blockers.append(f"heading_plan_item_invalid:{item_id}:{heading_position}")
                continue
            block_id = heading.get("block_id")
            wording = heading.get("heading")
            if not isinstance(block_id, str) or not block_id.strip():
                blockers.append(f"heading_plan_block_id_invalid:{item_id}:{heading_position}")
                continue
            planned_ids.append(block_id)
            if not isinstance(wording, str) or not wording.strip():
                blockers.append(f"heading_plan_wording_invalid:{item_id}:{block_id}")
                continue
            normalized_heading = _normalized_text(wording, engine)
            prior = headings_by_block.setdefault(block_id, {}).get(normalized_heading)
            if prior and not _requested_shared_headings(series_pack):
                blockers.append(f"duplicate_heading_wording:{block_id}:{prior}:{item_id}")
            else:
                headings_by_block[block_id][normalized_heading] = item_id
        if planned_ids != block_ids:
            blockers.append(f"heading_plan_not_bound_to_shared_structure:{item_id}")
    return sorted(set(blockers))


def verify_series_structure(series_pack: dict[str, Any]) -> dict[str, Any]:
    """First of exactly two series redundancy checks: the shared blueprint."""

    blockers = _series_structure_blockers(series_pack)
    result = {
        "schema_version": 1,
        "artifact_type": "series_structure_report",
        "series_id": series_pack.get("series_id"),
        "structure_sha256": shared_structure_sha256(series_pack),
        "approved_structure_sha256": series_pack.get("approved_structure_sha256"),
        "structure_approval_sha256": shared_structure_approval_sha256(series_pack),
        "approved_structure_approval_sha256": series_pack.get("approved_structure_approval_sha256"),
        "shared_block_count": len(series_pack.get("shared_structure", {}).get("blocks", []))
        if isinstance(series_pack.get("shared_structure"), dict)
        else 0,
        "item_count": len(series_pack.get("items", []))
        if isinstance(series_pack.get("items"), list)
        else 0,
        "same_block_types_and_order_expected": True,
        "item_specific_structure_forbidden": True,
        "fact_core_review": {
            "checked_once": True,
            "fact_count": len(series_pack.get("fact_core", []))
            if isinstance(series_pack.get("fact_core"), list)
            else 0,
            "fact_core_sha256": stable_hash(series_pack.get("fact_core", [])),
            "excluded_from_cross_page_duplicate_scoring": True,
        },
        "report_ordinal": 1,
        "report_scope": "shared_series",
        "blockers": blockers,
        "status": "pass" if not blockers else "fail",
    }
    result["report_sha256"] = stable_hash(result)
    return result


def _item_has_business_signals(item: dict[str, Any]) -> bool:
    if item.get("brand_specific") is True:
        return True
    for field in ("brand", "price", "term", "deadline", "guarantee", "cta", "offer"):
        if item.get(field) not in (None, "", [], {}):
            return True
    searchable = " ".join(str(item.get(field, "")) for field in ("title", "intent", "reader_job", "angle"))
    return bool(BUSINESS_SIGNAL_RE.search(searchable) or MONEY_VALUE_RE.search(searchable))


def _business_claim_blockers(series_pack: dict[str, Any], known_ids: set[str]) -> list[str]:
    blockers: list[str] = []
    claims = series_pack.get("business_claims", [])
    if not isinstance(claims, list):
        return ["series_business_claims_invalid"]
    seen_claim_ids: set[str] = set()
    for position, claim in enumerate(claims, start=1):
        if not isinstance(claim, dict):
            blockers.append(f"series_business_claim_invalid:{position}")
            continue
        claim_id = claim.get("claim_id")
        if not isinstance(claim_id, str) or not claim_id.strip():
            blockers.append(f"series_business_claim_id_invalid:{position}")
            continue
        if claim_id in seen_claim_ids:
            blockers.append(f"series_business_claim_id_duplicate:{claim_id}")
        seen_claim_ids.add(claim_id)
        if claim.get("claim_type") not in {"brand", "price", "term", "guarantee", "cta", "other"}:
            blockers.append(f"series_business_claim_type_invalid:{claim_id}")
        if not isinstance(claim.get("value"), str) or not claim.get("value", "").strip():
            blockers.append(f"series_business_claim_value_invalid:{claim_id}")
        evidence_refs = claim.get("evidence_refs")
        if not isinstance(evidence_refs, list) or not evidence_refs or any(
            not isinstance(value, str) or not value.strip() for value in evidence_refs
        ):
            blockers.append(f"series_business_claim_evidence_required:{claim_id}")
        scope = claim.get("scope")
        if scope == "items":
            applies_to = claim.get("applies_to_item_ids")
            if not isinstance(applies_to, list) or not applies_to or any(value not in known_ids for value in applies_to):
                blockers.append(f"series_business_claim_item_scope_invalid:{claim_id}")
        elif scope == "series":
            scope_ref = claim.get("series_wide_scope_evidence_ref")
            if not isinstance(scope_ref, str) or not scope_ref.strip():
                blockers.append(f"series_wide_business_claim_scope_evidence_required:{claim_id}")
        else:
            blockers.append(f"series_business_claim_scope_invalid:{claim_id}")
    for index, fact in enumerate(series_pack.get("fact_core", []), start=1):
        if isinstance(fact, str) and MONEY_VALUE_RE.search(fact):
            blockers.append(f"unscoped_price_in_fact_core:{index}")
    return sorted(set(blockers))


def normalize_series_item_request(series_pack: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    """Build a series-member request with shared-report ownership and resolved create/update intent."""

    request = dict(item.get("request") or {})
    for field in (
        "id", "topic", "language", "audience", "intent", "target_url",
        "proposed_target_url", "target_url_evidence", "target_state_evidence",
        "target_state",
        "current_content", "current_content_snapshot_ref", "brand_specific",
    ):
        if field in item and field not in request:
            request[field] = item[field]
    request.setdefault("id", item.get("id"))
    request.setdefault("topic", item.get("title") or item.get("reader_job"))
    page_family = item.get("page_type")
    if page_family not in {"article", "commercial", "rating"}:
        page_family = "article"
    request.setdefault("family", "commercial" if series_pack.get("series_type") == "commercial" else page_family)
    target_state = item.get("target_state", "unknown")
    if item.get("target_url") and not isinstance(
        item.get("target_url_evidence"), dict
    ):
        raise ValueError(
            f"series item target_url provenance is missing for {item.get('id')}"
        )
    if target_state == "new":
        if item.get("target_url"):
            raise ValueError(
                f"new series item must use proposed_target_url for {item.get('id')}"
            )
        if not isinstance(item.get("target_state_evidence"), dict):
            raise ValueError(
                f"new series item confirmation is missing for {item.get('id')}"
            )
    snapshot_ref = item.get("current_content_snapshot_ref") or request.get("current_content_snapshot_ref")
    current_content = item.get("current_content") or request.get("current_content")
    if target_state == "existing" or snapshot_ref or current_content:
        operation = "update"
        operation_basis = "existing_target_state" if target_state == "existing" else "current_content_snapshot"
    elif target_state == "new":
        operation = "create"
        operation_basis = "confirmed_new_target_state"
    else:
        explicit_operation = request.get("operation", item.get("operation"))
        if explicit_operation not in {"create", "update"}:
            raise ValueError(
                f"series item operation is unresolved for {item.get('id')}: "
                "set target_state, provide a current snapshot, or declare create/update"
            )
        operation = explicit_operation
        operation_basis = "explicit_operation_for_unknown_target_state"
    request["operation"] = operation
    request["operation_resolution"] = {
        "target_state": target_state,
        "basis": operation_basis,
        "current_content_snapshot_ref": snapshot_ref,
    }
    claims = [
        claim for claim in series_pack.get("business_claims", [])
        if isinstance(claim, dict) and (
            claim.get("scope") == "series" or item.get("id") in claim.get("applies_to_item_ids", [])
        )
    ]
    request["business_claims_required"] = series_pack.get("series_type") == "commercial" and _item_has_business_signals(item)
    request["resolved_business_claims"] = claims
    structure_sha256 = shared_structure_sha256(series_pack)
    request["series_member"] = True
    request["series_id"] = series_pack.get("series_id")
    request["series_redundancy"] = {
        "scope": "shared_series",
        "owner": "series_coordinator",
        "local_report_count": 0,
        "shared_report_count": 2,
        "structure_report_ref": f"series/{series_pack.get('series_id')}/reports/01-structure.json",
        "structure_sha256": structure_sha256,
        "structure_approval_sha256": shared_structure_approval_sha256(series_pack),
        "final_portfolio_report_ref": f"series/{series_pack.get('series_id')}/reports/02-final-portfolio.json",
    }
    request["series_structure"] = {
        "series_id": series_pack.get("series_id"),
        "structure_sha256": structure_sha256,
        "structure_approval_sha256": shared_structure_approval_sha256(series_pack),
        "blocks": series_pack.get("shared_structure", {}).get("blocks", []),
        "heading_plan": item.get("heading_plan", []),
    }
    return request


def _without_common_fact_core(text: str, fact_core: Any) -> str:
    """Remove allowed exact common facts before cross-page duplicate scoring."""

    cleaned = text
    if not isinstance(fact_core, list):
        return cleaned
    for fact in sorted(
        (value.strip() for value in fact_core if isinstance(value, str) and value.strip()),
        key=len,
        reverse=True,
    ):
        cleaned = re.sub(re.escape(fact), " ", cleaned, flags=re.IGNORECASE)
    return cleaned


def _phrase_tokens(value: Any, engine: MorphologyEngine) -> set[str]:
    return set(engine.tokens(str(value), remove_stopwords=True))


def _max_phrase_overlap(
    scopes: list[Any],
    signals: list[Any],
    engine: MorphologyEngine,
    limit: float,
) -> tuple[float, list[dict[str, Any]]]:
    maximum = 0.0
    collisions: list[dict[str, Any]] = []
    for scope in scopes:
        scope_tokens = _phrase_tokens(scope, engine)
        for signal in signals:
            score = _jaccard(scope_tokens, _phrase_tokens(signal, engine))
            maximum = max(maximum, score)
            if score > limit:
                collisions.append({
                    "scope": str(scope),
                    "signal": str(signal),
                    "score": round(score, 4),
                })
    return maximum, collisions


def validate_series_pack(series_pack: dict[str, Any]) -> list[str]:
    blockers: list[str] = []
    if not isinstance(series_pack.get("series_id"), str) or not series_pack.get("series_id", "").strip():
        blockers.append("series_id_invalid")
    if series_pack.get("series_type") not in {"thematic", "commercial", "portfolio"}:
        blockers.append("series_type_invalid")
    items = series_pack.get("items", [])
    if not isinstance(items, list) or len(items) < 2:
        blockers.append("series_requires_at_least_two_items")
        items = items if isinstance(items, list) else []
    ids = [item.get("id") for item in items if isinstance(item, dict)]
    urls = [item.get("target_url") for item in items if isinstance(item, dict) and item.get("target_url")]
    proposed_urls = [
        item.get("proposed_target_url")
        for item in items
        if isinstance(item, dict) and item.get("proposed_target_url")
    ]
    string_ids = [value for value in ids if isinstance(value, str)]
    string_urls = [value for value in urls if isinstance(value, str)]
    if len(string_ids) != len(set(string_ids)):
        blockers.append("duplicate_series_item_id")
    if len(string_urls) != len(set(string_urls)):
        blockers.append("duplicate_target_url")
    string_proposed_urls = [
        value for value in proposed_urls if isinstance(value, str)
    ]
    if len(string_proposed_urls) != len(set(string_proposed_urls)):
        blockers.append("duplicate_proposed_target_url")
    required = {
        "id", "page_type", "title", "intent", "reader_job", "query_cluster",
        "semantic_owners", "angle", "heading_plan",
    }
    for position, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            blockers.append(f"series_item_not_object:{position}")
            continue
        item_id = item.get("id") or f"position-{position}"
        missing = sorted(required - set(item))
        if missing:
            blockers.append(f"missing_fields:{item_id}:{','.join(missing)}")
        for field in ("id", "page_type", "title", "intent", "reader_job", "angle"):
            if field in item and (not isinstance(item[field], str) or not item[field].strip()):
                blockers.append(f"invalid_field:{item_id}:{field}")
        for field in ("query_cluster", "semantic_owners"):
            value = item.get(field)
            if not isinstance(value, list) or not value or any(not isinstance(entry, str) or not entry.strip() for entry in value):
                blockers.append(f"invalid_field:{item_id}:{field}")
        excluded = item.get("excluded_sibling_scopes", [])
        if not isinstance(excluded, list) or any(not isinstance(entry, str) or not entry.strip() for entry in excluded):
            blockers.append(f"invalid_field:{item_id}:excluded_sibling_scopes")
        owner = item.get("canonical_owner")
        if owner is not None and (not isinstance(owner, str) or not owner.strip()):
            blockers.append(f"invalid_field:{item_id}:canonical_owner")
        for field in ("target_url", "proposed_target_url", "producer_run_id"):
            value = item.get(field)
            if value is not None and (not isinstance(value, str) or not value.strip()):
                blockers.append(f"invalid_field:{item_id}:{field}")
        for field in ("target_url_evidence", "target_state_evidence"):
            evidence = item.get(field)
            if evidence is None:
                continue
            if not isinstance(evidence, dict):
                blockers.append(f"invalid_field:{item_id}:{field}")
                continue
            if evidence.get("source") not in {"user", "project_pack", "source_file"}:
                blockers.append(f"invalid_field:{item_id}:{field}:source")
            if not isinstance(evidence.get("ref"), str) or not evidence.get("ref", "").strip():
                blockers.append(f"invalid_field:{item_id}:{field}:ref")
        target_state = item.get("target_state", "unknown")
        if target_state not in {"new", "existing", "unknown"}:
            blockers.append(f"invalid_field:{item_id}:target_state")
        snapshot_ref = item.get("current_content_snapshot_ref")
        if snapshot_ref is not None and (not isinstance(snapshot_ref, str) or not snapshot_ref.strip()):
            blockers.append(f"invalid_field:{item_id}:current_content_snapshot_ref")
        if target_state == "existing" and not (snapshot_ref or item.get("current_content") or item.get("target_url")):
            blockers.append(f"existing_target_evidence_missing:{item_id}")
        if item.get("target_url") and not isinstance(item.get("target_url_evidence"), dict):
            blockers.append(f"target_url_provenance_missing:{item_id}")
        if target_state == "new":
            if item.get("target_url"):
                blockers.append(f"new_target_uses_target_url_instead_of_proposal:{item_id}")
            if not isinstance(item.get("target_state_evidence"), dict):
                blockers.append(f"new_target_confirmation_missing:{item_id}")
    known_ids = {value for value in ids if isinstance(value, str) and value}
    for item in items:
        if not isinstance(item, dict):
            continue
        owner = item.get("canonical_owner")
        if owner and owner not in known_ids:
            blockers.append(f"canonical_owner_unknown:{item.get('id')}:{owner}")
    canonical_owners = series_pack.get("canonical_owners", {})
    if not isinstance(canonical_owners, dict):
        blockers.append("canonical_owners_invalid")
    else:
        for scope, owner in canonical_owners.items():
            if not isinstance(scope, str) or not scope.strip() or not isinstance(owner, str) or owner not in known_ids:
                blockers.append(f"canonical_owner_registry_invalid:{scope}:{owner}")
    fact_core = series_pack.get("fact_core")
    if not isinstance(fact_core, list) or not fact_core or any(not isinstance(value, str) or not value.strip() for value in fact_core):
        blockers.append("fact_core_missing")
    reuse_policy = series_pack.get("reuse_policy")
    if not isinstance(reuse_policy, dict) or not reuse_policy:
        blockers.append("reuse_policy_missing")
    else:
        expected_reuse = {
            "structure": "shared_required",
            "block_types": "shared_required",
            "wording": "unique_per_item",
            "headings": "unique_per_item",
        }
        for field, expected in expected_reuse.items():
            if field == "headings" and _requested_shared_headings(series_pack):
                continue
            if reuse_policy.get(field) != expected:
                blockers.append(f"reuse_policy_invalid:{field}:{expected}")
    blockers.extend(_series_structure_blockers(series_pack))
    query_engine = MorphologyEngine(str(series_pack.get("language") or "ru"))
    for left, right in itertools.combinations(
        [item for item in items if isinstance(item, dict)], 2
    ):
        left_id = str(left.get("id", "left"))
        right_id = str(right.get("id", "right"))
        normalize = lambda value: " ".join(str(value).lower().split())
        same_job = normalize(left.get("reader_job")) == normalize(
            right.get("reader_job")
        )
        same_angle = normalize(left.get("angle")) == normalize(
            right.get("angle")
        )
        left_queries = sorted(normalize(value) for value in left.get("query_cluster", []))
        right_queries = sorted(normalize(value) for value in right.get("query_cluster", []))
        left_query_tokens = set(
            query_engine.tokens(" ".join(left_queries), remove_stopwords=True)
        )
        right_query_tokens = set(
            query_engine.tokens(" ".join(right_queries), remove_stopwords=True)
        )
        query_overlap = _jaccard(left_query_tokens, right_query_tokens)
        if query_overlap > SERIES_PLAN_QUERY_OVERLAP_LIMIT:
            blockers.append(f"query_cluster_collision:{left_id}:{right_id}")
        if same_job and same_angle and left_queries == right_queries:
            blockers.append(
                f"insufficient_item_differentiation:{left_id}:{right_id}"
            )
    blockers.extend(_business_claim_blockers(series_pack, known_ids))
    if any(field in series_pack for field in ("status", "final_status", "completed")):
        blockers.append("declared_final_series_status_forbidden")
    return sorted(set(blockers))


def _series_pair_id(scope: str, left_id: str, right_id: str) -> str:
    left, right = sorted((left_id, right_id))
    pair_digest = sha256_bytes(f"{left}\0{right}".encode("utf-8"))
    return f"{scope}-pair-{pair_digest[:20]}"


def _within_page_h2_inventory(
    contents: dict[str, str], engine: MorphologyEngine
) -> tuple[list[dict[str, Any]], list[str]]:
    """Enumerate every unordered H2-section pair inside every completed page."""

    pairs: list[dict[str, Any]] = []
    blockers: list[str] = []
    for item_id in sorted(contents):
        try:
            units = [unit for unit in segment_markdown(contents[item_id]) if unit.get("kind") == "h2_section"]
        except ValueError as exc:
            blockers.append(f"within_page_h2_inventory_invalid:{item_id}:{exc}")
            continue
        if len(units) < 2:
            blockers.append(f"within_page_h2_pair_scope_too_small:{item_id}")
        for left, right in itertools.combinations(units, 2):
            left_id = f"{item_id}:{left['unit_id']}"
            right_id = f"{item_id}:{right['unit_id']}"
            pairs.append({
                "pair_id": _series_pair_id("within", left_id, right_id),
                "page_id": item_id,
                "left_id": left_id,
                "right_id": right_id,
                "left_heading": left.get("heading"),
                "right_heading": right.get("heading"),
                "left_position": left.get("position"),
                "right_position": right.get("position"),
                "left_text_sha256": left.get("text_sha256"),
                "right_text_sha256": right.get("text_sha256"),
                "exact_normalized_match": _normalized_text(str(left.get("text", "")), engine)
                == _normalized_text(str(right.get("text", "")), engine),
            })
    return pairs, blockers


def _validate_pair_judgments(
    rows: Any,
    expected_pairs: list[dict[str, Any]],
    scope: str,
) -> tuple[list[str], list[dict[str, Any]]]:
    blockers: list[str] = []
    if not isinstance(rows, list):
        return [f"independent_review_{scope}_judgments_required"], []
    expected = {str(pair["pair_id"]): pair for pair in expected_pairs}
    seen: set[str] = set()
    normalized: list[dict[str, Any]] = []
    seen_notes: dict[str, str] = {}
    generic_notes = {
        "keep", "ok", "pass", "distinct", "все остальное keep", "всё остальное keep",
        "без проблем", "нет проблем", "не повторяется", "no issue", "no issues",
    }
    for position, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            blockers.append(f"independent_review_{scope}_judgment_invalid:{position}")
            continue
        pair_id = row.get("pair_id")
        if pair_id not in expected:
            blockers.append(f"independent_review_{scope}_pair_unknown:{pair_id}")
            continue
        if pair_id in seen:
            blockers.append(f"independent_review_{scope}_pair_duplicate:{pair_id}")
        seen.add(str(pair_id))
        expected_pair = expected[str(pair_id)]
        if {row.get("left_id"), row.get("right_id")} != {
            expected_pair.get("left_id"), expected_pair.get("right_id")
        }:
            blockers.append(f"independent_review_{scope}_pair_binding_mismatch:{pair_id}")
        classification = row.get("classification")
        if classification not in CLASSIFICATIONS:
            blockers.append(f"independent_review_{scope}_classification_invalid:{pair_id}")
        rationale = row.get("pair_specific_note", row.get("rationale"))
        normalized_note = " ".join(str(rationale or "").lower().split())
        if len(normalized_note) < 16 or normalized_note in generic_notes:
            blockers.append(f"independent_review_{scope}_pair_specific_note_missing:{pair_id}")
        elif normalized_note in seen_notes:
            blockers.append(
                f"independent_review_{scope}_reused_generic_note:{seen_notes[normalized_note]}:{pair_id}"
            )
        else:
            seen_notes[normalized_note] = str(pair_id)
        if classification == "useful_progression" and (
            not isinstance(row.get("semantic_delta"), str) or not row.get("semantic_delta", "").strip()
        ):
            blockers.append(f"independent_review_{scope}_semantic_delta_missing:{pair_id}")
        if classification in BLOCKING_CLASSIFICATIONS and (
            not isinstance(row.get("repair_action"), str) or not row.get("repair_action", "").strip()
        ):
            blockers.append(f"independent_review_{scope}_repair_action_missing:{pair_id}")
        if expected_pair.get("exact_normalized_match") is True and classification != "harmful_duplicate":
            blockers.append(f"independent_review_{scope}_exact_duplicate_misclassified:{pair_id}")
        normalized.append(dict(row))
    missing = sorted(set(expected) - seen)
    extra = sorted(seen - set(expected))
    if missing:
        blockers.append(f"independent_review_{scope}_pair_coverage_incomplete:{','.join(missing)}")
    if extra:
        blockers.append(f"independent_review_{scope}_pair_coverage_extra:{','.join(extra)}")
    return sorted(set(blockers)), normalized


def _review_validation_blockers(
    review: dict[str, Any] | None,
    expected_candidate_sha256: str,
    item_ids: list[str],
    declared_producer_run_ids: list[str],
    within_page_pairs: list[dict[str, Any]],
    cross_page_pairs: list[dict[str, Any]],
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    if review is None:
        return ["independent_review_missing"], [], []
    if not isinstance(review, dict):
        return ["independent_review_not_object"], [], []
    blockers: list[str] = []
    checker_run_id = review.get("checker_run_id")
    if not isinstance(checker_run_id, str) or not checker_run_id.strip():
        blockers.append("independent_reviewer_run_id_missing")
    review_candidate_sha256 = review.get("candidate_sha256")
    if not isinstance(review_candidate_sha256, str) or not SHA256_RE.fullmatch(review_candidate_sha256):
        blockers.append("independent_review_candidate_hash_invalid")
    elif review_candidate_sha256 != expected_candidate_sha256:
        blockers.append("independent_review_candidate_hash_mismatch")
    if review.get("independent") is not True:
        blockers.append("independent_review_independence_unproven")
    if (
        not isinstance(review.get("unresolved_blockers"), list)
        or any(not isinstance(value, str) for value in review.get("unresolved_blockers", []))
    ):
        blockers.append("independent_review_blockers_invalid")
    reviewed_item_ids = review.get("reviewed_item_ids")
    if (
        not isinstance(reviewed_item_ids, list)
        or any(not isinstance(value, str) or not value.strip() for value in reviewed_item_ids)
        or len(reviewed_item_ids) != len(set(reviewed_item_ids))
    ):
        blockers.append("independent_review_item_scope_invalid")
    elif set(reviewed_item_ids) != set(item_ids):
        blockers.append("independent_review_item_scope_incomplete")
    if len(declared_producer_run_ids) != len(item_ids):
        blockers.append("series_producer_scope_incomplete")
    elif len(declared_producer_run_ids) != len(set(declared_producer_run_ids)):
        blockers.append("series_producer_scope_not_isolated")
    producer_run_ids = review.get("producer_run_ids")
    if (
        not isinstance(producer_run_ids, list)
        or any(not isinstance(value, str) or not value.strip() for value in producer_run_ids)
        or len(producer_run_ids) != len(set(producer_run_ids))
    ):
        blockers.append("independent_review_producer_ids_invalid")
    elif set(producer_run_ids) != set(declared_producer_run_ids):
        blockers.append("independent_review_producer_scope_mismatch")
    elif checker_run_id in producer_run_ids:
        blockers.append("independent_reviewer_is_producer")
    if checker_run_id in declared_producer_run_ids:
        blockers.append("independent_reviewer_is_producer")
    if review.get("agent_verdict") not in {"pass", "fail", "blocked"}:
        blockers.append("independent_review_agent_verdict_missing")
    within_blockers, within_judgments = _validate_pair_judgments(
        review.get("within_page_judgments"), within_page_pairs, "within_page"
    )
    cross_blockers, cross_judgments = _validate_pair_judgments(
        review.get("cross_page_judgments"), cross_page_pairs, "cross_page"
    )
    blockers.extend(within_blockers)
    blockers.extend(cross_blockers)
    notes_seen: dict[str, str] = {}
    for row in [*within_judgments, *cross_judgments]:
        note = " ".join(str(row.get("pair_specific_note", row.get("rationale", ""))).lower().split())
        if not note:
            continue
        prior = notes_seen.get(note)
        if prior and prior != row.get("pair_id"):
            blockers.append(f"independent_review_reused_pair_note:{prior}:{row.get('pair_id')}")
        else:
            notes_seen[note] = str(row.get("pair_id"))
    return sorted(set(blockers)), within_judgments, cross_judgments


def verify_content_series(
    series_pack: dict[str, Any],
    contents: dict[str, str],
    language: str = "ru",
    thresholds: dict[str, float] | None = None,
    independent_review: dict[str, Any] | None = None,
) -> dict[str, Any]:
    blockers = validate_series_pack(series_pack)
    limits = {
        "title": 0.75,
        "intro": 0.55,
        # Shared block architecture is expected; wording collisions are checked separately.
        "headings": 0.92,
        "cta": 0.65,
        "full": 0.45,
        "semantic": 0.70,
        "query": 0.70,
        "reader_job": 0.85,
        "angle": 0.85,
        "intent": 0.99,
        "excluded_scope": 0.70,
    }
    if thresholds:
        unknown_thresholds = sorted(set(thresholds) - set(limits))
        if unknown_thresholds:
            raise ValueError(f"unknown series thresholds: {','.join(unknown_thresholds)}")
        limits.update(thresholds)
    engine = MorphologyEngine(language)
    items = series_pack.get("items", [])
    for item in items:
        if isinstance(item, dict) and item.get("id") not in contents:
            blockers.append(f"content_missing:{item.get('id')}")
    surfaces = {
        item_id: _surface(text, engine) for item_id, text in contents.items()
    }
    cross_page_texts = {
        item_id: _without_common_fact_core(text, series_pack.get("fact_core", []))
        for item_id, text in contents.items()
    }
    cross_page_surfaces = {
        item_id: _surface(text, engine) for item_id, text in cross_page_texts.items()
    }
    shared_blocks = (
        series_pack.get("shared_structure", {}).get("blocks", [])
        if isinstance(series_pack.get("shared_structure"), dict)
        else []
    )
    expected_levels = [block.get("level") for block in shared_blocks if isinstance(block, dict)]
    for item in items:
        if not isinstance(item, dict) or item.get("id") not in surfaces:
            continue
        item_id = str(item.get("id"))
        surface = surfaces[item_id]
        if _normalized_text(surface["title"], engine) != _normalized_text(item.get("title", ""), engine):
            blockers.append(f"content_title_not_bound_to_series_plan:{item_id}")
        if surface["heading_levels"] != expected_levels:
            blockers.append(f"content_structure_mismatch:{item_id}")
        planned_headings = [
            heading.get("heading", "") for heading in item.get("heading_plan", [])
            if isinstance(heading, dict)
        ]
        actual_headings = surface["headings"]
        if len(actual_headings) != len(planned_headings) or any(
            _normalized_text(actual, engine) != _normalized_text(planned, engine)
            for actual, planned in zip(actual_headings, planned_headings)
        ):
            blockers.append(f"content_headings_not_bound_to_series_plan:{item_id}")
    within_page_pairs, within_inventory_blockers = _within_page_h2_inventory(
        {item_id: text for item_id, text in contents.items() if item_id in surfaces}, engine
    )
    blockers.extend(within_inventory_blockers)
    pairs: list[dict[str, Any]] = []
    for left, right in itertools.combinations([item for item in items if isinstance(item, dict)], 2):
        left_id, right_id = left.get("id"), right.get("id")
        if left_id not in surfaces or right_id not in surfaces:
            continue
        left_surface, right_surface = cross_page_surfaces[left_id], cross_page_surfaces[right_id]
        semantic_left_values = list(map(str, left.get("semantic_owners", [])))
        semantic_right_values = list(map(str, right.get("semantic_owners", [])))
        query_left_values = list(map(str, left.get("query_cluster", [])))
        query_right_values = list(map(str, right.get("query_cluster", [])))
        semantic_left = {
            engine.normalize(value) or " ".join(value.casefold().split())
            for value in semantic_left_values
            if value.strip()
        }
        semantic_right = {
            engine.normalize(value) or " ".join(value.casefold().split())
            for value in semantic_right_values
            if value.strip()
        }
        query_left = set(engine.tokens(" ".join(query_left_values), remove_stopwords=True))
        query_right = set(engine.tokens(" ".join(query_right_values), remove_stopwords=True))
        left_intent = engine.normalize(str(left.get("intent", "")))
        right_intent = engine.normalize(str(right.get("intent", "")))
        scores = {
            "title": _jaccard(left_surface["title_tokens"], right_surface["title_tokens"]),
            "intro": _jaccard(left_surface["intro_ngrams"], right_surface["intro_ngrams"]),
            "headings": _jaccard(left_surface["heading_tokens"], right_surface["heading_tokens"]),
            "cta": _jaccard(left_surface["cta_ngrams"], right_surface["cta_ngrams"]),
            "full": _jaccard(left_surface["full_ngrams"], right_surface["full_ngrams"]),
            "semantic": _jaccard(semantic_left, semantic_right),
            "query": _jaccard(query_left, query_right),
            "reader_job": _jaccard(
                _phrase_tokens(left.get("reader_job", ""), engine),
                _phrase_tokens(right.get("reader_job", ""), engine),
            ),
            "angle": _jaccard(
                _phrase_tokens(left.get("angle", ""), engine),
                _phrase_tokens(right.get("angle", ""), engine),
            ),
            "intent": 1.0 if left_intent and left_intent == right_intent else 0.0,
        }
        blocking_score_names = {
            "title", "intro", "cta", "full", "semantic", "query", "reader_job", "angle",
        }
        pair_blockers = [
            name for name, score in scores.items()
            if name in blocking_score_names and score > limits[name]
        ]
        left_headings = {_normalized_text(value, engine) for value in left_surface["headings"]}
        right_headings = {_normalized_text(value, engine) for value in right_surface["headings"]}
        if left_headings & right_headings and not _requested_shared_headings(series_pack):
            pair_blockers.append("duplicate_heading_wording")
        if left.get("target_url") and left.get("target_url") == right.get("target_url"):
            pair_blockers.append("same_target_url")
        if left_intent and left_intent == right_intent and scores["semantic"] > 0.5:
            pair_blockers.append("same_intent_semantic_collision")

        left_signals = [
            *semantic_left_values,
            *query_left_values,
            *left_surface["architecture_phrases"],
        ]
        right_signals = [
            *semantic_right_values,
            *query_right_values,
            *right_surface["architecture_phrases"],
        ]
        left_excluded = list(left.get("excluded_sibling_scopes", []))
        right_excluded = list(right.get("excluded_sibling_scopes", []))
        left_self_score, left_self_collisions = _max_phrase_overlap(
            left_excluded, left_signals, engine, limits["excluded_scope"]
        )
        right_self_score, right_self_collisions = _max_phrase_overlap(
            right_excluded, right_signals, engine, limits["excluded_scope"]
        )
        left_to_right_score, left_to_right_matches = _max_phrase_overlap(
            left_excluded, right_signals, engine, limits["excluded_scope"]
        )
        right_to_left_score, right_to_left_matches = _max_phrase_overlap(
            right_excluded, left_signals, engine, limits["excluded_scope"]
        )
        if left_self_collisions:
            pair_blockers.append("left_excluded_scope_collision")
        if right_self_collisions:
            pair_blockers.append("right_excluded_scope_collision")

        left_owner = left.get("canonical_owner")
        right_owner = right.get("canonical_owner")
        canonical_owner = left_owner or right_owner
        if left_owner and right_owner and left_owner != right_owner:
            canonical_owner = None
            pair_blockers.append("canonical_owner_conflict")
        if pair_blockers:
            blockers.append(f"pair_collision:{left_id}:{right_id}:{','.join(sorted(set(pair_blockers)))}")
        cross_left_id = f"page:{left_id}"
        cross_right_id = f"page:{right_id}"
        pairs.append({
            "pair_id": _series_pair_id("cross", cross_left_id, cross_right_id),
            "left": left_id,
            "right": right_id,
            "left_id": cross_left_id,
            "right_id": cross_right_id,
            "exact_normalized_match": _normalized_text(cross_page_texts[str(left_id)], engine)
            == _normalized_text(cross_page_texts[str(right_id)], engine),
            "scores": {key: round(value, 4) for key, value in scores.items()},
            "limits": limits,
            "excluded_scope_checks": {
                "left_self_overlap": round(left_self_score, 4),
                "right_self_overlap": round(right_self_score, 4),
                "left_to_right_owner_overlap": round(left_to_right_score, 4),
                "right_to_left_owner_overlap": round(right_to_left_score, 4),
                "left_self_collisions": left_self_collisions,
                "right_self_collisions": right_self_collisions,
                "left_to_right_owner_matches": left_to_right_matches,
                "right_to_left_owner_matches": right_to_left_matches,
            },
            "canonical_owner_claims": {
                "left": left_owner,
                "right": right_owner,
            },
            "canonical_owner": canonical_owner,
            "blockers": sorted(set(pair_blockers)),
            "status": "fail" if pair_blockers else "pass",
        })
    expected_cross_page_pairs = len(items) * (len(items) - 1) // 2
    if len(pairs) != expected_cross_page_pairs:
        blockers.append("cross_page_pair_matrix_incomplete")
    within_pair_counts: dict[str, int] = {}
    for pair in within_page_pairs:
        page_id = str(pair.get("page_id"))
        within_pair_counts[page_id] = within_pair_counts.get(page_id, 0) + 1
    expected_within_page_pairs = 0
    for item_id in [str(item.get("id")) for item in items if isinstance(item, dict)]:
        h2_count = len([record for record in surfaces.get(item_id, {}).get("heading_records", []) if record.get("level") == 2])
        expected_within_page_pairs += h2_count * (h2_count - 1) // 2
    if len(within_page_pairs) != expected_within_page_pairs:
        blockers.append("within_page_h2_pair_matrix_incomplete")
    blockers = sorted(set(blockers))
    item_ids = [str(item.get("id")) for item in items if isinstance(item, dict)]
    declared_producer_run_ids = [
        str(item["producer_run_id"])
        for item in items
        if isinstance(item, dict) and item.get("producer_run_id")
    ]
    content_sha256 = {
        item_id: sha256_bytes(contents[item_id].encode("utf-8"))
        for item_id in item_ids
        if item_id in contents
    }
    producer_run_ids_by_item = {
        str(item.get("id")): str(item.get("producer_run_id"))
        for item in items
        if isinstance(item, dict) and item.get("id") and item.get("producer_run_id")
    }
    final_portfolio_candidate = {
        "artifact_type": "series_final_portfolio_candidate",
        "series_id": series_pack.get("series_id"),
        "shared_structure_sha256": shared_structure_sha256(series_pack),
        "fact_core_sha256": stable_hash(series_pack.get("fact_core", [])),
        "common_fact_core_excluded_from_cross_page_scoring": True,
        "item_ids": item_ids,
        "content_sha256": content_sha256,
        "producer_run_ids_by_item": producer_run_ids_by_item,
        "expected_within_page_h2_pair_count": expected_within_page_pairs,
        "listed_within_page_h2_pair_count": len(within_page_pairs),
        "within_page_h2_pairs": within_page_pairs,
        "expected_cross_page_pair_count": expected_cross_page_pairs,
        "listed_cross_page_pair_count": len(pairs),
        "cross_page_differentiation_pairs": pairs,
        "deterministic_blockers": blockers,
    }
    final_portfolio_candidate_sha256 = stable_hash(final_portfolio_candidate)
    (
        review_validation_blockers,
        within_page_judgments,
        cross_page_judgments,
    ) = _review_validation_blockers(
        independent_review,
        final_portfolio_candidate_sha256,
        item_ids,
        declared_producer_run_ids,
        within_page_pairs,
        pairs,
    )
    review_provided = independent_review is not None
    review_verdict = independent_review.get("agent_verdict") if isinstance(independent_review, dict) else None
    unresolved_review_blockers = (
        independent_review.get("unresolved_blockers", [])
        if isinstance(independent_review, dict) and isinstance(independent_review.get("unresolved_blockers"), list)
        else []
    )
    review_accepted = (
        review_provided
        and not review_validation_blockers
        and review_verdict == "pass"
        and not unresolved_review_blockers
    )
    semantic_review_blockers = [
        row for row in [*within_page_judgments, *cross_page_judgments]
        if row.get("classification") in BLOCKING_CLASSIFICATIONS
    ]
    if semantic_review_blockers:
        blockers.extend(
            f"final_portfolio_semantic_blocker:{row.get('classification')}:{row.get('pair_id')}"
            for row in semantic_review_blockers
        )
        blockers = sorted(set(blockers))
    if blockers:
        status = "fail"
    elif review_accepted:
        status = "pass"
    elif review_provided and not review_validation_blockers:
        status = "fail"
        blockers.append("independent_review_failed")
        blockers.extend(f"independent_review_blocker:{value}" for value in unresolved_review_blockers)
        blockers = sorted(set(blockers))
    else:
        status = "needs_independent_review"
    result = {
        "schema_version": 3,
        "artifact_type": "series_final_portfolio_report",
        "report_ordinal": 2,
        "report_scope": "shared_series",
        "series_id": series_pack.get("series_id"),
        "item_count": len(items),
        "expected_pair_count": expected_cross_page_pairs,
        "checked_pair_count": len(pairs),
        "expected_within_page_h2_pair_count": expected_within_page_pairs,
        "checked_within_page_h2_pair_count": len(within_page_judgments),
        "within_page_pair_counts": within_pair_counts,
        "within_page_h2_pairs": within_page_pairs,
        "within_page_judgments": within_page_judgments,
        "expected_cross_page_pair_count": expected_cross_page_pairs,
        "checked_cross_page_pair_count": len(cross_page_judgments),
        "cross_page_differentiation_pairs": pairs,
        "cross_page_judgments": cross_page_judgments,
        "morphology_backend": engine.backend.name,
        # Compatibility alias for older consumers; these are cross-page pairs.
        "pairs": pairs,
        "content_sha256": content_sha256,
        "producer_run_ids_by_item": producer_run_ids_by_item,
        "pair_matrix_sha256": final_portfolio_candidate_sha256,
        "final_portfolio_candidate_sha256": final_portfolio_candidate_sha256,
        "fact_core_sha256": stable_hash(series_pack.get("fact_core", [])),
        "common_fact_core_excluded_from_cross_page_scoring": True,
        "series_state": {
            "status_source": "runtime",
            "computed_final_status": status,
            "shared_structure_sha256": shared_structure_sha256(series_pack),
            "approved_structure_sha256": series_pack.get("approved_structure_sha256"),
            "shared_structure_changed": series_pack.get("approved_structure_sha256")
            != shared_structure_sha256(series_pack),
            "content_count": len(content_sha256),
            "expected_content_count": len(item_ids),
            "final_portfolio_review_accepted": review_accepted,
        },
        "report_topology": {
            "actual_series_report_count": 2,
            "individual_member_report_count": 0,
            "reports": [
                "series_structure_report",
                "series_final_portfolio_report",
            ],
            "within_and_cross_page_checks_combined_in_report_2": True,
        },
        "redundancy_stages": [
            "shared_structure_before_writing",
            "final_portfolio_after_writing",
        ],
        "redundancy_stage_count": 2,
        "independent_portfolio_review_required": True,
        "independent_portfolio_review_completed": review_accepted,
        "independent_review": {
            "provided": review_provided,
            "accepted": review_accepted,
            "checker_run_id": independent_review.get("checker_run_id") if isinstance(independent_review, dict) else None,
            "candidate_sha256": independent_review.get("candidate_sha256") if isinstance(independent_review, dict) else None,
            "verdict": review_verdict,
            "validation_blockers": review_validation_blockers,
            "unresolved_blockers": unresolved_review_blockers,
        },
        "blockers": blockers,
        "status": status,
    }
    result["report_sha256"] = stable_hash(result)
    return result


def _report_hash_valid(report: dict[str, Any]) -> bool:
    declared = report.get("report_sha256")
    payload = {key: value for key, value in report.items() if key != "report_sha256"}
    return isinstance(declared, str) and SHA256_RE.fullmatch(declared) is not None and stable_hash(payload) == declared


def build_series_report_binding(
    series_pack: dict[str, Any],
    structure_report: dict[str, Any],
    final_portfolio_report: dict[str, Any],
    member_run_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Bind N member runs to the same two physical series reports.

    This runtime artifact is a reference ledger, not a third review report.
    """

    expected_member_ids = [
        str(item.get("producer_run_id"))
        for item in series_pack.get("items", [])
        if isinstance(item, dict) and item.get("producer_run_id")
    ]
    resolved_member_ids = list(member_run_ids) if member_run_ids is not None else expected_member_ids
    blockers: list[str] = []
    if len(resolved_member_ids) != len(set(resolved_member_ids)):
        blockers.append("series_report_binding_member_ids_not_unique")
    if set(resolved_member_ids) != set(expected_member_ids):
        blockers.append("series_report_binding_member_scope_mismatch")
    if structure_report.get("artifact_type") != "series_structure_report":
        blockers.append("series_structure_report_type_invalid")
    if structure_report.get("series_id") != series_pack.get("series_id"):
        blockers.append("series_structure_report_series_mismatch")
    if structure_report.get("structure_sha256") != shared_structure_sha256(series_pack):
        blockers.append("series_structure_report_structure_hash_mismatch")
    if not _report_hash_valid(structure_report):
        blockers.append("series_structure_report_hash_invalid")
    if structure_report.get("status") != "pass":
        blockers.append("series_structure_report_not_pass")
    if final_portfolio_report.get("artifact_type") != "series_final_portfolio_report":
        blockers.append("series_final_portfolio_report_type_invalid")
    if final_portfolio_report.get("series_id") != series_pack.get("series_id"):
        blockers.append("series_final_portfolio_report_series_mismatch")
    if not _report_hash_valid(final_portfolio_report):
        blockers.append("series_final_portfolio_report_hash_invalid")
    if final_portfolio_report.get("status") != "pass":
        blockers.append("series_final_portfolio_report_not_pass")
    report_hashes = [structure_report.get("report_sha256"), final_portfolio_report.get("report_sha256")]
    if len(set(report_hashes)) != 2:
        blockers.append("series_report_binding_requires_two_distinct_reports")
    member_bindings = {
        run_id: {
            "local_redundancy_report_count": 0,
            "shared_structure_report_sha256": structure_report.get("report_sha256"),
            "shared_final_portfolio_report_sha256": final_portfolio_report.get("report_sha256"),
        }
        for run_id in resolved_member_ids
    }
    result = {
        "schema_version": 1,
        "artifact_type": "series_report_binding",
        "series_id": series_pack.get("series_id"),
        "actual_report_count": 2,
        "individual_member_report_count": 0,
        "member_run_count": len(resolved_member_ids),
        "suppressed_member_report_count": 2 * len(resolved_member_ids),
        "would_be_report_count_without_shared_scope": 2 + 2 * len(resolved_member_ids),
        "shared_reports": [
            {
                "ordinal": 1,
                "artifact_type": "series_structure_report",
                "report_sha256": structure_report.get("report_sha256"),
            },
            {
                "ordinal": 2,
                "artifact_type": "series_final_portfolio_report",
                "report_sha256": final_portfolio_report.get("report_sha256"),
            },
        ],
        "member_bindings": member_bindings,
        "blockers": sorted(set(blockers)),
        "status": "pass" if not blockers else "fail",
    }
    result["binding_sha256"] = stable_hash(result)
    return result


def render_human_series_structure(series_pack: dict[str, Any]) -> str:
    """Render the shared block sequence and per-page heading wording for people."""

    def cell(value: Any) -> str:
        return str(value or "").replace("|", "\\|").replace("\n", " ").strip()

    lines = [
        f"# Общая структура серии {cell(series_pack.get('series_id'))}",
        "",
        "Одна последовательность и типы блоков используются на всех страницах. Тексты и формулировки заголовков различаются.",
        "",
        "| Порядок | ID блока | Тип блока | Уровень | Назначение |",
        "|---:|---|---|---:|---|",
    ]
    blocks = series_pack.get("shared_structure", {}).get("blocks", [])
    for position, block in enumerate(blocks, start=1):
        if isinstance(block, dict):
            lines.append(
                f"| {position} | {cell(block.get('block_id'))} | {cell(block.get('block_type'))} | "
                f"{cell(block.get('level'))} | {cell(block.get('purpose'))} |"
            )
    lines.extend(["", "## Заголовки страниц", ""])
    for item in series_pack.get("items", []):
        if not isinstance(item, dict):
            continue
        lines.extend([f"### {cell(item.get('title') or item.get('id'))}", ""])
        for heading in item.get("heading_plan", []):
            if isinstance(heading, dict):
                lines.append(f"- {cell(heading.get('block_id'))} — {cell(heading.get('heading'))}")
        lines.append("")
    lines.extend([
        "## Контроль состояния",
        "",
        f"- Полный хеш структуры — `{shared_structure_sha256(series_pack)}`",
        f"- Хеш основания для согласования — `{shared_structure_approval_sha256(series_pack)}`",
        "",
    ])
    return "\n".join(lines)


def persist_series_state_atomic(
    series_root: str | Path,
    series_pack: dict[str, Any],
    *,
    previous_series_pack: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Commit Series Pack, human structure, and every member binding via one pointer.

    Immutable revision contents are fully written first. Readers switch to the
    new state only after the single ``current.json`` pointer is atomically replaced.
    """

    root = Path(series_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    pointer_path = root / "current.json"
    previous = deepcopy(previous_series_pack) if previous_series_pack is not None else None
    if previous is None and pointer_path.is_file():
        pointer = read_data(pointer_path)
        state_ref = pointer.get("state_ref") if isinstance(pointer, dict) else None
        if not isinstance(state_ref, str) or not state_ref.strip():
            raise ValueError("current series state pointer is invalid")
        previous_path = (root / state_ref / "series-pack.yaml").resolve()
        if root not in previous_path.parents or not previous_path.is_file():
            raise ValueError("current series state pointer escapes or is stale")
        previous = read_data(previous_path)

    resolved = deepcopy(series_pack)
    current_full_sha256 = shared_structure_sha256(resolved)
    current_approval_sha256 = shared_structure_approval_sha256(resolved)
    if previous is None:
        if resolved.get("approved_structure_sha256") != current_full_sha256:
            raise ValueError("initial shared structure must be approved before persistence")
        resolved.setdefault("approved_structure_approval_sha256", current_approval_sha256)
        structure_diff = {
            "artifact_type": "series_structure_diff",
            "initial_state": True,
            "human_structure_changed": True,
            "reapproval_required": True,
            "reapproval_reasons": ["initial_structure_approval"],
            "editorial_only_change": False,
        }
    else:
        structure_diff = diff_series_structure(previous, resolved)
        if structure_diff["reapproval_required"]:
            if resolved.get("approved_structure_approval_sha256") != current_approval_sha256:
                raise ValueError(
                    "series structure reapproval required: "
                    + ",".join(structure_diff["reapproval_reasons"])
                )
            resolved["approved_structure_sha256"] = current_full_sha256
        else:
            resolved["approved_structure_approval_sha256"] = previous.get(
                "approved_structure_approval_sha256",
                shared_structure_approval_sha256(previous),
            )
            resolved["approved_structure_sha256"] = previous.get(
                "approved_structure_sha256",
                shared_structure_sha256(previous),
            )

    blockers = validate_series_pack(resolved)
    if blockers:
        raise ValueError("series pack is invalid: " + ",".join(blockers))
    items = [item for item in resolved.get("items", []) if isinstance(item, dict)]
    member_ids = [str(item.get("producer_run_id", "")).strip() for item in items]
    if any(not value for value in member_ids) or len(member_ids) != len(set(member_ids)):
        raise ValueError("every series item requires one unique producer_run_id binding")

    state_payload = {
        "series_id": resolved.get("series_id"),
        "series_pack_sha256": stable_hash(resolved),
        "structure_sha256": shared_structure_sha256(resolved),
        "structure_approval_sha256": shared_structure_approval_sha256(resolved),
        "member_run_ids": member_ids,
    }
    state_sha256 = stable_hash(state_payload)
    revisions_root = root / "revisions"
    revisions_root.mkdir(parents=True, exist_ok=True)
    final_revision = revisions_root / state_sha256
    if not final_revision.is_dir():
        stage = revisions_root / f".staging-{state_sha256}"
        if stage.exists():
            raise FileExistsError(f"stale series transaction exists: {stage}")
        (stage / "run-pack-bindings").mkdir(parents=True, exist_ok=False)
        atomic_write_text(
            stage / "series-pack.yaml",
            yaml.safe_dump(resolved, allow_unicode=True, sort_keys=False),
        )
        atomic_write_text(stage / "SHARED_STRUCTURE.md", render_human_series_structure(resolved))
        bindings: list[dict[str, Any]] = []
        for item, run_id in zip(items, member_ids):
            binding = {
                "schema_version": 1,
                "artifact_type": "series_member_structure_binding",
                "series_id": resolved.get("series_id"),
                "item_id": item.get("id"),
                "producer_run_id": run_id,
                "series_state_sha256": state_sha256,
                "shared_structure_sha256": shared_structure_sha256(resolved),
                "shared_structure_approval_sha256": shared_structure_approval_sha256(resolved),
                "local_redundancy_report_count": 0,
                "shared_redundancy_report_count": 2,
                "structure_report_ref": f"series/{resolved.get('series_id')}/reports/01-structure.json",
                "final_portfolio_report_ref": f"series/{resolved.get('series_id')}/reports/02-final-portfolio.json",
            }
            binding["binding_sha256"] = stable_hash(binding)
            atomic_write_text(
                stage / "run-pack-bindings" / f"{run_id}.json",
                json.dumps(binding, ensure_ascii=False, indent=2) + "\n",
            )
            bindings.append(binding)
        manifest = {
            "schema_version": 1,
            "artifact_type": "series_state_revision",
            **state_payload,
            "state_sha256": state_sha256,
            "series_pack_ref": "series-pack.yaml",
            "human_structure_ref": "SHARED_STRUCTURE.md",
            "member_binding_count": len(bindings),
            "member_binding_sha256": {
                binding["producer_run_id"]: binding["binding_sha256"] for binding in bindings
            },
            "structure_diff": structure_diff,
        }
        manifest["manifest_sha256"] = stable_hash(manifest)
        atomic_write_text(stage / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        stage.replace(final_revision)
    else:
        manifest = read_data(final_revision / "manifest.json")

    pointer = {
        "schema_version": 1,
        "artifact_type": "series_state_pointer",
        "series_id": resolved.get("series_id"),
        "state_ref": final_revision.relative_to(root).as_posix(),
        "state_sha256": state_sha256,
        "manifest_sha256": manifest.get("manifest_sha256"),
    }
    pointer["pointer_sha256"] = stable_hash(pointer)
    atomic_write_text(pointer_path, json.dumps(pointer, ensure_ascii=False, indent=2) + "\n")
    return {"status": "committed", "pointer": pointer, "manifest": manifest}

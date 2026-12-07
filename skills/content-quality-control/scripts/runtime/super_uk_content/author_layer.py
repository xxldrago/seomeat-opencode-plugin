from __future__ import annotations

from typing import Any


FORBIDDEN_UNVERIFIED_TYPES = {"client", "test", "study", "personal_event", "achieved_result", "quote"}


def verify_author_layer(pack: dict[str, Any], allowed_authors: list[str]) -> dict[str, Any]:
    blockers: list[str] = []
    author = pack.get("author")
    if author not in allowed_authors:
        blockers.append("author_not_allowed")
    voice = pack.get("voice", "neutral")
    if voice not in {"neutral", "composite", "first_person"}:
        blockers.append("author_voice_invalid")
    items = pack.get("items", [])
    if not items:
        blockers.append("author_layer_empty")
    item_ids = [item.get("id") for item in items]
    if len(item_ids) != len(set(item_ids)):
        blockers.append("duplicate_author_layer_item")
    for item in items:
        item_id = item.get("id")
        if not item_id:
            blockers.append("author_item_id_missing")
        if not str(item.get("text", "")).strip():
            blockers.append(f"author_item_text_missing:{item_id}")
        provenance = item.get("provenance")
        if not item.get("source_refs") and provenance not in {"author_confirmed", "project_confirmed"}:
            blockers.append(f"author_item_source_missing:{item_id}")
        if item.get("type") in FORBIDDEN_UNVERIFIED_TYPES and not item.get("verified"):
            blockers.append(f"unverified_forbidden_experience:{item_id}")
        if item.get("verified") is not True:
            blockers.append(f"author_item_not_verified:{item_id}")
        if voice == "first_person" and not item.get("author_confirmed"):
            blockers.append(f"first_person_item_not_confirmed:{item_id}")
    if voice == "first_person" and not pack.get("author_attestation"):
        blockers.append("first_person_attestation_missing")
    if voice == "composite" and not pack.get("disclosure"):
        blockers.append("composite_disclosure_missing")
    return {
        "schema_version": 1,
        "author": author,
        "voice": voice,
        "item_count": len(items),
        "blockers": sorted(set(blockers)),
        "status": "pass" if not blockers else "fail",
    }

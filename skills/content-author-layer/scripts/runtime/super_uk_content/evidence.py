from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any


ALLOWED_CLAIM_STATUSES = frozenset({
    "verified",
    "unsupported",
    "contradicted",
    "unresolved",
})
EDITORIAL_GUIDANCE_FIELDS = frozenset({
    "record_type",
    "id",
    "text",
    "rationale",
    "applies_to",
    "source_ids",
})


def _parse_date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(str(value))
        except ValueError:
            return None


def verify_evidence_pack(pack: dict[str, Any], max_age_days: int | None = None) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []
    if not isinstance(pack, dict):
        return {
            "schema_version": 1,
            "source_count": 0,
            "claim_count": 0,
            "editorial_guidance_count": 0,
            "material_claim_count": 0,
            "verified_claim_count": 0,
            "warnings": [],
            "blockers": ["evidence_pack_object_required"],
            "status": "fail",
        }
    sources = pack.get("sources", [])
    claims = pack.get("claims", [])
    editorial_guidance = pack.get("editorial_guidance", [])
    if not isinstance(sources, list):
        blockers.append("sources_array_required")
        sources = []
    if not isinstance(claims, list):
        blockers.append("claims_array_required")
        claims = []
    if not isinstance(editorial_guidance, list):
        blockers.append("editorial_guidance_array_required")
        editorial_guidance = []
    source_ids = [
        source.get("id") for source in sources if isinstance(source, dict)
    ]
    claim_ids = [
        claim.get("id") for claim in claims if isinstance(claim, dict)
    ]
    guidance_ids = [
        guidance.get("id")
        for guidance in editorial_guidance
        if isinstance(guidance, dict)
    ]
    if len(source_ids) != len(sources):
        blockers.append("source_record_invalid")
    if len(claim_ids) != len(claims):
        blockers.append("claim_record_invalid")
    if len(guidance_ids) != len(editorial_guidance):
        blockers.append("editorial_guidance_record_invalid")
    if len(source_ids) != len(set(source_ids)):
        blockers.append("duplicate_source_id")
    if len(claim_ids) != len(set(claim_ids)):
        blockers.append("duplicate_claim_id")
    if len(guidance_ids) != len(set(guidance_ids)):
        blockers.append("duplicate_editorial_guidance_id")
    if set(claim_ids) & set(guidance_ids):
        blockers.append("duplicate_evidence_record_id")
    sources_by_id = {
        source.get("id"): source
        for source in sources
        if isinstance(source, dict)
    }
    today = datetime.now(timezone.utc).date()
    for source in sources:
        if not isinstance(source, dict):
            continue
        source_id = source.get("id")
        if not source_id:
            blockers.append("source_id_missing")
        if not source.get("ref"):
            blockers.append(f"source_ref_missing:{source_id}")
        if not str(source.get("source_class", "")).strip():
            blockers.append(f"source_class_missing:{source_id}")
        observed = _parse_date(source.get("observed_at"))
        if not observed:
            blockers.append(f"source_date_missing_or_invalid:{source_id}")
        elif observed > today:
            blockers.append(f"source_date_in_future:{source_id}")
        elif max_age_days is not None and (today - observed).days > max_age_days:
            warnings.append(f"source_may_be_stale:{source_id}")
    material_claims = 0
    verified_claims = 0
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        claim_id = claim.get("id")
        if not claim_id:
            blockers.append("claim_id_missing")
        if not str(claim.get("text", "")).strip():
            blockers.append(f"claim_text_missing:{claim_id}")
        if claim.get("material", True):
            material_claims += 1
        raw_refs = claim.get("source_ids", [])
        if not isinstance(raw_refs, list) or any(
            not isinstance(source_id, str) for source_id in raw_refs
        ):
            blockers.append(f"claim_source_ids_invalid:{claim_id}")
            raw_refs = []
        refs = list(raw_refs)
        missing = [source_id for source_id in refs if source_id not in sources_by_id]
        if missing:
            blockers.append(f"claim_source_missing:{claim_id}:{','.join(map(str, missing))}")
        if claim.get("material", True) and not refs and claim.get("provenance") != "confirmed_firsthand":
            blockers.append(f"material_claim_without_evidence:{claim_id}")
        status = claim.get("status")
        if status not in ALLOWED_CLAIM_STATUSES:
            blockers.append(f"claim_status_invalid:{claim_id}:{status}")
        elif status == "verified":
            verified_claims += 1
        elif claim.get("material", True):
            blockers.append(f"material_claim_not_verified:{claim_id}:{status}")
        if claim.get("contradictions") and not claim.get("contradiction_resolution"):
            blockers.append(f"contradiction_unresolved:{claim_id}")

    for guidance in editorial_guidance:
        if not isinstance(guidance, dict):
            continue
        guidance_id = guidance.get("id")
        if guidance.get("record_type") != "editorial_guidance":
            blockers.append(
                f"editorial_guidance_record_type_invalid:{guidance_id}"
            )
        if not guidance_id:
            blockers.append("editorial_guidance_id_missing")
        if not str(guidance.get("text", "")).strip():
            blockers.append(f"editorial_guidance_text_missing:{guidance_id}")
        unexpected = sorted(set(guidance) - EDITORIAL_GUIDANCE_FIELDS)
        if unexpected:
            blockers.append(
                f"editorial_guidance_fields_invalid:{guidance_id}:"
                + ",".join(unexpected)
            )
        raw_refs = guidance.get("source_ids", [])
        if not isinstance(raw_refs, list) or any(
            not isinstance(source_id, str) for source_id in raw_refs
        ):
            blockers.append(
                f"editorial_guidance_source_ids_invalid:{guidance_id}"
            )
            raw_refs = []
        missing = [
            source_id for source_id in raw_refs if source_id not in sources_by_id
        ]
        if missing:
            blockers.append(
                f"editorial_guidance_source_missing:{guidance_id}:"
                + ",".join(map(str, missing))
            )
    return {
        "schema_version": 1,
        "source_count": len(sources),
        "claim_count": len(claims),
        "editorial_guidance_count": len(editorial_guidance),
        "material_claim_count": material_claims,
        "verified_claim_count": verified_claims,
        "warnings": sorted(set(warnings)),
        "blockers": sorted(set(blockers)),
        "status": "pass" if not blockers else "fail",
    }

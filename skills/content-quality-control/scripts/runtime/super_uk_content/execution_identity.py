from __future__ import annotations

import secrets
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from .utils import sha256_bytes, stable_hash


IDENTITY_ROLES = {"producer", "checker"}


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _token_sha256(token: str) -> str:
    return sha256_bytes(token.encode("utf-8"))


def _without_hash(value: dict[str, Any]) -> dict[str, Any]:
    return {key: item for key, item in value.items() if key != "ledger_sha256"}


def empty_execution_identity_ledger(material_id: str) -> dict[str, Any]:
    ledger: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "run_execution_identity_ledger",
        "material_id": material_id,
        "issuer": "super_uk_content.runtime",
        "identities": [],
    }
    ledger["ledger_sha256"] = stable_hash(ledger)
    return ledger


def validate_execution_identity_ledger(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return ["execution_identity_ledger_not_object"]
    blockers: list[str] = []
    if value.get("schema_version") != 1:
        blockers.append("execution_identity_schema_version_invalid")
    if value.get("artifact_type") != "run_execution_identity_ledger":
        blockers.append("execution_identity_artifact_type_invalid")
    if value.get("issuer") != "super_uk_content.runtime":
        blockers.append("execution_identity_issuer_invalid")
    if not isinstance(value.get("material_id"), str) or not value.get("material_id", "").strip():
        blockers.append("execution_identity_material_id_invalid")
    identities = value.get("identities")
    if not isinstance(identities, list):
        blockers.append("execution_identity_entries_invalid")
        identities = []
    seen: set[str] = set()
    for position, identity in enumerate(identities, start=1):
        prefix = f"execution_identity_{position}"
        if not isinstance(identity, dict):
            blockers.append(f"{prefix}_not_object")
            continue
        if set(identity) != {
            "execution_id", "role", "label", "issued_at", "token_sha256", "revoked"
        }:
            blockers.append(f"{prefix}_shape_invalid")
            continue
        execution_id = identity.get("execution_id")
        if not isinstance(execution_id, str) or not execution_id.startswith("host-"):
            blockers.append(f"{prefix}_id_invalid")
        elif execution_id in seen:
            blockers.append(f"{prefix}_id_duplicate")
        else:
            seen.add(execution_id)
        if identity.get("role") not in IDENTITY_ROLES:
            blockers.append(f"{prefix}_role_invalid")
        if not isinstance(identity.get("label"), str):
            blockers.append(f"{prefix}_label_invalid")
        if not isinstance(identity.get("issued_at"), str) or not identity.get("issued_at", "").strip():
            blockers.append(f"{prefix}_issued_at_invalid")
        token_hash = identity.get("token_sha256")
        if not isinstance(token_hash, str) or len(token_hash) != 64:
            blockers.append(f"{prefix}_token_hash_invalid")
        if not isinstance(identity.get("revoked"), bool):
            blockers.append(f"{prefix}_revoked_invalid")
    if value.get("ledger_sha256") != stable_hash(_without_hash(value)):
        blockers.append("execution_identity_ledger_hash_mismatch")
    return sorted(set(blockers))


def execution_identity_ledger_snapshot(
    ledger: dict[str, Any],
    ledger_sha256: Any,
) -> dict[str, Any] | None:
    """Resolve a historical append-only ledger snapshot by its hash.

    Execution identities are issued by appending records to the v1 ledger. An
    attempt therefore remains bound to the prefix that existed when it was
    recorded even after more identities are issued. Only an exact prefix of a
    currently valid ledger is accepted; reordered, removed, or modified
    identity records cannot satisfy the historical hash.
    """

    if validate_execution_identity_ledger(ledger):
        return None
    if not isinstance(ledger_sha256, str) or len(ledger_sha256) != 64:
        return None
    identities = ledger.get("identities", [])
    if not isinstance(identities, list):
        return None
    base = deepcopy(_without_hash(ledger))
    for prefix_length in range(len(identities), -1, -1):
        snapshot = deepcopy(base)
        snapshot["identities"] = deepcopy(identities[:prefix_length])
        snapshot_sha256 = stable_hash(snapshot)
        if secrets.compare_digest(snapshot_sha256, ledger_sha256):
            snapshot["ledger_sha256"] = snapshot_sha256
            return snapshot
    return None


def issue_execution_identity(
    ledger: dict[str, Any],
    role: str,
    *,
    label: str = "",
    issued_at: str | None = None,
    _token: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    blockers = validate_execution_identity_ledger(ledger)
    if blockers:
        raise ValueError("invalid execution identity ledger: " + ",".join(blockers))
    if role not in IDENTITY_ROLES:
        raise ValueError("execution identity role must be producer or checker")
    token = _token or f"id_{secrets.token_urlsafe(32)}"
    if len(token) < 32:
        raise ValueError("execution identity token is too short")
    execution_id = "host-" + secrets.token_hex(16)
    updated = deepcopy(_without_hash(ledger))
    updated["identities"].append({
        "execution_id": execution_id,
        "role": role,
        "label": str(label),
        "issued_at": issued_at or _now(),
        "token_sha256": _token_sha256(token),
        "revoked": False,
    })
    updated["ledger_sha256"] = stable_hash(updated)
    receipt = {
        "schema_version": 1,
        "artifact_type": "issued_execution_identity",
        "material_id": updated["material_id"],
        "execution_id": execution_id,
        "role": role,
        "token": token,
        "ledger_sha256": updated["ledger_sha256"],
    }
    return updated, receipt


def attest_execution_identity(
    ledger: dict[str, Any],
    *,
    execution_id: str,
    token: str,
    role: str,
) -> dict[str, Any]:
    blockers = validate_execution_identity_ledger(ledger)
    if blockers:
        return {"status": "fail", "blockers": blockers}
    identity = next(
        (
            item
            for item in ledger["identities"]
            if item.get("execution_id") == execution_id
        ),
        None,
    )
    if identity is None:
        blockers.append("execution_identity_not_issued")
    else:
        if identity.get("role") != role:
            blockers.append("execution_identity_role_mismatch")
        if identity.get("revoked") is True:
            blockers.append("execution_identity_revoked")
        if not isinstance(token, str) or not secrets.compare_digest(
            str(identity.get("token_sha256", "")), _token_sha256(token)
        ):
            blockers.append("execution_identity_token_invalid")
    attestation = {
        "schema_version": 1,
        "artifact_type": "execution_identity_attestation",
        "execution_id": execution_id,
        "role": role,
        "ledger_sha256": ledger.get("ledger_sha256"),
        "identity_record_sha256": (
            stable_hash(identity) if isinstance(identity, dict) else None
        ),
        "status": "pass" if not blockers else "fail",
        "blockers": sorted(set(blockers)),
    }
    attestation["attestation_sha256"] = stable_hash(attestation)
    return attestation

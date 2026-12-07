from __future__ import annotations

import json
import os
import re
import shutil
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from .completion_report import validate_tz_completion_report
from .html_delivery import HTML_PAGE_FUNCTIONS, validate_html_delivery
from .seo_tz import load_seomeat_tz_bundle
from .semantic_redundancy import (
    blueprint_units,
    segment_markdown,
    validate_redundancy_report,
)
from .utils import read_data, sha256_bytes, sha256_file, stable_hash, write_json
from .visuals import validate_visual_manifest


SHA256_RE = re.compile(r"^[a-f0-9]{64}$")

# Canonical evidence keys deliberately differ from producer output names.  They
# describe the gate phase and stay stable when an owner skill renames a file.
REPORT_PHASES = {
    "structure": "blueprint",
    "final": "final",
}
STEP_REPORT_REQUIREMENTS = {
    "build-content-blueprint": ("structure",),
    # Semantic completion produces lexical/coverage evidence.  The final
    # meaning-repetition report belongs to the one coordinated final checker
    # execution, not to this upstream deterministic step.
    "verify-semantic-output": (),
    "final-quality-check": ("structure", "final"),
}
FINAL_REPORT_KEYS = STEP_REPORT_REQUIREMENTS["final-quality-check"]
REPORT_PRODUCER_STEPS = {
    "structure": "build-content-blueprint",
    "final": "final-quality-check",
}
REPORT_CANDIDATE_STEPS = {
    "structure": "build-content-blueprint",
    "final": "final-quality-check",
}
DURABLE_PROVIDER_ALLOWLIST = frozenset({"configured_durable_filesystem"})
DURABLE_ROOT_ENV = "SUPER_UK_DURABLE_ROOT"
RECOVERY_MANIFEST_MEMBER = "recovery-manifest.json"
ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)


def _series_final_quality_active(step_id: str, active_steps: list[str]) -> bool:
    return step_id == "final-quality-check" and "verify-content-series" in active_steps


def _step_report_requirements(
    step_id: str,
    active_steps: list[str],
) -> tuple[str, ...]:
    if _series_final_quality_active(step_id, active_steps):
        return ("structure",)
    return STEP_REPORT_REQUIREMENTS.get(step_id, ())


def _release_ready_requested(run_root: Path) -> bool:
    route_path = run_root / "route-card.yaml"
    if not route_path.is_file():
        return False
    route = read_data(route_path)
    return route.get("delivery_target", "review_ready") == "release_ready"


def _without_hash(payload: dict[str, Any], field: str) -> dict[str, Any]:
    return {key: value for key, value in payload.items() if key != field}


def _ref_path(value: Any, field: str, *, base: Path | None = None) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty file reference")
    source = Path(value).expanduser()
    if source.is_absolute():
        candidates = [source.resolve()]
    else:
        candidates = []
        if base is not None:
            candidates.append((base / source).resolve())
        candidates.append((Path.cwd() / source).resolve())
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(candidates[0])


def _copy_verified(source: Path, target: Path) -> tuple[str, int]:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    source_hash = sha256_file(source)
    if sha256_file(target) != source_hash:
        raise RuntimeError(f"evidence snapshot hash mismatch: {source}")
    return source_hash, target.stat().st_size


def _entry_ref(row: Any, field: str) -> str:
    if isinstance(row, str):
        return row
    if isinstance(row, dict):
        value = row.get("ref")
        if isinstance(value, str) and value.strip():
            return value
    raise ValueError(f"{field}.ref is required")


def _hash_is_valid(value: Any) -> bool:
    return isinstance(value, str) and SHA256_RE.fullmatch(value) is not None


def _snapshot_structured_artifact(
    root: Path,
    target_root: Path,
    value: Any,
    *,
    field: str,
    target_stem: str,
) -> tuple[dict[str, Any] | list[Any] | None, dict[str, Any], list[str]]:
    """Copy one JSON/YAML evidence dependency and record its immutable bytes."""

    blockers: list[str] = []
    try:
        source = _ref_path(value, field, base=root)
        suffix = (
            source.suffix
            if source.suffix.lower() in {".json", ".yaml", ".yml"}
            else ".json"
        )
        target = target_root / f"{target_stem}{suffix}"
        file_sha, byte_size = _copy_verified(source, target)
        payload = read_data(target)
    except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
        blockers.append(
            f"semantic_completion_artifact_unreadable:{field}:{type(exc).__name__}"
        )
        return None, {}, blockers
    if not isinstance(payload, (dict, list)):
        blockers.append(f"semantic_completion_artifact_invalid:{field}")
        return None, {}, blockers
    row: dict[str, Any] = {
        "ref": target.relative_to(root).as_posix(),
        "file_sha256": file_sha,
        "byte_size": byte_size,
    }
    if (
        isinstance(payload, dict)
        and payload.get("artifact_type") == "normalized_semantic_intake"
        and payload.get("schema_version") == 2
    ):
        bundle_files: list[dict[str, Any]] = []
        try:
            for ledger in payload.get("ledgers", {}).values():
                if not isinstance(ledger, dict):
                    continue
                relative = Path(str(ledger.get("path") or ""))
                source_ledger = (source.parent / relative).resolve()
                target_ledger = (target.parent / relative).resolve()
                if (
                    relative.is_absolute()
                    or ".." in relative.parts
                    or target.parent not in target_ledger.parents
                ):
                    raise ValueError("contract_v2_ledger_path_unsafe")
                ledger_sha, ledger_size = _copy_verified(
                    source_ledger,
                    target_ledger,
                )
                bundle_files.append({
                    "ref": target_ledger.relative_to(root).as_posix(),
                    "file_sha256": ledger_sha,
                    "byte_size": ledger_size,
                })
            payload = load_seomeat_tz_bundle(target, hydrate=True)
        except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
            blockers.append(
                f"semantic_completion_contract_v2_bundle_invalid:{field}:"
                f"{type(exc).__name__}"
            )
            return None, {}, blockers
        row["bundle_files"] = sorted(
            bundle_files,
            key=lambda item: item["ref"],
        )
    return payload, row, blockers


def _load_persisted_completion_artifact(
    root: Path,
    completion: dict[str, Any],
    prefix: str,
) -> tuple[dict[str, Any] | list[Any] | None, list[str]]:
    blockers: list[str] = []
    reference = completion.get(f"{prefix}_ref")
    if not isinstance(reference, str) or not reference:
        return None, blockers
    path = (root / reference).resolve()
    if root not in path.parents or not path.is_file():
        return None, [f"persisted_semantic_completion_artifact_missing:{prefix}"]
    if sha256_file(path) != completion.get(f"{prefix}_file_sha256"):
        blockers.append(
            f"persisted_semantic_completion_file_hash_mismatch:{prefix}"
        )
    if path.stat().st_size != completion.get(f"{prefix}_byte_size"):
        blockers.append(
            f"persisted_semantic_completion_file_size_mismatch:{prefix}"
        )
    bundle_files = completion.get(f"{prefix}_bundle_files")
    if bundle_files is not None:
        if not isinstance(bundle_files, list):
            blockers.append(
                f"persisted_semantic_completion_bundle_metadata_invalid:{prefix}"
            )
        else:
            for index, row in enumerate(bundle_files, start=1):
                if not isinstance(row, dict):
                    blockers.append(
                        "persisted_semantic_completion_bundle_metadata_invalid:"
                        f"{prefix}:{index}"
                    )
                    continue
                bundle_ref = row.get("ref")
                bundle_path = (root / str(bundle_ref or "")).resolve()
                if root not in bundle_path.parents or not bundle_path.is_file():
                    blockers.append(
                        "persisted_semantic_completion_bundle_file_missing:"
                        f"{prefix}:{index}"
                    )
                    continue
                if sha256_file(bundle_path) != row.get("file_sha256"):
                    blockers.append(
                        "persisted_semantic_completion_bundle_file_hash_mismatch:"
                        f"{prefix}:{index}"
                    )
                if bundle_path.stat().st_size != row.get("byte_size"):
                    blockers.append(
                        "persisted_semantic_completion_bundle_file_size_mismatch:"
                        f"{prefix}:{index}"
                    )
    try:
        payload = read_data(path)
        if (
            isinstance(payload, dict)
            and payload.get("artifact_type") == "normalized_semantic_intake"
            and payload.get("schema_version") == 2
        ):
            payload = load_seomeat_tz_bundle(path, hydrate=True)
    except Exception as exc:
        blockers.append(
            f"persisted_semantic_completion_unreadable:{prefix}:"
            f"{type(exc).__name__}"
        )
        return None, blockers
    if not isinstance(payload, (dict, list)):
        blockers.append(f"persisted_semantic_completion_invalid:{prefix}")
        return None, blockers
    return payload, blockers


def _validate_report_payload(
    key: str,
    report: Any,
    *,
    expected_candidate_sha256: str | None = None,
    expected_units: list[dict[str, Any]] | None = None,
) -> list[str]:
    phase = REPORT_PHASES[key]
    blockers = validate_redundancy_report(
        report,
        expected_phase=phase,
        expected_candidate_sha256=expected_candidate_sha256,
        expected_units=expected_units,
        require_pass=True,
    )
    if not isinstance(report, dict):
        return blockers
    unit_count = report.get("unit_count")
    if not isinstance(unit_count, int) or isinstance(unit_count, bool) or unit_count < 1:
        blockers.append("semantic_redundancy_report_unit_count_invalid")
    else:
        expected_pair_count = unit_count * (unit_count - 1) // 2
        judgments = report.get("judgments")
        judgment_count = len(judgments) if isinstance(judgments, list) else -1
        for field in (
            "pair_inventory_count",
            "required_pair_count",
            "reviewed_pair_count",
        ):
            if report.get(field) != expected_pair_count:
                blockers.append(
                    f"semantic_redundancy_report_pair_formula_mismatch:{field}"
                )
        if judgment_count != expected_pair_count:
            blockers.append("semantic_redundancy_report_judgment_count_mismatch")
    return sorted(set(blockers))


def _validate_report_integrity(key: str, report: Any) -> list[str]:
    """Check persisted report identity without turning a failed gate into corruption."""

    blockers: list[str] = []
    if not isinstance(report, dict):
        return ["semantic_redundancy_report_object_required"]
    if report.get("artifact_type") != "semantic_redundancy_report":
        blockers.append("semantic_redundancy_report_artifact_type_required")
    if report.get("schema_version") != 2:
        blockers.append("semantic_redundancy_report_schema_version_invalid")
    if report.get("phase") != REPORT_PHASES[key]:
        blockers.append("semantic_redundancy_report_phase_mismatch")
    claimed = report.get("report_sha256")
    if not _hash_is_valid(claimed):
        blockers.append("semantic_redundancy_report_hash_missing_or_invalid")
    elif stable_hash(_without_hash(report, "report_sha256")) != claimed:
        blockers.append("semantic_redundancy_report_hash_mismatch")
    return sorted(set(blockers))


def _validate_series_portfolio_report(
    report: Any,
    *,
    expected_document_sha256: str,
    require_pass: bool,
) -> list[str]:
    blockers: list[str] = []
    if not isinstance(report, dict):
        return ["series_portfolio_report_object_required"]
    if report.get("schema_version") != 3:
        blockers.append("series_portfolio_report_schema_invalid")
    if report.get("artifact_type") != "series_final_portfolio_report":
        blockers.append("series_portfolio_report_type_invalid")
    if report.get("report_ordinal") != 2 or report.get("report_scope") != "shared_series":
        blockers.append("series_portfolio_report_scope_invalid")
    claimed = report.get("report_sha256")
    if not _hash_is_valid(claimed):
        blockers.append("series_portfolio_report_hash_missing_or_invalid")
    elif stable_hash(_without_hash(report, "report_sha256")) != claimed:
        blockers.append("series_portfolio_report_hash_mismatch")
    if report.get("portfolio_document_sha256") != expected_document_sha256:
        blockers.append("series_portfolio_document_hash_mismatch")
    topology = report.get("report_topology")
    if (
        not isinstance(topology, dict)
        or topology.get("actual_series_report_count") != 2
        or topology.get("individual_member_report_count") != 0
        or topology.get("within_and_cross_page_checks_combined_in_report_2")
        is not True
    ):
        blockers.append("series_portfolio_report_topology_invalid")
    for prefix, judgments_field in (
        ("within_page_h2", "within_page_judgments"),
        ("cross_page", "cross_page_judgments"),
    ):
        expected = report.get(f"expected_{prefix}_pair_count")
        checked = report.get(f"checked_{prefix}_pair_count")
        judgments = report.get(judgments_field)
        if (
            not isinstance(expected, int)
            or isinstance(expected, bool)
            or expected < 0
            or checked != expected
            or not isinstance(judgments, list)
            or len(judgments) != expected
        ):
            blockers.append(f"series_portfolio_{prefix}_coverage_invalid")
    independent = report.get("independent_review")
    if (
        not isinstance(independent, dict)
        or independent.get("accepted") is not True
        or independent.get("validation_blockers") != []
        or not str(independent.get("checker_run_id") or "").strip()
    ):
        blockers.append("series_portfolio_independent_review_invalid")
    if require_pass and (
        report.get("status") != "pass"
        or report.get("blockers") != []
        or report.get("series_state", {}).get("computed_final_status") != "pass"
    ):
        blockers.append("series_portfolio_report_not_passed")
    return sorted(set(blockers))


def _final_checker_coordination_blockers(
    step_id: str,
    report_key: str,
    report: Any,
    final_checker_run_id: Any,
) -> list[str]:
    """Keep final repetition review and full acceptance in one checker run."""

    if step_id != "final-quality-check" or report_key != "final":
        return []
    checker_id = str(final_checker_run_id or "").strip()
    if not checker_id:
        return ["final_coordinated_checker_run_id_missing"]
    if not isinstance(report, dict) or report.get("reviewer_run_id") != checker_id:
        return ["final_repetition_reviewer_not_final_quality_checker"]
    return []


def _validate_recovery_manifest(payload: Any) -> list[str]:
    blockers: list[str] = []
    if not isinstance(payload, dict):
        return ["recovery_manifest_object_required"]
    if payload.get("schema_version") != 1:
        blockers.append("recovery_manifest_schema_version_invalid")
    if payload.get("artifact_type") != "recovery_manifest":
        blockers.append("recovery_manifest_artifact_type_invalid")
    claimed = payload.get("manifest_sha256")
    if not _hash_is_valid(claimed):
        blockers.append("recovery_manifest_hash_missing_or_invalid")
    elif stable_hash(_without_hash(payload, "manifest_sha256")) != claimed:
        blockers.append("recovery_manifest_hash_mismatch")
    if not isinstance(payload.get("material_id"), str) or not payload["material_id"].strip():
        blockers.append("recovery_manifest_material_id_missing")
    entries = payload.get("entries")
    if not isinstance(entries, list) or not entries:
        blockers.append("recovery_manifest_entries_required")
        entries = []
    roles: list[str] = []
    for index, row in enumerate(entries, start=1):
        if not isinstance(row, dict):
            blockers.append(f"recovery_manifest_entry_invalid:{index}")
            continue
        role = row.get("role")
        if not isinstance(role, str) or not role.strip():
            blockers.append(f"recovery_manifest_entry_role_missing:{index}")
        else:
            roles.append(role)
        if not isinstance(row.get("artifact_ref"), str) or not row["artifact_ref"].strip():
            blockers.append(f"recovery_manifest_entry_ref_missing:{index}")
        package_path = row.get("package_path")
        if (
            not isinstance(package_path, str)
            or not package_path.strip()
            or not _safe_zip_member(package_path)
        ):
            blockers.append(f"recovery_manifest_entry_package_path_invalid:{index}")
        size = row.get("byte_size")
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            blockers.append(f"recovery_manifest_entry_size_invalid:{index}")
        if not _hash_is_valid(row.get("sha256")):
            blockers.append(f"recovery_manifest_entry_hash_invalid:{index}")
    if len(roles) != len(set(roles)):
        blockers.append("recovery_manifest_duplicate_roles")
    package_paths = [
        row.get("package_path") for row in entries if isinstance(row, dict)
    ]
    if len(package_paths) != len(set(package_paths)):
        blockers.append("recovery_manifest_duplicate_package_paths")
    return sorted(set(blockers))


def _safe_zip_member(value: str) -> bool:
    if not value or "\\" in value or value.startswith("/"):
        return False
    parts = Path(value).parts
    return bool(parts) and all(part not in {"", ".", ".."} for part in parts)


def _zip_info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, ZIP_TIMESTAMP)
    info.compress_type = zipfile.ZIP_STORED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    return info


def build_recovery_package(
    package_path: str | Path,
    material_id: str,
    entries: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build a byte-deterministic ZIP that can restore every manifest entry."""

    if not isinstance(material_id, str) or not material_id.strip():
        raise ValueError("material_id is required")
    if not isinstance(entries, list) or not entries:
        raise ValueError("non-empty recovery entries are required")
    normalized: list[tuple[dict[str, Any], bytes]] = []
    seen_roles: set[str] = set()
    seen_paths: set[str] = set()
    for index, raw in enumerate(entries, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f"recovery entry object required: {index}")
        role = str(raw.get("role", "")).strip()
        if not role or role in seen_roles:
            raise ValueError(f"missing or duplicate recovery role: {role!r}")
        source = _ref_path(raw.get("source_ref"), f"entries[{index}].source_ref")
        suffix = source.suffix or ".artifact"
        safe_role = re.sub(r"[^A-Za-z0-9._-]+", "-", role).strip("-._")
        safe_role = safe_role or f"entry-{index:03d}"
        member = str(raw.get("package_path") or f"artifacts/{index:03d}-{safe_role}{suffix}")
        if not _safe_zip_member(member) or member == RECOVERY_MANIFEST_MEMBER:
            raise ValueError(f"unsafe recovery package path: {member!r}")
        if member in seen_paths:
            raise ValueError(f"duplicate recovery package path: {member}")
        seen_roles.add(role)
        seen_paths.add(member)
        data = source.read_bytes()
        normalized.append(({
            "role": role,
            "artifact_ref": str(raw.get("artifact_ref") or f"package:{member}"),
            "package_path": member,
            "byte_size": len(data),
            "sha256": sha256_file(source),
        }, data))
    normalized.sort(key=lambda item: (item[0]["role"], item[0]["package_path"]))
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "recovery_manifest",
        "material_id": material_id.strip(),
        "entries": [row for row, _ in normalized],
    }
    manifest["manifest_sha256"] = stable_hash(manifest)
    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    )
    target = Path(package_path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_STORED) as archive:
            archive.writestr(_zip_info(RECOVERY_MANIFEST_MEMBER), manifest_bytes)
            for row, data in normalized:
                archive.writestr(_zip_info(row["package_path"]), data)
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink()
    package_blockers, verified_manifest = _validate_recovery_package(target)
    if package_blockers or verified_manifest != manifest:
        raise RuntimeError(
            "invalid deterministic recovery package: " + ",".join(package_blockers)
        )
    return {
        "package_ref": str(target),
        "package_sha256": sha256_file(target),
        "package_byte_size": target.stat().st_size,
        "manifest": manifest,
    }


def _validate_recovery_package(
    package_path: str | Path,
) -> tuple[list[str], dict[str, Any] | None]:
    blockers: list[str] = []
    source = Path(package_path).resolve()
    if not source.is_file() or not zipfile.is_zipfile(source):
        return ["recovery_package_zip_required"], None
    try:
        with zipfile.ZipFile(source, "r") as archive:
            infos = archive.infolist()
            names = [info.filename for info in infos]
            if len(names) != len(set(names)):
                blockers.append("recovery_package_duplicate_members")
            for info in infos:
                if not _safe_zip_member(info.filename) or info.is_dir():
                    blockers.append(f"recovery_package_member_unsafe:{info.filename}")
                if info.date_time != ZIP_TIMESTAMP:
                    blockers.append(f"recovery_package_member_timestamp_invalid:{info.filename}")
                if info.compress_type != zipfile.ZIP_STORED:
                    blockers.append(f"recovery_package_member_compression_invalid:{info.filename}")
            if RECOVERY_MANIFEST_MEMBER not in names:
                return sorted(set(blockers + ["recovery_package_manifest_missing"])), None
            try:
                manifest = json.loads(
                    archive.read(RECOVERY_MANIFEST_MEMBER).decode("utf-8")
                )
            except (UnicodeDecodeError, json.JSONDecodeError):
                return sorted(set(blockers + ["recovery_package_manifest_unreadable"])), None
            blockers.extend(_validate_recovery_manifest(manifest))
            entries = manifest.get("entries", []) if isinstance(manifest, dict) else []
            expected_names = {RECOVERY_MANIFEST_MEMBER}
            for index, row in enumerate(entries, start=1):
                if not isinstance(row, dict):
                    continue
                member = row.get("package_path")
                if not isinstance(member, str):
                    continue
                expected_names.add(member)
                if member not in names:
                    blockers.append(f"recovery_package_entry_missing:{index}")
                    continue
                data = archive.read(member)
                if len(data) != row.get("byte_size"):
                    blockers.append(f"recovery_package_entry_size_mismatch:{index}")
                if sha256_bytes(data) != row.get("sha256"):
                    blockers.append(f"recovery_package_entry_hash_mismatch:{index}")
            if set(names) != expected_names:
                blockers.append("recovery_package_unmanifested_members")
    except (OSError, zipfile.BadZipFile):
        return ["recovery_package_unreadable"], None
    return sorted(set(blockers)), manifest if isinstance(manifest, dict) else None


def restore_recovery_package(
    package_path: str | Path,
    destination: str | Path,
) -> dict[str, Any]:
    """Cold-restore a verified package without consulting the original Run Pack."""

    blockers, manifest = _validate_recovery_package(package_path)
    if blockers or manifest is None:
        raise ValueError("recovery package validation failed: " + ",".join(blockers))
    target = Path(destination).expanduser().resolve()
    if target.exists():
        raise FileExistsError(target)
    target.mkdir(parents=True)
    restored: list[dict[str, Any]] = []
    with zipfile.ZipFile(Path(package_path).resolve(), "r") as archive:
        manifest_target = target / RECOVERY_MANIFEST_MEMBER
        manifest_target.write_bytes(archive.read(RECOVERY_MANIFEST_MEMBER))
        for row in manifest["entries"]:
            member_target = (target / row["package_path"]).resolve()
            if target not in member_target.parents:
                raise ValueError(f"recovery member escapes destination: {row['package_path']}")
            member_target.parent.mkdir(parents=True, exist_ok=True)
            member_target.write_bytes(archive.read(row["package_path"]))
            restored.append({
                "role": row["role"],
                "path": str(member_target),
                "byte_size": member_target.stat().st_size,
                "sha256": sha256_file(member_target),
            })
    return {
        "status": "restored",
        "material_id": manifest["material_id"],
        "manifest_sha256": manifest["manifest_sha256"],
        "entries": restored,
    }


def _configured_durable_artifact_path(
    receipt: dict[str, Any],
    *,
    expected_kind: str,
) -> tuple[Path | None, list[str]]:
    """Resolve a durable artifact without trusting a receipt-supplied root/ref."""

    provider = receipt.get("provider")
    if provider not in DURABLE_PROVIDER_ALLOWLIST:
        return None, [
            f"persistence_receipt_provider_not_allowed:{expected_kind}"
        ]
    configured_root = os.environ.get(DURABLE_ROOT_ENV)
    if not isinstance(configured_root, str) or not configured_root.strip():
        return None, [
            f"persistence_provider_configuration_missing:{expected_kind}"
        ]
    try:
        durable_root = Path(configured_root).expanduser().resolve(strict=True)
    except (OSError, RuntimeError):
        return None, [
            f"persistence_provider_configuration_invalid:{expected_kind}"
        ]
    if not durable_root.is_dir():
        return None, [
            f"persistence_provider_configuration_invalid:{expected_kind}"
        ]

    identity_value = receipt.get("persistent_identity")
    version_value = receipt.get("persistent_version")
    if not isinstance(identity_value, str) or not identity_value.strip():
        return None, [
            f"persistence_receipt_persistent_identity_missing:{expected_kind}"
        ]
    if not isinstance(version_value, str) or not version_value.strip():
        return None, [
            f"persistence_receipt_persistent_version_missing:{expected_kind}"
        ]
    if "\\" in identity_value or "\\" in version_value:
        return None, [
            f"persistence_receipt_identity_or_version_unsafe:{expected_kind}"
        ]
    identity = PurePosixPath(identity_value)
    version = PurePosixPath(version_value)
    if (
        identity.is_absolute()
        or not identity.parts
        or any(part in {"", ".", ".."} for part in identity.parts)
        or version.is_absolute()
        or len(version.parts) != 1
        or version.name in {"", ".", ".."}
    ):
        return None, [
            f"persistence_receipt_identity_or_version_unsafe:{expected_kind}"
        ]
    try:
        artifact = (
            durable_root.joinpath(*identity.parts, version.name).resolve(strict=True)
        )
    except (OSError, RuntimeError):
        return None, [f"persistence_receipt_readback_missing:{expected_kind}"]
    if durable_root not in artifact.parents or not artifact.is_file():
        return None, [f"persistence_receipt_readback_missing:{expected_kind}"]
    return artifact, []


def _validate_receipt(
    receipt: Any,
    *,
    expected_kind: str,
    expected_sha256: str,
    expected_size: int,
    snapshot_root: Path | None = None,
    readback_override: Path | None = None,
) -> list[str]:
    blockers: list[str] = []
    if not isinstance(receipt, dict):
        return [f"persistence_receipt_object_required:{expected_kind}"]
    if receipt.get("schema_version") != 1:
        blockers.append(f"persistence_receipt_schema_version_invalid:{expected_kind}")
    if receipt.get("artifact_type") != "persistence_receipt":
        blockers.append(f"persistence_receipt_artifact_type_invalid:{expected_kind}")
    if receipt.get("receipt_kind") != expected_kind:
        blockers.append(f"persistence_receipt_kind_mismatch:{expected_kind}")
    if receipt.get("status") != "persisted":
        blockers.append(f"persistence_receipt_status_invalid:{expected_kind}")
    for field in ("provider", "persistent_identity", "persistent_version"):
        if not isinstance(receipt.get(field), str) or not receipt[field].strip():
            blockers.append(f"persistence_receipt_{field}_missing:{expected_kind}")
    claimed = receipt.get("receipt_sha256")
    if not _hash_is_valid(claimed):
        blockers.append(f"persistence_receipt_hash_missing_or_invalid:{expected_kind}")
    elif stable_hash(_without_hash(receipt, "receipt_sha256")) != claimed:
        blockers.append(f"persistence_receipt_hash_mismatch:{expected_kind}")
    if receipt.get("sha256") != expected_sha256:
        blockers.append(f"persistence_receipt_artifact_hash_mismatch:{expected_kind}")
    if receipt.get("byte_size") != expected_size:
        blockers.append(f"persistence_receipt_artifact_size_mismatch:{expected_kind}")
    if receipt.get("byte_readback_available") is not True:
        blockers.append(f"persistence_receipt_readback_required:{expected_kind}")

    readback, provider_blockers = _configured_durable_artifact_path(
        receipt,
        expected_kind=expected_kind,
    )
    blockers.extend(provider_blockers)
    provider_bytes_valid = False
    if readback is not None:
        actual_sha = sha256_file(readback)
        actual_size = readback.stat().st_size
        if actual_sha != expected_sha256:
            blockers.append(
                f"persistence_receipt_readback_hash_mismatch:{expected_kind}"
            )
        if actual_size != expected_size:
            blockers.append(
                f"persistence_receipt_readback_size_mismatch:{expected_kind}"
            )
        provider_bytes_valid = (
            receipt.get("byte_readback_available") is True
            and not provider_blockers
            and receipt.get("sha256") == expected_sha256
            and receipt.get("byte_size") == expected_size
            and actual_sha == expected_sha256
            and actual_size == expected_size
        )

    # The canonical Run Pack keeps immutable evidence of the bytes actually
    # read through the trusted provider adapter.  A generic receipt ref is not
    # a substitute for this adapter-derived readback.
    if readback_override is not None:
        if not readback_override.is_file():
            blockers.append(
                f"persistence_receipt_snapshot_readback_missing:{expected_kind}"
            )
        else:
            if sha256_file(readback_override) != expected_sha256:
                blockers.append(
                    "persistence_receipt_snapshot_readback_hash_mismatch:"
                    f"{expected_kind}"
                )
            if readback_override.stat().st_size != expected_size:
                blockers.append(
                    "persistence_receipt_snapshot_readback_size_mismatch:"
                    f"{expected_kind}"
                )
    if snapshot_root is not None and readback is not None and provider_bytes_valid:
        suffix = readback.suffix or ".artifact"
        snapshot_sha, snapshot_size = _copy_verified(
            readback,
            snapshot_root / f"readback-{expected_kind}{suffix}",
        )
        if snapshot_sha != expected_sha256:
            blockers.append(
                f"persistence_receipt_snapshot_readback_hash_mismatch:{expected_kind}"
            )
        if snapshot_size != expected_size:
            blockers.append(
                f"persistence_receipt_snapshot_readback_size_mismatch:{expected_kind}"
            )
    return sorted(set(blockers))


def _latest_upstream_bindings(
    run_root: Path,
    active_steps: list[str],
    step_id: str,
) -> dict[str, str]:
    bindings: dict[str, str] = {}
    for upstream_step in active_steps[: active_steps.index(step_id)]:
        attempts = sorted(
            (run_root / "steps" / upstream_step).glob("attempt-*.yaml")
        )
        if not attempts:
            continue
        latest = read_data(attempts[-1])
        candidate_hash = latest.get("candidate_sha256")
        if _hash_is_valid(candidate_hash):
            bindings[upstream_step] = candidate_hash
    return bindings


def _latest_attempt(run_root: Path, step_id: str) -> dict[str, Any] | None:
    paths = sorted((run_root / "steps" / step_id).glob("attempt-*.yaml"))
    return read_data(paths[-1]) if paths else None


def _relative_existing_run_ref(root: Path, path: Path, field: str) -> str:
    """Return a safe ref even when Windows exposes one root through an 8.3 alias."""

    root = root.resolve()
    path = path.resolve()
    try:
        relative = path.relative_to(root)
    except ValueError:
        components: list[str] = []
        cursor = path
        while True:
            try:
                if cursor.exists() and root.exists() and os.path.samefile(cursor, root):
                    return PurePosixPath(*reversed(components)).as_posix() or "."
            except OSError:
                pass
            parent = cursor.parent
            if parent == cursor:
                break
            components.append(cursor.name)
            cursor = parent
        raise ValueError(f"{field} must stay inside the Run Pack")
    return relative.as_posix() or "."


def _producer_candidate_asset_binding(
    root: Path,
    attempt: dict[str, Any],
    asset_id: str,
    asset_sha256: str,
) -> tuple[str | None, list[str]]:
    """Bind an asset either directly or through a passed asset manifest."""

    candidate_sha256 = str(attempt.get("candidate_sha256") or "")
    candidate_ref = str(attempt.get("candidate_ref") or "")
    if not SHA256_RE.fullmatch(asset_sha256):
        return None, ["asset_hash_invalid"]
    if not SHA256_RE.fullmatch(candidate_sha256):
        return None, ["producer_candidate_hash_invalid"]
    if candidate_sha256 == asset_sha256:
        return "direct_asset", []
    if not candidate_ref:
        return None, ["producer_candidate_ref_missing"]
    candidate_path = (root / candidate_ref).resolve()
    try:
        _relative_existing_run_ref(
            root, candidate_path, "visual_producer_candidate"
        )
    except ValueError:
        return None, ["producer_candidate_ref_unsafe"]
    if not candidate_path.is_file():
        return None, ["producer_candidate_missing"]
    if sha256_file(candidate_path) != candidate_sha256:
        return None, ["producer_candidate_hash_mismatch"]
    try:
        candidate_payload = read_data(candidate_path)
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError):
        return None, ["producer_candidate_asset_not_bound"]
    if not isinstance(candidate_payload, dict):
        return None, ["producer_candidate_asset_not_bound"]
    candidate_assets = candidate_payload.get("assets")
    if not isinstance(candidate_assets, list):
        return None, ["producer_candidate_asset_not_bound"]
    matches = [
        row
        for row in candidate_assets
        if isinstance(row, dict)
        and str(row.get("id") or "") == asset_id
        and row.get("sha256") == asset_sha256
    ]
    if len(matches) != 1:
        return None, ["producer_candidate_asset_not_bound"]
    return "asset_manifest", []


def _safe_run_directory(root: Path, value: Any, field: str) -> Path:
    root = root.resolve()
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty relative directory")
    relative = Path(value)
    resolved = (root / relative).resolve()
    try:
        _relative_existing_run_ref(root, resolved, field)
    except ValueError:
        inside = False
    else:
        inside = True
    if relative.is_absolute() or ".." in relative.parts or not inside or not resolved.is_dir():
        raise ValueError(f"{field} must resolve to a Run Pack directory")
    return resolved


def _snapshot_visual_acceptance(
    root: Path,
    target_root: Path,
    supplied: Any,
    *,
    active_steps: list[str],
    accepted_path: Path | None,
) -> tuple[dict[str, Any], list[str]]:
    root = root.resolve()
    target_root = target_root.resolve()
    blockers: list[str] = []
    if not isinstance(supplied, dict):
        return {}, ["visual_acceptance_evidence_missing"]
    try:
        manifest_source = _ref_path(
            supplied.get("manifest_ref"),
            "visual_acceptance.manifest_ref",
            base=root,
        )
        qa_source = _ref_path(
            supplied.get("qa_report_ref"),
            "visual_acceptance.qa_report_ref",
            base=root,
        )
        base_dir = _safe_run_directory(
            root,
            supplied.get("base_dir_ref"),
            "visual_acceptance.base_dir_ref",
        )
        manifest_target = target_root / "visual-manifest.json"
        qa_target = target_root / "visual-qa-report.json"
        manifest_file_sha, manifest_size = _copy_verified(
            manifest_source, manifest_target
        )
        qa_file_sha, qa_size = _copy_verified(qa_source, qa_target)
        manifest = read_data(manifest_target)
        qa_report = read_data(qa_target)
    except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
        detail = str(exc).strip().replace(":", "_").replace(" ", "_")
        return {}, [
            f"visual_acceptance_unreadable:{type(exc).__name__}:{detail}"
        ]
    if not isinstance(manifest, dict):
        return {}, ["visual_manifest_object_required"]
    if not isinstance(qa_report, dict):
        return {}, ["visual_qa_report_object_required"]
    try:
        final_content = (
            accepted_path.read_text(encoding="utf-8")
            if accepted_path is not None and accepted_path.is_file()
            else ""
        )
    except (OSError, UnicodeError) as exc:
        final_content = ""
        blockers.append(f"visual_acceptance_content_unreadable:{type(exc).__name__}")
    recomputed = validate_visual_manifest(manifest, base_dir, final_content)
    if recomputed.get("status") != "pass":
        blockers.extend(
            f"visual_manifest:{value}" for value in recomputed.get("blockers", [])
        )
    if qa_report.get("acceptance_scope") != "diagnostic_only":
        blockers.append("visual_qa_acceptance_scope_invalid")
    if qa_report.get("status") != "pass":
        blockers.append("visual_qa_report_not_passed")
    claimed_qa_hash = qa_report.get("report_sha256")
    if claimed_qa_hash != stable_hash(_without_hash(qa_report, "report_sha256")):
        blockers.append("visual_qa_report_hash_mismatch")
    if claimed_qa_hash != recomputed.get("report_sha256"):
        blockers.append("visual_qa_report_stale")

    canonical_assets: list[dict[str, Any]] = []
    for index, asset in enumerate(manifest.get("assets", []), start=1):
        if not isinstance(asset, dict):
            blockers.append(f"visual_asset_invalid:{index}")
            continue
        asset_id = str(asset.get("id") or index)
        binding = asset.get("accepted_candidate")
        if not isinstance(binding, dict):
            blockers.append(f"visual_candidate_binding_missing:{asset_id}")
            continue
        producer_step = str(binding.get("producer_step_id") or "")
        producer_attempt = _latest_attempt(root, producer_step)
        if producer_step not in {"generate-raster-visuals", "create-svg-or-chart"}:
            blockers.append(f"visual_candidate_producer_invalid:{asset_id}")
        elif producer_step not in active_steps:
            blockers.append(f"visual_candidate_producer_inactive:{asset_id}")
        elif not isinstance(producer_attempt, dict):
            blockers.append(f"visual_candidate_attempt_missing:{asset_id}")
        else:
            if producer_attempt.get("decision", {}).get("status") != "passed":
                blockers.append(f"visual_candidate_attempt_not_passed:{asset_id}")
            if producer_attempt.get("execution_number") != binding.get(
                "producer_execution_number"
            ):
                blockers.append(f"visual_candidate_execution_mismatch:{asset_id}")
            if producer_attempt.get("candidate_sha256") != binding.get(
                "candidate_sha256"
            ):
                blockers.append(f"visual_candidate_hash_mismatch:{asset_id}")
        relative = Path(str(asset.get("path") or ""))
        working_path = (base_dir / relative).resolve()
        try:
            _relative_existing_run_ref(
                base_dir,
                working_path,
                f"visual_asset.{asset_id}.path",
            )
        except ValueError:
            working_inside_base = False
        else:
            working_inside_base = True
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or not working_inside_base
            or not working_path.is_file()
        ):
            blockers.append(f"visual_working_asset_missing:{asset_id}")
            continue
        actual_sha = sha256_file(working_path)
        actual_size = working_path.stat().st_size
        if actual_sha != asset.get("sha256"):
            blockers.append(f"visual_working_asset_hash_mismatch:{asset_id}")
        binding_mode: str | None = None
        if isinstance(producer_attempt, dict):
            binding_mode, binding_blockers = (
                _producer_candidate_asset_binding(
                    root,
                    producer_attempt,
                    asset_id,
                    actual_sha,
                )
            )
            blockers.extend(
                f"visual_asset_candidate_binding:{asset_id}:{value}"
                for value in binding_blockers
            )
        asset_target = (
            target_root
            / "visual-assets"
            / f"{index:03d}-{working_path.name}"
        )
        snapshot_sha, snapshot_size = _copy_verified(working_path, asset_target)
        canonical_assets.append({
            "id": asset_id,
            "working_ref": _relative_existing_run_ref(
                root, working_path, f"visual_asset.{asset_id}.working_ref"
            ),
            "working_sha256": actual_sha,
            "working_byte_size": actual_size,
            "snapshot_ref": _relative_existing_run_ref(
                root, asset_target, f"visual_asset.{asset_id}.snapshot_ref"
            ),
            "snapshot_sha256": snapshot_sha,
            "snapshot_byte_size": snapshot_size,
            "producer_step_id": producer_step,
            "producer_execution_number": binding.get("producer_execution_number"),
            "producer_candidate_sha256": binding.get("candidate_sha256"),
            "producer_asset_sha256": actual_sha,
            "producer_binding_mode": binding_mode,
        })
    canonical = {
        "manifest_ref": _relative_existing_run_ref(
            root, manifest_target, "visual_acceptance.manifest_ref"
        ),
        "manifest_file_sha256": manifest_file_sha,
        "manifest_byte_size": manifest_size,
        "qa_report_ref": _relative_existing_run_ref(
            root, qa_target, "visual_acceptance.qa_report_ref"
        ),
        "qa_report_file_sha256": qa_file_sha,
        "qa_report_byte_size": qa_size,
        "qa_report_sha256": qa_report.get("report_sha256"),
        "base_dir_ref": _relative_existing_run_ref(
            root, base_dir, "visual_acceptance.base_dir_ref"
        ),
        "assets": canonical_assets,
    }
    canonical["acceptance_sha256"] = stable_hash(canonical)
    return canonical, sorted(set(blockers))


def _validate_persisted_visual_acceptance(
    root: Path,
    value: Any,
    *,
    active_steps: list[str],
    accepted_path: Path | None,
) -> list[str]:
    root = root.resolve()
    if not isinstance(value, dict):
        return ["persisted_visual_acceptance_missing"]
    blockers: list[str] = []
    if stable_hash(_without_hash(value, "acceptance_sha256")) != value.get(
        "acceptance_sha256"
    ):
        blockers.append("persisted_visual_acceptance_hash_mismatch")
    for prefix in ("manifest", "qa_report"):
        path = (root / str(value.get(f"{prefix}_ref") or "")).resolve()
        try:
            _relative_existing_run_ref(root, path, f"persisted_visual_{prefix}")
        except ValueError:
            path_inside_root = False
        else:
            path_inside_root = True
        if not path_inside_root or not path.is_file():
            blockers.append(f"persisted_visual_{prefix}_missing")
            continue
        if sha256_file(path) != value.get(f"{prefix}_file_sha256"):
            blockers.append(f"persisted_visual_{prefix}_file_hash_mismatch")
        if path.stat().st_size != value.get(f"{prefix}_byte_size"):
            blockers.append(f"persisted_visual_{prefix}_size_mismatch")
    try:
        base_dir = _safe_run_directory(
            root, value.get("base_dir_ref"), "visual_acceptance.base_dir_ref"
        )
        manifest = read_data(root / str(value.get("manifest_ref")))
        qa_report = read_data(root / str(value.get("qa_report_ref")))
        final_content = (
            accepted_path.read_text(encoding="utf-8")
            if accepted_path is not None and accepted_path.is_file()
            else ""
        )
    except Exception as exc:
        blockers.append(f"persisted_visual_acceptance_unreadable:{type(exc).__name__}")
        return sorted(set(blockers))
    recomputed = validate_visual_manifest(manifest, base_dir, final_content)
    if recomputed.get("status") != "pass":
        blockers.extend(
            f"persisted_visual_manifest:{row}"
            for row in recomputed.get("blockers", [])
        )
    if not isinstance(qa_report, dict) or qa_report.get("status") != "pass":
        blockers.append("persisted_visual_qa_not_passed")
    elif qa_report.get("report_sha256") != recomputed.get("report_sha256"):
        blockers.append("persisted_visual_qa_stale")
    for row in value.get("assets", []):
        if not isinstance(row, dict):
            blockers.append("persisted_visual_asset_binding_invalid")
            continue
        asset_id = row.get("id")
        for kind in ("working", "snapshot"):
            path = (root / str(row.get(f"{kind}_ref") or "")).resolve()
            try:
                _relative_existing_run_ref(
                    root, path, f"persisted_visual_{kind}_asset"
                )
            except ValueError:
                path_inside_root = False
            else:
                path_inside_root = True
            if not path_inside_root or not path.is_file():
                blockers.append(f"persisted_visual_{kind}_asset_missing:{asset_id}")
                continue
            if sha256_file(path) != row.get(f"{kind}_sha256"):
                blockers.append(f"persisted_visual_{kind}_asset_hash_mismatch:{asset_id}")
            if path.stat().st_size != row.get(f"{kind}_byte_size"):
                blockers.append(f"persisted_visual_{kind}_asset_size_mismatch:{asset_id}")
        producer_step = str(row.get("producer_step_id") or "")
        attempt = _latest_attempt(root, producer_step)
        if producer_step not in active_steps or not isinstance(attempt, dict):
            blockers.append(f"persisted_visual_producer_attempt_missing:{asset_id}")
        elif (
            attempt.get("decision", {}).get("status") != "passed"
            or attempt.get("execution_number") != row.get("producer_execution_number")
            or attempt.get("candidate_sha256") != row.get("producer_candidate_sha256")
        ):
            blockers.append(f"persisted_visual_producer_binding_stale:{asset_id}")
        working_sha = row.get("working_sha256")
        if working_sha != row.get("producer_asset_sha256"):
            blockers.append(
                f"persisted_visual_producer_asset_hash_mismatch:{asset_id}"
            )
        if isinstance(attempt, dict):
            binding_mode, binding_blockers = _producer_candidate_asset_binding(
                root,
                attempt,
                str(asset_id),
                str(working_sha or ""),
            )
            blockers.extend(
                f"persisted_visual_asset_candidate_binding:{asset_id}:{value}"
                for value in binding_blockers
            )
            if binding_mode != row.get("producer_binding_mode"):
                blockers.append(
                    f"persisted_visual_candidate_binding_mode_mismatch:{asset_id}"
                )
    return sorted(set(blockers))


def _route_delivery_contract(root: Path) -> tuple[str, str]:
    route_path = root / "route-card.yaml"
    route = read_data(route_path) if route_path.is_file() else {}
    family = str(route.get("family") or "article")
    default_page_function = {
        "article": "informational_article",
        "commercial": "commercial_landing",
        "rating": "comparison_rating",
    }.get(family, "informational_article")
    return (
        str(route.get("delivery_shape") or "markdown"),
        str(route.get("page_function") or default_page_function),
    )


def _delivery_visual_manifest(
    root: Path,
    visual_acceptance: Any,
) -> tuple[dict[str, Any] | None, list[str]]:
    if visual_acceptance is None:
        return None, []
    if not isinstance(visual_acceptance, dict):
        return None, ["delivery_html_visual_acceptance_invalid"]
    manifest_path = (
        root / str(visual_acceptance.get("manifest_ref") or "")
    ).resolve()
    if root not in manifest_path.parents or not manifest_path.is_file():
        return None, ["delivery_html_visual_manifest_missing"]
    if sha256_file(manifest_path) != visual_acceptance.get(
        "manifest_file_sha256"
    ):
        return None, ["delivery_html_visual_manifest_hash_mismatch"]
    try:
        manifest = read_data(manifest_path)
    except Exception as exc:
        return None, [f"delivery_html_visual_manifest_unreadable:{type(exc).__name__}"]
    if not isinstance(manifest, dict):
        return None, ["delivery_html_visual_manifest_object_required"]
    return manifest, []


def _delivery_asset_target(target_root: Path, value: Any) -> Path:
    reference = str(value or "")
    relative = PurePosixPath(reference)
    if (
        not reference
        or relative.is_absolute()
        or relative.as_posix() != reference
        or any(part in {"", ".", ".."} for part in relative.parts)
    ):
        raise ValueError("delivery_visual_asset_path_unsafe")
    target = (target_root / Path(*relative.parts)).resolve()
    if target_root.resolve() not in target.parents:
        raise ValueError("delivery_visual_asset_path_unsafe")
    return target


def _snapshot_delivery_visual_assets(
    root: Path,
    target_root: Path,
    visual_manifest: dict[str, Any] | None,
    visual_acceptance: Any,
    *,
    reserved_targets: set[Path],
) -> list[str]:
    """Copy manifest-bound visuals beside delivery HTML at their public paths."""

    if visual_manifest is None:
        return []
    if not isinstance(visual_acceptance, dict):
        return ["delivery_visual_acceptance_invalid"]
    accepted_rows = visual_acceptance.get("assets")
    if not isinstance(accepted_rows, list):
        return ["delivery_visual_acceptance_assets_invalid"]
    accepted_by_id = {
        str(row.get("id")): row
        for row in accepted_rows
        if isinstance(row, dict) and row.get("id")
    }
    blockers: list[str] = []
    for index, asset in enumerate(visual_manifest.get("assets") or [], start=1):
        if not isinstance(asset, dict):
            blockers.append(f"delivery_visual_asset_invalid:{index}")
            continue
        asset_id = str(asset.get("id") or index)
        accepted = accepted_by_id.get(asset_id)
        if not isinstance(accepted, dict):
            blockers.append(f"delivery_visual_asset_acceptance_missing:{asset_id}")
            continue
        try:
            source = _ref_path(
                accepted.get("snapshot_ref"),
                f"delivery_visual_asset.{asset_id}.snapshot_ref",
                base=root,
            )
            if root.resolve() not in source.parents:
                raise ValueError("snapshot outside run root")
            expected_sha = str(asset.get("sha256") or "")
            if (
                not SHA256_RE.fullmatch(expected_sha)
                or accepted.get("snapshot_sha256") != expected_sha
                or sha256_file(source) != expected_sha
            ):
                blockers.append(f"delivery_visual_asset_hash_mismatch:{asset_id}")
                continue
            target = _delivery_asset_target(target_root, asset.get("path"))
            if target in reserved_targets:
                blockers.append(f"delivery_visual_asset_path_collision:{asset_id}")
                continue
            copied_sha, _ = _copy_verified(source, target)
            if copied_sha != expected_sha:
                blockers.append(f"delivery_visual_asset_copy_mismatch:{asset_id}")
        except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
            blockers.append(
                f"delivery_visual_asset_unreadable:{asset_id}:{type(exc).__name__}"
            )
    return sorted(set(blockers))


def _validate_delivery_visual_assets(
    html_path: Path,
    visual_manifest: dict[str, Any] | None,
) -> list[str]:
    if visual_manifest is None:
        return []
    blockers: list[str] = []
    target_root = html_path.resolve().parent
    for index, asset in enumerate(visual_manifest.get("assets") or [], start=1):
        if not isinstance(asset, dict):
            blockers.append(f"delivery_visual_asset_invalid:{index}")
            continue
        asset_id = str(asset.get("id") or index)
        try:
            target = _delivery_asset_target(target_root, asset.get("path"))
        except ValueError:
            blockers.append(f"delivery_visual_asset_path_unsafe:{asset_id}")
            continue
        if not target.is_file():
            blockers.append(f"delivery_visual_asset_missing:{asset_id}")
            continue
        if sha256_file(target) != asset.get("sha256"):
            blockers.append(f"delivery_visual_asset_hash_mismatch:{asset_id}")
    return sorted(set(blockers))


def _snapshot_html_delivery(
    root: Path,
    target_root: Path,
    supplied: Any,
    *,
    accepted_path: Path | None,
    visual_acceptance: Any,
    page_function: str,
    delivery_shape: str,
) -> tuple[dict[str, Any], list[str]]:
    """Snapshot and validate the exact HTML paired with accepted Markdown."""

    root = root.resolve()
    target_root = target_root.resolve()
    blockers: list[str] = []
    if not isinstance(supplied, dict):
        return {}, ["delivery_html_evidence_missing"]
    try:
        html_source = _ref_path(
            supplied.get("html_ref"),
            "delivery_html.html_ref",
            base=root,
        )
        manifest_source = _ref_path(
            supplied.get("manifest_ref"),
            "delivery_html.manifest_ref",
            base=root,
        )
        html_target = target_root / "delivery.html"
        manifest_target = target_root / "delivery-html-manifest.json"
        html_file_sha, html_size = _copy_verified(html_source, html_target)
        manifest_file_sha, manifest_size = _copy_verified(
            manifest_source,
            manifest_target,
        )
        html_document = html_target.read_text(encoding="utf-8")
        manifest = read_data(manifest_target)
        accepted_markdown = (
            accepted_path.read_text(encoding="utf-8")
            if accepted_path is not None and accepted_path.is_file()
            else ""
        )
    except (ValueError, FileNotFoundError, RuntimeError, OSError, UnicodeError) as exc:
        return {}, [f"delivery_html_unreadable:{type(exc).__name__}"]
    if not isinstance(manifest, dict):
        return {}, ["delivery_html_manifest_object_required"]
    visual_manifest, visual_blockers = _delivery_visual_manifest(
        root,
        visual_acceptance,
    )
    blockers.extend(visual_blockers)
    blockers.extend(
        _snapshot_delivery_visual_assets(
            root,
            target_root,
            visual_manifest,
            visual_acceptance,
            reserved_targets={html_target.resolve(), manifest_target.resolve()},
        )
    )
    validation = validate_html_delivery(
        accepted_markdown,
        html_document,
        manifest,
        visual_manifest,
    )
    blockers.extend(
        f"delivery_html:{value}" for value in validation.get("blockers", [])
    )
    if page_function not in HTML_PAGE_FUNCTIONS:
        blockers.append("delivery_html_route_page_function_invalid")
    elif manifest.get("page_function") != page_function:
        blockers.append("delivery_html_page_function_mismatch")
    if delivery_shape not in {"html", "html_and_markdown"}:
        blockers.append("delivery_html_route_shape_invalid")
    canonical = {
        "html_ref": _relative_existing_run_ref(
            root,
            html_target,
            "delivery_html.html_ref",
        ),
        "html_file_sha256": html_file_sha,
        "html_byte_size": html_size,
        "manifest_ref": _relative_existing_run_ref(
            root,
            manifest_target,
            "delivery_html.manifest_ref",
        ),
        "manifest_file_sha256": manifest_file_sha,
        "manifest_byte_size": manifest_size,
        "manifest_sha256": manifest.get("manifest_sha256"),
        "content_sha256": manifest.get("content_sha256"),
        "page_function": manifest.get("page_function"),
        "delivery_shape": delivery_shape,
    }
    canonical["acceptance_sha256"] = stable_hash(canonical)
    return canonical, sorted(set(blockers))


def _validate_persisted_html_delivery(
    root: Path,
    value: Any,
    *,
    accepted_path: Path | None,
    visual_acceptance: Any,
    page_function: str,
    delivery_shape: str,
) -> list[str]:
    root = root.resolve()
    if not isinstance(value, dict):
        return ["persisted_delivery_html_missing"]
    blockers: list[str] = []
    if stable_hash(_without_hash(value, "acceptance_sha256")) != value.get(
        "acceptance_sha256"
    ):
        blockers.append("persisted_delivery_html_acceptance_hash_mismatch")
    paths: dict[str, Path] = {}
    for prefix in ("html", "manifest"):
        path = (root / str(value.get(f"{prefix}_ref") or "")).resolve()
        paths[prefix] = path
        if root not in path.parents or not path.is_file():
            blockers.append(f"persisted_delivery_html_{prefix}_missing")
            continue
        if sha256_file(path) != value.get(f"{prefix}_file_sha256"):
            blockers.append(f"persisted_delivery_html_{prefix}_hash_mismatch")
        if path.stat().st_size != value.get(f"{prefix}_byte_size"):
            blockers.append(f"persisted_delivery_html_{prefix}_size_mismatch")
    if not all(path.is_file() for path in paths.values()):
        return sorted(set(blockers))
    try:
        accepted_markdown = (
            accepted_path.read_text(encoding="utf-8")
            if accepted_path is not None and accepted_path.is_file()
            else ""
        )
        html_document = paths["html"].read_text(encoding="utf-8")
        manifest = read_data(paths["manifest"])
    except Exception as exc:
        blockers.append(f"persisted_delivery_html_unreadable:{type(exc).__name__}")
        return sorted(set(blockers))
    if not isinstance(manifest, dict):
        blockers.append("persisted_delivery_html_manifest_object_required")
        return sorted(set(blockers))
    visual_manifest, visual_blockers = _delivery_visual_manifest(
        root,
        visual_acceptance,
    )
    blockers.extend("persisted_" + blocker for blocker in visual_blockers)
    blockers.extend(
        "persisted_" + blocker
        for blocker in _validate_delivery_visual_assets(
            paths["html"],
            visual_manifest,
        )
    )
    validation = validate_html_delivery(
        accepted_markdown,
        html_document,
        manifest,
        visual_manifest,
    )
    blockers.extend(
        f"persisted_delivery_html:{value}"
        for value in validation.get("blockers", [])
    )
    if value.get("manifest_sha256") != manifest.get("manifest_sha256"):
        blockers.append("persisted_delivery_html_manifest_binding_mismatch")
    if value.get("content_sha256") != manifest.get("content_sha256"):
        blockers.append("persisted_delivery_html_content_binding_mismatch")
    if (
        page_function not in HTML_PAGE_FUNCTIONS
        or value.get("page_function") != page_function
        or manifest.get("page_function") != page_function
    ):
        blockers.append("persisted_delivery_html_page_function_mismatch")
    if (
        delivery_shape not in {"html", "html_and_markdown"}
        or value.get("delivery_shape") != delivery_shape
    ):
        blockers.append("persisted_delivery_html_route_shape_mismatch")
    return sorted(set(blockers))


def _attempt_candidate_path(
    run_root: Path,
    step_id: str,
    attempt: Any,
    *,
    report_key: str,
) -> tuple[Path | None, list[str]]:
    if not isinstance(attempt, dict):
        return None, [
            f"report_candidate_attempt_missing:{report_key}:{step_id}"
        ]
    candidate_ref = attempt.get("candidate_ref")
    candidate_path = (run_root / str(candidate_ref or "")).resolve()
    if run_root not in candidate_path.parents or not candidate_path.is_file():
        return None, [
            f"report_candidate_snapshot_missing:{report_key}:{step_id}"
        ]
    actual_sha = sha256_file(candidate_path)
    if actual_sha != attempt.get("candidate_sha256"):
        return None, [
            f"report_candidate_snapshot_hash_mismatch:{report_key}:{step_id}"
        ]
    return candidate_path, []


def _candidate_units_and_hash(
    report_key: str,
    candidate_path: Path,
) -> tuple[str | None, list[dict[str, Any]] | None, list[str]]:
    try:
        if report_key == "structure":
            blueprint = read_data(candidate_path)
            blocks = blueprint.get("blocks") if isinstance(blueprint, dict) else None
            units = blueprint_units(blocks)
            candidate_sha = stable_hash(units)
        else:
            units = segment_markdown(candidate_path.read_text(encoding="utf-8"))
            candidate_sha = sha256_file(candidate_path)
    except (OSError, UnicodeError, ValueError, TypeError, json.JSONDecodeError) as exc:
        return None, None, [
            f"report_candidate_unreadable:{report_key}:{type(exc).__name__}"
        ]
    return candidate_sha, units, []


def _resolve_report_candidate(
    run_root: Path,
    active_steps: list[str],
    step_id: str,
    report_key: str,
    *,
    current_candidate_path: Path | None = None,
    current_candidate_sha256: str | None = None,
) -> tuple[Path | None, dict[str, Any], list[str]]:
    """Resolve the immutable bytes that independently define a report task."""

    candidate_step = REPORT_CANDIDATE_STEPS.get(report_key)
    if candidate_step is None:
        return None, {}, [f"report_candidate_binding_unsupported:{report_key}"]
    if step_id == candidate_step and current_candidate_path is not None:
        candidate_path = current_candidate_path.resolve()
        if not candidate_path.is_file():
            return None, {}, [
                f"report_candidate_snapshot_missing:{report_key}:{candidate_step}"
            ]
        actual_sha = sha256_file(candidate_path)
        if current_candidate_sha256 is not None and actual_sha != current_candidate_sha256:
            return None, {}, [
                f"report_candidate_snapshot_hash_mismatch:{report_key}:{candidate_step}"
            ]
        return candidate_path, {
            "source_step": candidate_step,
            "source_execution_number": None,
            "source_candidate_sha256": actual_sha,
        }, []
    if candidate_step not in active_steps:
        return None, {}, [
            f"report_candidate_step_inactive:{report_key}:{candidate_step}"
        ]
    attempt = _latest_attempt(run_root, candidate_step)
    candidate_path, blockers = _attempt_candidate_path(
        run_root,
        candidate_step,
        attempt,
        report_key=report_key,
    )
    metadata = {
        "source_step": candidate_step,
        "source_execution_number": attempt.get("execution_number")
        if isinstance(attempt, dict)
        else None,
        "source_candidate_sha256": attempt.get("candidate_sha256")
        if isinstance(attempt, dict)
        else None,
    }
    return candidate_path, metadata, blockers


def _validate_final_report_producer_bindings(
    run_root: Path,
    active_steps: list[str],
    canonical_reports: dict[str, Any],
    *,
    current_step_id: str | None = None,
    current_producer_run_id: str | None = None,
) -> list[str]:
    blockers: list[str] = []
    producer_lineage = {
        str(attempt.get("producer_run_id"))
        for upstream_step in active_steps
        if upstream_step != "final-quality-check"
        for attempt_path in sorted(
            (run_root / "steps" / upstream_step).glob("attempt-*.yaml")
        )
        for attempt in [read_data(attempt_path)]
        if isinstance(attempt, dict)
        and isinstance(attempt.get("producer_run_id"), str)
        and attempt["producer_run_id"].strip()
    }
    if isinstance(current_producer_run_id, str) and current_producer_run_id.strip():
        producer_lineage.add(current_producer_run_id.strip())
    for key, producer_step in REPORT_PRODUCER_STEPS.items():
        if producer_step not in active_steps:
            continue
        if producer_step == current_step_id:
            expected_producer = str(current_producer_run_id or "").strip()
            if not expected_producer:
                blockers.append(
                    f"final_report_current_producer_missing:{key}:{producer_step}"
                )
                continue
        else:
            upstream = _latest_attempt(run_root, producer_step)
            if not isinstance(upstream, dict):
                blockers.append(
                    f"final_report_upstream_attempt_missing:{key}:{producer_step}"
                )
                continue
            expected_producer = str(upstream.get("producer_run_id") or "").strip()
        report_row = canonical_reports.get(key)
        if not isinstance(report_row, dict):
            continue
        report_path = (run_root / str(report_row.get("ref", ""))).resolve()
        if run_root not in report_path.parents or not report_path.is_file():
            continue
        report = read_data(report_path)
        if not isinstance(report, dict):
            continue
        if report.get("producer_run_id") != expected_producer:
            blockers.append(f"final_report_producer_binding_mismatch:{key}")
        if report.get("reviewer_run_id") in producer_lineage:
            blockers.append(f"final_report_reviewer_in_producer_lineage:{key}")
    return sorted(set(blockers))


def snapshot_and_validate_step_evidence(
    run_root: str | Path,
    step_id: str,
    execution_number: int,
    evidence_manifest: Any,
    *,
    candidate_sha256: str,
    active_steps: list[str],
    candidate_path: str | Path | None = None,
    final_checker_run_id: str | None = None,
    current_producer_run_id: str | None = None,
) -> dict[str, Any]:
    """Snapshot all gate evidence and return its immutable Run Pack binding.

    Invalid evidence is still snapshotted when possible.  The returned blocker
    codes are merged into the checker result so an attempt cannot pass merely
    because its checker declared success.
    """

    root = Path(run_root).resolve()
    series_final_quality = _series_final_quality_active(step_id, active_steps)
    required = _step_report_requirements(step_id, active_steps)
    blockers: list[str] = []
    if not isinstance(evidence_manifest, dict):
        evidence_manifest = {}
        if required:
            blockers.append(f"step_evidence_manifest_missing:{step_id}")
    if evidence_manifest and evidence_manifest.get("schema_version") != 1:
        blockers.append("step_evidence_manifest_schema_version_invalid")
    if evidence_manifest and evidence_manifest.get("artifact_type") != "step_evidence_manifest":
        blockers.append("step_evidence_manifest_artifact_type_invalid")

    target_root = (
        root
        / "steps"
        / step_id
        / "artifacts"
        / f"evidence-{execution_number}"
    )
    target_root.mkdir(parents=True, exist_ok=True)
    canonical: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "step_evidence_manifest",
        "step_id": step_id,
        "execution_number": execution_number,
        "upstream_candidate_sha256": _latest_upstream_bindings(
            root, active_steps, step_id
        ),
        "redundancy_reports": {},
    }
    current_candidate_path = (
        Path(candidate_path).resolve() if candidate_path is not None else None
    )

    supplied_reports = evidence_manifest.get("redundancy_reports", {})
    if not isinstance(supplied_reports, dict):
        blockers.append("step_evidence_redundancy_reports_invalid")
        supplied_reports = {}
    for key in required:
        if key not in supplied_reports:
            blockers.append(f"step_evidence_redundancy_report_missing:{key}")
    validated_reports: dict[str, Any] = {}
    for key, row in supplied_reports.items():
        if key not in REPORT_PHASES:
            blockers.append(f"step_evidence_redundancy_report_key_invalid:{key}")
            continue
        try:
            source = _ref_path(
                _entry_ref(row, f"redundancy_reports.{key}"),
                key,
                base=root,
            )
            suffix = (
                source.suffix
                if source.suffix.lower() in {".json", ".yaml", ".yml"}
                else ".json"
            )
            target = target_root / f"redundancy-{key}{suffix}"
            file_hash, byte_size = _copy_verified(source, target)
            report = read_data(target)
        except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
            blockers.append(
                f"step_evidence_redundancy_report_unreadable:{key}:{type(exc).__name__}"
            )
            continue
        expected_candidate: str | None = None
        expected_units: list[dict[str, Any]] | None = None
        source_metadata: dict[str, Any] = {}
        if key in FINAL_REPORT_KEYS:
            (
                report_candidate_path,
                source_metadata,
                candidate_blockers,
            ) = _resolve_report_candidate(
                root,
                active_steps,
                step_id,
                key,
                current_candidate_path=current_candidate_path,
                current_candidate_sha256=candidate_sha256,
            )
            blockers.extend(candidate_blockers)
            if report_candidate_path is not None:
                (
                    expected_candidate,
                    expected_units,
                    candidate_blockers,
                ) = _candidate_units_and_hash(key, report_candidate_path)
                blockers.extend(candidate_blockers)
        for blocker in _validate_report_payload(
            key,
            report,
            expected_candidate_sha256=expected_candidate,
            expected_units=expected_units,
        ):
            blockers.append(f"{key}:{blocker}")
        blockers.extend(
            _final_checker_coordination_blockers(
                step_id,
                key,
                report,
                final_checker_run_id,
            )
        )
        validated_reports[key] = report
        canonical["redundancy_reports"][key] = {
            "ref": target.relative_to(root).as_posix(),
            "file_sha256": file_hash,
            "byte_size": byte_size,
            "report_sha256": report.get("report_sha256") if isinstance(report, dict) else None,
            "candidate_sha256": (
                report.get("candidate_sha256")
                if isinstance(report, dict)
                else None
            ),
            "phase": report.get("phase") if isinstance(report, dict) else None,
            "reviewer_run_id": (
                report.get("reviewer_run_id")
                if isinstance(report, dict)
                else None
            ),
            "candidate_source_step": source_metadata.get("source_step"),
            "candidate_source_execution_number": source_metadata.get(
                "source_execution_number"
            ),
        }

    supplied_series_report = evidence_manifest.get("series_portfolio_report")
    if supplied_series_report is not None and not series_final_quality:
        blockers.append("series_portfolio_report_evidence_unexpected")
    if series_final_quality or supplied_series_report is not None:
        if not isinstance(supplied_series_report, dict):
            blockers.append("series_portfolio_report_evidence_missing")
        else:
            try:
                source = _ref_path(
                    supplied_series_report.get("ref"),
                    "series_portfolio_report.ref",
                    base=root,
                )
                target = target_root / "series-final-portfolio-report.json"
                file_hash, byte_size = _copy_verified(source, target)
                series_report = read_data(target)
            except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
                blockers.append(
                    "series_portfolio_report_unreadable:" + type(exc).__name__
                )
            else:
                blockers.extend(
                    _validate_series_portfolio_report(
                        series_report,
                        expected_document_sha256=candidate_sha256,
                        require_pass=True,
                    )
                )
                if supplied_series_report.get(
                    "portfolio_document_sha256"
                ) != candidate_sha256:
                    blockers.append(
                        "series_portfolio_evidence_document_hash_mismatch"
                    )
                canonical["series_portfolio_report"] = {
                    "ref": target.relative_to(root).as_posix(),
                    "file_sha256": file_hash,
                    "byte_size": byte_size,
                    "report_sha256": (
                        series_report.get("report_sha256")
                        if isinstance(series_report, dict)
                        else None
                    ),
                    "portfolio_document_sha256": candidate_sha256,
                    "portfolio_checker_run_id": (
                        series_report.get("independent_review", {}).get(
                            "checker_run_id"
                        )
                        if isinstance(series_report, dict)
                        and isinstance(
                            series_report.get("independent_review"), dict
                        )
                        else None
                    ),
                }

    accepted_ref = evidence_manifest.get("accepted_content_ref")
    accepted_sha = evidence_manifest.get("accepted_content_sha256")
    accepted_path: Path | None = None
    accepted_size: int | None = None
    if accepted_ref is not None or accepted_sha is not None or step_id == "final-quality-check":
        try:
            source = _ref_path(accepted_ref, "accepted_content_ref", base=root)
            suffix = source.suffix or ".artifact"
            accepted_path = target_root / f"accepted-content{suffix}"
            actual_sha, accepted_size = _copy_verified(source, accepted_path)
        except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
            blockers.append(f"accepted_content_unreadable:{type(exc).__name__}")
        else:
            if accepted_sha != actual_sha:
                blockers.append("accepted_content_sha256_mismatch")
            canonical["accepted_content_ref"] = accepted_path.relative_to(root).as_posix()
            canonical["accepted_content_sha256"] = actual_sha
            canonical["accepted_content_byte_size"] = accepted_size
            final_report = canonical["redundancy_reports"].get("final", {})
            if step_id == "final-quality-check":
                if actual_sha != candidate_sha256:
                    blockers.append("accepted_content_candidate_hash_mismatch")
                if (
                    not series_final_quality
                    and final_report.get("candidate_sha256") != actual_sha
                ):
                    blockers.append("final_redundancy_report_accepted_content_hash_mismatch")

    if step_id == "final-quality-check":
        blockers.extend(_validate_final_report_producer_bindings(
            root,
            active_steps,
            canonical["redundancy_reports"],
            current_step_id=step_id,
            current_producer_run_id=current_producer_run_id,
        ))

        supplied_completion = evidence_manifest.get("semantic_completion")
        canonical_completion: dict[str, Any] = {}
        if not isinstance(supplied_completion, dict):
            blockers.append("semantic_completion_evidence_missing")
        else:
            report_payload, report_row, report_blockers = (
                _snapshot_structured_artifact(
                    root,
                    target_root,
                    supplied_completion.get("report_ref"),
                    field="semantic_completion.report_ref",
                    target_stem="tz-completion-report",
                )
            )
            blockers.extend(report_blockers)
            if report_row:
                canonical_completion.update({
                    "report_ref": report_row["ref"],
                    "report_file_sha256": report_row["file_sha256"],
                    "report_byte_size": report_row["byte_size"],
                })
            if isinstance(report_payload, dict):
                canonical_completion.update({
                    "mode": report_payload.get("mode"),
                    "status": report_payload.get("status"),
                    "report_sha256": report_payload.get("report_sha256"),
                    "final_content_sha256": report_payload.get(
                        "final_content_sha256"
                    ),
                    "summary": report_payload.get("summary"),
                })
            elif report_payload is not None:
                blockers.append("semantic_completion_report_object_required")

            dependency_specs = (
                ("writer_pack_ref", "writer-ready-semantic-pack"),
                ("reconciliation_ref", "final-semantic-reconciliation"),
                ("intake_ref", "normalized-semantic-intake"),
                ("design_ref", "semantic-design"),
                ("coverage_report_ref", "semantic-coverage-report"),
                ("volume_requirements_ref", "explicit-volume-requirements"),
            )
            dependency_payloads: dict[str, Any] = {}
            for field, target_stem in dependency_specs:
                reference = supplied_completion.get(field)
                if reference is None:
                    continue
                payload, row, row_blockers = _snapshot_structured_artifact(
                    root,
                    target_root,
                    reference,
                    field=f"semantic_completion.{field}",
                    target_stem=target_stem,
                )
                blockers.extend(row_blockers)
                if row:
                    canonical_completion[field] = row["ref"]
                    prefix = field.removesuffix("_ref")
                    canonical_completion[prefix + "_file_sha256"] = row[
                        "file_sha256"
                    ]
                    canonical_completion[prefix + "_byte_size"] = row[
                        "byte_size"
                    ]
                    if row.get("bundle_files"):
                        canonical_completion[prefix + "_bundle_files"] = row[
                            "bundle_files"
                        ]
                dependency_payloads[field] = payload

            mode = (
                report_payload.get("mode")
                if isinstance(report_payload, dict)
                else None
            )
            if mode == "tz":
                for field in (
                    "writer_pack_ref",
                    "reconciliation_ref",
                    "intake_ref",
                    "design_ref",
                    "coverage_report_ref",
                ):
                    if field not in canonical_completion:
                        blockers.append(
                            f"semantic_completion_dependency_missing:{field}"
                        )
            elif mode == "no_tz":
                for field in (
                    "writer_pack_ref",
                    "reconciliation_ref",
                    "intake_ref",
                    "design_ref",
                    "coverage_report_ref",
                ):
                    if field in canonical_completion:
                        blockers.append(
                            f"semantic_completion_dependency_unexpected:{field}"
                        )

            if isinstance(report_payload, dict) and accepted_path is not None:
                try:
                    final_text = accepted_path.read_bytes().decode("utf-8")
                except (OSError, UnicodeDecodeError) as exc:
                    blockers.append(
                        "semantic_completion_content_unreadable:"
                        + type(exc).__name__
                    )
                else:
                    writer_pack = dependency_payloads.get("writer_pack_ref")
                    reconciliation = dependency_payloads.get(
                        "reconciliation_ref"
                    )
                    normalized_intake = dependency_payloads.get("intake_ref")
                    semantic_design = dependency_payloads.get("design_ref")
                    coverage_report = dependency_payloads.get(
                        "coverage_report_ref"
                    )
                    if writer_pack is not None and not isinstance(
                        writer_pack, dict
                    ):
                        blockers.append(
                            "semantic_completion_writer_pack_object_required"
                        )
                        writer_pack = None
                    if reconciliation is not None and not isinstance(
                        reconciliation, dict
                    ):
                        blockers.append(
                            "semantic_completion_reconciliation_object_required"
                        )
                        reconciliation = None
                    if normalized_intake is not None and not isinstance(
                        normalized_intake, dict
                    ):
                        blockers.append(
                            "semantic_completion_intake_object_required"
                        )
                        normalized_intake = None
                    if semantic_design is not None and not isinstance(
                        semantic_design, dict
                    ):
                        blockers.append(
                            "semantic_completion_design_object_required"
                        )
                        semantic_design = None
                    if coverage_report is not None and not isinstance(
                        coverage_report, dict
                    ):
                        blockers.append(
                            "semantic_completion_coverage_report_object_required"
                        )
                        coverage_report = None
                    validation = validate_tz_completion_report(
                        report_payload,
                        final_text,
                        writer_ready_semantic_pack=writer_pack,
                        final_semantic_reconciliation=reconciliation,
                        normalized_intake=normalized_intake,
                        semantic_design=semantic_design,
                        semantic_coverage_report=coverage_report,
                        explicit_volume_requirements=dependency_payloads.get(
                            "volume_requirements_ref"
                        ),
                        language=str(report_payload.get("language") or "ru"),
                    )
                    blockers.extend(
                        f"semantic_completion:{blocker}"
                        for blocker in validation.get("blockers", [])
                    )
                    if report_payload.get("status") != "pass":
                        blockers.append("semantic_completion_report_not_passed")
                    if report_payload.get("final_content_sha256") != canonical.get(
                        "accepted_content_sha256"
                    ):
                        blockers.append(
                            "semantic_completion_accepted_content_hash_mismatch"
                        )
            if canonical_completion:
                canonical["semantic_completion"] = canonical_completion

        visual_gate_active = "verify-content-visuals" in active_steps
        supplied_visual_acceptance = evidence_manifest.get("visual_acceptance")
        if visual_gate_active or supplied_visual_acceptance is not None:
            visual_acceptance, visual_blockers = _snapshot_visual_acceptance(
                root,
                target_root,
                supplied_visual_acceptance,
                active_steps=active_steps,
                accepted_path=accepted_path,
            )
            blockers.extend(visual_blockers)
            if visual_acceptance:
                canonical["visual_acceptance"] = visual_acceptance

        delivery_shape, page_function = _route_delivery_contract(root)
        html_gate_active = "render-delivery-html" in active_steps
        html_requested = delivery_shape in {"html", "html_and_markdown"}
        if html_requested and not html_gate_active:
            blockers.append("delivery_html_route_stage_missing")
        if html_gate_active and not html_requested:
            blockers.append("delivery_html_route_shape_mismatch")
        supplied_html_delivery = evidence_manifest.get("delivery_html")
        if supplied_html_delivery is not None and not html_gate_active:
            blockers.append("delivery_html_evidence_unexpected")
        if html_gate_active or supplied_html_delivery is not None:
            html_delivery, html_blockers = _snapshot_html_delivery(
                root,
                target_root,
                supplied_html_delivery,
                accepted_path=accepted_path,
                visual_acceptance=canonical.get("visual_acceptance"),
                page_function=page_function,
                delivery_shape=delivery_shape,
            )
            blockers.extend(html_blockers)
            if html_delivery:
                canonical["delivery_html"] = html_delivery

    persistence = evidence_manifest.get("persistence")
    canonical_persistence: dict[str, Any] = {}
    release_persistence_required = (
        step_id == "final-quality-check" and _release_ready_requested(root)
    )
    if release_persistence_required and not isinstance(persistence, dict):
        blockers.append("handoff_persistence_evidence_missing")
        persistence = {}
    elif not isinstance(persistence, dict):
        persistence = {}
    receipt_specs = {
        "material_receipt_ref": "material",
        "recovery_receipt_ref": "recovery_package",
    }
    recovery_payload: dict[str, Any] | None = None
    recovery_path: Path | None = None
    recovery_sha: str | None = None
    recovery_size: int | None = None
    recovery_ref = persistence.get("recovery_package_ref")
    if recovery_ref is not None or release_persistence_required:
        try:
            source = _ref_path(
                recovery_ref,
                "persistence.recovery_package_ref",
                base=root,
            )
            recovery_path = target_root / "recovery-package.zip"
            recovery_sha, recovery_size = _copy_verified(source, recovery_path)
            package_blockers, recovery_payload = _validate_recovery_package(
                recovery_path
            )
        except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
            blockers.append(f"recovery_package_unreadable:{type(exc).__name__}")
        else:
            blockers.extend(package_blockers)
            if recovery_payload and recovery_payload.get("material_id") != root.name:
                blockers.append("recovery_manifest_material_id_mismatch")
            canonical_persistence["recovery_package_ref"] = (
                recovery_path.relative_to(root).as_posix()
            )
            canonical_persistence["recovery_package_sha256"] = recovery_sha
            canonical_persistence["recovery_package_byte_size"] = recovery_size
            if recovery_payload:
                canonical_persistence["recovery_manifest_sha256"] = (
                    recovery_payload.get("manifest_sha256")
                )

    for field, kind in receipt_specs.items():
        receipt_ref = persistence.get(field)
        if receipt_ref is None and not release_persistence_required:
            continue
        try:
            source = _ref_path(receipt_ref, f"persistence.{field}", base=root)
            suffix = (
                source.suffix
                if source.suffix.lower() in {".json", ".yaml", ".yml"}
                else ".json"
            )
            target = target_root / f"{kind}-persistence-receipt{suffix}"
            receipt_file_sha, receipt_size = _copy_verified(source, target)
            receipt = read_data(target)
        except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
            blockers.append(f"persistence_receipt_unreadable:{kind}:{type(exc).__name__}")
            continue
        expected_sha = (
            canonical.get("accepted_content_sha256")
            if kind == "material"
            else recovery_sha
        )
        expected_size = (
            canonical.get("accepted_content_byte_size")
            if kind == "material"
            else recovery_size
        )
        if not isinstance(expected_sha, str) or not isinstance(expected_size, int):
            blockers.append(f"persistence_receipt_target_missing:{kind}")
        else:
            blockers.extend(_validate_receipt(
                receipt,
                expected_kind=kind,
                expected_sha256=expected_sha,
                expected_size=expected_size,
                snapshot_root=target_root,
            ))
        canonical_persistence[field] = target.relative_to(root).as_posix()
        canonical_persistence[f"{kind}_receipt_file_sha256"] = receipt_file_sha
        canonical_persistence[f"{kind}_receipt_byte_size"] = receipt_size
        readback_snapshot = next(
            iter(sorted(target_root.glob(f"readback-{kind}.*"))),
            None,
        )
        if readback_snapshot is not None:
            canonical_persistence[f"{kind}_readback_ref"] = (
                readback_snapshot.relative_to(root).as_posix()
            )
            canonical_persistence[f"{kind}_readback_sha256"] = sha256_file(
                readback_snapshot
            )
            canonical_persistence[f"{kind}_readback_byte_size"] = (
                readback_snapshot.stat().st_size
            )

    if canonical_persistence:
        canonical["persistence"] = canonical_persistence

    if step_id == "final-quality-check" and recovery_payload:
        entries = {
            row.get("role"): row
            for row in recovery_payload.get("entries", [])
            if isinstance(row, dict) and isinstance(row.get("role"), str)
        }
        required_artifacts: dict[str, tuple[str | None, int | None]] = {
            "final_content": (
                canonical.get("accepted_content_sha256"),
                canonical.get("accepted_content_byte_size"),
            ),
        }
        for key in _step_report_requirements(step_id, active_steps):
            report_row = canonical["redundancy_reports"].get(key, {})
            required_artifacts[f"redundancy_{key}"] = (
                report_row.get("file_sha256"),
                report_row.get("byte_size"),
            )
        if series_final_quality:
            series_report_row = canonical.get("series_portfolio_report", {})
            required_artifacts["series_portfolio_report"] = (
                series_report_row.get("file_sha256"),
                series_report_row.get("byte_size"),
            )
        source_manifest_path = root / "inputs" / "source-input-manifest.json"
        required_package_paths: dict[str, str] = {}
        completion = canonical.get("semantic_completion")
        if isinstance(completion, dict):
            for role, prefix in (
                ("tz_completion_report", "report"),
                ("writer_ready_semantic_pack", "writer_pack"),
                ("final_semantic_reconciliation", "reconciliation"),
                ("normalized_semantic_intake", "intake"),
                ("semantic_design", "design"),
                ("semantic_coverage_report", "coverage_report"),
                ("explicit_volume_requirements", "volume_requirements"),
            ):
                reference = completion.get(f"{prefix}_ref")
                if not isinstance(reference, str):
                    continue
                required_artifacts[role] = (
                    completion.get(f"{prefix}_file_sha256"),
                    completion.get(f"{prefix}_byte_size"),
                )
                required_package_paths[role] = reference
            for index, row in enumerate(
                completion.get("intake_bundle_files", []),
                start=1,
            ):
                if not isinstance(row, dict):
                    continue
                role = f"normalized_semantic_intake_bundle_{index:03d}"
                required_artifacts[role] = (
                    row.get("file_sha256"),
                    row.get("byte_size"),
                )
                if isinstance(row.get("ref"), str):
                    required_package_paths[role] = row["ref"]
        visual_acceptance = canonical.get("visual_acceptance")
        if isinstance(visual_acceptance, dict):
            for role, prefix in (
                ("visual_manifest", "manifest"),
                ("visual_qa_report", "qa_report"),
            ):
                required_artifacts[role] = (
                    visual_acceptance.get(f"{prefix}_file_sha256"),
                    visual_acceptance.get(f"{prefix}_byte_size"),
                )
                required_package_paths[role] = str(
                    visual_acceptance.get(f"{prefix}_ref") or ""
                )
            for index, row in enumerate(
                visual_acceptance.get("assets", []), start=1
            ):
                if not isinstance(row, dict):
                    continue
                role = f"visual_asset_{index:03d}"
                required_artifacts[role] = (
                    row.get("snapshot_sha256"),
                    row.get("snapshot_byte_size"),
                )
                required_package_paths[role] = str(
                    row.get("snapshot_ref") or ""
                )
        html_acceptance = canonical.get("delivery_html")
        if isinstance(html_acceptance, dict):
            for role, prefix in (
                ("delivery_html", "html"),
                ("delivery_html_manifest", "manifest"),
            ):
                required_artifacts[role] = (
                    html_acceptance.get(f"{prefix}_file_sha256"),
                    html_acceptance.get(f"{prefix}_byte_size"),
                )
                required_package_paths[role] = str(
                    html_acceptance.get(f"{prefix}_ref") or ""
                )
        if source_manifest_path.is_file():
            required_artifacts["source_input_manifest"] = (
                sha256_file(source_manifest_path),
                source_manifest_path.stat().st_size,
            )
            required_package_paths["source_input_manifest"] = (
                "inputs/source-input-manifest.json"
            )
            source_manifest = read_data(source_manifest_path)
            for index, source_row in enumerate(
                source_manifest.get("entries", [])
                if isinstance(source_manifest, dict)
                else [],
                start=1,
            ):
                if not isinstance(source_row, dict):
                    continue
                required_artifacts[f"source_input_{index:03d}"] = (
                    source_row.get("sha256"),
                    source_row.get("byte_size"),
                )
                if isinstance(source_row.get("snapshot_ref"), str):
                    required_package_paths[f"source_input_{index:03d}"] = (
                        source_row["snapshot_ref"]
                    )
        context_required = {
            "context_resolution": "inputs/context-resolution.json",
            "context_binding": "inputs/context-binding.json",
        }
        for role, relative in context_required.items():
            path = root / relative
            if not path.is_file():
                continue
            required_artifacts[role] = (sha256_file(path), path.stat().st_size)
            required_package_paths[role] = relative
        context_binding_path = root / "inputs/context-binding.json"
        if context_binding_path.is_file():
            context_binding = read_data(context_binding_path)
            snapshot_ref = context_binding.get("context_snapshot_ref")
            if isinstance(snapshot_ref, str):
                snapshot_path = (root / snapshot_ref).resolve()
                if root in snapshot_path.parents and snapshot_path.is_file():
                    required_artifacts["context_snapshot"] = (
                        sha256_file(snapshot_path),
                        snapshot_path.stat().st_size,
                    )
                    required_package_paths["context_snapshot"] = snapshot_ref
            if context_binding.get("resolved_scope") == "project":
                project_binding_path = root / "inputs/project-pack-binding.json"
                if project_binding_path.is_file():
                    required_artifacts["project_pack_binding"] = (
                        sha256_file(project_binding_path),
                        project_binding_path.stat().st_size,
                    )
                    required_package_paths["project_pack_binding"] = (
                        "inputs/project-pack-binding.json"
                    )
        for role, (expected_sha, expected_size) in required_artifacts.items():
            row = entries.get(role)
            if not isinstance(row, dict):
                blockers.append(f"recovery_manifest_required_role_missing:{role}")
                continue
            if row.get("sha256") != expected_sha:
                blockers.append(f"recovery_manifest_role_hash_mismatch:{role}")
            if row.get("byte_size") != expected_size:
                blockers.append(f"recovery_manifest_role_size_mismatch:{role}")
            expected_package_path = required_package_paths.get(role)
            if (
                expected_package_path is not None
                and row.get("package_path") != expected_package_path
            ):
                blockers.append(f"recovery_manifest_role_path_mismatch:{role}")

    canonical["blockers"] = sorted(set(blockers))
    canonical["manifest_sha256"] = stable_hash(canonical)
    manifest_path = target_root / "evidence-manifest.json"
    write_json(manifest_path, canonical)
    return {
        "evidence_manifest_ref": manifest_path.relative_to(root).as_posix(),
        "evidence_manifest_sha256": sha256_file(manifest_path),
        "evidence_manifest_content_sha256": canonical["manifest_sha256"],
        "upstream_candidate_sha256": canonical["upstream_candidate_sha256"],
        "redundancy_reports": canonical["redundancy_reports"],
        "blockers": canonical["blockers"],
    }


def validate_persisted_step_evidence(
    run_root: str | Path,
    step_id: str,
    attempt: dict[str, Any],
    *,
    active_steps: list[str] | None = None,
    expected_upstream_bindings: dict[str, str] | None = None,
) -> list[str]:
    """Revalidate immutable evidence without trusting attempt declarations."""

    root = Path(run_root).resolve()
    blockers: list[str] = []
    resolved_active_steps = active_steps or []
    series_final_quality = _series_final_quality_active(
        step_id,
        resolved_active_steps,
    )
    required = _step_report_requirements(step_id, resolved_active_steps)
    ref = attempt.get("evidence_manifest_ref")
    if not isinstance(ref, str) or not ref.strip():
        return [f"persisted_step_evidence_missing:{step_id}"] if required else []
    manifest_path = (root / ref).resolve()
    if root not in manifest_path.parents or not manifest_path.is_file():
        return [f"persisted_step_evidence_ref_invalid:{step_id}"]
    if sha256_file(manifest_path) != attempt.get("evidence_manifest_sha256"):
        blockers.append(f"persisted_step_evidence_file_hash_mismatch:{step_id}")
    manifest = read_data(manifest_path)
    if not isinstance(manifest, dict):
        return blockers + [f"persisted_step_evidence_object_required:{step_id}"]
    if stable_hash(_without_hash(manifest, "manifest_sha256")) != manifest.get("manifest_sha256"):
        blockers.append(f"persisted_step_evidence_content_hash_mismatch:{step_id}")
    if manifest.get("manifest_sha256") != attempt.get(
        "evidence_manifest_content_sha256"
    ):
        blockers.append(f"persisted_step_evidence_attempt_hash_mismatch:{step_id}")
    if manifest.get("step_id") != step_id:
        blockers.append(f"persisted_step_evidence_step_mismatch:{step_id}")
    if manifest.get("execution_number") != attempt.get("execution_number"):
        blockers.append(f"persisted_step_evidence_execution_mismatch:{step_id}")
    gate_passed = attempt.get("decision", {}).get("status") == "passed"
    if gate_passed and manifest.get("blockers"):
        blockers.append(f"persisted_step_evidence_declares_blockers:{step_id}")
    if attempt.get("upstream_candidate_sha256") != manifest.get("upstream_candidate_sha256"):
        blockers.append(f"persisted_step_evidence_upstream_binding_mismatch:{step_id}")
    if active_steps is not None and step_id in active_steps:
        expected_upstream = (
            expected_upstream_bindings
            if expected_upstream_bindings is not None
            else _latest_upstream_bindings(root, active_steps, step_id)
        )
        if manifest.get("upstream_candidate_sha256") != expected_upstream:
            blockers.append(f"persisted_step_evidence_upstream_stale:{step_id}")

    reports = manifest.get("redundancy_reports")
    if not isinstance(reports, dict):
        reports = {}
        blockers.append(f"persisted_step_evidence_reports_invalid:{step_id}")
    for key in required:
        if gate_passed and key not in reports:
            blockers.append(f"persisted_step_evidence_report_missing:{step_id}:{key}")
    current_candidate_path: Path | None = None
    if gate_passed and step_id in REPORT_CANDIDATE_STEPS.values():
        current_candidate_path, current_candidate_blockers = _attempt_candidate_path(
            root,
            step_id,
            attempt,
            report_key=next(
                (
                    key
                    for key, candidate_step in REPORT_CANDIDATE_STEPS.items()
                    if candidate_step == step_id and key in required
                ),
                step_id,
            ),
        )
        blockers.extend(current_candidate_blockers)
    validated_reports: dict[str, Any] = {}
    for key, row in reports.items():
        if key not in REPORT_PHASES or not isinstance(row, dict):
            blockers.append(f"persisted_step_evidence_report_entry_invalid:{step_id}:{key}")
            continue
        report_path = (root / str(row.get("ref", ""))).resolve()
        if root not in report_path.parents or not report_path.is_file():
            blockers.append(f"persisted_step_evidence_report_missing:{step_id}:{key}")
            continue
        if sha256_file(report_path) != row.get("file_sha256"):
            blockers.append(f"persisted_step_evidence_report_file_hash_mismatch:{step_id}:{key}")
        if report_path.stat().st_size != row.get("byte_size"):
            blockers.append(f"persisted_step_evidence_report_size_mismatch:{step_id}:{key}")
        report = read_data(report_path)
        if row.get("reviewer_run_id") != (
            report.get("reviewer_run_id") if isinstance(report, dict) else None
        ):
            blockers.append(
                f"persisted_report_reviewer_binding_mismatch:{step_id}:{key}"
            )
        expected_candidate: str | None = None
        expected_units: list[dict[str, Any]] | None = None
        source_metadata: dict[str, Any] = {}
        if gate_passed and key in FINAL_REPORT_KEYS:
            (
                report_candidate_path,
                source_metadata,
                candidate_blockers,
            ) = _resolve_report_candidate(
                root,
                active_steps or [],
                step_id,
                key,
                current_candidate_path=current_candidate_path,
                current_candidate_sha256=attempt.get("candidate_sha256"),
            )
            blockers.extend(candidate_blockers)
            if report_candidate_path is not None:
                (
                    expected_candidate,
                    expected_units,
                    candidate_blockers,
                ) = _candidate_units_and_hash(key, report_candidate_path)
                blockers.extend(candidate_blockers)
            if row.get("candidate_source_step") != source_metadata.get("source_step"):
                blockers.append(
                    f"persisted_report_candidate_source_step_mismatch:{step_id}:{key}"
                )
            expected_execution = source_metadata.get("source_execution_number")
            if row.get("candidate_source_execution_number") != expected_execution:
                blockers.append(
                    "persisted_report_candidate_source_execution_mismatch:"
                    f"{step_id}:{key}"
                )
        report_blockers = (
            _validate_report_payload(
                key,
                report,
                expected_candidate_sha256=expected_candidate,
                expected_units=expected_units,
            )
            if gate_passed
            else _validate_report_integrity(key, report)
        )
        for blocker in report_blockers:
            blockers.append(f"persisted:{step_id}:{key}:{blocker}")
        validated_reports[key] = report

    series_row = manifest.get("series_portfolio_report")
    if series_row is not None and not series_final_quality:
        blockers.append(
            f"persisted_series_portfolio_report_unexpected:{step_id}"
        )
    if series_final_quality:
        if not isinstance(series_row, dict):
            blockers.append("persisted_series_portfolio_report_missing")
        else:
            series_path = (root / str(series_row.get("ref") or "")).resolve()
            if root not in series_path.parents or not series_path.is_file():
                blockers.append("persisted_series_portfolio_report_ref_invalid")
            else:
                if sha256_file(series_path) != series_row.get("file_sha256"):
                    blockers.append("persisted_series_portfolio_report_file_hash_mismatch")
                if series_path.stat().st_size != series_row.get("byte_size"):
                    blockers.append("persisted_series_portfolio_report_size_mismatch")
                try:
                    series_report = read_data(series_path)
                except Exception as exc:
                    blockers.append(
                        "persisted_series_portfolio_report_unreadable:"
                        + type(exc).__name__
                    )
                else:
                    blockers.extend(
                        "persisted:" + blocker
                        for blocker in _validate_series_portfolio_report(
                            series_report,
                            expected_document_sha256=str(
                                manifest.get("accepted_content_sha256") or ""
                            ),
                            require_pass=gate_passed,
                        )
                    )
                    if isinstance(series_report, dict):
                        if series_row.get("report_sha256") != series_report.get(
                            "report_sha256"
                        ):
                            blockers.append(
                                "persisted_series_portfolio_report_content_binding_mismatch"
                            )
                        checker_id = series_report.get(
                            "independent_review", {}
                        ).get("checker_run_id")
                        if series_row.get("portfolio_checker_run_id") != checker_id:
                            blockers.append(
                                "persisted_series_portfolio_checker_binding_mismatch"
                            )

    if step_id == "final-quality-check" and gate_passed:
        final_report = validated_reports.get("final")
        if not series_final_quality:
            blockers.extend(
                "persisted:" + blocker
                for blocker in _final_checker_coordination_blockers(
                    step_id,
                    "final",
                    final_report,
                    attempt.get("checker", {}).get("checker_run_id")
                    if isinstance(attempt.get("checker"), dict)
                    else None,
                )
            )
        blockers.extend(_validate_final_report_producer_bindings(
            root,
            active_steps or [],
            reports,
            current_step_id=step_id,
            current_producer_run_id=(
                str(attempt.get("producer_run_id") or "").strip()
                if isinstance(attempt, dict)
                else None
            ),
        ))
        accepted_ref = manifest.get("accepted_content_ref")
        accepted_path = (root / str(accepted_ref or "")).resolve()
        if root not in accepted_path.parents or not accepted_path.is_file():
            blockers.append("persisted_final_accepted_content_missing")
        else:
            accepted_sha = sha256_file(accepted_path)
            accepted_size = accepted_path.stat().st_size
            if accepted_sha != manifest.get("accepted_content_sha256"):
                blockers.append("persisted_final_accepted_content_hash_mismatch")
            if accepted_sha != attempt.get("candidate_sha256"):
                blockers.append("accepted_content_candidate_hash_mismatch")
            if accepted_size != manifest.get("accepted_content_byte_size"):
                blockers.append("persisted_final_accepted_content_size_mismatch")
            final_row = reports.get("final", {})
            if (
                not series_final_quality
                and isinstance(final_row, dict)
                and final_row.get("candidate_sha256") != accepted_sha
            ):
                blockers.append("persisted_final_report_content_binding_mismatch")

        visual_gate_active = "verify-content-visuals" in (active_steps or [])
        visual_acceptance = manifest.get("visual_acceptance")
        if visual_gate_active or visual_acceptance is not None:
            blockers.extend(_validate_persisted_visual_acceptance(
                root,
                visual_acceptance,
                active_steps=active_steps or [],
                accepted_path=accepted_path if accepted_path.is_file() else None,
            ))

        delivery_shape, page_function = _route_delivery_contract(root)
        html_gate_active = "render-delivery-html" in (active_steps or [])
        html_requested = delivery_shape in {"html", "html_and_markdown"}
        if html_requested and not html_gate_active:
            blockers.append("persisted_delivery_html_route_stage_missing")
        if html_gate_active and not html_requested:
            blockers.append("persisted_delivery_html_route_shape_mismatch")
        html_acceptance = manifest.get("delivery_html")
        if html_acceptance is not None and not html_gate_active:
            blockers.append("persisted_delivery_html_unexpected")
        if html_gate_active or html_acceptance is not None:
            blockers.extend(_validate_persisted_html_delivery(
                root,
                html_acceptance,
                accepted_path=accepted_path if accepted_path.is_file() else None,
                visual_acceptance=visual_acceptance,
                page_function=page_function,
                delivery_shape=delivery_shape,
            ))

        completion = manifest.get("semantic_completion")
        if not isinstance(completion, dict):
            blockers.append("persisted_semantic_completion_evidence_missing")
        else:
            payloads: dict[str, Any] = {}
            for prefix in (
                "report",
                "writer_pack",
                "reconciliation",
                "intake",
                "design",
                "coverage_report",
                "volume_requirements",
            ):
                payload, artifact_blockers = (
                    _load_persisted_completion_artifact(
                        root,
                        completion,
                        prefix,
                    )
                )
                blockers.extend(artifact_blockers)
                payloads[prefix] = payload
            completion_report = payloads.get("report")
            if not isinstance(completion_report, dict):
                blockers.append("persisted_semantic_completion_report_missing")
            else:
                for field in (
                    "mode",
                    "status",
                    "report_sha256",
                    "final_content_sha256",
                    "summary",
                ):
                    if completion.get(field) != completion_report.get(field):
                        blockers.append(
                            "persisted_semantic_completion_metadata_mismatch:"
                            + field
                        )
                mode = completion_report.get("mode")
                if mode == "tz":
                    for prefix in (
                        "writer_pack",
                        "reconciliation",
                        "intake",
                        "design",
                        "coverage_report",
                    ):
                        if payloads.get(prefix) is None:
                            blockers.append(
                                "persisted_semantic_completion_dependency_missing:"
                                + prefix
                            )
                elif mode == "no_tz":
                    for prefix in (
                        "writer_pack",
                        "reconciliation",
                        "intake",
                        "design",
                        "coverage_report",
                    ):
                        if payloads.get(prefix) is not None:
                            blockers.append(
                                "persisted_semantic_completion_dependency_unexpected:"
                                + prefix
                            )
                writer_pack = payloads.get("writer_pack")
                reconciliation = payloads.get("reconciliation")
                normalized_intake = payloads.get("intake")
                semantic_design = payloads.get("design")
                coverage_report = payloads.get("coverage_report")
                if writer_pack is not None and not isinstance(writer_pack, dict):
                    blockers.append(
                        "persisted_semantic_completion_writer_pack_invalid"
                    )
                    writer_pack = None
                if reconciliation is not None and not isinstance(
                    reconciliation, dict
                ):
                    blockers.append(
                        "persisted_semantic_completion_reconciliation_invalid"
                    )
                    reconciliation = None
                if normalized_intake is not None and not isinstance(
                    normalized_intake, dict
                ):
                    blockers.append(
                        "persisted_semantic_completion_intake_invalid"
                    )
                    normalized_intake = None
                if semantic_design is not None and not isinstance(
                    semantic_design, dict
                ):
                    blockers.append(
                        "persisted_semantic_completion_design_invalid"
                    )
                    semantic_design = None
                if coverage_report is not None and not isinstance(
                    coverage_report, dict
                ):
                    blockers.append(
                        "persisted_semantic_completion_coverage_report_invalid"
                    )
                    coverage_report = None
                if accepted_path.is_file():
                    try:
                        final_text = accepted_path.read_bytes().decode("utf-8")
                    except (OSError, UnicodeDecodeError) as exc:
                        blockers.append(
                            "persisted_semantic_completion_content_unreadable:"
                            + type(exc).__name__
                        )
                    else:
                        validation = validate_tz_completion_report(
                            completion_report,
                            final_text,
                            writer_ready_semantic_pack=writer_pack,
                            final_semantic_reconciliation=reconciliation,
                            normalized_intake=normalized_intake,
                            semantic_design=semantic_design,
                            semantic_coverage_report=coverage_report,
                            explicit_volume_requirements=payloads.get(
                                "volume_requirements"
                            ),
                            language=str(
                                completion_report.get("language") or "ru"
                            ),
                        )
                        blockers.extend(
                            f"persisted_semantic_completion:{blocker}"
                            for blocker in validation.get("blockers", [])
                        )
                        if completion_report.get("status") != "pass":
                            blockers.append(
                                "persisted_semantic_completion_report_not_passed"
                            )
                        if completion_report.get(
                            "final_content_sha256"
                        ) != manifest.get("accepted_content_sha256"):
                            blockers.append(
                                "persisted_semantic_completion_content_hash_mismatch"
                            )
        persistence = manifest.get("persistence")
        release_persistence_required = _release_ready_requested(root)
        if not isinstance(persistence, dict):
            if release_persistence_required:
                blockers.append("persisted_handoff_receipts_missing")
        elif persistence:
            recovery_ref = persistence.get("recovery_package_ref")
            recovery_path = (root / str(recovery_ref or "")).resolve()
            if root not in recovery_path.parents or not recovery_path.is_file():
                blockers.append("persisted_recovery_package_missing")
                recovery_sha = None
                recovery_size = None
            else:
                recovery_sha = sha256_file(recovery_path)
                recovery_size = recovery_path.stat().st_size
                if recovery_sha != persistence.get("recovery_package_sha256"):
                    blockers.append("persisted_recovery_package_hash_mismatch")
                if recovery_size != persistence.get("recovery_package_byte_size"):
                    blockers.append("persisted_recovery_package_size_mismatch")
                package_blockers, recovery_manifest = _validate_recovery_package(
                    recovery_path
                )
                blockers.extend(package_blockers)
                if (
                    recovery_manifest
                    and recovery_manifest.get("manifest_sha256")
                    != persistence.get("recovery_manifest_sha256")
                ):
                    blockers.append("persisted_recovery_manifest_hash_mismatch")
            targets = {
                "material_receipt_ref": (
                    "material",
                    manifest.get("accepted_content_sha256"),
                    manifest.get("accepted_content_byte_size"),
                ),
                "recovery_receipt_ref": (
                    "recovery_package",
                    recovery_sha,
                    recovery_size,
                ),
            }
            for field, (kind, expected_sha, expected_size) in targets.items():
                receipt_path = (root / str(persistence.get(field) or "")).resolve()
                if root not in receipt_path.parents or not receipt_path.is_file():
                    blockers.append(f"persisted_receipt_missing:{kind}")
                    continue
                if sha256_file(receipt_path) != persistence.get(
                    f"{kind}_receipt_file_sha256"
                ):
                    blockers.append(f"persisted_receipt_file_hash_mismatch:{kind}")
                if receipt_path.stat().st_size != persistence.get(
                    f"{kind}_receipt_byte_size"
                ):
                    blockers.append(f"persisted_receipt_file_size_mismatch:{kind}")
                if isinstance(expected_sha, str) and isinstance(expected_size, int):
                    readback_ref = persistence.get(f"{kind}_readback_ref")
                    readback_path = (
                        (root / str(readback_ref)).resolve()
                        if isinstance(readback_ref, str) and readback_ref
                        else None
                    )
                    if readback_path is None:
                        blockers.append(
                            f"persisted_receipt_readback_missing:{kind}"
                        )
                    elif root not in readback_path.parents or not readback_path.is_file():
                        blockers.append(f"persisted_receipt_readback_missing:{kind}")
                        readback_path = None
                    else:
                        readback_sha = sha256_file(readback_path)
                        readback_size = readback_path.stat().st_size
                        if readback_sha != persistence.get(
                            f"{kind}_readback_sha256"
                        ):
                            blockers.append(
                                f"persisted_receipt_readback_hash_mismatch:{kind}"
                            )
                        if readback_size != persistence.get(
                            f"{kind}_readback_byte_size"
                        ):
                            blockers.append(
                                f"persisted_receipt_readback_size_mismatch:{kind}"
                            )
                    blockers.extend(_validate_receipt(
                        read_data(receipt_path),
                        expected_kind=kind,
                        expected_sha256=expected_sha,
                        expected_size=expected_size,
                        readback_override=readback_path,
                    ))
    return sorted(set(blockers))


def handoff_persistence_status(run_root: str | Path) -> dict[str, Any]:
    """Return the independent persistence gate used by material reports."""

    root = Path(run_root).resolve()
    route_path = root / "route-card.yaml"
    if not route_path.is_file():
        return {
            "status": "fail",
            "acceptance_scope": "diagnostic_only",
            "blockers": ["handoff_route_missing"],
        }
    route = read_data(route_path)
    active_steps = [
        str(row.get("id"))
        for row in route.get("steps", [])
        if row.get("status") not in {"not_applicable", "deferred"}
    ]
    attempts = sorted(
        (root / "steps" / "final-quality-check").glob("attempt-*.yaml")
    )
    if not attempts:
        return {
            "status": "fail",
            "acceptance_scope": "diagnostic_only",
            "blockers": ["handoff_final_attempt_missing"],
        }
    attempt = read_data(attempts[-1])
    blockers = validate_persisted_step_evidence(
        root,
        "final-quality-check",
        attempt,
        active_steps=active_steps,
    )
    if attempt.get("decision", {}).get("status") != "passed":
        blockers.append("handoff_final_decision_not_passed")
    accepted_content_sha256: str | None = None
    evidence_ref = attempt.get("evidence_manifest_ref")
    if isinstance(evidence_ref, str) and evidence_ref:
        evidence_path = (root / evidence_ref).resolve()
        if root in evidence_path.parents and evidence_path.is_file():
            evidence_payload = read_data(evidence_path)
            if isinstance(evidence_payload, dict):
                accepted_content_sha256 = evidence_payload.get(
                    "accepted_content_sha256"
                )
    return {
        "status": "pass" if not blockers else "fail",
        "acceptance_scope": "diagnostic_only",
        "blockers": sorted(set(blockers)),
        "evidence_manifest_ref": attempt.get("evidence_manifest_ref"),
        "evidence_manifest_sha256": attempt.get("evidence_manifest_sha256"),
        "accepted_content_sha256": accepted_content_sha256,
    }


def accepted_semantic_completion_projection(
    run_root: str | Path,
) -> dict[str, Any]:
    """Project BUG-014-safe completion evidence from the accepted semantic step.

    This is reporting evidence only. It never grants final acceptance or handoff.
    """

    root = Path(run_root).resolve()
    attempt = _latest_attempt(root, "verify-semantic-output")
    blockers: list[str] = []
    if not isinstance(attempt, dict):
        return {"status": "not_run", "acceptance_scope": "diagnostic_only"}
    if attempt.get("decision", {}).get("status") != "passed":
        blockers.append("semantic_completion_source_step_not_passed")
    candidate_ref = attempt.get("candidate_ref")
    candidate_path = (root / str(candidate_ref or "")).resolve()
    if root not in candidate_path.parents or not candidate_path.is_file():
        blockers.append("semantic_completion_source_candidate_missing")
    elif sha256_file(candidate_path) != attempt.get("candidate_sha256"):
        blockers.append("semantic_completion_source_candidate_hash_mismatch")
    checker = attempt.get("checker")
    metadata = (
        checker.get("tz_completion_report")
        if isinstance(checker, dict)
        else None
    )
    if not isinstance(metadata, dict):
        blockers.append("semantic_completion_step_report_binding_missing")
        metadata = {}
    report_ref = metadata.get("ref")
    report_path = (root / str(report_ref or "")).resolve()
    report: dict[str, Any] | None = None
    if root not in report_path.parents or not report_path.is_file():
        blockers.append("semantic_completion_step_report_missing")
    else:
        if sha256_file(report_path) != metadata.get("file_sha256"):
            blockers.append("semantic_completion_step_report_file_hash_mismatch")
        try:
            loaded = read_data(report_path)
        except Exception as exc:
            blockers.append(
                f"semantic_completion_step_report_unreadable:{type(exc).__name__}"
            )
        else:
            if isinstance(loaded, dict):
                report = loaded
            else:
                blockers.append("semantic_completion_step_report_object_required")
    if report is not None:
        if report.get("report_sha256") != stable_hash(
            _without_hash(report, "report_sha256")
        ):
            blockers.append("semantic_completion_step_report_hash_mismatch")
        if report.get("report_sha256") != metadata.get("report_sha256"):
            blockers.append("semantic_completion_step_report_binding_mismatch")
        if report.get("final_content_sha256") != attempt.get("candidate_sha256"):
            blockers.append("semantic_completion_step_content_hash_mismatch")
        if report.get("status") != "pass" or metadata.get("status") != "pass":
            blockers.append("semantic_completion_step_report_not_passed")
    if report is None:
        report = {}
    return {
        "mode": report.get("mode", "unknown"),
        "status": "invalid" if blockers else report.get("status", "invalid"),
        "acceptance_scope": "diagnostic_only",
        "source_step": "verify-semantic-output",
        "source_execution_number": attempt.get("execution_number"),
        "source_attempt_sha256": attempt.get("attempt_sha256"),
        "report_ref": report_ref,
        "report_sha256": report.get("report_sha256"),
        "actual_volume": report.get("actual_volume"),
        "volume_guidance": report.get("volume_guidance", []),
        "summary": report.get("summary", {}),
        "items": report.get("items", []),
        "blockers": sorted(set(blockers)),
    }


def run_pack_finalize_receipt(
    run_root: str | Path,
    *,
    run_integrity: dict[str, Any] | None,
) -> dict[str, Any]:
    """Return the sole receipt allowed to grant review/release readiness."""

    root = Path(run_root).resolve()
    blockers: list[str] = []
    route_path = root / "route-card.yaml"
    if not route_path.is_file():
        route: dict[str, Any] = {}
        blockers.append("finalize_route_missing")
    else:
        route = read_data(route_path)
    if not isinstance(run_integrity, dict) or run_integrity.get("status") != "pass":
        blockers.append("finalize_run_integrity_not_passed")
        if isinstance(run_integrity, dict):
            blockers.extend(
                f"run_integrity:{row}"
                for row in run_integrity.get("blockers", [])
            )
    active_steps = [
        str(row.get("id"))
        for row in route.get("steps", [])
        if isinstance(row, dict)
        and row.get("status") not in {"not_applicable", "deferred"}
    ]
    if "final-quality-check" not in active_steps:
        blockers.append("finalize_final_quality_step_inactive")
        required_steps = active_steps
    else:
        required_steps = active_steps[: active_steps.index("final-quality-check") + 1]
    for step_id in required_steps:
        attempt = _latest_attempt(root, step_id)
        if not isinstance(attempt, dict):
            blockers.append(f"finalize_step_attempt_missing:{step_id}")
        elif attempt.get("decision", {}).get("status") != "passed":
            blockers.append(f"finalize_step_not_passed:{step_id}")
    final_attempt = _latest_attempt(root, "final-quality-check")
    accepted_content_sha256: str | None = None
    evidence_manifest_ref: str | None = None
    evidence_manifest_sha256: str | None = None
    final_attempt_sha256: str | None = None
    accepted_html: dict[str, Any] | None = None
    if not isinstance(final_attempt, dict):
        blockers.append("finalize_final_attempt_missing")
    else:
        final_attempt_sha256 = final_attempt.get("attempt_sha256")
        if final_attempt.get("terminal_reason") != "final_quality_passed":
            blockers.append("finalize_terminal_reason_invalid")
        blockers.extend(validate_persisted_step_evidence(
            root,
            "final-quality-check",
            final_attempt,
            active_steps=active_steps,
        ))
        evidence_manifest_ref = final_attempt.get("evidence_manifest_ref")
        evidence_manifest_sha256 = final_attempt.get("evidence_manifest_sha256")
        evidence_path = (root / str(evidence_manifest_ref or "")).resolve()
        if root in evidence_path.parents and evidence_path.is_file():
            evidence = read_data(evidence_path)
            if isinstance(evidence, dict):
                accepted_content_sha256 = evidence.get("accepted_content_sha256")
                delivery = evidence.get("delivery_html")
                if isinstance(delivery, dict):
                    accepted_html = {
                        "html_ref": delivery.get("html_ref"),
                        "html_sha256": delivery.get("html_file_sha256"),
                        "manifest_ref": delivery.get("manifest_ref"),
                        "manifest_sha256": delivery.get("manifest_sha256"),
                        "content_sha256": delivery.get("content_sha256"),
                        "page_function": delivery.get("page_function"),
                        "delivery_shape": delivery.get("delivery_shape"),
                    }
    receipt = {
        "schema_version": 1,
        "artifact_type": "run_pack_finalize_receipt",
        "acceptance_scope": "run_pack_finalize",
        "status": "pass" if not blockers else "fail",
        "delivery_target": route.get("delivery_target", "review_ready"),
        "route_plan_sha256": route.get("plan_sha256"),
        "final_step_id": "final-quality-check",
        "final_attempt_sha256": final_attempt_sha256,
        "evidence_manifest_ref": evidence_manifest_ref,
        "evidence_manifest_sha256": evidence_manifest_sha256,
        "accepted_content_sha256": accepted_content_sha256,
        "accepted_html": accepted_html,
        "blockers": sorted(set(blockers)),
    }
    receipt["receipt_sha256"] = stable_hash(receipt)
    return receipt

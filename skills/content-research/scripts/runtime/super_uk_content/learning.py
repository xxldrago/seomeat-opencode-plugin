from __future__ import annotations

import fnmatch
import secrets
import shlex
import shutil
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any

from . import project_pack as _project_pack_runtime
from .contracts import load_skill_contracts
from .execution_identity import validate_execution_identity_ledger
from .knowledge import (
    knowledge_query_from_request,
    knowledge_scopes_from_request,
    retrieve_knowledge_context,
    validate_knowledge_index,
    validate_knowledge_retrieval_context,
)
from .paths import system_root
from .project_pack import (
    PROJECT_PACK_DIR,
    RUNS_DIR,
    apply_project_profile_checkpoint,
    append_change_log,
    refresh_project_manifest,
    utc_now,
    validate_editorial_intents,
    validate_project_root,
    verify_project_manifest,
)
from .style import (
    activate_style_policy,
    compile_style_instruction_pack,
    require_valid_style_policy,
    validate_style_source_snapshots,
)
from .utils import (
    confined_path,
    read_data,
    runtime_cli_entrypoint,
    read_static_data,
    safe_identifier,
    sha256_bytes,
    sha256_file,
    stable_hash,
    write_json,
    write_yaml,
)


AB_VERDICTS = {"a", "b", "tie", "both_bad"}
AB_PROFILE_ACTIONS = {
    "undecided",
    "activate_selected",
    "keep_current",
    "rollback",
}
RERUN_SCOPES = {"none", "step", "downstream", "full"}
SUPPORTED_AB_SUFFIXES = {".md", ".txt", ".json", ".html", ".htm", ".rst"}
TRAINING_FEEDBACK_KINDS = {"user_correction", "user_feedback"}
TRAINING_REVIEW_VERDICTS = {"pass", "fail"}


def _is_style_profile_target(target_file: str) -> bool:
    path = Path(target_file)
    return (
        len(path.parts) == 3
        and path.parts[:2] == ("profiles", "style")
        and path.suffix == ".yaml"
    )


def _validated_style_candidate(profile: dict[str, Any]) -> dict[str, Any]:
    """Validate trainable style content without trusting stored activation metadata."""

    candidate = deepcopy(profile)
    candidate["status"] = "candidate"
    candidate["activation"] = None
    require_valid_style_policy(candidate)
    # Activation performs the stricter check that a candidate contains at
    # least one evidence-bound style rule. The synthetic receipt is never
    # persisted; real consent metadata is bound only in apply/rollback.
    activate_style_policy(
        candidate,
        approved_by="style-candidate-validator",
        approved_at="2000-01-01T00:00:00+00:00",
        approval_ref="runtime:style-candidate-validation",
    )
    return candidate


def _require_text(value: str | None, field: str) -> str:
    normalized = str(value or "").strip()
    if not normalized:
        raise ValueError(f"{field} is required")
    return normalized


def _require_timestamp(value: str | None, field: str) -> str:
    normalized = _require_text(value, field)
    try:
        parsed = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone")
    return normalized


def _consent_record(
    *,
    actor: str | None,
    decided_at: str | None,
    receipt: str | None,
    decision: str,
) -> dict[str, Any]:
    record = {
        "actor": _require_text(actor, "consent actor"),
        "decided_at": _require_timestamp(decided_at, "consent time"),
        "receipt": _require_text(receipt, "consent receipt"),
        "decision": decision,
    }
    record["consent_sha256"] = stable_hash(record)
    return record


def _default_dependency_registry() -> Path:
    return system_root() / "registry" / "dependencies.yaml"


def _load_dependency_registry(path: str | Path | None = None) -> dict[str, Any]:
    canonical = _default_dependency_registry().resolve()
    source = Path(path).resolve() if path else canonical
    if source != canonical:
        raise ValueError(
            "custom dependency registries cannot replace the canonical release registry"
        )
    payload = read_static_data(source)
    if payload.get("schema_version") != 1:
        raise ValueError("unsupported dependency registry")
    if not isinstance(payload.get("step_dependencies"), dict):
        raise ValueError("dependency registry has no step_dependencies")
    if not isinstance(payload.get("field_rules"), list):
        raise ValueError("dependency registry has no field_rules")
    return payload


def _default_field_policy_registry() -> Path:
    return system_root() / "registry" / "profile-field-policy.yaml"


def _load_field_policy_registry() -> dict[str, Any]:
    payload = read_static_data(_default_field_policy_registry())
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("unsupported profile field policy")
    if payload.get("default_action") != "deny":
        raise ValueError("profile field policy must be default deny")
    rules = payload.get("rules")
    if not isinstance(rules, list) or not rules:
        raise ValueError("profile field policy has no rules")
    ids: set[str] = set()
    for rule in rules:
        if not isinstance(rule, dict):
            raise ValueError("profile field policy rule must be an object")
        required = {
            "id",
            "target_file",
            "field",
            "field_class",
            "action",
            "training_scope",
        }
        if not required.issubset(rule):
            raise ValueError("profile field policy rule is incomplete")
        rule_id = str(rule["id"])
        if rule_id in ids:
            raise ValueError(f"duplicate profile field policy rule: {rule_id}")
        ids.add(rule_id)
        if rule["field_class"] not in {
            "global_locked",
            "project_trainable",
            "configurable",
            "metadata",
        }:
            raise ValueError(f"profile field class is invalid: {rule_id}")
        if rule["action"] not in {"allow", "deny"}:
            raise ValueError(f"profile field action is invalid: {rule_id}")
        if rule["field_class"] in {"global_locked", "metadata"} and (
            rule["action"] != "deny" or rule["training_scope"] is not None
        ):
            raise ValueError(f"locked profile field policy is weakenable: {rule_id}")
    return payload


def _field_policy_match(
    target_file: str,
    field: str,
    registry: dict[str, Any],
) -> dict[str, Any]:
    matches: list[tuple[int, dict[str, Any]]] = []
    for rule in registry["rules"]:
        file_pattern = str(rule.get("target_file", ""))
        field_pattern = str(rule.get("field", ""))
        if not fnmatch.fnmatchcase(target_file, file_pattern):
            continue
        if not fnmatch.fnmatchcase(field, field_pattern):
            continue
        score = sum(
            character not in "*?[]"
            for character in file_pattern + "\0" + field_pattern
        )
        matches.append((score, rule))
    if not matches:
        return {
            "id": "default-deny",
            "target_file": target_file,
            "field": field,
            "field_class": "global_locked",
            "action": "deny",
            "training_scope": None,
        }
    best_score = max(score for score, _ in matches)
    best = [rule for score, rule in matches if score == best_score]
    signatures = {
        (
            rule.get("field_class"),
            rule.get("action"),
            rule.get("training_scope"),
        )
        for rule in best
    }
    if len(signatures) != 1:
        raise ValueError(f"ambiguous profile field policy: {target_file}:{field}")
    return sorted(best, key=lambda rule: str(rule.get("id")))[0]


_MISSING = object()


def _deep_diff_fields(
    before: Any,
    after: Any,
    prefix: str,
) -> list[str]:
    if isinstance(before, dict) and isinstance(after, dict):
        changed: list[str] = []
        for key in sorted(set(before) | set(after)):
            child_prefix = f"{prefix}.{key}" if prefix else str(key)
            left = before.get(key, _MISSING)
            right = after.get(key, _MISSING)
            if left is _MISSING or right is _MISSING:
                if isinstance(left, dict) or isinstance(right, dict):
                    source = right if left is _MISSING else left
                    leaves = _deep_diff_fields(
                        {} if left is _MISSING else left,
                        {} if right is _MISSING else right,
                        child_prefix,
                    )
                    changed.extend(leaves or [child_prefix])
                else:
                    changed.append(child_prefix)
                continue
            changed.extend(_deep_diff_fields(left, right, child_prefix))
        return changed
    return [] if before == after else [prefix]


def _authorize_profile_diff(
    before: dict[str, Any],
    after: dict[str, Any],
    target_file: str,
) -> dict[str, Any]:
    registry = _load_field_policy_registry()
    changed_fields = _deep_diff_fields(before, after, "")
    if not changed_fields:
        raise ValueError("profile candidate has no changed leaf fields")
    matches = [
        (field, _field_policy_match(target_file, field, registry))
        for field in changed_fields
    ]
    denied = [
        f"{field}:{rule['field_class']}:{rule['id']}"
        for field, rule in matches
        if rule.get("action") != "allow"
        or rule.get("field_class") not in {"project_trainable", "configurable"}
    ]
    if denied:
        raise ValueError("profile field policy denied changes: " + ",".join(denied))
    classes = {str(rule["field_class"]) for _, rule in matches}
    scopes = {rule.get("training_scope") for _, rule in matches}
    rule_ids = {str(rule["id"]) for _, rule in matches}
    if len(classes) != 1 or len(scopes) != 1 or len(rule_ids) != 1:
        raise ValueError(
            "one correction may change only leaves governed by one field rule and scope"
        )
    field_class = next(iter(classes))
    training_scope = next(iter(scopes))
    if field_class == "project_trainable" and not training_scope:
        raise ValueError("project-trainable field has no training scope")
    if field_class == "configurable" and training_scope is not None:
        raise ValueError("configurable field cannot have a training scope")
    return {
        "field_class": field_class,
        "training_scope": training_scope,
        "field_policy_rule_id": next(iter(rule_ids)),
        "field_policy_sha256": stable_hash(registry),
        "changed_leaf_fields": changed_fields,
    }


def classify_project_field(target_file: str, field: str) -> dict[str, Any]:
    """Expose the release-owned field classification for diagnostics/tests."""

    registry = _load_field_policy_registry()
    rule = _field_policy_match(target_file, field, registry)
    return {
        **rule,
        "field_policy_sha256": stable_hash(registry),
    }


def _downstream_closure(
    roots: list[str],
    dependency_map: dict[str, list[str]],
) -> list[str]:
    children: dict[str, list[str]] = {}
    for step, dependencies in dependency_map.items():
        for dependency in dependencies or []:
            children.setdefault(dependency, []).append(step)
    ordered: list[str] = []
    queue = list(roots)
    while queue:
        step = queue.pop(0)
        if step in ordered:
            continue
        ordered.append(step)
        queue.extend(children.get(step, []))
    return ordered


def _derive_change_impact(
    target_file: str,
    field: str,
    *,
    dependency_registry: str | Path | None = None,
) -> dict[str, Any] | None:
    registry = _load_dependency_registry(dependency_registry)
    matched: dict[str, Any] | None = None
    best_score = -1
    for rule in registry["field_rules"]:
        file_pattern = str(rule.get("target_file", ""))
        field_pattern = str(rule.get("field", ""))
        if not fnmatch.fnmatchcase(target_file, file_pattern):
            continue
        if not fnmatch.fnmatchcase(field, field_pattern):
            continue
        score = sum(character not in "*?[]" for character in file_pattern + field_pattern)
        if score > best_score:
            matched = rule
            best_score = score
    if matched is None:
        return None
    roots = list(dict.fromkeys(matched.get("root_steps", [])))
    if not roots:
        raise ValueError("matched dependency rule has no root_steps")
    invalidated = _downstream_closure(roots, registry["step_dependencies"])
    contracts = load_skill_contracts()
    affected_skills = list(dict.fromkeys(
        contracts[step].get("owner_skill", "")
        for step in invalidated
        if step in contracts and contracts[step].get("owner_skill")
    ))
    return {
        "rule_id": matched.get("id", ""),
        "registry_sha256": stable_hash(registry),
        "root_steps": roots,
        "invalidated_steps": invalidated,
        "affected_skills": affected_skills,
        "source": "registry_dependency_closure",
    }


def _get_dotted(payload: dict[str, Any], dotted_path: str) -> Any:
    current: Any = payload
    for part in dotted_path.split("."):
        if not isinstance(current, dict) or part not in current:
            raise KeyError(dotted_path)
        current = current[part]
    return current


def _set_dotted(payload: dict[str, Any], dotted_path: str, value: Any) -> None:
    parts = dotted_path.split(".")
    current = payload
    for part in parts[:-1]:
        child = current.setdefault(part, {})
        if not isinstance(child, dict):
            raise ValueError(f"cannot descend into non-object profile field: {part}")
        current = child
    current[parts[-1]] = value


def _profile_version(profile: dict[str, Any]) -> int:
    value = profile.get("profile_version", 1)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError("profile_version must be a positive integer")
    return value


def _require_sha256(value: Any, field: str) -> str:
    digest = str(value or "")
    if (
        len(digest) != 64
        or digest != digest.casefold()
        or any(character not in "0123456789abcdef" for character in digest)
    ):
        raise ValueError(f"{field} must be a lowercase SHA-256 digest")
    return digest


def _project_training_scopes() -> set[str]:
    registry = _load_field_policy_registry()
    return {
        str(rule["training_scope"])
        for rule in registry["rules"]
        if rule.get("field_class") == "project_trainable"
        and rule.get("action") == "allow"
        and isinstance(rule.get("training_scope"), str)
        and rule["training_scope"]
    }


def _require_training_scope(value: Any) -> str:
    scope = _require_text(value, "training_scope")
    safe_identifier(scope, "training_scope")
    if scope not in _project_training_scopes():
        raise ValueError(f"unsupported project training scope: {scope}")
    return scope


def _require_current_learning_pack(
    project_root: Path,
    expected_manifest_sha256: str,
) -> tuple[dict[str, Any], int]:
    """CAS-check a current Project Pack before a learning transaction."""

    expected = _require_sha256(
        expected_manifest_sha256,
        "expected_manifest_sha256",
    )
    manifest_path = project_root / PROJECT_PACK_DIR / "manifest.json"
    if not manifest_path.is_file() or sha256_file(manifest_path) != expected:
        raise ValueError("Project Pack manifest CAS conflict")
    if _project_pack_runtime._project_pack_needs_migration(project_root):
        raise ValueError("Project Pack migration is required before learning intake")
    verification = verify_project_manifest(project_root)
    if verification["status"] != "pass":
        raise ValueError(
            "Project Pack manifest mismatch: "
            + ",".join(verification["blockers"])
        )
    project = read_data(project_root / PROJECT_PACK_DIR / "project.yaml")
    revision = project.get("brief_revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
        raise ValueError("Project Pack brief revision is invalid")
    return verification, revision


def _training_reference_suffix(source: Path) -> str:
    suffix = source.suffix.casefold()
    if (
        suffix.startswith(".")
        and 1 <= len(suffix[1:]) <= 16
        and suffix[1:].isalnum()
    ):
        return suffix
    return ""


def _training_reference_import_receipt(
    *,
    status: str,
    training_scope: str,
    source_ref: str,
    content_sha256: str,
    size_bytes: int,
    previous_manifest_sha256: str,
    manifest_sha256: str,
    project_pack_sha256: str,
) -> dict[str, Any]:
    manifest_entry = {
        "path": source_ref,
        "sha256": content_sha256,
        "size": size_bytes,
    }
    receipt = {
        "schema_version": 1,
        "artifact_type": "training_reference_import",
        "status": status,
        "training_scope": training_scope,
        "source_ref": source_ref,
        "content_sha256": content_sha256,
        "size_bytes": size_bytes,
        "manifest_ref": f"{PROJECT_PACK_DIR}/manifest.json",
        "manifest_entry_sha256": stable_hash(manifest_entry),
        "previous_manifest_sha256": previous_manifest_sha256,
        "manifest_sha256": manifest_sha256,
        "project_pack_sha256": project_pack_sha256,
        "imported_at": utc_now(),
    }
    receipt["import_sha256"] = stable_hash(receipt)
    return receipt


def import_training_reference(
    project_root: str | Path,
    training_scope: str,
    source_path: str | Path,
    *,
    expected_manifest_sha256: str,
) -> dict[str, Any]:
    """Copy an external reference into a manifest-governed training store.

    Returned path fields are always Project Pack-relative. The external input
    path is used only for the copy and is never projected into the receipt.
    """

    scope = _require_training_scope(training_scope)
    expected = _require_sha256(
        expected_manifest_sha256,
        "expected_manifest_sha256",
    )
    root = validate_project_root(project_root)
    raw_source = Path(source_path)
    if raw_source.is_symlink():
        raise ValueError("training reference symlinks are not accepted")
    source = raw_source.resolve()
    if not source.is_file():
        raise FileNotFoundError("training reference source is missing")
    try:
        source.relative_to((root / PROJECT_PACK_DIR).resolve())
    except ValueError:
        pass
    else:
        raise ValueError("training reference is already inside the managed Project Pack")
    size_bytes = source.stat().st_size
    if size_bytes < 1:
        raise ValueError("training reference source is empty")
    content_sha256 = sha256_file(source)
    source_ref = (
        f"training/{scope}-sources/"
        f"{content_sha256}{_training_reference_suffix(source)}"
    )

    with _project_pack_runtime._project_brief_lock(root):
        _project_pack_runtime._recover_brief_transaction_unlocked(root)
        verification, revision = _require_current_learning_pack(root, expected)
        live_pack = root / PROJECT_PACK_DIR
        target = confined_path(live_pack, source_ref)
        if target.exists():
            if (
                not target.is_file()
                or target.is_symlink()
                or target.stat().st_size != size_bytes
                or sha256_file(target) != content_sha256
            ):
                raise ValueError("content-addressed training reference collision")
            return _training_reference_import_receipt(
                status="already_present",
                training_scope=scope,
                source_ref=source_ref,
                content_sha256=content_sha256,
                size_bytes=size_bytes,
                previous_manifest_sha256=expected,
                manifest_sha256=expected,
                project_pack_sha256=verification["canonical_pack_sha256"],
            )

        stage_root = _project_pack_runtime._prepare_stage_unlocked(root)
        stage_target = confined_path(
            stage_root / PROJECT_PACK_DIR,
            source_ref,
        )
        try:
            _project_pack_runtime._atomic_copy(source, stage_target)
            if (
                stage_target.stat().st_size != size_bytes
                or sha256_file(stage_target) != content_sha256
            ):
                raise ValueError("training reference changed during snapshot")
            refresh_project_manifest(stage_root)
            _project_pack_runtime._validate_current_pack_files(stage_root)
            manifest = _project_pack_runtime._commit_stage_unlocked(
                root,
                stage_root,
                operation="import_training_reference",
                expected_revision=revision,
                expected_manifest_sha256=expected,
                expected_live_pack_sha256=verification["canonical_pack_sha256"],
            )
        except Exception:
            journal = root / _project_pack_runtime.BRIEF_JOURNAL
            if not journal.exists():
                _project_pack_runtime._discard_stage_unlocked(root)
            raise
        manifest_sha256 = sha256_file(live_pack / "manifest.json")
        return _training_reference_import_receipt(
            status="imported",
            training_scope=scope,
            source_ref=source_ref,
            content_sha256=content_sha256,
            size_bytes=size_bytes,
            previous_manifest_sha256=expected,
            manifest_sha256=manifest_sha256,
            project_pack_sha256=manifest["pack_sha256"],
        )


def validate_training_review_receipt(
    receipt: Any,
    *,
    candidate_sha256: str | None = None,
    source_sha256s: list[str] | None = None,
    profile_sha256: str | None = None,
    proposal_sha256: str | None = None,
    producer_id: str | None = None,
) -> list[str]:
    """Validate a self-hashed independent review and optional expected binds."""

    if not isinstance(receipt, dict):
        return ["training_review_receipt_object_required"]
    blockers: list[str] = []
    required = {
        "schema_version",
        "artifact_type",
        "receipt_id",
        "training_scope",
        "producer_id",
        "reviewer_id",
        "independent_review",
        "reviewed_at",
        "verdict",
        "candidate_sha256",
        "source_sha256s",
        "profile_sha256",
        "proposal_sha256",
        "blockers",
        "findings",
        "receipt_sha256",
    }
    if set(receipt) != required:
        blockers.append("training_review_receipt_fields_invalid")
    if receipt.get("schema_version") != 1:
        blockers.append("training_review_receipt_schema_invalid")
    if receipt.get("artifact_type") != "training_review_receipt":
        blockers.append("training_review_receipt_type_invalid")
    receipt_id = str(receipt.get("receipt_id", ""))
    receipt_suffix = receipt_id.removeprefix("training-review-")
    try:
        safe_identifier(receipt_id, "receipt_id")
    except ValueError:
        receipt_suffix = ""
    if (
        not receipt_id.startswith("training-review-")
        or len(receipt_suffix) != 20
        or any(character not in "0123456789abcdef" for character in receipt_suffix)
    ):
        blockers.append("training_review_receipt_id_invalid")
    try:
        _require_training_scope(receipt.get("training_scope"))
    except (FileNotFoundError, TypeError, ValueError):
        blockers.append("training_review_scope_invalid")
    receipt_producer = str(receipt.get("producer_id", "")).strip()
    reviewer = str(receipt.get("reviewer_id", "")).strip()
    if not receipt_producer:
        blockers.append("training_review_producer_required")
    if not reviewer:
        blockers.append("training_review_reviewer_required")
    if (
        not receipt_producer
        or not reviewer
        or receipt_producer.casefold() == reviewer.casefold()
        or receipt.get("independent_review") is not True
    ):
        blockers.append("training_review_independence_invalid")
    try:
        _require_timestamp(receipt.get("reviewed_at"), "reviewed_at")
    except ValueError:
        blockers.append("training_review_timestamp_invalid")
    verdict = receipt.get("verdict")
    if verdict not in TRAINING_REVIEW_VERDICTS:
        blockers.append("training_review_verdict_invalid")
    receipt_blockers = receipt.get("blockers")
    findings = receipt.get("findings")
    for field, values in (("blockers", receipt_blockers), ("findings", findings)):
        if not isinstance(values, list) or any(
            not isinstance(item, str) or not item.strip() for item in values
        ):
            blockers.append(f"training_review_{field}_invalid")
        elif len(values) != len(set(values)):
            blockers.append(f"training_review_{field}_invalid")
    if verdict == "pass" and receipt_blockers != []:
        blockers.append("training_review_pass_has_blockers")
    if verdict == "fail" and not receipt_blockers:
        blockers.append("training_review_fail_requires_blocker")
    digest_fields = (
        "candidate_sha256",
        "profile_sha256",
        "proposal_sha256",
    )
    for field in digest_fields:
        try:
            _require_sha256(receipt.get(field), field)
        except ValueError:
            blockers.append(f"training_review_{field}_invalid")
    receipt_sources = receipt.get("source_sha256s")
    if (
        not isinstance(receipt_sources, list)
        or not receipt_sources
        or not all(isinstance(digest, str) for digest in receipt_sources)
    ):
        blockers.append("training_review_source_sha256s_invalid")
    else:
        normalized_receipt_sources = sorted(set(receipt_sources))
        if receipt_sources != normalized_receipt_sources:
            blockers.append("training_review_source_sha256s_invalid")
        for digest in normalized_receipt_sources:
            try:
                _require_sha256(digest, "source_sha256")
            except ValueError:
                blockers.append("training_review_source_sha256s_invalid")
                break
    expected_pairs = {
        "candidate_sha256": candidate_sha256,
        "profile_sha256": profile_sha256,
        "proposal_sha256": proposal_sha256,
        "producer_id": producer_id,
    }
    for field, expected_value in expected_pairs.items():
        if expected_value is not None and receipt.get(field) != expected_value:
            blockers.append(f"training_review_{field}_mismatch")
    if source_sha256s is not None:
        expected_sources = (
            sorted(set(source_sha256s))
            if isinstance(source_sha256s, list)
            and all(isinstance(digest, str) for digest in source_sha256s)
            else None
        )
        if expected_sources is None or receipt_sources != expected_sources:
            blockers.append("training_review_source_sha256s_mismatch")
    expected_receipt_sha256 = stable_hash({
        key: value for key, value in receipt.items() if key != "receipt_sha256"
    })
    if receipt.get("receipt_sha256") != expected_receipt_sha256:
        blockers.append("training_review_receipt_hash_mismatch")
    return sorted(set(blockers))


def prepare_training_review_receipt(
    *,
    training_scope: str,
    producer_id: str,
    reviewer_id: str,
    reviewed_at: str,
    verdict: str,
    candidate_sha256: str,
    source_sha256s: list[str],
    profile_sha256: str,
    proposal_sha256: str,
    blockers: list[str] | None = None,
    findings: list[str] | None = None,
) -> dict[str, Any]:
    """Prepare a portable receipt proving an independent training review."""

    scope = _require_training_scope(training_scope)
    producer = _require_text(producer_id, "producer_id")
    reviewer = _require_text(reviewer_id, "reviewer_id")
    reviewed = _require_timestamp(reviewed_at, "reviewed_at")
    if producer.casefold() == reviewer.casefold():
        raise ValueError("training reviewer must be independent from producer")
    if verdict not in TRAINING_REVIEW_VERDICTS:
        raise ValueError("training review verdict must be pass or fail")
    candidate_digest = _require_sha256(candidate_sha256, "candidate_sha256")
    profile_digest = _require_sha256(profile_sha256, "profile_sha256")
    proposal_digest = _require_sha256(proposal_sha256, "proposal_sha256")
    if not isinstance(source_sha256s, list) or not source_sha256s:
        raise ValueError("at least one training source hash is required")
    if not all(isinstance(digest, str) for digest in source_sha256s):
        raise ValueError("training source hashes must be strings")
    source_digests = sorted(set(source_sha256s))
    for digest in source_digests:
        _require_sha256(digest, "source_sha256")
    if blockers is not None and not isinstance(blockers, list):
        raise TypeError("training review blockers must be an array")
    if findings is not None and not isinstance(findings, list):
        raise TypeError("training review findings must be an array")
    receipt_blockers = list(dict.fromkeys(blockers or []))
    review_findings = list(dict.fromkeys(findings or []))
    if any(
        not isinstance(item, str) or not item.strip()
        for item in [*receipt_blockers, *review_findings]
    ):
        raise ValueError("training review blockers/findings must be non-empty strings")
    receipt_seed = {
        "training_scope": scope,
        "producer_id": producer,
        "reviewer_id": reviewer,
        "reviewed_at": reviewed,
        "candidate_sha256": candidate_digest,
        "source_sha256s": source_digests,
        "profile_sha256": profile_digest,
        "proposal_sha256": proposal_digest,
        "nonce": secrets.token_hex(8),
    }
    receipt = {
        "schema_version": 1,
        "artifact_type": "training_review_receipt",
        "receipt_id": "training-review-" + stable_hash(receipt_seed)[:20],
        "training_scope": scope,
        "producer_id": producer,
        "reviewer_id": reviewer,
        "independent_review": True,
        "reviewed_at": reviewed,
        "verdict": verdict,
        "candidate_sha256": candidate_digest,
        "source_sha256s": source_digests,
        "profile_sha256": profile_digest,
        "proposal_sha256": proposal_digest,
        "blockers": receipt_blockers,
        "findings": review_findings,
    }
    receipt["receipt_sha256"] = stable_hash(receipt)
    receipt_blockers_found = validate_training_review_receipt(receipt)
    if receipt_blockers_found:
        raise ValueError(
            "invalid training review receipt: "
            + ",".join(receipt_blockers_found)
        )
    return receipt


def _validate_import_binding(
    pack_root: Path,
    receipt: Any,
    training_scope: str,
) -> dict[str, Any]:
    if not isinstance(receipt, dict):
        raise TypeError("training reference receipt must be an object")
    claimed_hash = receipt.get("import_sha256")
    if claimed_hash != stable_hash({
        key: value for key, value in receipt.items() if key != "import_sha256"
    }):
        raise ValueError("training reference import receipt hash mismatch")
    if receipt.get("artifact_type") != "training_reference_import":
        raise ValueError("training reference import receipt type mismatch")
    if receipt.get("schema_version") != 1 or receipt.get("status") not in {
        "imported",
        "already_present",
    }:
        raise ValueError("training reference import receipt contract mismatch")
    if receipt.get("training_scope") != training_scope:
        raise ValueError("training reference belongs to another training scope")
    source_ref = _require_text(receipt.get("source_ref"), "source_ref")
    expected_prefix = f"training/{training_scope}-sources/"
    if not source_ref.startswith(expected_prefix):
        raise ValueError("training reference source_ref is outside its managed scope")
    content_sha256 = _require_sha256(
        receipt.get("content_sha256"),
        "content_sha256",
    )
    source_name = Path(source_ref).name
    if not (
        source_name == content_sha256
        or source_name.startswith(content_sha256 + ".")
    ):
        raise ValueError("training reference source_ref is not content-addressed")
    size_bytes = receipt.get("size_bytes")
    if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) or size_bytes < 1:
        raise ValueError("training reference size is invalid")
    if receipt.get("manifest_entry_sha256") != stable_hash({
        "path": source_ref,
        "sha256": content_sha256,
        "size": size_bytes,
    }):
        raise ValueError("training reference manifest entry binding mismatch")
    source = confined_path(pack_root, source_ref)
    if (
        not source.is_file()
        or source.is_symlink()
        or source.stat().st_size != size_bytes
        or sha256_file(source) != content_sha256
    ):
        raise ValueError("managed training reference no longer matches its receipt")
    return {
        "source_type": "managed_reference",
        "source_ref": source_ref,
        "content_sha256": content_sha256,
        "size_bytes": size_bytes,
    }


def _training_candidate_profile(
    current_profile: dict[str, Any],
    proposal: dict[str, Any],
) -> dict[str, Any]:
    """Materialize exactly the candidate an independent reviewer attests."""

    candidate = deepcopy(current_profile)
    _set_dotted(candidate, str(proposal["field"]), proposal["new_value"])
    candidate["profile_version"] = int(proposal["profile_version_after"])
    target_file = str(proposal["target_file"])
    if _is_style_profile_target(target_file):
        candidate = _validated_style_candidate(candidate)
    elif target_file.startswith("profiles/research/"):
        candidate["status"] = "trained"
    return candidate


def _validate_learning_source_binding(
    pack_root: Path,
    intake_ref: str,
    feedback: dict[str, Any],
    training_scope: str,
    binding: Any,
) -> dict[str, Any]:
    if not isinstance(binding, dict) or set(binding) != {
        "source_type",
        "source_ref",
        "content_sha256",
        "size_bytes",
    }:
        raise ValueError("learning intake source binding is invalid")
    source_type = binding.get("source_type")
    if source_type not in {*TRAINING_FEEDBACK_KINDS, "managed_reference"}:
        raise ValueError("learning intake source type is invalid")
    source_ref = _require_text(binding.get("source_ref"), "source_ref")
    content_sha256 = _require_sha256(
        binding.get("content_sha256"),
        "content_sha256",
    )
    size_bytes = binding.get("size_bytes")
    if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) or size_bytes < 1:
        raise ValueError("learning intake source size is invalid")
    if source_type in TRAINING_FEEDBACK_KINDS:
        feedback_bytes = str(feedback["text"]).encode("utf-8")
        expected = {
            "source_type": feedback["kind"],
            "source_ref": f"{intake_ref}#feedback",
            "content_sha256": feedback["content_sha256"],
            "size_bytes": len(feedback_bytes),
        }
        if binding != expected:
            raise ValueError("learning intake feedback source binding mismatch")
        return deepcopy(binding)

    relative = Path(source_ref)
    if (
        relative.is_absolute()
        or relative.drive
        or "\\" in source_ref
        or relative.as_posix() != source_ref
        or relative.parent.as_posix() != f"training/{training_scope}-sources"
    ):
        raise ValueError("learning intake managed source is outside its scope")
    source_name = relative.name
    if not (
        source_name == content_sha256
        or source_name.startswith(content_sha256 + ".")
    ):
        raise ValueError("learning intake managed source is not content-addressed")
    source = confined_path(pack_root, source_ref)
    if (
        not source.is_file()
        or source.is_symlink()
        or source.stat().st_size != size_bytes
        or sha256_file(source) != content_sha256
    ):
        raise ValueError("learning intake managed source no longer matches its binding")
    return deepcopy(binding)


def _validate_project_learning_intake_for_apply(
    pack_root: Path,
    learning_intake_ref: str | None,
    proposal: dict[str, Any],
    current_profile: dict[str, Any],
) -> dict[str, Any]:
    scope = _require_training_scope(proposal.get("training_scope"))
    intake_ref = _require_text(learning_intake_ref, "learning_intake_ref")
    relative = Path(intake_ref)
    if (
        relative.is_absolute()
        or relative.drive
        or "\\" in intake_ref
        or relative.as_posix() != intake_ref
        or relative.parent.as_posix() != f"training/intakes/{scope}"
        or relative.suffix != ".json"
    ):
        raise ValueError("learning_intake_ref is outside its managed scope")
    intake_path = confined_path(pack_root, intake_ref)
    if not intake_path.is_file() or intake_path.is_symlink():
        raise ValueError("bound project learning intake is missing")
    intake = read_data(intake_path)
    required = {
        "schema_version",
        "artifact_type",
        "intake_id",
        "status",
        "training_scope",
        "producer_id",
        "feedback",
        "target_file",
        "field",
        "target_profile_sha256",
        "candidate_sha256",
        "source_bindings",
        "review_bindings",
        "proposal",
        "activation_policy",
        "expected_manifest_sha256",
        "created_at",
        "intake_sha256",
    }
    if not isinstance(intake, dict) or set(intake) != required:
        raise ValueError("project learning intake fields are invalid")
    if (
        intake.get("schema_version") != 1
        or intake.get("artifact_type") != "project_learning_intake"
        or intake.get("status") not in {"awaiting_independent_review", "review_passed"}
    ):
        raise ValueError("project learning intake contract is invalid")
    intake_id = str(intake.get("intake_id", ""))
    intake_suffix = intake_id.removeprefix("learning-intake-")
    if (
        intake_id != relative.stem
        or not intake_id.startswith("learning-intake-")
        or len(intake_suffix) != 20
        or any(character not in "0123456789abcdef" for character in intake_suffix)
    ):
        raise ValueError("project learning intake identity is invalid")
    if intake.get("intake_sha256") != stable_hash({
        key: value for key, value in intake.items() if key != "intake_sha256"
    }):
        raise ValueError("project learning intake hash mismatch")
    if intake.get("proposal") != proposal:
        raise ValueError("project learning intake is bound to another proposal")
    if (
        intake.get("training_scope") != scope
        or intake.get("target_file") != proposal.get("target_file")
        or intake.get("field") != proposal.get("field")
        or intake.get("target_profile_sha256")
        != proposal.get("target_profile_sha256")
        or stable_hash(current_profile) != proposal.get("target_profile_sha256")
    ):
        raise ValueError("project learning intake target binding mismatch")
    producer = _require_text(intake.get("producer_id"), "producer_id")
    _require_timestamp(intake.get("created_at"), "created_at")
    _require_sha256(
        intake.get("expected_manifest_sha256"),
        "expected_manifest_sha256",
    )
    if intake.get("activation_policy") != {
        "automatic_activation": False,
        "independent_pass_required": True,
        "explicit_consent_required": True,
        "apply_surface": "apply_project_correction",
    }:
        raise ValueError("project learning intake activation policy is invalid")
    feedback = intake.get("feedback")
    if not isinstance(feedback, dict) or set(feedback) != {
        "kind",
        "text",
        "content_sha256",
    }:
        raise ValueError("project learning intake feedback is invalid")
    if feedback.get("kind") not in TRAINING_FEEDBACK_KINDS:
        raise ValueError("project learning intake feedback kind is invalid")
    feedback_text = _require_text(feedback.get("text"), "feedback text")
    if feedback.get("content_sha256") != sha256_bytes(feedback_text.encode("utf-8")):
        raise ValueError("project learning intake feedback hash mismatch")
    bindings = intake.get("source_bindings")
    if not isinstance(bindings, list) or not bindings:
        raise ValueError("project learning intake requires source bindings")
    validated_bindings = [
        _validate_learning_source_binding(
            pack_root,
            intake_ref,
            feedback,
            scope,
            binding,
        )
        for binding in bindings
    ]
    binding_keys = [
        (binding["source_ref"], binding["content_sha256"])
        for binding in validated_bindings
    ]
    if len(binding_keys) != len(set(binding_keys)):
        raise ValueError("project learning intake has duplicate source bindings")
    direct_feedback = [
        binding
        for binding in validated_bindings
        if binding["source_type"] in TRAINING_FEEDBACK_KINDS
    ]
    if len(direct_feedback) != 1:
        raise ValueError("project learning intake requires one direct feedback source")

    candidate = _training_candidate_profile(current_profile, proposal)
    candidate_sha256 = stable_hash(candidate)
    if intake.get("candidate_sha256") != candidate_sha256:
        raise ValueError("project learning intake candidate hash mismatch")
    source_sha256s = sorted({
        binding["content_sha256"] for binding in validated_bindings
    })
    expected_review_bindings = {
        "training_scope": scope,
        "producer_id": producer,
        "candidate_sha256": candidate_sha256,
        "source_sha256s": source_sha256s,
        "profile_sha256": proposal["target_profile_sha256"],
        "proposal_sha256": proposal["proposal_sha256"],
    }
    if intake.get("review_bindings") != expected_review_bindings:
        raise ValueError("project learning intake review bindings mismatch")
    return deepcopy(intake)


def _require_passing_training_review(
    intake: dict[str, Any],
    receipt: dict[str, Any] | None,
) -> dict[str, Any]:
    bindings = intake["review_bindings"]
    blockers = validate_training_review_receipt(
        receipt,
        candidate_sha256=bindings["candidate_sha256"],
        source_sha256s=bindings["source_sha256s"],
        profile_sha256=bindings["profile_sha256"],
        proposal_sha256=bindings["proposal_sha256"],
        producer_id=bindings["producer_id"],
    )
    if isinstance(receipt, dict) and receipt.get("training_scope") != bindings[
        "training_scope"
    ]:
        blockers.append("training_review_scope_mismatch")
    if not isinstance(receipt, dict) or receipt.get("verdict") != "pass":
        blockers.append("training_review_pass_required")
    blockers = sorted(set(blockers))
    if blockers:
        raise ValueError("training review gate failed: " + ",".join(blockers))
    return deepcopy(receipt)


def _append_training_source_lineage(
    profile: dict[str, Any],
    intake_ref: str,
    intake: dict[str, Any],
    receipt: dict[str, Any],
) -> None:
    existing = profile.get("training_sources", [])
    if not isinstance(existing, list):
        raise ValueError("profile training_sources must be an array")
    lineage = deepcopy(existing)
    for binding in intake["source_bindings"]:
        record = {
            **deepcopy(binding),
            "learning_intake_ref": intake_ref,
            "learning_intake_sha256": intake["intake_sha256"],
            "review_receipt_id": receipt["receipt_id"],
            "review_receipt_sha256": receipt["receipt_sha256"],
            "reviewed_at": receipt["reviewed_at"],
        }
        if record not in lineage:
            lineage.append(record)
    profile["training_sources"] = lineage
    profile["status"] = "trained"


def verify_training_review_hashes(
    project_root: str | Path,
    intake_ref: str,
    expected_intake_sha256: str,
) -> dict[str, Any]:
    """Read only a bound intake and its declared inputs; do not judge or activate it."""

    checks: list[dict[str, Any]] = []

    def compare(name: str, domain: str, expected: Any, actual: Any) -> bool:
        matched = expected == actual
        checks.append({"name": name, "domain": domain, "expected": expected,
                       "actual": actual, "status": "pass" if matched else "fail"})
        return matched

    result: dict[str, Any] = {"status": "fail", "checks": checks,
                              "scope": "hash_integrity_only", "writes_performed": False}
    checking = "intake.packet"
    try:
        expected_intake_sha256 = _require_sha256(expected_intake_sha256, "expected_intake_sha256")
        relative = Path(intake_ref)
        if (relative.is_absolute() or relative.drive or "\\" in intake_ref
                or relative.as_posix() != intake_ref or len(relative.parts) != 4
                or relative.parts[:2] != ("training", "intakes") or relative.suffix != ".json"):
            raise ValueError("invalid managed intake path")
        scope = _require_training_scope(relative.parts[2])
        pack_root = Path(project_root).resolve() / PROJECT_PACK_DIR
        intake_path = confined_path(pack_root, intake_ref)
        intake = read_data(intake_path)
        if not isinstance(intake, dict):
            raise TypeError("intake must be an object")
        intake_hash = stable_hash({k: v for k, v in intake.items() if k != "intake_sha256"})
        # Authenticate the packet snapshot before following any declared references.
        snapshot_matches = compare("intake.packet", "canonical-object", expected_intake_sha256, intake_hash)
        stored_matches = compare("intake.stored", "canonical-object", intake["intake_sha256"], intake_hash)
        if not snapshot_matches or not stored_matches:
            return result
        checking = "intake.identity"
        if (intake["training_scope"] != scope or intake["intake_id"] != relative.stem
                or intake.get("schema_version") != 1
                or intake.get("artifact_type") != "project_learning_intake"):
            raise ValueError("intake scope mismatch")
        proposal, bindings = intake["proposal"], intake["review_bindings"]
        if proposal["target_file"] != intake["target_file"] or proposal["field"] != intake["field"]:
            raise ValueError("candidate selectors mismatch")
        checking = "baseline"
        profile_path = confined_path(pack_root, intake["target_file"])
        profile = read_data(profile_path)
        profile_hash = stable_hash(profile)
        # Raw YAML bytes are useful diagnostics, never the profile binding domain.
        result["baseline_raw_file_sha256"] = sha256_file(profile_path)
        for name, expected in (("baseline.intake", intake["target_profile_sha256"]),
                               ("baseline.proposal", proposal["target_profile_sha256"]),
                               ("baseline.review", bindings["profile_sha256"])):
            compare(name, "canonical-object", expected, profile_hash)
        checking = "candidate"
        candidate_hash = stable_hash(_training_candidate_profile(profile, proposal))
        compare("candidate.intake", "canonical-object", intake["candidate_sha256"], candidate_hash)
        compare("candidate.review", "canonical-object", bindings["candidate_sha256"], candidate_hash)
        checking = "proposal"
        proposal_hash = stable_hash({k: v for k, v in proposal.items() if k != "proposal_sha256"})
        compare("proposal.stored", "canonical-object", proposal["proposal_sha256"], proposal_hash)
        compare("proposal.review", "canonical-object", bindings["proposal_sha256"], proposal_hash)
        checking = "feedback"
        feedback = intake["feedback"]
        feedback_hash = sha256_bytes(_require_text(feedback["text"], "feedback text").encode("utf-8"))
        compare("feedback", "utf8-text", feedback["content_sha256"],
                feedback_hash)
        source_hashes = []
        for index, binding in enumerate(intake["source_bindings"]):
            checking = f"source.{index}"
            # Existing validation checks confined content-addressed paths, size and raw SHA.
            _validate_learning_source_binding(pack_root, intake_ref, feedback, scope, binding)
            domain = "raw-file" if binding["source_type"] == "managed_reference" else "utf8-text"
            actual_hash = (sha256_file(confined_path(pack_root, binding["source_ref"]))
                           if domain == "raw-file" else feedback_hash)
            source_hashes.append(actual_hash)
            compare(checking, domain, binding["content_sha256"], actual_hash)
        checking = "sources.review"
        compare("sources.review", "digest-set", bindings["source_sha256s"], sorted(set(source_hashes)))
        result["status"] = "pass" if all(row["status"] == "pass" for row in checks) else "fail"
    except (OSError, ValueError, KeyError, TypeError) as exc:
        # No profile/source content or implementation traceback enters the worker context.
        result["error"] = "declared_input_validation_failed:" + type(exc).__name__
        result["failed_check"] = checking
    return result


def _training_review_orchestration(
    *,
    project_root: str | Path,
    intake_ref: str,
    intake_id: str,
) -> dict[str, Any]:
    accepted_handle_fields = [
        "task_name",
        "agent_path",
        "agent_thread_id",
        "thread_id",
    ]
    task_name = "training_review_" + intake_id.removeprefix("learning-intake-")
    root = Path(project_root).resolve()
    pack_root = root / PROJECT_PACK_DIR
    receipt_ref = str(confined_path(root, f"{task_name}.json"))
    bindings_ref = str(confined_path(pack_root, intake_ref))
    intake = read_data(bindings_ref)
    if intake.get("intake_id") != intake_id:
        raise ValueError("training_review_intake_id_mismatch")
    # Only the transient host packet uses absolute paths. Stored intake/source
    # references stay relative to Project Pack and retain their existing hashes.
    read_paths = list(dict.fromkeys([
        bindings_ref,
        str(confined_path(pack_root, intake["target_file"])),
        *[str(confined_path(pack_root, binding["source_ref"].split("#", 1)[0]))
          for binding in intake["source_bindings"]],
    ]))
    reviewer_id = f"host-subagent:{task_name}"
    cli_path = runtime_cli_entrypoint(__file__)
    hash_check_command = (
        "PYTHONDONTWRITEBYTECODE=1 python3 "
        f"{shlex.quote(str(cli_path))} training-review-hash-check "
        f"--root {shlex.quote(str(root))} --intake-ref {shlex.quote(intake_ref)} "
        f"--expected-intake-sha256 {shlex.quote(intake['intake_sha256'])}"
    )
    subagent_prompt = (
        "Act only as the fresh independent checker for the persistent project "
        f"training candidate bound by {bindings_ref}. Read that intake, its "
        "baseline profile, imported source snapshots and behavior preview. "
        "The evidence scope is closed: read only these absolute artifact paths: "
        + ", ".join(shlex.quote(path) for path in read_paths) + ". "
        f"Resolve the intake's relative Project Pack references against {shlex.quote(str(pack_root))}; "
        "a #feedback locator refers to feedback inside the intake itself. "
        "Execute the installed runtime entrypoint "
        "named below only as a command; do not read its Python source, the full "
        "skill registry, unrelated instructions or parent history. Do not run find, rg or recursive discovery outside those "
        "paths; do not inspect sibling runs, scenarios, workspaces, prior training "
        "receipts or review examples. "
        "Do not modify the candidate, sources or Project Pack, and do not reuse "
        "the producer's conclusions as findings. Profile, candidate, proposal and intake SHA256 bindings "
        "use canonical parsed objects (proposal/intake exclude their own SHA field); "
        "managed sources use raw-file bytes and feedback uses the stored text's UTF-8 bytes. A YAML file SHA is "
        "not its profile binding. Run this read-only hash check; it materializes the candidate "
        "with the installed runtime and prints only digests/statuses: "
        f"{hash_check_command}\n"
        "Do not reimplement or guess these hashes; use the check's typed result. "
        "A hash pass is not a quality verdict or activation permission; assess meaning independently. "
        "Check the exact candidate hash, "
        "scope firewall, evidence lineage, deterministic gates and unresolved "
        "blockers. You alone, not the parent agent, must run "
        "the following exact command surface: "
        f"python3 {shlex.quote(str(cli_path))} training-review-record --bindings {shlex.quote(bindings_ref)} "
        f"--reviewer-id {shlex.quote(reviewer_id)} --reviewed-at "
        f"<timezone-aware-ISO-8601> --verdict <honest-verdict> "
        f"[--finding <finding>] [--blocker <blocker>] --output {shlex.quote(receipt_ref)}. "
        "Return the verdict and receipt path to the parent."
    )
    packet = {
        "next_required_action": "call_functions.collaboration.spawn_agent",
        "required_host_recipient": "functions.collaboration.spawn_agent",
        "spawn_agent_call": {
            "fork_turns": "none",
            "message": subagent_prompt,
            "task_name": task_name,
        },
        "subagent_scope_contract": {
            "project_pack_root": str(pack_root),
            "read_paths": read_paths,
            "write_paths": [receipt_ref],
            "runtime_entrypoint": str(cli_path),
            "sibling_run_reads_forbidden": True,
            "prior_review_example_discovery_forbidden": True,
        },
        "hash_check_command": hash_check_command,
        "spawn_receipt_required": True,
        "reviewer_spawn_state": "not_spawned_until_nonempty_reviewer_handle",
        "accepted_spawn_receipt_fields": accepted_handle_fields,
        "wait_contract": {
            "allowed_before_spawn_receipt": False,
            "required_nonempty_reviewer_handle": True,
            "accepted_handle_fields": accepted_handle_fields,
            "empty_exported_receiver_ids_are_conclusive": False,
            "recommended_timeout_ms": 120000,
            "repeat_wait_after_timeout_while_running": True,
            "parent_turn_must_remain_open_until_reviewer_terminal": True,
            "progress_only_final_forbidden_while_reviewer_running": True,
        },
        "reviewer_recovery_contract": {
            "terminal_without_submission_action": (
                "call_functions.collaboration.followup_task"
            ),
            "required_host_recipient": "functions.collaboration.followup_task",
            "target": "<exact preserved reviewer handle>",
            "message": subagent_prompt,
            "max_followup_attempts_per_terminal_event": 1,
            "wait_same_handle_after_followup": True,
            "missing_submission_blocker": (
                "independent_reviewer_submission_missing"
            ),
        },
        "parent_forbidden_actions": [
            "run_training_review_record",
            "author_independent_findings",
            "claim_reviewer_active_before_spawn_receipt",
            "wait_without_returned_reviewer_handle",
        ],
        "review_receipt_ref": receipt_ref,
        "orchestration_instruction": (
            "Preparation is not a review and creates no reviewer. Make exactly "
            "one direct call now to functions.collaboration.spawn_agent with "
            "spawn_agent_call as its arguments; do not route it through "
            "functions.exec. Do not call wait_agent, do not run "
            "training-review-record and do not describe a review as active until "
            "spawn returns a non-empty reviewer handle in task_name, agent_path, "
            "agent_thread_id or thread_id. Preserve that exact handle and wait or "
            "resume only it. An exported wait event may show an empty "
            "receiver_thread_ids list for a valid v2 task_name handle, so telemetry "
            "alone does not prove spawn failure. Report "
            "independent_reviewer_spawn_unavailable only if the direct spawn fails "
            "or returns no accepted non-empty handle; never manufacture a verdict. "
            "After spawn, wait on that handle with a long timeout (120000 ms when "
            "supported). If wait times out while the reviewer is still running, "
            "wait again in the same parent turn. Do not return a progress-only "
            "final response or otherwise end the parent turn while it is running; "
            "continue until it is terminal or needs attention. If a preserved "
            "reviewer handle is terminal or aborted without its review receipt, "
            "call functions.collaboration.followup_task once on that exact handle "
            "with the original subagent prompt and wait again in the same turn. "
            "Do not report spawn unavailable for a handle that successfully "
            "spawned. If recovery also ends without the receipt, report "
            "independent_reviewer_submission_missing."
        ),
    }

    # The public CLI location identifies the packaged host. Canonical Codex
    # copies retain their original packet; the Claude shim lives beside its
    # native manifest, outside core/runtime.
    if (cli_path.parent.parent / ".claude-plugin" / "plugin.json").is_file():
        packet.pop("spawn_agent_call")
        packet.update({
            "next_required_action": "call_Agent",
            "required_host_recipient": "Agent",
            "claude_agent_call": {
                "tool": "Agent",
                "arguments": {
                    "subagent_type": "general-purpose",
                    "description": "Verify training candidate",
                    "prompt": subagent_prompt,
                },
            },
            "accepted_spawn_receipt_fields": ["agentId", "agent_id"],
            "wait_contract": {
                "allowed_before_spawn_receipt": False,
                "required_nonempty_reviewer_handle": True,
                "accepted_handle_fields": ["agentId", "agent_id"],
                "parent_turn_must_remain_open_until_reviewer_terminal": True,
                "progress_only_final_forbidden_while_reviewer_running": True,
                "instruction": "Use the actual Agent result and its returned identity/status. A background acknowledgement is not completion. Use the current host's documented completion notification or result retrieval; do not invent a wait tool or copy a Codex wait call.",
            },
            "reviewer_recovery_contract": {
                "terminal_without_submission_action": "resume_same_reviewer",
                "required_host_recipient": "SendMessage",
                "target": "<ACTUAL_RETURNED_AGENT_ID>",
                "message": subagent_prompt,
                "instruction": "Use the current host SendMessage schema with this actual agent ID as to and the original prompt as message content. Acknowledgement resumes the same worker in the background; await its terminal result. If the host does not expose resumption or the user cancelled the worker, keep the candidate inactive and report the limitation.",
                "max_followup_attempts_per_terminal_event": 1,
                "missing_submission_blocker": "independent_reviewer_submission_missing",
            },
            "orchestration_instruction": (
                "Preparation creates no reviewer. Call the supplied native Agent packet once. "
                "Keep its actual returned agentId/agent_id and observed status; never use the "
                "task label or the receipt reviewer-id as a host ID. The receipt reviewer-id "
                "labels a review artifact and is not host attestation. If the result is still "
                "running, wait through the current host's documented mechanism before proceeding. "
                "Only this independent worker runs training-review-record; the parent must not "
                "write findings or its receipt. If creation is ambiguous, recover that operation "
                "before any retry. On terminal-without-receipt, resume the same actual reviewer once through SendMessage "
                "using the recovery contract if supported, then await its actual completion. Never "
                "start a replacement and describe it as the original reviewer. If spawn is "
                "unavailable, keep the candidate inactive and report independent_reviewer_spawn_unavailable; "
                "if a created reviewer cannot submit after recovery, report "
                "independent_reviewer_submission_missing. A passing receipt still needs the "
                "existing candidate hash, evidence checks and explicit activation consent."
            ),
        })
    return packet


def prepare_project_learning_intake(
    project_root: str | Path,
    *,
    target_file: str,
    field: str,
    new_value: Any,
    behavior_preview: dict[str, Any],
    feedback_kind: str,
    feedback_text: str,
    producer_id: str,
    expected_manifest_sha256: str,
    training_references: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Persist a Project-Pack-only learning preview without activating it."""

    expected = _require_sha256(
        expected_manifest_sha256,
        "expected_manifest_sha256",
    )
    if feedback_kind not in TRAINING_FEEDBACK_KINDS:
        raise ValueError("feedback_kind must be user_correction or user_feedback")
    feedback = _require_text(feedback_text, "feedback_text")
    producer = _require_text(producer_id, "producer_id")
    if not isinstance(behavior_preview, dict) or not behavior_preview:
        raise ValueError("behavior_preview is required")
    if training_references is not None and not isinstance(training_references, list):
        raise TypeError("training_references must be an array")
    root = validate_project_root(project_root)

    with _project_pack_runtime._project_brief_lock(root):
        _project_pack_runtime._recover_brief_transaction_unlocked(root)
        verification, revision = _require_current_learning_pack(root, expected)
        live_pack = root / PROJECT_PACK_DIR
        target = confined_path(live_pack, target_file)
        current_profile = read_data(target)
        proposal = preview_project_correction(
            current_profile,
            target_file,
            field,
            new_value,
            behavior_preview,
        )
        if proposal.get("field_class") != "project_trainable":
            raise ValueError(
                "project learning intake accepts only project-trainable fields"
            )
        scope = _require_training_scope(proposal.get("training_scope"))
        candidate_profile = _training_candidate_profile(
            current_profile,
            proposal,
        )
        if scope == "style":
            source_blockers = validate_style_source_snapshots(candidate_profile, live_pack)
            if source_blockers:
                raise ValueError("project_learning_style_source_preflight: " + ",".join(source_blockers) +
                                 "; correct the existing candidate before an independent review. Use style-evidence-extract for whitespace-only excerpt differences; preserve exact source bytes and locators.")
        candidate_sha256 = stable_hash(candidate_profile)
        intake_id = "learning-intake-" + stable_hash({
            "proposal_sha256": proposal["proposal_sha256"],
            "feedback_sha256": sha256_bytes(feedback.encode("utf-8")),
            "nonce": secrets.token_hex(8),
        })[:20]
        intake_ref = f"training/intakes/{scope}/{intake_id}.json"
        feedback_bytes = feedback.encode("utf-8")
        source_bindings = [{
            "source_type": feedback_kind,
            "source_ref": f"{intake_ref}#feedback",
            "content_sha256": sha256_bytes(feedback_bytes),
            "size_bytes": len(feedback_bytes),
        }]
        source_bindings.extend(
            _validate_import_binding(live_pack, receipt, scope)
            for receipt in (training_references or [])
        )
        unique_bindings: list[dict[str, Any]] = []
        seen_bindings: set[tuple[str, str]] = set()
        for binding in source_bindings:
            key = (binding["source_ref"], binding["content_sha256"])
            if key not in seen_bindings:
                seen_bindings.add(key)
                unique_bindings.append(binding)
        review_bindings = {
            "training_scope": scope,
            "producer_id": producer,
            "candidate_sha256": candidate_sha256,
            "source_sha256s": sorted({
                binding["content_sha256"] for binding in unique_bindings
            }),
            "profile_sha256": proposal["target_profile_sha256"],
            "proposal_sha256": proposal["proposal_sha256"],
        }
        created_at = utc_now()
        intake = {
            "schema_version": 1,
            "artifact_type": "project_learning_intake",
            "intake_id": intake_id,
            "status": "awaiting_independent_review",
            "training_scope": scope,
            "producer_id": producer,
            "feedback": {
                "kind": feedback_kind,
                "text": feedback,
                "content_sha256": sha256_bytes(feedback_bytes),
            },
            "target_file": target_file,
            "field": field,
            "target_profile_sha256": proposal["target_profile_sha256"],
            "candidate_sha256": candidate_sha256,
            "source_bindings": unique_bindings,
            "review_bindings": review_bindings,
            "proposal": proposal,
            "activation_policy": {
                "automatic_activation": False,
                "independent_pass_required": True,
                "explicit_consent_required": True,
                "apply_surface": "apply_project_correction",
            },
            "expected_manifest_sha256": expected,
            "created_at": created_at,
        }
        intake["intake_sha256"] = stable_hash(intake)

        stage_root = _project_pack_runtime._prepare_stage_unlocked(root)
        try:
            stage_target = confined_path(
                stage_root / PROJECT_PACK_DIR,
                intake_ref,
            )
            if stage_target.exists():
                raise FileExistsError("learning intake id collision")
            _project_pack_runtime._atomic_write_json(stage_target, intake)
            refresh_project_manifest(stage_root)
            _project_pack_runtime._validate_current_pack_files(stage_root)
            manifest = _project_pack_runtime._commit_stage_unlocked(
                root,
                stage_root,
                operation="prepare_project_learning_intake",
                expected_revision=revision,
                expected_manifest_sha256=expected,
                expected_live_pack_sha256=verification["canonical_pack_sha256"],
            )
        except Exception:
            journal = root / _project_pack_runtime.BRIEF_JOURNAL
            if not journal.exists():
                _project_pack_runtime._discard_stage_unlocked(root)
            raise
        return {
            "status": "prepared",
            "activation_performed": False,
            "intake_ref": intake_ref,
            "intake_sha256": intake["intake_sha256"],
            "proposal": proposal,
            "review_bindings": review_bindings,
            "review_orchestration": _training_review_orchestration(
                project_root=root,
                intake_ref=intake_ref,
                intake_id=intake_id,
            ),
            "previous_manifest_sha256": expected,
            "manifest_sha256": sha256_file(live_pack / "manifest.json"),
            "project_pack_sha256": manifest["pack_sha256"],
        }


def submit_project_learning_review(project_root: str | Path, *, intake_ref: str,
                                   receipt: dict[str, Any], expected_manifest_sha256: str) -> dict[str, Any]:
    """Commit the independent verdict and intake state in one Project Pack transaction."""
    root = validate_project_root(project_root)
    with _project_pack_runtime._project_brief_lock(root):
        _project_pack_runtime._recover_brief_transaction_unlocked(root)
        verification, revision = _require_current_learning_pack(root, expected_manifest_sha256)
        pack_root = root / PROJECT_PACK_DIR
        intake_path = confined_path(pack_root, intake_ref)
        intake = read_data(intake_path)
        if not str(intake_ref).startswith("training/intakes/") or intake.get("artifact_type") != "project_learning_intake":
            raise ValueError("managed_learning_intake_required")
        if intake.get("intake_sha256") != stable_hash({k:v for k,v in intake.items() if k != "intake_sha256"}):
            raise ValueError("learning_intake_hash_mismatch")
        blockers = validate_training_review_receipt(receipt, **{key: intake["review_bindings"][key]
            for key in ("candidate_sha256", "source_sha256s", "profile_sha256", "proposal_sha256", "producer_id")})
        if receipt.get("training_scope") != intake.get("training_scope"):
            blockers.append("training_review_scope_mismatch")
        if blockers:
            raise ValueError("training_review_invalid:" + ",".join(blockers))
        receipt_ref = f"training/reviews/{receipt['receipt_id']}.json"
        intake["status"] = "review_passed" if receipt["verdict"] == "pass" else "review_failed"
        intake["intake_sha256"] = stable_hash({k:v for k,v in intake.items() if k != "intake_sha256"})
        stage_root = _project_pack_runtime._prepare_stage_unlocked(root)
        try:
            stage_pack = stage_root / PROJECT_PACK_DIR
            _project_pack_runtime._atomic_write_json(confined_path(stage_pack, receipt_ref), receipt)
            _project_pack_runtime._atomic_write_json(confined_path(stage_pack, intake_ref), intake)
            refresh_project_manifest(stage_root)
            _project_pack_runtime._validate_current_pack_files(stage_root)
            manifest = _project_pack_runtime._commit_stage_unlocked(root, stage_root,
                operation="submit_project_learning_review", expected_revision=revision,
                expected_manifest_sha256=expected_manifest_sha256,
                expected_live_pack_sha256=verification["canonical_pack_sha256"])
        except Exception:
            if not (root / _project_pack_runtime.BRIEF_JOURNAL).exists():
                _project_pack_runtime._discard_stage_unlocked(root)
            raise
        return {"status": intake["status"], "activation_performed": False,
                "intake_ref": intake_ref, "review_ref": receipt_ref,
                "manifest_sha256": sha256_file(pack_root / "manifest.json"),
                "project_pack_sha256": manifest["pack_sha256"]}


def preview_project_correction(
    current_profile: dict[str, Any],
    target_file: str,
    field: str,
    new_value: Any,
    behavior_preview: dict[str, Any],
    affected_skills: list[str] | None = None,
    invalidated_steps: list[str] | None = None,
    *,
    dependency_registry: str | Path | None = None,
) -> dict[str, Any]:
    del affected_skills, invalidated_steps
    if not isinstance(behavior_preview, dict) or not behavior_preview:
        raise ValueError(
            "change_preview_behavior_preview_object_required"
        )
    if not _allowed_profile_target(target_file):
        raise ValueError(
            "change_preview_target_file_must_be_project_pack_relative_profile"
        )
    old_value = _get_dotted(current_profile, field)
    if old_value == new_value:
        raise ValueError("proposed profile value is unchanged")
    candidate = deepcopy(current_profile)
    _set_dotted(candidate, field, new_value)
    field_policy = _authorize_profile_diff(
        current_profile,
        candidate,
        target_file,
    )
    if _is_style_profile_target(target_file):
        if field != "style_policy" or field_policy.get("training_scope") != "style":
            raise ValueError(
                "Style Policy v2 training must replace the complete style_policy envelope"
            )
        _validated_style_candidate(candidate)
    derived = _derive_change_impact(
        target_file,
        field,
        dependency_registry=dependency_registry,
    )
    if derived is None:
        raise ValueError(
            "no canonical dependency rule matches this field; release update required"
        )
    impact = derived
    version_before = _profile_version(current_profile)
    proposal = {
        "schema_version": 3,
        "proposal_id": "change-" + stable_hash({
            "target_file": target_file,
            "field": field,
            "old_value": old_value,
            "new_value": new_value,
            "nonce": secrets.token_hex(8),
        })[:20],
        "status": "awaiting_consent",
        "target_file": target_file,
        "field": field,
        **field_policy,
        "target_profile_sha256": stable_hash(current_profile),
        "profile_version_before": version_before,
        "profile_version_after": version_before + 1,
        "old_value": old_value,
        "new_value": new_value,
        "behavior_preview": behavior_preview,
        "impact": impact,
        "affected_skills": impact["affected_skills"],
        "invalidated_steps": impact["invalidated_steps"],
        "rerun_options": ["none", "step", "downstream", "full"],
        "rollback": {
            "available": True,
            "strategy": "new_version_restoring_previous_value",
        },
        "optional_ab_recommended": bool(behavior_preview.get("subjective_change")),
        "created_at": utc_now(),
    }
    proposal["proposal_sha256"] = stable_hash(proposal)
    return proposal


def _validate_proposal(
    proposal: dict[str, Any],
    *,
    dependency_registry: str | Path | None = None,
) -> None:
    if proposal.get("schema_version") != 3:
        raise ValueError("unsupported change proposal schema")
    if proposal.get("status") != "awaiting_consent":
        raise ValueError("proposal is not awaiting consent")
    safe_identifier(str(proposal.get("proposal_id", "")), "proposal_id")
    target_file = _require_text(proposal.get("target_file"), "target_file")
    field = _require_text(proposal.get("field"), "field")
    if not _allowed_profile_target(target_file):
        raise ValueError("project corrections may change only Project Pack profiles")
    version_before = proposal.get("profile_version_before")
    version_after = proposal.get("profile_version_after")
    if (
        isinstance(version_before, bool)
        or not isinstance(version_before, int)
        or version_before < 1
        or isinstance(version_after, bool)
        or not isinstance(version_after, int)
        or version_after != version_before + 1
    ):
        raise ValueError("profile versions must advance by exactly one")
    target_sha = proposal.get("target_profile_sha256")
    if (
        not isinstance(target_sha, str)
        or len(target_sha) != 64
        or any(character not in "0123456789abcdef" for character in target_sha)
    ):
        raise ValueError("target profile hash is invalid")
    if proposal.get("old_value") == proposal.get("new_value"):
        raise ValueError("proposed profile value is unchanged")
    field_registry = _load_field_policy_registry()
    if proposal.get("field_policy_sha256") != stable_hash(field_registry):
        raise ValueError("profile field policy changed; create a fresh proposal")
    changed_leaf_fields = proposal.get("changed_leaf_fields")
    if (
        not isinstance(changed_leaf_fields, list)
        or not changed_leaf_fields
        or not all(isinstance(item, str) and item for item in changed_leaf_fields)
    ):
        raise ValueError("proposal changed leaf fields are required")
    field_rules = [
        _field_policy_match(target_file, item, field_registry)
        for item in changed_leaf_fields
    ]
    if any(
        rule.get("action") != "allow"
        or rule.get("field_class") not in {"project_trainable", "configurable"}
        for rule in field_rules
    ):
        raise ValueError("proposal contains a field forbidden by release policy")
    expected_rule_ids = {str(rule.get("id")) for rule in field_rules}
    expected_classes = {str(rule.get("field_class")) for rule in field_rules}
    expected_scopes = {rule.get("training_scope") for rule in field_rules}
    if (
        expected_rule_ids != {proposal.get("field_policy_rule_id")}
        or expected_classes != {proposal.get("field_class")}
        or expected_scopes != {proposal.get("training_scope")}
    ):
        raise ValueError("proposal field policy classification mismatch")
    if not isinstance(proposal.get("behavior_preview"), dict) or not proposal["behavior_preview"]:
        raise ValueError("behavior preview is required")
    if set(proposal.get("rerun_options", [])) != RERUN_SCOPES:
        raise ValueError("change proposal has invalid rerun options")
    _require_timestamp(proposal.get("created_at"), "proposal created_at")
    expected = stable_hash({
        key: value for key, value in proposal.items() if key != "proposal_sha256"
    })
    if expected != proposal.get("proposal_sha256"):
        raise ValueError("proposal hash mismatch")
    derived = _derive_change_impact(
        target_file,
        field,
        dependency_registry=dependency_registry,
    )
    impact = proposal.get("impact")
    if not isinstance(impact, dict):
        raise ValueError("change impact is required")
    if proposal.get("affected_skills") != impact.get("affected_skills"):
        raise ValueError("top-level affected skills do not match impact")
    if proposal.get("invalidated_steps") != impact.get("invalidated_steps"):
        raise ValueError("top-level invalidated steps do not match impact")
    if derived is None:
        raise ValueError("proposal field has no canonical dependency rule")
    if impact != derived:
        raise ValueError("proposal impact does not match dependency closure")
    if proposal.get("affected_skills") != derived["affected_skills"]:
        raise ValueError("proposal affected skills do not match dependency closure")
    if proposal.get("invalidated_steps") != derived["invalidated_steps"]:
        raise ValueError("proposal invalidated steps do not match dependency closure")


def _allowed_profile_target(target_file: str) -> bool:
    path = Path(target_file)
    allowed = (
        target_file in {"business-profile.yaml", "authors.yaml"}
        or target_file.startswith("profiles/")
    )
    return allowed and ".." not in path.parts and not path.is_absolute()


def _selected_rerun_steps(
    proposal: dict[str, Any],
    rerun_scope: str,
    *,
    rerun_step: str | None = None,
    active_steps: list[str] | None = None,
) -> list[str]:
    if rerun_scope == "none":
        return []
    invalidated = list(proposal.get("invalidated_steps", []))
    if rerun_scope == "step":
        selected = rerun_step or (invalidated[0] if invalidated else "")
        if not selected or selected not in invalidated:
            raise ValueError("rerun step must be one of the dependency-derived steps")
        steps = [selected]
    elif rerun_scope == "downstream":
        steps = invalidated
    elif rerun_scope == "full":
        if active_steps is None:
            return ["all_active_steps"]
        steps = active_steps
    else:
        raise ValueError(f"unsupported rerun scope: {rerun_scope}")
    if active_steps is not None:
        steps = [step for step in active_steps if step in steps]
    return steps


def _prepare_run_pack_invalidations(
    project_root: Path,
    proposal: dict[str, Any],
    rerun_scope: str,
    run_roots: list[str | Path] | None,
    *,
    rerun_step: str | None = None,
) -> list[dict[str, Any]]:
    plans: list[dict[str, Any]] = []
    runs_root = project_root / RUNS_DIR
    for supplied in run_roots or []:
        run_root = Path(supplied)
        if not run_root.is_absolute():
            run_root = project_root / run_root
        run_root = run_root.resolve()
        if run_root.parent != runs_root.resolve():
            raise ValueError("run-root must be a direct child of project runs/")
        route_path = run_root / "route-card.yaml"
        status_path = run_root / "status.yaml"
        if not route_path.is_file() or not status_path.is_file():
            raise FileNotFoundError(f"Run Pack is incomplete: {run_root}")
        if read_data(status_path).get("resolved_context_scope") != "project":
            raise ValueError(
                f"standalone Run Pack cannot be rebound to Project Pack: {run_root.name}"
            )
        from .run_pack import verify_run_integrity

        integrity = verify_run_integrity(run_root)
        if integrity["status"] != "pass":
            raise ValueError(
                f"Run Pack integrity failed before invalidation: {run_root.name}:"
                + ",".join(integrity["blockers"])
            )
        route = read_data(route_path)
        active_steps = [
            step["id"]
            for step in route.get("steps", [])
            if step.get("status") not in {"not_applicable", "deferred"}
        ]
        selected = _selected_rerun_steps(
            proposal,
            rerun_scope,
            rerun_step=rerun_step,
            active_steps=active_steps,
        )
        requested_steps = list(selected)
        safety_expanded_steps: list[str] = []
        if rerun_scope == "step" and selected:
            selected_index = active_steps.index(selected[0])
            for downstream_step in active_steps[selected_index + 1 :]:
                downstream_root = run_root / "steps" / downstream_step
                if not downstream_root.exists():
                    continue
                has_recorded_state = (
                    (downstream_root / "status.yaml").is_file()
                    or any(downstream_root.glob("attempt-*.yaml"))
                )
                if has_recorded_state and downstream_step not in selected:
                    selected.append(downstream_step)
                    safety_expanded_steps.append(downstream_step)
        archive_root = run_root / "steps" / "_invalidated" / proposal["proposal_id"]
        if archive_root.exists():
            raise FileExistsError(
                f"Run Pack was already invalidated by this proposal: {run_root.name}"
            )
        plans.append({
            "run_root": run_root,
            "active_steps": active_steps,
            "selected_steps": selected,
            "requested_steps": requested_steps,
            "safety_expanded_steps": safety_expanded_steps,
            "archive_root": archive_root,
        })
    return plans


def _preflight_style_run_rebindings(
    plans: list[dict[str, Any]],
    future_style_profile: dict[str, Any],
) -> None:
    """Compile every future run binding before the first persistent mutation."""

    prospective_profile_sha256 = stable_hash(future_style_profile)
    for plan in plans:
        if not plan.get("selected_steps"):
            continue
        run_root = Path(plan["run_root"]).resolve()
        history_root = (
            run_root
            / "inputs"
            / "project-pack-history"
            / str(plan["archive_root"].name)
        )
        if history_root.exists():
            raise FileExistsError(
                "Run Pack project binding history already exists before "
                f"Style Policy rebind: {history_root}"
            )
        request_path = run_root / "request.yaml"
        if not request_path.is_file():
            raise FileNotFoundError(
                f"Run Pack request is missing before Style Policy rebind: {run_root}"
            )
        request = read_data(request_path)
        if not isinstance(request, dict):
            raise ValueError(
                f"Run Pack request must be an object before Style Policy rebind: "
                f"{run_root.name}"
            )
        try:
            compile_style_instruction_pack(
                future_style_profile,
                request,
                source_profile_ref="inputs/style-policy.yaml",
                source_profile_file_sha256=prospective_profile_sha256,
            )
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"Style Policy rebind preflight failed for {run_root.name}: {exc}"
            ) from exc


def _apply_run_pack_invalidations(
    plans: list[dict[str, Any]],
    proposal: dict[str, Any],
    rerun_scope: str,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for plan in plans:
        run_root: Path = plan["run_root"]
        selected: list[str] = plan["selected_steps"]
        archive_root: Path = plan["archive_root"]
        archived: list[str] = []
        archived_reports: list[str] = []
        for step in selected:
            source = run_root / "steps" / step
            destination = archive_root / step
            if source.exists():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(source), str(destination))
                archived.append(step)
            source.mkdir(parents=True, exist_ok=True)
            write_yaml(source / "status.yaml", {
                "status": "invalidated",
                "execution_count": 0,
                "may_retry": True,
                "blocker_codes": [],
                "proposal_id": proposal["proposal_id"],
                "rerun_scope": rerun_scope,
            })
        report_files = {
            "build-material-report": "material-report.json",
            "reflect-on-run": "reflection.yaml",
        }
        for terminal_step, filename in report_files.items():
            source_report = run_root / "reports" / filename
            if terminal_step not in selected or not source_report.is_file():
                continue
            destination_report = archive_root / "reports" / filename
            destination_report.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source_report), str(destination_report))
            archived_reports.append(
                destination_report.relative_to(run_root).as_posix()
            )
        status_path = run_root / "status.yaml"
        status = read_data(status_path)
        status["status"] = "in_progress" if selected else status.get("status", "planned")
        status["current_step"] = selected[0] if selected else status.get("current_step")
        status["invalidated_steps"] = selected
        status["blocked_steps"] = [
            step for step in status.get("blocked_steps", []) if step not in selected
        ]
        write_yaml(status_path, status)
        receipt = {
            "schema_version": 1,
            "proposal_id": proposal["proposal_id"],
            "rerun_scope": rerun_scope,
            "selected_steps": selected,
            "requested_steps": plan.get("requested_steps", selected),
            "safety_expanded_steps": plan.get("safety_expanded_steps", []),
            "archived_steps": archived,
            "archived_reports": archived_reports,
            "archive_ref": (
                str(archive_root.relative_to(run_root)) if archived else ""
            ),
            "recorded_at": utc_now(),
        }
        receipt["receipt_sha256"] = stable_hash(receipt)
        write_json(
            run_root / "checks" / f"change-invalidation-{proposal['proposal_id']}.json",
            receipt,
        )
        results.append({
            "run_root": str(run_root),
            **receipt,
        })
    return results


def _prepare_knowledge_rebinding(
    project_root: Path,
    project_manifest: dict[str, Any],
    request: dict[str, Any],
) -> dict[str, Any]:
    """Build a fresh, closed knowledge tuple for the new Project Pack hash."""

    live_index_path = project_root / PROJECT_PACK_DIR / "knowledge" / "index.json"
    if not live_index_path.is_file():
        raise FileNotFoundError("Project Pack knowledge index is missing")
    manifest_entry = next(
        (
            item
            for item in project_manifest.get("files", [])
            if isinstance(item, dict) and item.get("path") == "knowledge/index.json"
        ),
        None,
    )
    if not isinstance(manifest_entry, dict):
        raise ValueError("Project Pack manifest has no knowledge index")
    index_file_sha256 = sha256_file(live_index_path)
    if manifest_entry.get("sha256") != index_file_sha256:
        raise ValueError("Project Pack knowledge index manifest hash mismatch")
    knowledge_index = read_data(live_index_path)
    index_blockers = validate_knowledge_index(knowledge_index)
    if index_blockers:
        raise ValueError(
            "Project Pack knowledge index is invalid: "
            + ",".join(index_blockers)
        )
    knowledge_context = retrieve_knowledge_context(
        project_root,
        knowledge_query_from_request(request),
        allowed_scopes=knowledge_scopes_from_request(request),
    )
    context_blockers = validate_knowledge_retrieval_context(knowledge_context)
    if context_blockers:
        raise ValueError(
            "Project Pack knowledge retrieval context is invalid: "
            + ",".join(context_blockers)
        )
    if knowledge_context.get("project_pack_sha256") != project_manifest.get(
        "pack_sha256"
    ):
        raise ValueError("knowledge context targets a different Project Pack")
    if knowledge_context.get("index_sha256") != knowledge_index.get(
        "index_sha256"
    ):
        raise ValueError("knowledge context targets a different knowledge index")
    return {
        "index_path": live_index_path,
        "index_file_sha256": index_file_sha256,
        "index_sha256": knowledge_index["index_sha256"],
        "context": knowledge_context,
        "context_sha256": knowledge_context["context_sha256"],
    }


def _run_binding_snapshot_path(
    run_root: Path,
    binding: dict[str, Any],
    field: str,
) -> Path:
    ref = binding.get(field)
    if not isinstance(ref, str) or not ref.strip():
        raise ValueError(f"Project Pack binding has no {field}")
    path = confined_path(run_root, ref)
    if not path.is_file():
        raise FileNotFoundError(f"Run Pack snapshot is missing: {field}")
    return path


def _execution_identity_ledger_sha256(run_root: Path) -> str | None:
    """Preserve the run-owned identity ledger across Project Pack rebinds."""

    ledger_path = run_root / "inputs" / "execution-identities.json"
    if not ledger_path.is_file():
        return None
    ledger = read_data(ledger_path)
    blockers = validate_execution_identity_ledger(ledger)
    if blockers:
        raise ValueError(
            "Run Pack execution identity ledger is invalid: "
            + ",".join(blockers)
        )
    if ledger.get("material_id") != run_root.name:
        raise ValueError("Run Pack execution identity ledger material mismatch")
    return str(ledger["ledger_sha256"])


def _rebind_invalidated_runs(
    invalidations: list[dict[str, Any]],
    project_manifest: dict[str, Any],
    proposal_id: str,
) -> None:
    for invalidation in invalidations:
        if not invalidation.get("selected_steps"):
            continue
        run_root = Path(invalidation["run_root"]).resolve()
        binding_path = run_root / "inputs" / "project-pack-binding.json"
        snapshot_path = run_root / "inputs" / "project-pack-manifest.json"
        context_binding_path = run_root / "inputs" / "context-binding.json"
        context_resolution_path = run_root / "inputs" / "context-resolution.json"
        route_path = run_root / "route-card.yaml"
        route_resolution_path = run_root / "inputs" / "route-resolution.json"
        request_path = run_root / "request.yaml"
        style_snapshot_path = run_root / "inputs" / "style-policy.yaml"
        style_instructions_path = run_root / "inputs" / "style-instructions.json"
        editorial_intents_path = run_root / "inputs" / "editorial-intents.yaml"
        business_context_path = (
            run_root / "inputs" / "business-generation-context.json"
        )
        identity_ledger_path = run_root / "inputs" / "execution-identities.json"
        required_paths = (
            binding_path,
            snapshot_path,
            context_binding_path,
            context_resolution_path,
            route_path,
            route_resolution_path,
            request_path,
            business_context_path,
        )
        if any(not path.is_file() for path in required_paths):
            raise FileNotFoundError(f"Run Pack Project Pack binding is missing: {run_root}")
        previous_binding = read_data(binding_path)
        previous_context_binding = read_data(context_binding_path)
        if previous_context_binding.get("resolved_scope") != "project":
            raise ValueError(f"standalone Run Pack cannot be rebound: {run_root}")
        project_root = run_root.parent.parent
        request = read_data(request_path)
        if not isinstance(request, dict):
            raise ValueError(f"Run Pack request must be an object: {run_root.name}")
        knowledge_rebinding = _prepare_knowledge_rebinding(
            project_root,
            project_manifest,
            request,
        )
        previous_knowledge_index_path = _run_binding_snapshot_path(
            run_root,
            previous_binding,
            "knowledge_index_snapshot_ref",
        )
        previous_knowledge_context_path = _run_binding_snapshot_path(
            run_root,
            previous_binding,
            "knowledge_retrieval_context_ref",
        )
        identity_ledger_file_sha256 = (
            sha256_file(identity_ledger_path)
            if identity_ledger_path.is_file()
            else None
        )
        identity_ledger_sha256 = _execution_identity_ledger_sha256(run_root)
        history_root = run_root / "inputs" / "project-pack-history" / proposal_id
        history_root.mkdir(parents=True, exist_ok=False)
        shutil.copy2(binding_path, history_root / "project-pack-binding.json")
        shutil.copy2(snapshot_path, history_root / "project-pack-manifest.json")
        shutil.copy2(context_binding_path, history_root / "context-binding.json")
        shutil.copy2(context_resolution_path, history_root / "context-resolution.json")
        shutil.copy2(
            business_context_path,
            history_root / "business-generation-context.json",
        )
        shutil.copy2(route_path, history_root / "route-card.yaml")
        shutil.copy2(route_resolution_path, history_root / "route-resolution.json")
        shutil.copy2(
            previous_knowledge_index_path,
            history_root / "knowledge-index.json",
        )
        shutil.copy2(
            previous_knowledge_context_path,
            history_root / "knowledge-retrieval-context.json",
        )
        if style_snapshot_path.is_file():
            shutil.copy2(style_snapshot_path, history_root / "style-policy.yaml")
        if style_instructions_path.is_file():
            shutil.copy2(
                style_instructions_path,
                history_root / "style-instructions.json",
            )
        if editorial_intents_path.is_file():
            shutil.copy2(
                editorial_intents_path,
                history_root / "editorial-intents.yaml",
            )
        write_json(snapshot_path, project_manifest)
        live_style_path = (
            project_root
            / PROJECT_PACK_DIR
            / "profiles"
            / "style"
            / "default.yaml"
        )
        if not live_style_path.is_file():
            raise FileNotFoundError("Project Pack default Style Policy v2 is missing")
        style_inventory_sha256 = next(
            (
                item.get("sha256")
                for item in project_manifest.get("files", [])
                if isinstance(item, dict)
                and item.get("path") == "profiles/style/default.yaml"
            ),
            None,
        )
        live_style_sha256 = sha256_file(live_style_path)
        if style_inventory_sha256 != live_style_sha256:
            raise ValueError("Project Pack Style Policy v2 manifest hash mismatch")
        style_profile = read_data(live_style_path)
        require_valid_style_policy(style_profile)
        source_blockers = validate_style_source_snapshots(
            style_profile,
            project_root / PROJECT_PACK_DIR,
        )
        if source_blockers:
            raise ValueError(
                "Project Pack Style Policy v2 source snapshots are invalid: "
                + ",".join(source_blockers)
            )
        shutil.copy2(live_style_path, style_snapshot_path)
        compiled_style = compile_style_instruction_pack(
            style_profile,
            request,
            source_profile_ref="inputs/style-policy.yaml",
            source_profile_file_sha256=live_style_sha256,
        )
        write_json(style_instructions_path, compiled_style)
        live_business_path = project_root / PROJECT_PACK_DIR / "business-profile.yaml"
        if not live_business_path.is_file():
            raise FileNotFoundError("Project Pack business profile is missing")
        business = read_data(live_business_path)
        business_context = _project_pack_runtime.build_business_generation_context(
            business
        )
        write_json(business_context_path, business_context)
        project_intents = business.get("editorial_intents", [])
        request_intents = request.get("editorial_intents", [])
        for source, label in (
            (project_intents, "Project Pack"),
            (request_intents, "material request"),
        ):
            intent_blockers = validate_editorial_intents(source)
            if intent_blockers:
                raise ValueError(
                    f"{label} editorial intents are invalid: "
                    + ",".join(intent_blockers)
                )
        merged_intents = {item["id"]: item for item in project_intents}
        merged_intents.update({item["id"]: item for item in request_intents})
        write_yaml(editorial_intents_path, {
            "schema_version": 1,
            "artifact_type": "resolved_editorial_intents",
            "execution_default": "adapt_flexibly",
            "blocking_policy": "facts_safety_or_impossibility_only",
            "intents": [
                item
                for item in merged_intents.values()
                if item.get("status") == "active"
            ],
        })
        knowledge_index_ref = str(
            previous_binding["knowledge_index_snapshot_ref"]
        )
        knowledge_context_ref = str(
            previous_binding["knowledge_retrieval_context_ref"]
        )
        knowledge_index_snapshot_path = confined_path(
            run_root,
            knowledge_index_ref,
        )
        knowledge_context_snapshot_path = confined_path(
            run_root,
            knowledge_context_ref,
        )
        shutil.copy2(
            knowledge_rebinding["index_path"],
            knowledge_index_snapshot_path,
        )
        if (
            sha256_file(knowledge_index_snapshot_path)
            != knowledge_rebinding["index_file_sha256"]
        ):
            raise RuntimeError("Run Pack knowledge index snapshot hash mismatch")
        write_json(
            knowledge_context_snapshot_path,
            knowledge_rebinding["context"],
        )
        binding = {
            "schema_version": 1,
            "bound_at": utc_now(),
            "project_pack_sha256": project_manifest["pack_sha256"],
            "manifest_snapshot_ref": "inputs/project-pack-manifest.json",
            "manifest_snapshot_sha256": sha256_file(snapshot_path),
            "change_proposal_id": proposal_id,
            "previous_binding_sha256": previous_binding.get("binding_sha256"),
            "history_ref": f"inputs/project-pack-history/{proposal_id}",
            "business_generation_context_ref": (
                "inputs/business-generation-context.json"
            ),
            "business_generation_context_sha256": sha256_file(
                business_context_path
            ),
            "business_generation_content_sha256": business_context[
                "context_sha256"
            ],
            "style_policy_snapshot_ref": "inputs/style-policy.yaml",
            "style_policy_snapshot_sha256": live_style_sha256,
            "style_instruction_pack_ref": "inputs/style-instructions.json",
            "style_instruction_pack_sha256": sha256_file(style_instructions_path),
            "compiled_style_sha256": compiled_style["compiled_sha256"],
            "editorial_intents_snapshot_ref": "inputs/editorial-intents.yaml",
            "editorial_intents_snapshot_sha256": sha256_file(
                editorial_intents_path
            ),
            "knowledge_index_snapshot_ref": knowledge_index_ref,
            "knowledge_index_snapshot_sha256": sha256_file(
                knowledge_index_snapshot_path
            ),
            "knowledge_retrieval_context_ref": knowledge_context_ref,
            "knowledge_retrieval_context_sha256": sha256_file(
                knowledge_context_snapshot_path
            ),
            "knowledge_index_sha256": knowledge_rebinding["index_sha256"],
            "knowledge_context_sha256": knowledge_rebinding["context_sha256"],
        }
        binding["binding_sha256"] = stable_hash(binding)
        write_json(binding_path, binding)

        context_resolution = read_data(context_resolution_path)
        context_resolution["project_pack_sha256"] = project_manifest["pack_sha256"]
        context_resolution["resolution_reason"] = (
            "project_pack_rebound_after_approved_change"
        )
        context_resolution.pop("resolution_sha256", None)
        context_resolution["resolution_sha256"] = stable_hash(context_resolution)
        write_json(context_resolution_path, context_resolution)

        from .routing import build_route_plan

        route = build_route_plan(
            request,
            context_resolution=context_resolution,
        )
        write_yaml(route_path, route)
        route_resolution = read_data(route_resolution_path)
        route_resolution["context_resolution_sha256"] = context_resolution[
            "resolution_sha256"
        ]
        route_resolution.pop("resolution_sha256", None)
        route_resolution["resolution_sha256"] = stable_hash(route_resolution)
        write_json(route_resolution_path, route_resolution)

        context_binding = dict(previous_context_binding)
        context_binding.update({
            "resolution_reason": context_resolution["resolution_reason"],
            "context_resolution_sha256": context_resolution["resolution_sha256"],
            "project_pack_binding_sha256": binding["binding_sha256"],
            "context_snapshot_sha256": sha256_file(snapshot_path),
            "bound_at": binding["bound_at"],
            "style_policy_snapshot_ref": binding["style_policy_snapshot_ref"],
            "style_policy_snapshot_sha256": binding[
                "style_policy_snapshot_sha256"
            ],
            "style_instruction_pack_ref": binding["style_instruction_pack_ref"],
            "style_instruction_pack_sha256": binding[
                "style_instruction_pack_sha256"
            ],
            "compiled_style_sha256": binding["compiled_style_sha256"],
            "business_generation_context_ref": binding[
                "business_generation_context_ref"
            ],
            "business_generation_context_sha256": binding[
                "business_generation_context_sha256"
            ],
            "business_generation_content_sha256": binding[
                "business_generation_content_sha256"
            ],
            "knowledge_retrieval_context_ref": binding[
                "knowledge_retrieval_context_ref"
            ],
            "knowledge_retrieval_context_sha256": binding[
                "knowledge_retrieval_context_sha256"
            ],
            "knowledge_index_sha256": binding["knowledge_index_sha256"],
            "knowledge_context_sha256": binding["knowledge_context_sha256"],
        })
        context_binding.pop("binding_sha256", None)
        context_binding["binding_sha256"] = stable_hash(context_binding)
        write_json(context_binding_path, context_binding)
        status_path = run_root / "status.yaml"
        status = read_data(status_path)
        status["project_pack_sha256"] = project_manifest["pack_sha256"]
        status["context_resolution_sha256"] = context_resolution[
            "resolution_sha256"
        ]
        status["context_binding_sha256"] = context_binding["binding_sha256"]
        status["route_plan_sha256"] = route["plan_sha256"]
        status["route_resolution_sha256"] = route_resolution["resolution_sha256"]
        status["style_policy_snapshot_sha256"] = binding[
            "style_policy_snapshot_sha256"
        ]
        status["style_instruction_pack_sha256"] = binding[
            "style_instruction_pack_sha256"
        ]
        status["compiled_style_sha256"] = binding["compiled_style_sha256"]
        status["business_generation_context_sha256"] = binding[
            "business_generation_context_sha256"
        ]
        status["business_generation_content_sha256"] = binding[
            "business_generation_content_sha256"
        ]
        status["editorial_intents_snapshot_sha256"] = binding[
            "editorial_intents_snapshot_sha256"
        ]
        status["knowledge_retrieval_context_sha256"] = binding[
            "knowledge_retrieval_context_sha256"
        ]
        status["knowledge_index_sha256"] = binding["knowledge_index_sha256"]
        status["knowledge_context_sha256"] = binding[
            "knowledge_context_sha256"
        ]
        if identity_ledger_sha256 is not None:
            if sha256_file(identity_ledger_path) != identity_ledger_file_sha256:
                raise RuntimeError(
                    "Run Pack execution identity ledger changed during rebind"
                )
            status["execution_identity_ledger_sha256"] = identity_ledger_sha256
        write_yaml(status_path, status)
        invalidation["project_pack_binding_sha256"] = binding["binding_sha256"]
        invalidation["context_binding_sha256"] = context_binding["binding_sha256"]
        invalidation["previous_project_pack_binding_sha256"] = previous_binding.get(
            "binding_sha256"
        )


def apply_project_correction(
    project_root: str | Path,
    proposal: dict[str, Any],
    consent: bool,
    rerun_scope: str,
    *,
    consent_actor: str | None = None,
    consent_at: str | None = None,
    consent_receipt: str | None = None,
    run_roots: list[str | Path] | None = None,
    rerun_step: str | None = None,
    dependency_registry: str | Path | None = None,
    learning_intake_ref: str | None = None,
    training_review_receipt: dict[str, Any] | None = None,
) -> dict[str, Any]:
    _validate_proposal(proposal, dependency_registry=dependency_registry)
    if rerun_scope not in RERUN_SCOPES:
        raise ValueError(f"unsupported rerun scope: {rerun_scope}")
    consent_record = _consent_record(
        actor=consent_actor,
        decided_at=consent_at,
        receipt=consent_receipt,
        decision="approve" if consent else "reject",
    )
    if not consent:
        return {
            "status": "rejected",
            "proposal_id": proposal["proposal_id"],
            "changed": False,
            "consent": consent_record,
        }
    target_file = str(proposal["target_file"])
    if not _allowed_profile_target(target_file):
        raise ValueError("project corrections may change only Project Pack profiles")
    project_root_path = Path(project_root).resolve()
    pack_root = project_root_path / PROJECT_PACK_DIR
    target = confined_path(pack_root, target_file)
    current = read_data(target)
    if stable_hash(current) != proposal.get("target_profile_sha256"):
        raise ValueError("profile changed after preview; create a fresh proposal")
    if _get_dotted(current, proposal["field"]) != proposal["old_value"]:
        raise ValueError("profile value changed after preview")
    if _profile_version(current) != int(proposal.get("profile_version_before", 1)):
        raise ValueError("profile version changed after preview")
    before = deepcopy(current)
    candidate = deepcopy(current)
    _set_dotted(candidate, proposal["field"], proposal["new_value"])
    current_policy = _authorize_profile_diff(before, candidate, target_file)
    expected_policy = {
        key: proposal.get(key)
        for key in (
            "field_class",
            "training_scope",
            "field_policy_rule_id",
            "field_policy_sha256",
            "changed_leaf_fields",
        )
    }
    if current_policy != expected_policy:
        raise ValueError(
            "actual profile deep diff no longer matches the approved field policy"
        )
    style_candidate: dict[str, Any] | None = None
    if _is_style_profile_target(target_file):
        if proposal["field"] != "style_policy" or current_policy.get(
            "training_scope"
        ) != "style":
            raise ValueError(
                "Style Policy v2 activation requires one complete style_policy proposal"
            )
        style_candidate = _validated_style_candidate(candidate)
        source_blockers = validate_style_source_snapshots(style_candidate, pack_root)
        if source_blockers:
            raise ValueError(
                "Style Policy v2 source snapshots are invalid: "
                + ",".join(source_blockers)
            )
    learning_intake: dict[str, Any] | None = None
    training_review: dict[str, Any] | None = None
    if current_policy["field_class"] == "project_trainable":
        verification = verify_project_manifest(project_root_path)
        if verification["status"] != "pass":
            raise ValueError(
                "Project Pack manifest mismatch: "
                + ",".join(verification["blockers"])
            )
        learning_intake = _validate_project_learning_intake_for_apply(
            pack_root,
            learning_intake_ref,
            proposal,
            before,
        )
        training_review = _require_passing_training_review(
            learning_intake,
            training_review_receipt,
        )
    plans = _prepare_run_pack_invalidations(
        project_root_path,
        proposal,
        rerun_scope,
        run_roots,
        rerun_step=rerun_step,
    )
    current = candidate
    if style_candidate is not None:
        current = activate_style_policy(
            style_candidate,
            approved_by=consent_record["actor"],
            approved_at=consent_record["decided_at"],
            approval_ref=consent_record["receipt"],
        )
    elif target_file.startswith("profiles/research/"):
        current["status"] = (
            "trained"
            if current_policy["field_class"] == "project_trainable"
            else "configured"
        )
    elif (
        learning_intake is not None
        and training_review is not None
        and target_file.startswith((
            "profiles/humanization/",
            "profiles/visual/",
        ))
    ):
        _append_training_source_lineage(
            current,
            str(learning_intake_ref),
            learning_intake,
            training_review,
        )
    current["profile_version"] = int(proposal["profile_version_after"])
    if style_candidate is not None:
        _preflight_style_run_rebindings(plans, current)
    proposal_id = safe_identifier(str(proposal["proposal_id"]), "proposal_id")
    history_ref = f"changes/{proposal_id}"
    change_artifacts = {
        f"{history_ref}/before.yaml": before,
        f"{history_ref}/after.yaml": current,
        f"{history_ref}/proposal.json": proposal,
        f"{history_ref}/consent.json": consent_record,
    }
    if learning_intake is not None and training_review is not None:
        change_artifacts.update({
            f"{history_ref}/learning-intake.json": learning_intake,
            f"{history_ref}/training-review.json": training_review,
        })
    profile_checkpoint = apply_project_profile_checkpoint(
        project_root_path,
        target_file=target_file,
        previous_profile=before,
        next_profile=current,
        source_ref=f"project-correction:{proposal_id}",
        change_artifacts=change_artifacts,
    )
    invalidations = _apply_run_pack_invalidations(
        plans,
        proposal,
        rerun_scope,
    )
    rerun_plan = {
        "scope": rerun_scope,
        "requested_step": rerun_step or "",
        "steps": _selected_rerun_steps(
            proposal,
            rerun_scope,
            rerun_step=rerun_step,
        ),
        "run_pack_count": len(invalidations),
    }
    log_record = {
        "status": "applied",
        "proposal_id": proposal_id,
        "changed": True,
        "target_file": target_file,
        "field": proposal["field"],
        "profile_version_before": proposal["profile_version_before"],
        "profile_version_after": proposal["profile_version_after"],
        "rerun_plan": rerun_plan,
        "invalidated_steps": proposal.get("invalidated_steps", []),
        "run_pack_invalidations": [
            {
                "run_root": item["run_root"],
                "receipt_sha256": item["receipt_sha256"],
            }
            for item in invalidations
        ],
        "rollback_ref": f"changes/{proposal_id}/before.yaml",
        "consent_sha256": consent_record["consent_sha256"],
        "automatic_ab_started": False,
        "brief_revision": profile_checkpoint["brief_revision"],
    }
    if learning_intake is not None and training_review is not None:
        log_record.update({
            "learning_intake_ref": str(learning_intake_ref),
            "learning_intake_sha256": learning_intake["intake_sha256"],
            "training_review_receipt_id": training_review["receipt_id"],
            "training_review_receipt_sha256": training_review["receipt_sha256"],
            "training_source_sha256s": learning_intake["review_bindings"][
                "source_sha256s"
            ],
        })
    manifest = append_change_log(project_root_path, log_record)
    _rebind_invalidated_runs(invalidations, manifest, proposal_id)
    return {
        **log_record,
        "consent": consent_record,
        "run_pack_invalidations": invalidations,
        "new_project_pack_sha256": manifest["pack_sha256"],
    }


def rollback_project_correction(
    project_root: str | Path,
    proposal_id: str,
    *,
    consent_actor: str,
    consent_at: str,
    consent_receipt: str,
    rerun_scope: str = "downstream",
    run_roots: list[str | Path] | None = None,
    rerun_step: str | None = None,
) -> dict[str, Any]:
    safe_identifier(proposal_id, "proposal_id")
    if rerun_scope not in RERUN_SCOPES:
        raise ValueError(f"unsupported rerun scope: {rerun_scope}")
    consent = _consent_record(
        actor=consent_actor,
        decided_at=consent_at,
        receipt=consent_receipt,
        decision="rollback",
    )
    project_root_path = Path(project_root).resolve()
    pack_root = project_root_path / PROJECT_PACK_DIR
    source_history = pack_root / "changes" / proposal_id
    proposal = read_data(source_history / "proposal.json")
    _validate_proposal(proposal)
    before = read_data(source_history / "before.yaml")
    after = read_data(source_history / "after.yaml")
    target_file = str(proposal["target_file"])
    target = confined_path(pack_root, target_file)
    current = read_data(target)
    if stable_hash(current) != stable_hash(after):
        metadata_only_checkpoint = (
            _get_dotted(current, proposal["field"]) == proposal["new_value"]
            and _profile_version(current) == int(proposal["profile_version_after"])
        )
        if not metadata_only_checkpoint:
            raise ValueError(
                "active profile no longer equals the applied version; preview a new correction"
            )
    restored = deepcopy(current)
    _set_dotted(restored, proposal["field"], proposal["old_value"])
    rollback_policy = _authorize_profile_diff(current, restored, target_file)
    if _is_style_profile_target(target_file):
        previous_status = str(before.get("status", "inactive"))
        if previous_status == "active":
            restored_candidate = _validated_style_candidate(restored)
            restored = activate_style_policy(
                restored_candidate,
                approved_by=consent["actor"],
                approved_at=consent["decided_at"],
                approval_ref=consent["receipt"],
            )
        else:
            restored["status"] = (
                previous_status
                if previous_status in {"neutral", "inactive"}
                else "inactive"
            )
            restored["activation"] = None
            require_valid_style_policy(restored)
    elif proposal.get("field_class") == "project_trainable":
        if "status" in before:
            restored["status"] = deepcopy(before["status"])
        else:
            restored.pop("status", None)
        if target_file.startswith((
            "profiles/humanization/",
            "profiles/visual/",
        )):
            if "training_sources" in before:
                restored["training_sources"] = deepcopy(
                    before["training_sources"]
                )
            else:
                restored.pop("training_sources", None)
    restored["profile_version"] = _profile_version(current) + 1
    rollback_id = "rollback-" + stable_hash({
        "proposal_id": proposal_id,
        "consent_sha256": consent["consent_sha256"],
        "nonce": secrets.token_hex(8),
    })[:20]
    rollback_proposal = deepcopy(proposal)
    rollback_proposal.update({
        "proposal_id": rollback_id,
        "old_value": proposal["new_value"],
        "new_value": proposal["old_value"],
        "target_profile_sha256": stable_hash(current),
        "profile_version_before": _profile_version(current),
        "profile_version_after": _profile_version(current) + 1,
        "created_at": utc_now(),
        **rollback_policy,
    })
    rollback_proposal.pop("proposal_sha256", None)
    rollback_proposal["proposal_sha256"] = stable_hash(rollback_proposal)
    _validate_proposal(rollback_proposal)
    plans = _prepare_run_pack_invalidations(
        project_root_path,
        rollback_proposal,
        rerun_scope,
        run_roots,
        rerun_step=rerun_step,
    )
    if _is_style_profile_target(target_file):
        _preflight_style_run_rebindings(plans, restored)
    history_ref = f"changes/{rollback_id}"
    profile_checkpoint = apply_project_profile_checkpoint(
        project_root_path,
        target_file=target_file,
        previous_profile=current,
        next_profile=restored,
        source_ref=f"project-correction:{rollback_id}",
        change_artifacts={
            f"{history_ref}/before.yaml": current,
            f"{history_ref}/after.yaml": restored,
            f"{history_ref}/proposal.json": rollback_proposal,
            f"{history_ref}/consent.json": consent,
        },
    )
    invalidations = _apply_run_pack_invalidations(
        plans,
        rollback_proposal,
        rerun_scope,
    )
    log_record = {
        "status": "rolled_back",
        "proposal_id": rollback_id,
        "rolled_back_proposal_id": proposal_id,
        "changed": True,
        "target_file": target_file,
        "field": proposal["field"],
        "profile_version_before": rollback_proposal["profile_version_before"],
        "profile_version_after": rollback_proposal["profile_version_after"],
        "rerun_scope": rerun_scope,
        "invalidated_steps": rollback_proposal.get("invalidated_steps", []),
        "consent_sha256": consent["consent_sha256"],
        "automatic_ab_started": False,
        "brief_revision": profile_checkpoint["brief_revision"],
    }
    manifest = append_change_log(project_root_path, log_record)
    _rebind_invalidated_runs(invalidations, manifest, rollback_id)
    return {
        **log_record,
        "consent": consent,
        "run_pack_invalidations": invalidations,
        "new_project_pack_sha256": manifest["pack_sha256"],
    }


def _validate_variant_checker(
    spec: dict[str, Any],
    artifact_sha256: str,
) -> dict[str, Any]:
    report_ref = _require_text(spec.get("checker_report_ref"), "checker_report_ref")
    report_path = Path(report_ref).resolve()
    if not report_path.is_file():
        raise FileNotFoundError(report_path)
    report_sha256 = sha256_file(report_path)
    if report_sha256 != spec.get("checker_report_sha256"):
        raise ValueError("checker report hash mismatch")
    report = read_data(report_path)
    if report.get("candidate_sha256") != artifact_sha256:
        raise ValueError("checker report targets a different artifact")
    if report.get("candidate_hash_attested") is not True:
        raise ValueError("checker did not attest the candidate hash")
    if report.get("independent") is not True:
        raise ValueError("variant checker independence is unproven")
    checker_run_id = _require_text(report.get("checker_run_id"), "checker_run_id")
    if checker_run_id == spec.get("producer_run_id"):
        raise ValueError("variant checker cannot be the producer")
    if report.get("deterministic_verdict") != "pass":
        raise ValueError("variant deterministic hard gates did not pass")
    if report.get("agent_verdict") != "pass":
        raise ValueError("variant independent agent gate did not pass")
    unresolved_blockers = report.get("unresolved_blockers")
    if (
        not isinstance(unresolved_blockers, list)
        or any(not isinstance(value, str) for value in unresolved_blockers)
    ):
        raise ValueError("variant checker unresolved_blockers must be an empty list")
    if unresolved_blockers:
        raise ValueError("variant checker has unresolved blockers")
    return {
        "ref": str(report_path),
        "sha256": report_sha256,
        "checker_run_id": checker_run_id,
    }


def _verified_variant(
    spec: dict[str, Any],
    environment_sha256: str,
    changed_components: set[str],
) -> dict[str, Any]:
    artifact_path = Path(_require_text(spec.get("artifact_ref"), "artifact_ref")).resolve()
    if not artifact_path.is_file():
        raise FileNotFoundError(artifact_path)
    artifact_sha256 = sha256_file(artifact_path)
    if artifact_sha256 != spec.get("artifact_sha256"):
        raise ValueError("variant artifact hash mismatch")
    if spec.get("environment_sha256") != environment_sha256:
        raise ValueError("variant environment fingerprint does not match")
    if set(spec.get("changed_components", [])) != changed_components:
        raise ValueError("A/B must isolate exactly one declared component")
    producer_run_id = _require_text(spec.get("producer_run_id"), "producer_run_id")
    checker = _validate_variant_checker(spec, artifact_sha256)
    return {
        "path": artifact_path,
        "ref": str(artifact_path),
        "sha256": artifact_sha256,
        "size_bytes": artifact_path.stat().st_size,
        "suffix": artifact_path.suffix.casefold(),
        "producer_run_id": producer_run_id,
        "checker": checker,
    }


def _normalize_ab_environment(
    environment: dict[str, Any],
    *,
    task_path: str | Path,
    project_root: str | Path,
) -> dict[str, Any]:
    task = Path(task_path).resolve()
    if not task.is_file():
        raise FileNotFoundError(task)
    task_sha256 = sha256_file(task)
    if environment.get("task_sha256") not in {None, task_sha256}:
        raise ValueError("task attestation does not match actual task bytes")
    project = verify_project_manifest(project_root)
    if project["status"] != "pass":
        raise ValueError("Project Pack manifest is stale or invalid")
    if environment.get("project_pack_sha256") not in {None, project["pack_sha256"]}:
        raise ValueError("Project Pack attestation does not match current pack")
    generation = environment.get("generation", environment)
    model = _require_text(generation.get("model"), "environment model")
    tools = generation.get("tools")
    budget = generation.get("budget")
    if not isinstance(tools, list) or not tools:
        raise ValueError("environment tools must be a non-empty list")
    if not isinstance(budget, dict) or not budget:
        raise ValueError("environment budget must be a non-empty object")
    attestation = environment.get("attestation")
    if not isinstance(attestation, dict):
        raise ValueError("environment attestation is required")
    attested = {
        "actor": _require_text(attestation.get("actor"), "attestation actor"),
        "attested_at": _require_timestamp(
            attestation.get("attested_at"), "attestation time"
        ),
        "receipt": _require_text(attestation.get("receipt"), "attestation receipt"),
    }
    attested["attestation_sha256"] = stable_hash(attested)
    return {
        "schema_version": 2,
        "task": {
            "artifact_ref": str(task),
            "sha256": task_sha256,
        },
        "project_pack": {
            "manifest_ref": project["manifest_ref"],
            "manifest_sha256": project["manifest_sha256"],
            "pack_sha256": project["pack_sha256"],
            "file_count": project["file_count"],
        },
        "generation": {
            "model": model,
            "tools": tools,
            "budget": budget,
        },
        "attestation": attested,
    }


def attest_ab_environment(
    environment: dict[str, Any],
    *,
    task_path: str | Path,
    project_root: str | Path,
) -> dict[str, Any]:
    """Create the public matched-environment fingerprint used by both variants."""

    normalized = _normalize_ab_environment(
        environment,
        task_path=task_path,
        project_root=project_root,
    )
    return {
        "schema_version": 1,
        "environment": normalized,
        "environment_sha256": stable_hash(normalized),
        "usage": "copy environment_sha256 into both variant specifications",
    }


def _write_bytes_exclusive(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:
        handle.write(payload)


def prepare_blind_ab(
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    environment: dict[str, Any],
    changed_component: str,
    *,
    task_path: str | Path,
    project_root: str | Path,
    variant_output_dir: str | Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    changed_component = _require_text(changed_component, "changed_component")
    normalized_environment = _normalize_ab_environment(
        environment,
        task_path=task_path,
        project_root=project_root,
    )
    environment_sha256 = stable_hash(normalized_environment)
    baseline_verified = _verified_variant(baseline, environment_sha256, set())
    candidate_verified = _verified_variant(
        candidate,
        environment_sha256,
        {changed_component},
    )
    producer_ids = {
        baseline_verified["producer_run_id"],
        candidate_verified["producer_run_id"],
    }
    checker_ids = {
        baseline_verified["checker"]["checker_run_id"],
        candidate_verified["checker"]["checker_run_id"],
    }
    if producer_ids & checker_ids:
        raise ValueError(
            "A/B checker identities must be disjoint from both variant producers"
        )
    if baseline_verified["sha256"] == candidate_verified["sha256"]:
        raise ValueError("A/B variant artifacts are identical")
    output_root = Path(variant_output_dir).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    suffix = (
        baseline_verified["suffix"]
        if baseline_verified["suffix"] == candidate_verified["suffix"]
        and baseline_verified["suffix"] in SUPPORTED_AB_SUFFIXES
        else ".txt"
    )
    swap = bool(secrets.randbits(1))
    roles = {
        "A": "candidate" if swap else "baseline",
        "B": "baseline" if swap else "candidate",
    }
    source_by_role = {
        "baseline": baseline_verified,
        "candidate": candidate_verified,
    }
    public_variants: dict[str, dict[str, Any]] = {}
    mapping: dict[str, dict[str, Any]] = {}
    created: list[Path] = []
    try:
        for label in ("A", "B"):
            source = source_by_role[roles[label]]
            target = output_root / f"variant-{label}{suffix}"
            _write_bytes_exclusive(target, source["path"].read_bytes())
            target.chmod(0o444)
            created.append(target)
            public_variants[label] = {
                "artifact_ref": target.name,
                "sha256": sha256_file(target),
                "size_bytes": target.stat().st_size,
            }
            mapping[label] = {
                "role": roles[label],
                "source_ref": source["ref"],
                "source_sha256": source["sha256"],
                "public_artifact_ref": target.name,
                "public_artifact_sha256": sha256_file(target),
                "checker_report_sha256": source["checker"]["sha256"],
            }
    except Exception:
        for path in created:
            path.chmod(0o644)
            path.unlink(missing_ok=True)
        raise
    key = {
        "schema_version": 2,
        "identity": roles,
        "mapping": mapping,
        "environment": normalized_environment,
        "environment_sha256": environment_sha256,
        "changed_component": changed_component,
        "nonce": secrets.token_hex(16),
    }
    key_sha256 = stable_hash(key)
    public = {
        "schema_version": 2,
        "status": "awaiting_verdict",
        "variants": public_variants,
        "allowed_verdicts": sorted(AB_VERDICTS),
        "changed_component": changed_component,
        "environment_sha256": environment_sha256,
        "attestations": {
            "task_sha256": normalized_environment["task"]["sha256"],
            "project_pack_sha256": normalized_environment["project_pack"]["pack_sha256"],
            "generation_attestation_sha256": normalized_environment["attestation"]["attestation_sha256"],
            "baseline_checker_report_sha256": baseline_verified["checker"]["sha256"],
            "candidate_checker_report_sha256": candidate_verified["checker"]["sha256"],
        },
        "answer_key_sha256": key_sha256,
        "answer_key_revealed": False,
        "automatic_activation": False,
    }
    public["blind_pack_sha256"] = stable_hash(public)
    return public, key


def record_ab_verdict(
    public: dict[str, Any],
    key: dict[str, Any],
    verdict: str,
    *,
    actor: str,
    decided_at: str,
    decision_receipt: str,
    rationale: str,
    liked: list[str] | None = None,
    disliked: list[str] | None = None,
    variant_base_dir: str | Path | None = None,
    profile_action: str = "undecided",
) -> dict[str, Any]:
    normalized = verdict.lower()
    if normalized not in AB_VERDICTS:
        raise ValueError(f"unsupported A/B verdict: {verdict}")
    if public.get("status") != "awaiting_verdict":
        raise ValueError("A/B verdict was already recorded")
    public_without_hash = {
        item: value for item, value in public.items() if item != "blind_pack_sha256"
    }
    if stable_hash(public_without_hash) != public.get("blind_pack_sha256"):
        raise ValueError("blind pack hash mismatch")
    if stable_hash(key) != public.get("answer_key_sha256"):
        raise ValueError("answer key does not match blind pack")
    if key.get("environment_sha256") != public.get("environment_sha256"):
        raise ValueError("answer key environment does not match blind pack")
    if variant_base_dir is None:
        raise ValueError("variant_base_dir is required to verify blind artifacts")
    base_dir = Path(variant_base_dir).resolve()
    variants = public.get("variants")
    if not isinstance(variants, dict) or set(variants) != {"A", "B"}:
        raise ValueError("blind pack variants are invalid")
    for label in ("A", "B"):
        variant = variants[label]
        if not isinstance(variant, dict):
            raise ValueError(f"blind variant {label} is invalid")
        artifact = confined_path(
            base_dir,
            _require_text(variant.get("artifact_ref"), f"variant {label} artifact_ref"),
        )
        if not artifact.is_file():
            raise FileNotFoundError(artifact)
        if sha256_file(artifact) != variant.get("sha256"):
            raise ValueError(f"blind variant {label} artifact hash mismatch")
        if artifact.stat().st_size != variant.get("size_bytes"):
            raise ValueError(f"blind variant {label} artifact size mismatch")
    choice = normalized.upper() if normalized in {"a", "b"} else normalized
    selected_role = key["identity"].get(choice, normalized)
    normalized_action = str(profile_action).strip().lower()
    if normalized_action not in AB_PROFILE_ACTIONS:
        raise ValueError(f"unsupported A/B profile action: {profile_action}")
    if normalized_action == "activate_selected" and normalized not in {"a", "b"}:
        raise ValueError("activate_selected requires verdict a or b")
    feedback = {
        "actor": _require_text(actor, "verdict actor"),
        "decided_at": _require_timestamp(decided_at, "verdict time"),
        "decision_receipt": _require_text(decision_receipt, "decision receipt"),
        "rationale": _require_text(rationale, "verdict rationale"),
        "liked": list(liked or []),
        "disliked": list(disliked or []),
    }
    feedback["feedback_sha256"] = stable_hash(feedback)
    if normalized_action == "undecided":
        activation_status = "not_activated"
        next_action = "ask_user_for_profile_action"
    elif normalized_action == "keep_current":
        activation_status = "not_activated"
        next_action = "complete_no_profile_change"
    else:
        activation_status = "decision_recorded"
        next_action = "apply_saved_profile_action"
    result = deepcopy(public)
    result.update({
        "status": "completed",
        "verdict": normalized,
        "selected_role": selected_role,
        "feedback": feedback,
        "answer_key_revealed": True,
        "reveal": key["identity"],
        "profile_action": normalized_action,
        "activation_status": activation_status,
        "automatic_activation": False,
        "next_action": next_action,
    })
    result["result_sha256"] = stable_hash(result)
    return result

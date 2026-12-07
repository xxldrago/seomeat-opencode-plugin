from __future__ import annotations

from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from difflib import SequenceMatcher
import os
import re
import shlex
import shutil
import time
from pathlib import Path
from typing import Any

from .completion_report import (
    build_tz_completion_report,
    validate_tz_completion_report,
)
from .contracts import (
    VERDICTS,
    decide_step,
    load_skill_contracts,
    semantic_checker_envelope_fingerprint,
)
from .content_impact import (
    classify_content_impact,
    content_hashes,
    validate_content_impact_report,
)
from .execution_identity import (
    attest_execution_identity,
    execution_identity_ledger_snapshot,
    issue_execution_identity,
    validate_execution_identity_ledger,
)
from .language import deterministic_language_check, resolve_typography_policy
from .morphology import check_semantic_coverage
from .knowledge import (
    validate_knowledge_index,
    validate_knowledge_retrieval_context,
)
from .research import (
    resolve_material_research_profile,
    seal_research_evidence_bundle,
    validate_public_citation_projection,
    validate_research_evidence_bundle,
)
from .routing import (
    _resolved_operation,
    build_route_plan,
    resolve_deferred_visual_branch,
)
from .run_evidence import (
    snapshot_and_validate_step_evidence,
    validate_persisted_step_evidence,
)
from .semantic_design import (
    NORMALIZED_INTAKE,
    SEMANTIC_FITNESS_REASON_CODES_BY_VERDICT,
    build_final_semantic_reconciliation,
    build_bound_semantic_query_set,
    build_resolved_semantic_fitness_review,
    build_semantic_architecture_projection,
    build_semantic_design_from_draft,
    build_semantic_fitness_candidate,
    build_semantic_fitness_independent_review_from_draft,
    build_semantic_fitness_model_review_from_draft,
    build_semantic_fitness_review_gate,
    build_semantic_query_projection,
    build_writer_ready_semantic_export,
    build_writer_strategy_exclusions_from_review,
    semantic_fitness_independent_review_projection,
    semantic_fitness_model_projection,
    normalize_writer_strategy_review_draft,
    rebuild_final_coverage_from_text,
    validate_bound_semantic_query_set,
    validate_final_semantic_reconciliation,
    validate_semantic_design,
    validate_semantic_fitness_review,
    validate_semantic_stage_projection,
    validate_writer_strategy_review,
    validate_writer_ready_semantic_pack,
    writer_pack_coverage_requirements,
)
from .semantic_redundancy import (
    build_repair_lineage_scaffold,
    prepare_redundancy_task,
    verify_redundancy_review,
)
from .series import (
    build_series_report_binding,
    shared_structure_approval_sha256,
    shared_structure_sha256,
    validate_series_pack,
    verify_content_series,
    verify_series_structure,
)
from .seo_tz import (
    ITEM_LEDGER,
    ROW_LEDGER,
    load_seomeat_tz_bundle,
    validate_tz_contract,
    write_seomeat_tz_bundle,
)
from .style import validate_compiled_style_instruction_pack, validate_style_policy
from .utils import (
    atomic_write_bytes,
    read_artifact,
    read_data,
    runtime_cli_entrypoint,
    sha256_bytes,
    sha256_file,
    stable_hash,
    write_json,
    write_yaml,
)
from .visuals import validate_svg
from .writer_policy import build_writer_policy_bundle, validate_writer_policy_bundle
from .workflow_runtime import (
    build_content_block_manifest,
    build_incremental_recheck_plan,
    build_term_lock_manifest,
    build_update_editable_seed,
    build_update_preservation_manifest,
    evaluate_prose_shape,
    evaluate_update_preservation,
    promote_term_lock_manifest,
    validate_term_lock_manifest,
    validate_term_lock_transition,
)


SEMANTIC_QUERY_STEP = "build-semantic-query-set"
SEMANTIC_QUERY_BOOTSTRAP_SOURCE_MODE = "request_bootstrap"
SEMANTIC_FITNESS_STEP = "review-semantic-fitness"
SEMANTIC_ARCHITECTURE_STEP = "analyze-semantic-architecture"
SEMANTIC_STRATEGY_STEP = "design-semantic-strategy"
SEMANTIC_REVIEW_CHUNK_THRESHOLD = 400
SEMANTIC_REVIEW_CHUNK_SIZE = 400
SEMANTIC_REVIEW_CHUNK_MAX_CONCURRENCY = 3
SEMANTIC_OUTPUT_REVIEW_CHUNK_SIZE = 60
SEMANTIC_FITNESS_SOURCE_STEPS = (
    "generate-seo-task",
    "normalize-seo-tz-contract",
)
WRITER_POLICY_STEP = "compile-writer-policy-bundle"
WRITE_CONTENT_STEP = "write-content"
SEMANTIC_OUTPUT_STEP = "verify-semantic-output"
# Three evaluations in total: one initial evaluation plus two repairs.
SEMANTIC_REPAIR_MAX_CYCLES = 2
SEMANTIC_EVALUATION_MAX_TOTAL = SEMANTIC_REPAIR_MAX_CYCLES + 1
SEMANTIC_REPAIR_BUDGET_REF = "checks/semantic-repair-budget.json"
FINAL_QUALITY_STEP = "final-quality-check"
EDIT_CONTENT_STEP = "edit-content"
SERIES_PLAN_STEP = "plan-content-series"
SERIES_VERIFY_STEP = "verify-content-series"
CONTENT_POLICY_STEPS = {
    WRITE_CONTENT_STEP,
    FINAL_QUALITY_STEP,
}
TERM_LOCK_GUARDED_RECORD_STEPS = {
    EDIT_CONTENT_STEP,
    SEMANTIC_OUTPUT_STEP,
}
MANDATORY_CONTENT_POLICY_STEPS = CONTENT_POLICY_STEPS
RESEARCH_EVIDENCE_STEP = "research-evidence"
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
CODEX_WEB_SEARCH_TELEMETRY_NAME = "codex-web-search-telemetry.json"
APPLY_BUSINESS_CONTEXT_STEP = "apply-business-context"
BLUEPRINT_STEP = "build-content-blueprint"
RATING_STEP = "calculate-and-verify-rating"
TEXT_ARTIFACT_SUFFIXES = {".md", ".txt", ".html", ".htm", ".rst"}
RUNTIME_OWNED_AUTOMATIC_STEPS = frozenset({
    "apply-standalone-context",
    "classify-and-route",
    "detect-seo-tz-format",
    "normalize-seo-tz-contract",
    "change-impact-analysis",
    WRITER_POLICY_STEP,
})
LEXICAL_TOKEN_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9]+(?:-[A-Za-zА-Яа-яЁё0-9]+)*")
LOWERCASE_SENTENCE_START_RE = re.compile(
    r"[.!?]\s+(?:[#>*_`-]+\s*)?([а-яё])",
    re.UNICODE,
)
BUNDLE_LEDGER_ROLES = (ROW_LEDGER, ITEM_LEDGER)
GENERATED_CHECKER_FIELDS = {
    "candidate_hash_attested",
    "reported_candidate_sha256",
    "submitted_checker_envelope_sha256",
    "semantic_fitness_runtime_attestation",
    "semantic_design_runtime_attestation",
    "writer_ready_semantic_pack_runtime_attestation",
    "writer_strategy_review_runtime_attestation",
    "writer_policy_runtime_attestation",
    "writer_policy_consumption_attestation",
    "research_evidence_runtime_attestation",
    "business_context_runtime_attestation",
    "rating_objective_runtime_attestation",
    "runtime_content_policy_attestation",
    "semantic_term_lock_runtime_attestation",
}
WORD_COUNT_RANGE_RE = re.compile(
    r"(?<!\d)(\d[\d\s]*)\s*(?:-|\u2013|\u2014|\.\.)\s*(\d[\d\s]*)(?!\d)"
)
WORD_COUNT_LABELED_RANGE_RE = re.compile(
    r"(?<!\d)\d[\d\s]*\s*(?:-|\u2013|\u2014|\.\.)\s*\d[\d\s]*"
    r"\s*(?:\u0441\u043b\u043e\u0432\w*|words?)\b",
    re.IGNORECASE,
)
WORD_COUNT_MIN_RE = re.compile(
    r"(?:\u043d\u0435\s+\u043c\u0435\u043d\u0435\u0435|\u043c\u0438\u043d\u0438\u043c\u0443\u043c|\u043e\u0442|at\s+least|min(?:imum)?)\s*[:=]?\s*(\d[\d\s]*)",
    re.IGNORECASE,
)
WORD_COUNT_MAX_RE = re.compile(
    r"(?:\u043d\u0435\s+\u0431\u043e\u043b\u0435\u0435|\u043c\u0430\u043a\u0441\u0438\u043c\u0443\u043c|\u0434\u043e|up\s+to|max(?:imum)?)\s*[:=]?\s*(\d[\d\s]*)",
    re.IGNORECASE,
)
RATING_COUNT_DIGIT_RE = re.compile(
    r"(?<!\w)(\d{1,3})\s+(?:[^\W\d_]+(?:-[^\W\d_]+)*\s+){0,4}"
    r"(?:[^\W\d_]+-){0,2}"
    r"(?:инструмент|сервис|платформ|кандидат|решени|продукт)\w*",
    re.IGNORECASE,
)
RATING_COUNT_TOP_RE = re.compile(r"(?<!\w)(?:топ|top)\s*[-:]?\s*(\d{1,3})(?!\d)", re.IGNORECASE)
RATING_COUNT_WORDS = {
    "два": 2,
    "две": 2,
    "три": 3,
    "четыре": 4,
    "пять": 5,
    "шесть": 6,
    "семь": 7,
    "восемь": 8,
    "девять": 9,
    "десять": 10,
    "одиннадцать": 11,
    "двенадцать": 12,
    "тринадцать": 13,
    "четырнадцать": 14,
    "пятнадцать": 15,
    "шестнадцать": 16,
    "семнадцать": 17,
    "восемнадцать": 18,
    "девятнадцать": 19,
    "двадцать": 20,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
}
RATING_COUNT_WORD_RE = re.compile(
    r"(?<!\w)(" + "|".join(sorted(RATING_COUNT_WORDS, key=len, reverse=True)) + r")"
    r"\s+(?:[^\W\d_]+(?:-[^\W\d_]+)*\s+){0,4}"
    r"(?:[^\W\d_]+-){0,2}"
    r"(?:инструмент|сервис|платформ|кандидат|решени|продукт|tool|service|platform|candidate|solution|product)\w*",
    re.IGNORECASE,
)
OUTPUT_SCHEMA_FILES = {
    "author_layer_pack": "author-layer.schema.json",
    "batch_plan": "batch-plan.schema.json",
    "blind_pack": "blind-ab.schema.json",
    "change_proposal": "change-proposal.schema.json",
    "context_resolution": "context-resolution.schema.json",
    "delivery_html_manifest": "delivery-html-manifest.schema.json",
    "final_semantic_reconciliation": "final-semantic-reconciliation.schema.json",
    "final_semantic_redundancy_report": "semantic-redundancy-report.schema.json",
    "material_report_json": "material-report.schema.json",
    "project_pack": "project-pack.schema.json",
    "research_evidence_bundle": "research-evidence-bundle.schema.json",
    "research_query_plan": "research-query-plan.schema.json",
    "semantic_strategy": "semantic-design.schema.json",
    "seo_tz_contract": "seo-tz-contract.schema.json",
    "series_final_portfolio_report": "series-final-portfolio-report.schema.json",
    "series_pack": "series-pack.schema.json",
    "series_report_binding": "series-report-binding.schema.json",
    "series_structure_report": "series-structure-report.schema.json",
    "standalone_context": "standalone-context.schema.json",
    "structure_semantic_redundancy_report": "semantic-redundancy-report.schema.json",
    "task_business_contract": "task-business-contract.schema.json",
    "tz_completion_report": "tz-completion-report.schema.json",
    "writer_policy_bundle": "writer-policy-bundle.schema.json",
    "writer_ready_semantic_pack": "writer-ready-semantic-pack.schema.json",
}


def _checker_submission_fingerprint(checker: Any) -> str:
    payload = dict(checker) if isinstance(checker, dict) else {}
    for field in GENERATED_CHECKER_FIELDS:
        payload.pop(field, None)
    return stable_hash(payload)


def _path_contains_symlink(path: Path, base: Path) -> bool:
    """Check every lexical component without resolving a symlink first."""
    lexical_base = base.absolute()
    lexical_path = path.absolute()
    try:
        relative = lexical_path.relative_to(lexical_base)
    except ValueError:
        return True
    cursor = lexical_base
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            return True
    return False


def _safe_relative_file(base: Path, reference: Any, *, role: str) -> Path:
    if not isinstance(reference, str) or not reference:
        raise ValueError(f"{role}_ref_invalid")
    relative = Path(reference)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"{role}_ref_unsafe")
    lexical = base / relative
    if _path_contains_symlink(lexical, base):
        raise ValueError(f"{role}_symlink_forbidden")
    resolved_base = base.resolve()
    resolved = lexical.resolve()
    if resolved_base not in resolved.parents or not resolved.is_file():
        raise ValueError(f"{role}_file_missing_or_outside_bundle")
    return resolved


def _validated_v2_bundle(
    candidate: Path,
) -> tuple[dict[str, Any] | None, dict[str, Path]]:
    """Return verified Contract v2 members while leaving v1 artifacts alone."""
    if candidate.suffix.casefold() != ".json":
        return None, {}
    try:
        payload = read_data(candidate)
    except (OSError, ValueError):
        return None, {}
    if not isinstance(payload, dict) or not (
        payload.get("artifact_type") == NORMALIZED_INTAKE
        and payload.get("schema_version") == 2
    ):
        return None, {}
    blockers = validate_tz_contract(payload)
    if blockers:
        raise ValueError("seo_tz_manifest_invalid:" + ",".join(blockers))
    members: dict[str, Path] = {}
    for role in BUNDLE_LEDGER_ROLES:
        descriptor = payload["ledgers"][role]
        members[role] = _safe_relative_file(
            candidate.parent,
            descriptor["path"],
            role=role,
        )
    if len(set(members.values())) != len(members):
        raise ValueError("seo_tz_ledger_paths_not_unique")
    if candidate.resolve() in set(members.values()):
        raise ValueError("seo_tz_manifest_ledger_path_collision")
    # Passing the path is intentional: dict loading would lose the manifest base.
    load_seomeat_tz_bundle(candidate, hydrate=False)
    return payload, members


def _visual_asset_manifest_blockers(
    candidate: Path,
    *,
    verify_asset_files: bool,
) -> list[str]:
    if candidate.suffix.casefold() not in {".json", ".yaml", ".yml"}:
        return ["manifest_file_type_invalid"]
    try:
        payload = read_data(candidate)
    except (OSError, UnicodeError, ValueError):
        return ["manifest_unreadable"]
    if not isinstance(payload, dict):
        return ["manifest_object_required"]
    assets = payload.get("assets")
    if not isinstance(assets, list) or not assets:
        return ["manifest_assets_required"]

    blockers: list[str] = []
    seen_ids: set[str] = set()
    seen_paths: set[str] = set()
    for index, asset in enumerate(assets, start=1):
        prefix = f"asset_{index}"
        if not isinstance(asset, dict):
            blockers.append(f"{prefix}_object_required")
            continue
        asset_id = str(asset.get("id") or "").strip()
        if not asset_id:
            blockers.append(f"{prefix}_id_missing")
        elif asset_id in seen_ids:
            blockers.append(f"{prefix}_id_duplicate")
        seen_ids.add(asset_id)
        relative = str(asset.get("path") or "").strip()
        if not relative:
            blockers.append(f"{prefix}_path_missing")
        elif relative in seen_paths:
            blockers.append(f"{prefix}_path_duplicate")
        seen_paths.add(relative)
        expected_sha256 = str(asset.get("sha256") or "")
        if not SHA256_RE.fullmatch(expected_sha256):
            blockers.append(f"{prefix}_hash_invalid")
        if asset.get("format") not in {None, "svg"}:
            blockers.append(f"{prefix}_format_invalid")
        if not verify_asset_files or not relative:
            continue
        try:
            asset_path = _safe_relative_file(
                candidate.parent,
                relative,
                role=f"visual_manifest_{prefix}",
            )
        except ValueError:
            blockers.append(f"{prefix}_path_unsafe_or_missing")
            continue
        if asset_path.suffix.casefold() != ".svg":
            blockers.append(f"{prefix}_svg_required")
            continue
        if SHA256_RE.fullmatch(expected_sha256):
            if sha256_file(asset_path) != expected_sha256:
                blockers.append(f"{prefix}_hash_mismatch")
        blockers.extend(
            f"{prefix}_{blocker}" for blocker in validate_svg(asset_path)
        )
    return sorted(set(blockers))


def _validate_step_candidate_type(step_id: str, candidate: Path) -> None:
    """Fail closed before an attempt can snapshot the wrong artifact role."""

    if step_id == "capture-current-content":
        _captured_content_payload(candidate)
        return
    if step_id == "create-svg-or-chart":
        if candidate.suffix.casefold() == ".svg":
            svg_blockers = validate_svg(candidate)
            if svg_blockers:
                raise ValueError(
                    "create_svg_candidate_invalid:" + ",".join(svg_blockers)
                )
        else:
            manifest_blockers = _visual_asset_manifest_blockers(
                candidate,
                verify_asset_files=True,
            )
            if manifest_blockers:
                raise ValueError(
                    "create_svg_candidate_manifest_invalid:"
                    + ",".join(manifest_blockers)
                )
        return
    if step_id != "normalize-seo-tz-contract":
        return
    manifest, members = _validated_v2_bundle(candidate)
    if manifest is None or set(members) != set(BUNDLE_LEDGER_ROLES):
        raise ValueError(
            "normalize_seo_tz_contract_requires_full_contract_v2_bundle"
        )


def _captured_content_payload(candidate: Path) -> tuple[str, str]:
    """Return usable text and a stable suffix from a captured page artifact."""

    suffix = candidate.suffix.casefold()
    external_payload: dict[str, Any] | None = None
    if suffix in {".json", ".yaml", ".yml"}:
        payload = read_data(candidate)
        if not isinstance(payload, dict):
            raise ValueError("captured_current_content_object_required")
        source_url = payload.get("source_url") or payload.get("url")
        if isinstance(source_url, str) and source_url.strip():
            external_payload = payload
            if payload.get("capture_complete") is not True:
                raise ValueError(
                    "captured_current_content_completeness_attestation_required"
                )
            limitation = payload.get("capture_limitation")
            if isinstance(limitation, str) and limitation.strip():
                raise ValueError("captured_current_content_partial_or_limited")
        selected_field = next(
            (
                field
                for field in (
                    "content_html",
                    "html",
                    "content_text",
                    "current_content_text",
                    "text",
                    "markdown",
                    "body",
                )
                if isinstance(payload.get(field), str)
                and payload[field].strip()
            ),
            None,
        )
        if selected_field is None:
            raise ValueError("captured_current_content_text_required")
        text = str(payload[selected_field]).strip()
        output_suffix = (
            ".html"
            if selected_field in {"content_html", "html"}
            else ".md"
            if selected_field == "markdown"
            else ".txt"
        )
    else:
        try:
            text = candidate.read_text(encoding="utf-8-sig").strip()
        except (OSError, UnicodeError) as exc:
            raise ValueError("captured_current_content_unreadable") from exc
        output_suffix = suffix if suffix in TEXT_ARTIFACT_SUFFIXES else ".txt"
    if not text:
        raise ValueError("captured_current_content_empty")
    folded = text.casefold()
    challenge_markers = (
        "smartcaptcha",
        "verify you are human",
        "подтвердите, что вы не робот",
        "проверка, что вы не робот",
        "checking your browser before accessing",
    )
    if any(marker in folded for marker in challenge_markers):
        raise ValueError("captured_current_content_access_challenge")
    if external_payload is not None:
        encoded = text.encode("utf-8")
        if external_payload.get("source_content_bytes") != len(encoded):
            raise ValueError("captured_current_content_byte_count_mismatch")
        if external_payload.get("source_content_sha256") != sha256_bytes(encoded):
            raise ValueError("captured_current_content_hash_mismatch")
        visible = (
            re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip()
            if output_suffix == ".html"
            else re.sub(r"\s+", " ", text).strip()
        )
        if len(visible) < 1000:
            raise ValueError("captured_current_content_too_short_for_external_page")
        summary_markers = (
            "снимок зафиксирован",
            "в материале присутствуют",
            "страница содержит следующие разделы",
            "краткое описание страницы",
        )
        if any(marker in visible.casefold() for marker in summary_markers):
            raise ValueError("captured_current_content_summary_instead_of_source")
    return text, output_suffix


def _snapshot_candidate_artifact(
    candidate: Path,
    artifact_dir: Path,
    execution_number: int,
    run_root: Path,
) -> tuple[Path, list[dict[str, Any]]]:
    manifest, members = _validated_v2_bundle(candidate)
    if manifest is None:
        suffix = candidate.suffix if candidate.suffix else ".artifact"
        immutable = artifact_dir / f"candidate-{execution_number}{suffix}"
        if candidate.resolve() != immutable.resolve():
            shutil.copy2(candidate, immutable)
        return immutable, []

    bundle_dir = artifact_dir / f"candidate-{execution_number}-bundle"
    if bundle_dir.exists():
        raise FileExistsError(f"candidate bundle snapshot already exists: {bundle_dir}")
    bundle_dir.mkdir(parents=True)
    immutable = bundle_dir / candidate.name
    if candidate.resolve() != immutable.resolve():
        shutil.copy2(candidate, immutable)
    targets = {immutable.resolve()}
    for role in BUNDLE_LEDGER_ROLES:
        relative = Path(manifest["ledgers"][role]["path"])
        target = bundle_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.resolve() in targets:
            raise ValueError("seo_tz_snapshot_path_collision")
        targets.add(target.resolve())
        shutil.copy2(members[role], target)

    # Re-open the immutable copy through its path before sealing the attempt.
    load_seomeat_tz_bundle(immutable, hydrate=False)
    artifacts: list[dict[str, Any]] = [{
        "role": "manifest",
        "ref": immutable.relative_to(run_root).as_posix(),
        "sha256": sha256_file(immutable),
        "size": immutable.stat().st_size,
        "record_count": 1,
    }]
    for role in BUNDLE_LEDGER_ROLES:
        ledger = bundle_dir / manifest["ledgers"][role]["path"]
        artifacts.append({
            "role": role,
            "ref": ledger.relative_to(run_root).as_posix(),
            "sha256": sha256_file(ledger),
            "size": ledger.stat().st_size,
            "record_count": manifest["ledgers"][role]["record_count"],
        })
    return immutable, artifacts


def _bundle_integrity_blockers(
    root: Path,
    attempt: dict[str, Any],
    candidate_path: Path,
    candidate_payload: Any,
) -> list[str]:
    blockers: list[str] = []
    is_v2 = isinstance(candidate_payload, dict) and (
        candidate_payload.get("artifact_type") == NORMALIZED_INTAKE
        and candidate_payload.get("schema_version") == 2
    )
    artifacts = attempt.get("candidate_bundle_artifacts")
    if not is_v2:
        if artifacts not in (None, []):
            blockers.append("candidate_bundle_binding_on_non_v2_artifact")
        return blockers
    if not isinstance(artifacts, list):
        return ["candidate_v2_bundle_binding_missing"]
    if any(not isinstance(row, dict) for row in artifacts):
        return ["candidate_v2_bundle_binding_invalid"]
    roles = [str(row.get("role", "")) for row in artifacts]
    if set(roles) != {"manifest", *BUNDLE_LEDGER_ROLES} or len(roles) != 3:
        blockers.append("candidate_v2_bundle_roles_invalid")
    if len(roles) != len(set(roles)):
        blockers.append("candidate_v2_bundle_roles_duplicate")
    if attempt.get("candidate_bundle_sha256") != stable_hash(artifacts):
        blockers.append("candidate_v2_bundle_binding_hash_mismatch")

    by_role = {
        str(row.get("role", "")): row
        for row in artifacts
        if isinstance(row, dict)
    }
    for role, row in by_role.items():
        reference = row.get("ref")
        try:
            member = _safe_relative_file(root, reference, role=f"bundle_{role}")
        except ValueError as exc:
            blockers.append(str(exc))
            continue
        if sha256_file(member) != row.get("sha256"):
            blockers.append(f"candidate_bundle_hash_mismatch:{role}")
        if member.stat().st_size != row.get("size"):
            blockers.append(f"candidate_bundle_size_mismatch:{role}")
        expected_count = row.get("record_count")
        if role == "manifest":
            actual_count = 1
        else:
            actual_count = sum(
                1 for line in member.read_bytes().splitlines() if line.strip()
            )
        if actual_count != expected_count:
            blockers.append(f"candidate_bundle_record_count_mismatch:{role}")

    manifest_row = by_role.get("manifest", {})
    if manifest_row.get("ref") != attempt.get("candidate_ref"):
        blockers.append("candidate_bundle_manifest_ref_mismatch")
    if manifest_row.get("sha256") != attempt.get("candidate_sha256"):
        blockers.append("candidate_bundle_manifest_hash_mismatch")
    manifest_blockers = validate_tz_contract(candidate_payload)
    blockers.extend(
        f"candidate_v2_manifest:{value}" for value in manifest_blockers
    )
    if not manifest_blockers:
        for role in BUNDLE_LEDGER_ROLES:
            descriptor = candidate_payload["ledgers"][role]
            try:
                expected_member = _safe_relative_file(
                    candidate_path.parent,
                    descriptor["path"],
                    role=f"manifest_{role}",
                )
                expected_ref = expected_member.relative_to(root).as_posix()
            except (ValueError, OSError) as exc:
                blockers.append(str(exc))
                continue
            row = by_role.get(role, {})
            if row.get("ref") != expected_ref:
                blockers.append(f"candidate_bundle_descriptor_ref_mismatch:{role}")
            if row.get("sha256") != descriptor.get("sha256"):
                blockers.append(f"candidate_bundle_descriptor_hash_mismatch:{role}")
            if row.get("size") != descriptor.get("size"):
                blockers.append(f"candidate_bundle_descriptor_size_mismatch:{role}")
            if row.get("record_count") != descriptor.get("record_count"):
                blockers.append(f"candidate_bundle_descriptor_count_mismatch:{role}")
        try:
            load_seomeat_tz_bundle(candidate_path, hydrate=False)
        except Exception as exc:
            blockers.append(f"candidate_v2_bundle_invalid:{type(exc).__name__}")
    return blockers


def _resolved_content_policies(
    run_root: Path,
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    status = read_data(run_root / "status.yaml")
    scope = status.get("resolved_context_scope")
    blockers: list[str] = []
    if scope == "standalone":
        capsule = read_data(run_root / "inputs" / "standalone-context.yaml")
        defaults = capsule.get("applied_defaults", {})
        language_profile = defaults.get("language_profile")
        research_profile = defaults.get("research_profile")
    elif scope == "project":
        project_root = run_root.parent.parent
        snapshot = read_data(run_root / "inputs" / "project-pack-manifest.json")
        inventory = {
            str(item.get("path")): str(item.get("sha256"))
            for item in snapshot.get("files", [])
            if isinstance(item, dict)
        }
        language_path = (
            project_root
            / "project-pack"
            / "profiles"
            / "language"
            / "default.yaml"
        )
        research_path = (
            project_root
            / "project-pack"
            / "profiles"
            / "research"
            / "default.yaml"
        )
        for relative, path in (
            ("profiles/language/default.yaml", language_path),
            ("profiles/research/default.yaml", research_path),
        ):
            if not path.is_file():
                blockers.append(f"resolved_content_profile_missing:{relative}")
            elif sha256_file(path) != inventory.get(relative):
                blockers.append(f"resolved_content_profile_hash_mismatch:{relative}")
        language_profile = read_data(language_path) if language_path.is_file() else {}
        research_profile = read_data(research_path) if research_path.is_file() else {}
    else:
        return {}, {}, ["resolved_content_policy_scope_invalid"]
    if not isinstance(language_profile, dict):
        blockers.append("resolved_language_profile_invalid")
        language_profile = {}
    if not isinstance(research_profile, dict):
        blockers.append("resolved_research_profile_invalid")
        research_profile = {}
    else:
        try:
            request = read_data(run_root / "request.yaml")
            research_profile = resolve_material_research_profile(
                research_profile,
                request,
            )
        except (OSError, TypeError, ValueError) as exc:
            blockers.append(f"resolved_material_research_profile_invalid:{exc}")
    return language_profile, research_profile, blockers


def _runtime_content_policy_attestation(
    run_root: Path,
    step_id: str,
    candidate_path: Path,
    checker: dict[str, Any],
) -> dict[str, Any]:
    blockers: list[str] = []
    language_profile, research_profile, profile_blockers = _resolved_content_policies(
        run_root
    )
    blockers.extend(profile_blockers)
    if candidate_path.suffix.casefold() not in TEXT_ARTIFACT_SUFFIXES:
        if step_id in MANDATORY_CONTENT_POLICY_STEPS:
            blockers.append("content_policy_text_artifact_required")
        text = ""
    else:
        try:
            text = candidate_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = ""
            blockers.append("content_policy_utf8_text_required")
    language_report: dict[str, Any] = {}
    citation_report: dict[str, Any] = {}
    if text:
        language_report = deterministic_language_check(
            text,
            language_profile,
            exception_review=checker.get("typography_exception_review"),
        )
        citation_report = validate_public_citation_projection(
            text,
            research_profile,
        )
        blockers.extend(
            f"language:{value}" for value in language_report.get("blockers", [])
        )
        blockers.extend(
            f"citation:{value}" for value in citation_report.get("blockers", [])
        )
    attestation = {
        "schema_version": 1,
        "artifact_type": "runtime_content_policy_attestation",
        "generated_by": "super_uk_content.run_pack.record_step_attempt",
        "step_id": step_id,
        "candidate_sha256": sha256_file(candidate_path),
        "language_profile_sha256": stable_hash(language_profile),
        "research_profile_sha256": stable_hash(research_profile),
        "language_report": language_report,
        "citation_projection_report": citation_report,
        "status": "pass" if not blockers else "fail",
        "blockers": sorted(set(blockers)),
    }
    attestation["attestation_sha256"] = stable_hash(attestation)
    return attestation


def _attempt_dir(run_root: Path, step_id: str) -> Path:
    return run_root / "steps" / step_id


def load_attempts(run_root: str | Path, step_id: str) -> list[dict[str, Any]]:
    root = _attempt_dir(Path(run_root).resolve(), step_id)
    if not root.exists():
        return []
    return [read_data(path) for path in sorted(root.glob("attempt-*.yaml"))]


def _persisted_semantic_output_attempts(root: Path) -> list[dict[str, Any]]:
    """Return semantic-output attempts across live and invalidated revisions."""

    paths = list(
        (root / "steps" / SEMANTIC_OUTPUT_STEP).glob("attempt-*.yaml")
    )
    paths.extend(
        (root / "steps" / "_invalidated").glob(
            f"*/{SEMANTIC_OUTPUT_STEP}/attempt-*.yaml"
        )
    )
    attempts_by_hash: dict[str, dict[str, Any]] = {}
    for path in paths:
        attempt = read_data(path)
        if (
            not isinstance(attempt, dict)
            or attempt.get("step_id") != SEMANTIC_OUTPUT_STEP
        ):
            continue
        attempt_sha256 = attempt.get("attempt_sha256")
        if not isinstance(attempt_sha256, str) or not attempt_sha256:
            continue
        attempts_by_hash[attempt_sha256] = attempt
    return sorted(
        attempts_by_hash.values(),
        key=lambda attempt: (
            str(attempt.get("recorded_at", "")),
            int(attempt.get("execution_number", 0) or 0),
            str(attempt.get("attempt_sha256", "")),
        ),
    )


def _semantic_repair_attempt_projection(attempt: dict[str, Any]) -> dict[str, Any]:
    checker = attempt.get("checker", {})
    unresolved = (
        [str(value) for value in checker.get("unresolved_blockers", [])]
        if isinstance(checker, dict)
        and isinstance(checker.get("unresolved_blockers"), list)
        else []
    )
    unsatisfied_count: int | None = None
    for blocker in unresolved:
        match = re.search(r"unsatisfied_item_count=(\d+)", blocker)
        if match:
            unsatisfied_count = int(match.group(1))
            break
    decision = attempt.get("decision", {})
    return {
        "attempt_sha256": attempt.get("attempt_sha256"),
        "candidate_sha256": attempt.get("candidate_sha256"),
        "recorded_at": attempt.get("recorded_at"),
        "decision_status": decision.get("status"),
        "decision_blocker_codes": list(decision.get("blocker_codes", [])),
        "unsatisfied_item_count": unsatisfied_count,
        "unresolved_blockers": unresolved,
    }


def _current_semantic_repair_lineage(
    attempts: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Return attempts after the latest accepted semantic baseline.

    A passed evaluation closes the previous repair lineage.  Later editorial
    changes may start a new lineage, but failures from the accepted revision
    must not consume that new revision's two repair cycles.
    """

    latest_pass_index: int | None = None
    for index, attempt in enumerate(attempts):
        if attempt.get("decision", {}).get("status") == "passed":
            latest_pass_index = index
    if latest_pass_index is None:
        return attempts, None
    return attempts[latest_pass_index + 1:], attempts[latest_pass_index]


def _semantic_repair_budget_projection(root: Path) -> dict[str, Any]:
    """Build the repair budget for the current semantic revision lineage."""

    attempts = _persisted_semantic_output_attempts(root)
    lineage_attempts, accepted_baseline = _current_semantic_repair_lineage(
        attempts
    )
    repair_attempts = [
        attempt
        for attempt in lineage_attempts
        if attempt.get("decision", {}).get("status") == "repair_required"
    ]
    exhaustion_attempts = [
        attempt
        for attempt in lineage_attempts
        if (
            attempt.get("decision", {}).get("status") == "blocked"
            and "semantic_repair_budget_exhausted"
            in attempt.get("decision", {}).get("blocker_codes", [])
        )
    ]
    observed = len(repair_attempts)
    used = min(observed, SEMANTIC_REPAIR_MAX_CYCLES)
    excess = repair_attempts[SEMANTIC_REPAIR_MAX_CYCLES:]
    terminal_attempt = (
        exhaustion_attempts[-1]
        if exhaustion_attempts
        else excess[0]
        if excess
        else None
    )
    latest_decision = (
        attempts[-1].get("decision", {}).get("status") if attempts else None
    )
    exhausted = terminal_attempt is not None
    if exhausted:
        budget_status = "exhausted"
    elif latest_decision == "passed":
        budget_status = (
            "passed_after_repair" if observed else "passed_without_repair"
        )
    elif used == SEMANTIC_REPAIR_MAX_CYCLES:
        budget_status = "limit_reached_handoff_granted"
    elif used:
        budget_status = "repair_available"
    else:
        budget_status = "unused"
    budget = {
        "schema_version": 1,
        "artifact_type": "semantic_repair_budget",
        "policy": {
            "max_repair_cycles": SEMANTIC_REPAIR_MAX_CYCLES,
            "initial_semantic_evaluation_counted_as_repair": False,
            "max_total_evaluations_on_continuing_failures": (
                SEMANTIC_REPAIR_MAX_CYCLES + 1
            ),
            "reset_on_content_register": False,
            "reset_after_semantic_pass": True,
            "terminal_blocker_code": "semantic_repair_budget_exhausted",
        },
        "lineage": {
            "accepted_baseline_attempt_sha256": (
                accepted_baseline.get("attempt_sha256")
                if accepted_baseline is not None
                else None
            ),
            "attempt_count_after_baseline": len(lineage_attempts),
        },
        "status": budget_status,
        "used_repair_cycles": used,
        "remaining_repair_cycles": SEMANTIC_REPAIR_MAX_CYCLES - used,
        "observed_repair_required_attempts": observed,
        "excess_legacy_attempt_count": len(excess),
        "next_failed_evaluation_will_block": (
            used >= SEMANTIC_REPAIR_MAX_CYCLES
        ),
        "automatic_retry_allowed": not exhausted,
        "repair_cycles": [
            {
                "cycle_number": index,
                **_semantic_repair_attempt_projection(attempt),
            }
            for index, attempt in enumerate(
                repair_attempts[:SEMANTIC_REPAIR_MAX_CYCLES],
                start=1,
            )
        ],
        "excess_failures": [
            _semantic_repair_attempt_projection(attempt)
            for attempt in excess
        ],
        "terminal_failure": (
            _semantic_repair_attempt_projection(terminal_attempt)
            if terminal_attempt is not None
            else None
        ),
    }
    budget["budget_sha256"] = stable_hash(budget)
    return budget


def _write_semantic_repair_budget(root: Path) -> dict[str, Any]:
    budget = _semantic_repair_budget_projection(root)
    write_json(root / SEMANTIC_REPAIR_BUDGET_REF, budget)
    return budget


def _repair_legacy_semantic_repair_budget(
    root: Path,
) -> dict[str, Any] | None:
    """Migrate a valid pre-lineage budget without changing attempt history."""

    path = root / SEMANTIC_REPAIR_BUDGET_REF
    if not path.is_file():
        return None
    current = read_data(path)
    expected = _semantic_repair_budget_projection(root)
    if current == expected:
        return None
    if (
        not isinstance(current, dict)
        or current.get("artifact_type") != "semantic_repair_budget"
        or current.get("budget_sha256") != stable_hash({
            key: value
            for key, value in current.items()
            if key != "budget_sha256"
        })
        or current.get("policy", {}).get("reset_after_semantic_pass") is True
    ):
        return None
    archive = (
        root
        / "repairs"
        / "semantic-repair-budget"
        / f"legacy-{current['budget_sha256']}.json"
    )
    if archive.is_file():
        if read_data(archive) != current:
            raise ValueError("semantic_repair_budget_archive_changed")
    else:
        write_json(archive, current)
    write_json(path, expected)
    receipt = {
        "schema_version": 1,
        "artifact_type": "semantic_repair_budget_migration",
        "legacy_budget_ref": archive.relative_to(root).as_posix(),
        "legacy_budget_sha256": current["budget_sha256"],
        "current_budget_ref": SEMANTIC_REPAIR_BUDGET_REF,
        "current_budget_sha256": expected["budget_sha256"],
        "attempt_history_changed": False,
    }
    receipt["receipt_sha256"] = stable_hash(receipt)
    write_json(archive.with_name("migration-receipt.json"), receipt)
    return receipt


def _semantic_repair_budget_blocks_new_cycle(root: Path) -> bool:
    budget = _semantic_repair_budget_projection(root)
    return (
        budget["used_repair_cycles"] >= SEMANTIC_REPAIR_MAX_CYCLES
        or budget["status"] == "exhausted"
    )


def _content_revision_state_hash(state: dict[str, Any]) -> str:
    unhashed = dict(state)
    unhashed.pop("state_sha256", None)
    return stable_hash(unhashed)


def _validate_content_revision_state(root: Path, state: Any) -> list[str]:
    if not isinstance(state, dict):
        return ["content_revision_state_not_object"]
    blockers: list[str] = []
    required = {
        "schema_version",
        "artifact_type",
        "revision",
        "current_snapshot_ref",
        "document_sha256",
        "prose_sha256",
        "last_impact_report_ref",
        "last_impact_report_sha256",
        "last_impact_class",
        "invalidated_steps",
        "state_sha256",
    }
    if set(state) != required:
        blockers.append("content_revision_state_shape_invalid")
    if state.get("schema_version") != 1:
        blockers.append("content_revision_state_schema_invalid")
    if state.get("artifact_type") != "run_content_revision_state":
        blockers.append("content_revision_state_type_invalid")
    revision = state.get("revision")
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        blockers.append("content_revision_number_invalid")
    snapshot_ref = str(state.get("current_snapshot_ref", ""))
    try:
        snapshot = _safe_relative_file(
            root, snapshot_ref, role="content_revision_snapshot"
        )
    except ValueError as exc:
        blockers.append(str(exc))
    else:
        raw = snapshot.read_bytes()
        try:
            hashes = content_hashes(raw)
        except (TypeError, ValueError) as exc:
            blockers.append(f"content_revision_snapshot_invalid:{type(exc).__name__}")
        else:
            if hashes["document_sha256"] != state.get("document_sha256"):
                blockers.append("content_revision_document_hash_mismatch")
            if hashes["prose_sha256"] != state.get("prose_sha256"):
                blockers.append("content_revision_prose_hash_mismatch")
    report_ref = state.get("last_impact_report_ref")
    report_sha = state.get("last_impact_report_sha256")
    impact_class = state.get("last_impact_class")
    if revision == 1:
        if report_ref is not None or report_sha is not None or impact_class is not None:
            blockers.append("content_revision_initial_impact_must_be_null")
    else:
        try:
            report_path = _safe_relative_file(
                root, report_ref, role="content_impact_report"
            )
        except ValueError as exc:
            blockers.append(str(exc))
        else:
            if sha256_file(report_path) != report_sha:
                blockers.append("content_impact_report_file_hash_mismatch")
            try:
                report = read_data(report_path)
            except Exception as exc:
                blockers.append(f"content_impact_report_unreadable:{type(exc).__name__}")
            else:
                validation = validate_content_impact_report(report)
                blockers.extend(
                    f"content_impact:{item}"
                    for item in validation.get("blockers", [])
                )
                if report.get("impact_class") != impact_class:
                    blockers.append("content_impact_class_state_mismatch")
                if report.get("after", {}).get("document_sha256") != state.get(
                    "document_sha256"
                ):
                    blockers.append("content_impact_after_document_hash_mismatch")
                if report.get("after", {}).get("prose_sha256") != state.get(
                    "prose_sha256"
                ):
                    blockers.append("content_impact_after_prose_hash_mismatch")
    invalidated = state.get("invalidated_steps")
    if not isinstance(invalidated, list) or any(
        not isinstance(step, str) or not step
        for step in (invalidated if isinstance(invalidated, list) else [])
    ):
        blockers.append("content_revision_invalidated_steps_invalid")
    if state.get("state_sha256") != _content_revision_state_hash(state):
        blockers.append("content_revision_state_hash_mismatch")
    return sorted(set(blockers))


def _runtime_content_revision_invalidations(
    impact_report: dict[str, Any],
    active_steps: list[str],
) -> list[str]:
    """Apply the declared impact matrix without reopening preserved evidence."""

    invalidated = {
        str(step)
        for step in impact_report.get("steps", {}).get("invalidated", [])
        if isinstance(step, str) and step
    }
    return [step for step in active_steps if step in invalidated]


def _post_writer_revision_invalidations(active_steps: list[str]) -> list[str]:
    """Preserve the writer attempt that accepted the new revision."""

    if WRITE_CONTENT_STEP not in active_steps:
        raise ValueError("writer_revision_write_step_missing")
    invalidated = active_steps[active_steps.index(WRITE_CONTENT_STEP) + 1:]
    if not invalidated:
        raise ValueError("writer_revision_downstream_steps_missing")
    return invalidated


def _latest_incremental_recheck(root: Path) -> dict[str, Any] | None:
    state_path = root / "inputs" / "content-revision-state.json"
    if not state_path.is_file():
        return None
    state = read_data(state_path)
    report_ref = state.get("last_impact_report_ref")
    if not isinstance(report_ref, str) or not report_ref:
        return None
    path = (root / report_ref).resolve().with_name("incremental-recheck.json")
    if root not in path.parents or not path.is_file():
        return None
    plan = read_data(path)
    if plan.get("plan_sha256") != stable_hash({
        key: value for key, value in plan.items() if key != "plan_sha256"
    }):
        raise ValueError("incremental_recheck_plan_hash_mismatch")
    return {
        **plan,
        "plan_ref": path.relative_to(root).as_posix(),
    }


def _accepted_writer_revision_is_complete(
    root: Path,
    state: dict[str, Any],
    active_steps: list[str],
) -> bool:
    """Recognize the narrower invalidation owned by a passed writer attempt."""

    if WRITE_CONTENT_STEP not in active_steps:
        return False
    expected = _post_writer_revision_invalidations(active_steps)
    if state.get("invalidated_steps") != expected:
        return False
    attempts = load_attempts(root, WRITE_CONTENT_STEP)
    if not attempts:
        return False
    latest = attempts[-1]
    return (
        latest.get("decision", {}).get("status") == "passed"
        and latest.get("candidate_sha256") == state.get("document_sha256")
    )


def _repair_legacy_content_revision_invalidation(
    root: Path,
) -> dict[str, Any] | None:
    """Migrate h89 revisions that left passed steps after an invalidated gate."""

    state_path = root / "inputs" / "content-revision-state.json"
    route_path = root / "route-card.yaml"
    if not state_path.is_file() or not route_path.is_file():
        return None
    try:
        state = read_data(state_path)
    except Exception:
        return None
    if not isinstance(state, dict):
        return None
    revision = state.get("revision")
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 2:
        return None
    if _validate_content_revision_state(root, state):
        return None
    report_ref = state.get("last_impact_report_ref")
    try:
        report_path = _safe_relative_file(
            root,
            report_ref,
            role="content_impact_report",
        )
        report = read_data(report_path)
    except (OSError, TypeError, ValueError):
        return None
    if not isinstance(report, dict):
        return None
    route = read_data(route_path)
    active_steps = [
        str(step.get("id"))
        for step in route.get("steps", [])
        if isinstance(step, dict)
        and step.get("id")
        and step.get("status") not in {"not_applicable", "deferred"}
    ]
    if _accepted_writer_revision_is_complete(root, state, active_steps):
        return None
    expected = _runtime_content_revision_invalidations(report, active_steps)
    current = list(state.get("invalidated_steps", []))
    current_set = set(current)
    expected_set = set(expected)
    if not current_set < expected_set:
        return None
    missing = [step for step in expected if step not in current_set]
    revision_id = f"content-revision-{revision:04d}"
    archive_root = root / "steps" / "_invalidated" / revision_id
    moves: list[tuple[Path, Path]] = []
    for step in missing:
        source = root / "steps" / step
        target = archive_root / step
        if source.exists() and target.exists():
            raise FileExistsError(target)
        if source.exists():
            moves.append((source, target))

    previous_state = dict(state)
    completed_moves: list[tuple[Path, Path]] = []
    try:
        for source, target in moves:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(target))
            completed_moves.append((source, target))
        state["invalidated_steps"] = expected
        state["state_sha256"] = _content_revision_state_hash(state)
        write_json(state_path, state)
        _refresh_run_status(root)
    except Exception:
        for source, target in reversed(completed_moves):
            if target.exists() and not source.exists():
                source.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(target), str(source))
        write_json(state_path, previous_state)
        if (root / "status.yaml").is_file():
            _refresh_run_status(root)
        raise
    return {
        "schema_version": 1,
        "artifact_type": "content_revision_invalidation_repair",
        "status": "repaired",
        "revision": revision,
        "newly_invalidated_steps": missing,
    }


def register_content_revision(
    run_root: str | Path,
    content_path: str | Path,
    *,
    invalidated_steps_override: list[str] | None = None,
) -> dict[str, Any]:
    """Snapshot final text and invalidate only QA affected by its actual diff."""

    root = Path(run_root).resolve()
    source = Path(content_path)
    if source.is_symlink():
        raise ValueError("content_revision_symlink_forbidden")
    source = source.resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if source.suffix.casefold() not in TEXT_ARTIFACT_SUFFIXES:
        raise ValueError("content revision requires a UTF-8 text artifact")
    raw = source.read_bytes()
    hashes = content_hashes(raw)
    term_lock_transition: dict[str, Any] | None = None
    term_lock_path = root / "inputs" / "semantic-term-lock.json"
    if term_lock_path.is_file():
        term_lock_transition = validate_term_lock_transition(
            read_data(term_lock_path),
            raw.decode("utf-8-sig"),
        )
        if term_lock_transition.get("status") != "pass":
            raise ValueError(
                "semantic_term_lock_violation:"
                + ",".join(term_lock_transition.get("lost_item_ids", []))
            )
    state_path = root / "inputs" / "content-revision-state.json"
    snapshot_root = root / "artifacts" / "content-revisions"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    if not state_path.is_file():
        revision = 1
        snapshot = snapshot_root / f"revision-{revision:04d}{source.suffix}"
        shutil.copy2(source, snapshot)
        if sha256_file(snapshot) != hashes["document_sha256"]:
            raise RuntimeError("content revision baseline snapshot mismatch")
        state = {
            "schema_version": 1,
            "artifact_type": "run_content_revision_state",
            "revision": revision,
            "current_snapshot_ref": snapshot.relative_to(root).as_posix(),
            "document_sha256": hashes["document_sha256"],
            "prose_sha256": hashes["prose_sha256"],
            "last_impact_report_ref": None,
            "last_impact_report_sha256": None,
            "last_impact_class": None,
            "invalidated_steps": [],
        }
        state["state_sha256"] = _content_revision_state_hash(state)
        write_json(state_path, state)
        if term_lock_transition is not None:
            lock_check_path = (
                root / "checks" / "semantic-term-lock" / "revision-0001.json"
            )
            write_json(lock_check_path, term_lock_transition)
        return {
            "status": "baseline_registered",
            **state,
            "semantic_term_lock_transition": term_lock_transition,
        }

    previous = read_data(state_path)
    blockers = _validate_content_revision_state(root, previous)
    if blockers:
        raise ValueError("invalid content revision state: " + ",".join(blockers))
    previous_snapshot = _safe_relative_file(
        root,
        previous["current_snapshot_ref"],
        role="content_revision_snapshot",
    )
    report = classify_content_impact(previous_snapshot.read_bytes(), raw)
    validation = validate_content_impact_report(report)
    if validation.get("status") != "pass":
        raise RuntimeError(
            "content impact report failed: "
            + ",".join(validation.get("blockers", []))
        )
    before_text = previous_snapshot.read_text(encoding="utf-8-sig")
    after_text = raw.decode("utf-8-sig")
    incremental_recheck = build_incremental_recheck_plan(
        build_content_block_manifest(before_text),
        build_content_block_manifest(after_text),
        before_text=before_text,
        after_text=after_text,
    )
    if report["impact_class"] == "unchanged":
        return {
            "status": "unchanged",
            "revision": previous["revision"],
            "document_sha256": hashes["document_sha256"],
            "prose_sha256": hashes["prose_sha256"],
            "invalidated_steps": [],
            "semantic_term_lock_transition": term_lock_transition,
            "incremental_recheck": incremental_recheck,
        }

    revision = int(previous["revision"]) + 1
    revision_id = f"content-revision-{revision:04d}"
    snapshot = snapshot_root / f"revision-{revision:04d}{source.suffix}"
    if snapshot.exists():
        raise FileExistsError(snapshot)
    shutil.copy2(source, snapshot)
    if sha256_file(snapshot) != hashes["document_sha256"]:
        snapshot.unlink(missing_ok=True)
        raise RuntimeError("content revision snapshot mismatch")
    report_dir = root / "checks" / "content-impact" / revision_id
    report_dir.mkdir(parents=True, exist_ok=False)
    report_path = report_dir / "report.json"
    write_json(report_path, report)
    incremental_path = report_dir / "incremental-recheck.json"
    write_json(incremental_path, incremental_recheck)
    if term_lock_transition is not None:
        write_json(report_dir / "semantic-term-lock-transition.json", term_lock_transition)

    route = read_data(root / "route-card.yaml")
    active_steps = [
        str(step.get("id"))
        for step in route.get("steps", [])
        if isinstance(step, dict)
        and step.get("id")
        and step.get("status") not in {"not_applicable", "deferred"}
    ]
    active_step_set = set(active_steps)
    if invalidated_steps_override is None:
        invalidated = _runtime_content_revision_invalidations(
            report,
            active_steps,
        )
    else:
        invalidated = list(dict.fromkeys(invalidated_steps_override))
        if not invalidated or any(
            step not in active_step_set for step in invalidated
        ):
            raise ValueError("content_revision_invalidation_override_invalid")
    archive_root = root / "steps" / "_invalidated" / revision_id
    moves: list[tuple[Path, Path]] = []
    for step in invalidated:
        source_step = root / "steps" / step
        if source_step.exists():
            moves.append((source_step, archive_root / step))
    report_archive = root / "reports" / "_invalidated" / revision_id
    for name in (
        "material-report.json",
        "material-report.md",
        "reflection.yaml",
        "run-pack-finalize-receipt.json",
        "text-handoff-receipt.json",
    ):
        live_report = root / "reports" / name
        if live_report.exists():
            moves.append((live_report, report_archive / name))
    for _, target in moves:
        if target.exists():
            raise FileExistsError(target)
    for source_item, target in moves:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source_item), str(target))

    state = {
        "schema_version": 1,
        "artifact_type": "run_content_revision_state",
        "revision": revision,
        "current_snapshot_ref": snapshot.relative_to(root).as_posix(),
        "document_sha256": hashes["document_sha256"],
        "prose_sha256": hashes["prose_sha256"],
        "last_impact_report_ref": report_path.relative_to(root).as_posix(),
        "last_impact_report_sha256": sha256_file(report_path),
        "last_impact_class": report["impact_class"],
        "invalidated_steps": invalidated,
    }
    state["state_sha256"] = _content_revision_state_hash(state)
    write_json(state_path, state)
    if (root / "status.yaml").is_file():
        _refresh_run_status(root)
    return {
        "status": "registered",
        **state,
        "impact_report": report,
        "incremental_recheck": incremental_recheck,
        "incremental_recheck_ref": incremental_path.relative_to(root).as_posix(),
        "semantic_term_lock_transition": term_lock_transition,
    }


def _attest_attempt_identities(
    root: Path,
    *,
    producer_run_id: str,
    producer_identity_token: str | None,
    checker_run_id: Any,
    checker_identity_token: str | None,
    checker_required: bool = True,
) -> dict[str, Any] | None:
    ledger_path = root / "inputs" / "execution-identities.json"
    if not ledger_path.is_file():
        return None
    ledger = read_data(ledger_path)
    ledger_blockers = validate_execution_identity_ledger(ledger)
    if ledger_blockers:
        raise ValueError(
            "invalid execution identity ledger: " + ",".join(ledger_blockers)
        )
    producer = attest_execution_identity(
        ledger,
        execution_id=str(producer_run_id).strip(),
        token=str(producer_identity_token or ""),
        role="producer",
    )
    checker = (
        attest_execution_identity(
            ledger,
            execution_id=str(checker_run_id or "").strip(),
            token=str(checker_identity_token or ""),
            role="checker",
        )
        if checker_required
        else None
    )
    blockers = [
        f"producer:{item}" for item in producer.get("blockers", [])
    ]
    if checker is not None:
        blockers.extend(
            f"checker:{item}" for item in checker.get("blockers", [])
        )
    if blockers:
        raise PermissionError(
            "execution identity attestation failed: " + ",".join(blockers)
        )
    if checker_required and producer_run_id == str(checker_run_id or "").strip():
        raise PermissionError("producer and checker identities must differ")
    result = {
        "ledger_sha256": ledger["ledger_sha256"],
        "producer": producer,
    }
    if checker is not None:
        result["checker"] = checker
    return result


def _writer_policy_consumption_attestation(
    root: Path,
    *,
    producer_run_id: str,
    candidate_path: Path,
    receipt: Any,
) -> dict[str, Any]:
    blockers: list[str] = []
    policy_attempts = load_attempts(root, WRITER_POLICY_STEP)
    if not policy_attempts:
        blockers.append("writer_policy_attempt_missing")
        policy_attempt: dict[str, Any] = {}
        bundle: dict[str, Any] = {}
    else:
        policy_attempt = policy_attempts[-1]
        if policy_attempt.get("decision", {}).get("status") != "passed":
            blockers.append("writer_policy_attempt_not_passed")
        try:
            policy_path = _safe_relative_file(
                root,
                policy_attempt.get("candidate_ref"),
                role="writer_policy_candidate",
            )
        except ValueError as exc:
            blockers.append(str(exc))
            bundle = {}
        else:
            if sha256_file(policy_path) != policy_attempt.get("candidate_sha256"):
                blockers.append("writer_policy_candidate_hash_mismatch")
            try:
                bundle = read_data(policy_path)
            except Exception as exc:
                blockers.append(f"writer_policy_candidate_unreadable:{type(exc).__name__}")
                bundle = {}
            validation = validate_writer_policy_bundle(bundle)
            blockers.extend(
                f"writer_policy:{item}"
                for item in validation.get("blockers", [])
            )
    expected_receipt_keys = {
        "schema_version",
        "artifact_type",
        "producer_run_id",
        "task_business_contract_sha256",
        "semantic_strategy_sha256",
        "research_evidence_sha256",
        "writer_policy_bundle_sha256",
        "draft_candidate_sha256",
        "consumed_before_generation",
    }
    if not isinstance(receipt, dict) or set(receipt) != expected_receipt_keys:
        blockers.append("writer_policy_consumption_receipt_shape_invalid")
        receipt = {}
    expected_bundle_hash = bundle.get("bundle_sha256")
    expected_business_hash = _latest_passed_candidate_sha256(
        root, ("apply-business-context", "apply-standalone-context")
    )
    expected_semantic_hash = _latest_passed_candidate_sha256(
        root, ("design-semantic-strategy",)
    )
    semantic_binding_blockers: list[str] = []
    if expected_semantic_hash is None:
        expected_semantic_hash, _, semantic_binding_blockers = (
            _semantic_strategy_runtime_binding(root)
        )
    expected_research_hash = _latest_passed_candidate_sha256(
        root, (RESEARCH_EVIDENCE_STEP,)
    )
    if expected_business_hash is None:
        blockers.append("writer_business_contract_attempt_missing")
    blockers.extend(
        f"writer_semantic_strategy:{blocker}"
        for blocker in semantic_binding_blockers
    )
    if expected_semantic_hash is None:
        blockers.append("writer_semantic_strategy_attempt_missing")
    if expected_research_hash is None:
        blockers.append("writer_research_evidence_attempt_missing")
    candidate_sha = sha256_file(candidate_path)
    if receipt.get("schema_version") != 2:
        blockers.append("writer_policy_consumption_receipt_schema_invalid")
    if receipt.get("artifact_type") != "writer_policy_consumption_receipt":
        blockers.append("writer_policy_consumption_receipt_type_invalid")
    if receipt.get("producer_run_id") != producer_run_id:
        blockers.append("writer_policy_consumption_producer_mismatch")
    if receipt.get("task_business_contract_sha256") != expected_business_hash:
        blockers.append("writer_business_contract_consumption_mismatch")
    if receipt.get("semantic_strategy_sha256") != expected_semantic_hash:
        blockers.append("writer_semantic_strategy_consumption_mismatch")
    if receipt.get("research_evidence_sha256") != expected_research_hash:
        blockers.append("writer_research_evidence_consumption_mismatch")
    if receipt.get("writer_policy_bundle_sha256") != expected_bundle_hash:
        blockers.append("writer_policy_consumption_bundle_mismatch")
    if receipt.get("draft_candidate_sha256") != candidate_sha:
        blockers.append("writer_policy_consumption_candidate_mismatch")
    if receipt.get("consumed_before_generation") is not True:
        blockers.append("writer_policy_not_consumed_before_generation")
    attestation = {
        "schema_version": 2,
        "artifact_type": "writer_policy_consumption_attestation",
        "producer_run_id": producer_run_id,
        "writer_policy_attempt_sha256": policy_attempt.get("attempt_sha256"),
        "task_business_contract_sha256": expected_business_hash,
        "semantic_strategy_sha256": expected_semantic_hash,
        "research_evidence_sha256": expected_research_hash,
        "writer_policy_bundle_sha256": expected_bundle_hash,
        "draft_candidate_sha256": candidate_sha,
        "status": "pass" if not blockers else "fail",
        "blockers": sorted(set(blockers)),
    }
    attestation["attestation_sha256"] = stable_hash(attestation)
    return attestation


def _latest_passed_candidate_sha256(
    root: Path,
    step_ids: tuple[str, ...],
) -> str | None:
    for step_id in step_ids:
        attempts = load_attempts(root, step_id)
        if attempts and attempts[-1].get("decision", {}).get("status") == "passed":
            return attempts[-1].get("candidate_sha256")
    return None


def _latest_passed_candidate_info(
    root: Path,
    step_ids: tuple[str, ...],
) -> tuple[dict[str, Any], Path] | None:
    for step_id in step_ids:
        attempts = load_attempts(root, step_id)
        if not attempts or attempts[-1].get("decision", {}).get("status") != "passed":
            continue
        attempt = attempts[-1]
        path = _safe_relative_file(
            root,
            attempt.get("candidate_ref"),
            role=f"{step_id}_candidate",
        )
        if sha256_file(path) != attempt.get("candidate_sha256"):
            raise ValueError(f"{step_id}_candidate_hash_mismatch")
        return attempt, path
    return None


def _semantic_strategy_runtime_binding(
    root: Path,
) -> tuple[str | None, set[str] | None, list[str]]:
    """Resolve a full semantic candidate or the registered compact seed."""

    semantic_attempts = load_attempts(root, "design-semantic-strategy")
    semantic_attempt = semantic_attempts[-1] if semantic_attempts else {}
    if semantic_attempt.get("decision", {}).get("status") == "passed":
        semantic_sha = semantic_attempt.get("candidate_sha256")
        try:
            semantic_path = _safe_relative_file(
                root,
                semantic_attempt.get("candidate_ref"),
                role="semantic_strategy_candidate",
            )
            semantic_candidate = read_data(semantic_path)
        except Exception as exc:
            return semantic_sha, None, [
                f"research_semantic_strategy_unreadable:{type(exc).__name__}"
            ]
        semantic_payload = (
            semantic_candidate.get("semantic_strategy", semantic_candidate)
            if isinstance(semantic_candidate, dict)
            else {}
        )
        units = (
            semantic_payload.get("research_units")
            if isinstance(semantic_payload, dict)
            else None
        )
        if not isinstance(units, list) or not units:
            return semantic_sha, None, ["semantic_strategy_research_units_missing"]
        unit_ids = {
            str(unit.get("unit_id"))
            for unit in units
            if isinstance(unit, dict) and str(unit.get("unit_id", "")).strip()
        }
        blockers = []
        if len(unit_ids) != len(units):
            blockers.append("semantic_strategy_research_units_invalid")
        return semantic_sha, unit_ids, blockers

    research_info = _latest_passed_candidate_info(root, (RESEARCH_EVIDENCE_STEP,))
    if research_info is not None:
        _, research_path = research_info
        try:
            research_payload = read_data(research_path)
        except Exception as exc:
            return None, None, [
                f"research_semantic_seed_unreadable:{type(exc).__name__}"
            ]
        research_plan = (
            research_payload.get("research_query_plan", {})
            if isinstance(research_payload, dict)
            else {}
        )
        semantic_seed = research_plan.get("semantic_strategy_sha256")
        if (
            isinstance(semantic_seed, str)
            and len(semantic_seed) == 64
            and all(character in "0123456789abcdef" for character in semantic_seed)
        ):
            return semantic_seed, None, []
        return None, None, ["research_semantic_seed_invalid"]

    route = read_data(root / "route-card.yaml")
    design_step = next(
        (
            step
            for step in route.get("steps", [])
            if step.get("id") == "design-semantic-strategy"
        ),
        {},
    )
    status = read_data(root / "status.yaml")
    compact_seed = status.get("route_plan_sha256")
    if (
        route.get("route_profile") == "compact"
        and design_step.get("status") == "not_applicable"
        and isinstance(compact_seed, str)
        and len(compact_seed) == 64
    ):
        return compact_seed, None, []
    return None, None, ["research_semantic_strategy_attempt_missing"]


def _value_is_substantive(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        return any(_value_is_substantive(item) for item in value.values())
    if isinstance(value, (list, tuple, set)):
        return any(_value_is_substantive(item) for item in value)
    return True


def _business_context_runtime_attestation(
    root: Path,
    candidate_path: Path,
) -> dict[str, Any]:
    blockers: list[str] = []
    binding_path = root / "inputs" / "project-pack-binding.json"
    if not binding_path.is_file():
        blockers.append("business_context_project_binding_missing")
        binding: dict[str, Any] = {}
    else:
        binding = read_data(binding_path)
    context_ref = binding.get("business_generation_context_ref")
    try:
        context_path = _safe_relative_file(
            root, context_ref, role="business_generation_context"
        )
        context = read_data(context_path)
    except Exception as exc:
        blockers.append(f"business_generation_context_unavailable:{type(exc).__name__}")
        context = {}
    try:
        candidate = read_data(candidate_path)
    except Exception as exc:
        blockers.append(f"task_business_contract_unreadable:{type(exc).__name__}")
        candidate = {}
    if candidate.get("schema_version") != 1 or candidate.get("artifact_type") != "task_business_contract":
        blockers.append("task_business_contract_identity_invalid")
    if candidate.get("business_generation_context_sha256") != context.get(
        "context_sha256"
    ):
        blockers.append("task_business_contract_context_binding_mismatch")
    source_fields = candidate.get("source_fields")
    included_fields = set(context.get("included_fields", []))
    if (
        not isinstance(source_fields, list)
        or len(source_fields) != len(set(source_fields))
        or not set(source_fields) <= included_fields
    ):
        blockers.append("task_business_contract_source_fields_invalid")
    facts = candidate.get("facts")
    if not isinstance(facts, dict) or any(
        not _value_is_substantive(value) for value in facts.values()
    ):
        blockers.append("task_business_contract_facts_invalid")
    elif bool(source_fields) != bool(facts):
        blockers.append("task_business_contract_source_fact_mismatch")
    claimed_hash = candidate.get("contract_sha256")
    unhashed = dict(candidate)
    unhashed.pop("contract_sha256", None)
    if claimed_hash != stable_hash(unhashed):
        blockers.append("task_business_contract_hash_mismatch")
    attestation = {
        "schema_version": 1,
        "artifact_type": "business_context_runtime_attestation",
        "candidate_sha256": sha256_file(candidate_path),
        "business_generation_context_sha256": context.get("context_sha256"),
        "source_fields": source_fields if isinstance(source_fields, list) else [],
        "status": "pass" if not blockers else "fail",
        "blockers": sorted(set(blockers)),
    }
    attestation["attestation_sha256"] = stable_hash(attestation)
    return attestation


def _research_evidence_runtime_attestation(
    root: Path,
    candidate_path: Path,
) -> dict[str, Any]:
    _, research_profile, profile_blockers = _resolved_content_policies(root)
    blockers = list(profile_blockers)
    semantic_sha, expected_unit_ids, semantic_blockers = (
        _semantic_strategy_runtime_binding(root)
    )
    blockers.extend(semantic_blockers)
    business_sha = _latest_passed_candidate_sha256(
        root, ("apply-business-context", "apply-standalone-context")
    )
    if business_sha is None:
        blockers.append("research_business_context_attempt_missing")
    request = read_data(root / "request.yaml")
    rating_required = request.get("family") == "rating"
    requested_rating = (
        _requested_rating_candidate_count(request) if rating_required else None
    )
    if requested_rating is not None and requested_rating.get("valid") is not True:
        blockers.append("requested_rating_candidate_count_invalid")
    expected_rating_count = (
        requested_rating.get("count")
        if requested_rating is not None and requested_rating.get("valid") is True
        else None
    )
    try:
        candidate = read_data(candidate_path)
    except Exception as exc:
        blockers.append(f"research_evidence_candidate_unreadable:{type(exc).__name__}")
        candidate = {}
    validation = validate_research_evidence_bundle(
        candidate,
        research_profile,
        expected_semantic_strategy_sha256=semantic_sha,
        expected_business_context_sha256=business_sha,
        expected_research_unit_ids=expected_unit_ids,
        rating_required=rating_required,
        expected_rating_candidate_count=expected_rating_count,
    )
    blockers.extend(validation.get("blockers", []))
    host_search_attestation = _host_web_search_runtime_attestation(
        root,
        candidate,
    )
    blockers.extend(
        f"host_web_search:{blocker}"
        for blocker in host_search_attestation.get("blockers", [])
    )
    attestation = {
        "schema_version": 1,
        "artifact_type": "research_evidence_runtime_attestation",
        "candidate_sha256": sha256_file(candidate_path),
        "semantic_strategy_sha256": semantic_sha,
        "business_context_sha256": business_sha,
        "expected_research_unit_ids": sorted(expected_unit_ids or set()),
        "plan_research_unit_ids": validation.get(
            "plan_research_unit_ids", []
        ),
        "handoff_research_unit_ids": validation.get(
            "handoff_research_unit_ids", []
        ),
        "missing_plan_research_unit_ids": validation.get(
            "missing_plan_research_unit_ids", []
        ),
        "unexpected_plan_research_unit_ids": validation.get(
            "unexpected_plan_research_unit_ids", []
        ),
        "writer_research_handoff_sha256": validation.get(
            "writer_research_handoff_sha256"
        ),
        "rating_required": rating_required,
        "requested_rating_candidate_count": expected_rating_count,
        "rating_research_status": validation.get("rating_research_status"),
        "rating_research_candidate_count": validation.get(
            "rating_research_candidate_count"
        ),
        "host_web_search_telemetry": host_search_attestation,
        "status": "pass" if not blockers else "fail",
        "blockers": sorted(set(blockers)),
    }
    attestation["attestation_sha256"] = stable_hash(attestation)
    return attestation


def _normalized_host_search_query(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = " ".join(value.split()).casefold()
    return normalized if normalized else None


def _host_web_search_runtime_attestation(
    root: Path,
    candidate: Any,
) -> dict[str, Any]:
    telemetry_path = root / "inputs" / CODEX_WEB_SEARCH_TELEMETRY_NAME
    codex_session = os.environ.get("CODEX_SESSION_ID")
    required = telemetry_path.is_file() or telemetry_path.is_symlink()
    blockers: list[str] = []
    if not required:
        attestation = {
            "schema_version": 1,
            "artifact_type": "host_web_search_runtime_attestation",
            "required": False,
            "telemetry_sha256": None,
            "expected_query_count": 0,
            "observed_query_count": 0,
            "status": "not_applicable",
            "blockers": [],
        }
        attestation["attestation_sha256"] = stable_hash(attestation)
        return attestation

    telemetry: dict[str, Any] = {}
    if telemetry_path.is_symlink() or not telemetry_path.is_file():
        blockers.append("telemetry_missing")
    else:
        try:
            loaded = read_data(telemetry_path)
            telemetry = loaded if isinstance(loaded, dict) else {}
        except Exception as exc:
            blockers.append(f"telemetry_unreadable:{type(exc).__name__}")
    if telemetry:
        if (
            telemetry.get("schema_version") != 1
            or telemetry.get("artifact_type")
            != "codex_host_web_search_telemetry"
        ):
            blockers.append("telemetry_identity_invalid")
        claimed_hash = telemetry.get("telemetry_sha256")
        unhashed = dict(telemetry)
        unhashed.pop("telemetry_sha256", None)
        if claimed_hash != stable_hash(unhashed):
            blockers.append("telemetry_hash_mismatch")
        if codex_session and telemetry.get("session_id") != codex_session:
            blockers.append("telemetry_session_mismatch")

    observed_queries: Counter[str] = Counter()
    query_result_urls: dict[str, set[str]] = {}
    events = telemetry.get("events") if isinstance(telemetry, dict) else None
    if not isinstance(events, list):
        events = []
        if telemetry:
            blockers.append("telemetry_events_required")
    for position, event in enumerate(events):
        if not isinstance(event, dict):
            blockers.append(f"telemetry_event_invalid:{position}")
            continue
        event_queries = {
            query
            for query in (
                _normalized_host_search_query(value)
                for value in event.get("queries", [])
            )
            if query is not None
        }
        for value in event.get("queries", []):
            query = _normalized_host_search_query(value)
            if query is not None:
                observed_queries[query] += 1
        result_urls = {
            str(result.get("url")).strip()
            for result in event.get("results", [])
            if isinstance(result, dict)
            and isinstance(result.get("url"), str)
            and str(result.get("url")).strip()
        }
        for query in event_queries:
            query_result_urls.setdefault(query, set()).update(result_urls)

    source_ledger = (
        candidate.get("source_ledger", [])
        if isinstance(candidate, dict)
        else []
    )
    source_urls = {
        str(source.get("source_id")): str(source.get("url")).strip()
        for source in source_ledger
        if isinstance(source, dict)
        and str(source.get("source_id", "")).strip()
        and isinstance(source.get("url"), str)
        and str(source.get("url")).strip()
    }
    plan = (
        candidate.get("research_query_plan", {})
        if isinstance(candidate, dict)
        else {}
    )
    expected_queries: Counter[str] = Counter()
    for unit in plan.get("research_units", []):
        if not isinstance(unit, dict):
            continue
        unit_id = str(unit.get("unit_id", "unknown"))
        for lane in unit.get("web_lanes", []):
            if not isinstance(lane, dict) or lane.get("status") != "executed":
                continue
            lane_id = str(lane.get("lane_id", "unknown"))
            query = _normalized_host_search_query(lane.get("query"))
            if query is None:
                continue
            expected_queries[query] += 1
            if observed_queries[query] < expected_queries[query]:
                blockers.append(f"query_not_observed:{unit_id}:{lane_id}")
            returned_urls = query_result_urls.get(query, set())
            for source_id in lane.get("source_ids", []):
                source_url = source_urls.get(str(source_id))
                if source_url and source_url not in returned_urls:
                    blockers.append(
                        "source_url_not_observed:"
                        f"{unit_id}:{lane_id}:{source_id}"
                    )

    attestation = {
        "schema_version": 1,
        "artifact_type": "host_web_search_runtime_attestation",
        "required": True,
        "telemetry_sha256": telemetry.get("telemetry_sha256"),
        "expected_query_count": sum(expected_queries.values()),
        "observed_query_count": sum(observed_queries.values()),
        "status": "pass" if not blockers else "fail",
        "blockers": sorted(set(blockers)),
    }
    attestation["attestation_sha256"] = stable_hash(attestation)
    return attestation


def _issue_automatic_execution_identity(
    root: Path,
    role: str,
    *,
    label: str,
) -> dict[str, Any]:
    ledger_path = root / "inputs" / "execution-identities.json"
    ledger = read_data(ledger_path)
    ledger, receipt = issue_execution_identity(ledger, role, label=label)
    write_json(ledger_path, ledger)
    return receipt


def _unchanged_research_recheck(
    attempts: list[dict[str, Any]],
    candidate_sha256: str,
    *,
    host_telemetry_sha256: str | None = None,
) -> dict[str, Any] | None:
    if (
        not attempts
        or attempts[-1].get("candidate_sha256") != candidate_sha256
        or attempts[-1].get("decision", {}).get("status")
        != "repair_required"
    ):
        return None
    previous_checker = (
        attempts[-1].get("checker", {})
        if isinstance(attempts[-1].get("checker"), dict)
        else {}
    )
    previous_research_attestation = previous_checker.get(
        "research_evidence_runtime_attestation", {}
    )
    previous_host_attestation = (
        previous_research_attestation.get("host_web_search_telemetry", {})
        if isinstance(previous_research_attestation, dict)
        else {}
    )
    previous_telemetry_sha256 = (
        previous_host_attestation.get("telemetry_sha256")
        if isinstance(previous_host_attestation, dict)
        else None
    )
    if previous_telemetry_sha256 != host_telemetry_sha256:
        return None
    unresolved = sorted({
        str(value)
        for value in previous_checker.get("unresolved_blockers", [])
        if str(value).strip()
    })
    host_search_repair = any("host_web_search:" in value for value in unresolved)
    required_action = (
        "execute_missing_host_web_searches_then_finalize"
        if host_search_repair
        else "modify_research_draft_then_finalize"
    )
    note = (
        "The sealed research candidate and captured host WebSearch telemetry "
        "are unchanged from the latest rejected attempt, so no retry was "
        "counted. Execute every missing exact web query reported in the "
        "blockers, inspect a returned source, then run research-finalize again."
        if host_search_repair
        else (
            "The sealed research candidate is byte-identical to the latest "
            "rejected attempt and was not counted. Modify the research draft "
            "to resolve every listed research blocker, then run research-"
            "finalize again. New execution identities do not make unchanged "
            "evidence a new attempt."
        )
    )
    return {
        "status": "recheck_only",
        "step_id": RESEARCH_EVIDENCE_STEP,
        "execution_count": len(attempts),
        "candidate_sha256": candidate_sha256,
        "blocker_codes": unresolved,
        "unresolved_blockers": unresolved,
        "host_web_search_telemetry_sha256": host_telemetry_sha256,
        "required_action": required_action,
        "note": note,
    }


def finalize_research_step(
    run_root: str | Path,
    draft_path: str | Path,
    output_path: str | Path,
    *,
    agent_verdict: str,
) -> dict[str, Any]:
    """Seal and record one research attempt without model-authored lineage."""

    if agent_verdict not in {"pass", "fail", "blocked"}:
        raise ValueError("research_agent_verdict_invalid")
    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != RESEARCH_EVIDENCE_STEP:
        raise ValueError("research_finalize_requires_current_research_step")
    draft = Path(draft_path).resolve()
    output = Path(output_path).resolve()
    workspace_root = root.parent.parent
    if (
        workspace_root not in draft.parents
        or _path_contains_symlink(draft, workspace_root)
    ):
        raise ValueError("research_draft_outside_workspace")
    if root not in output.parents or _path_contains_symlink(output, root):
        raise ValueError("research_output_outside_run_pack")
    if not draft.is_file():
        raise FileNotFoundError(draft)

    _, research_profile, profile_blockers = _resolved_content_policies(root)
    semantic_sha, _, semantic_blockers = _semantic_strategy_runtime_binding(root)
    business_sha = _latest_passed_candidate_sha256(
        root, ("apply-business-context", "apply-standalone-context")
    )
    blockers = list(profile_blockers) + list(semantic_blockers)
    if semantic_sha is None:
        blockers.append("research_semantic_strategy_binding_missing")
    if business_sha is None:
        blockers.append("research_business_context_binding_missing")
    request = read_data(root / "request.yaml")
    rating_required = request.get("family") == "rating"
    requested_rating = (
        _requested_rating_candidate_count(request) if rating_required else None
    )
    if requested_rating is not None and requested_rating.get("valid") is not True:
        blockers.append("requested_rating_candidate_count_invalid")
    expected_rating_count = (
        requested_rating.get("count")
        if requested_rating is not None and requested_rating.get("valid") is True
        else None
    )
    if blockers:
        raise ValueError("research_finalize_context_blocked:" + ",".join(blockers))

    sealed = seal_research_evidence_bundle(
        read_data(draft),
        research_profile,
        semantic_strategy_sha256=semantic_sha,
        business_context_sha256=business_sha,
        context_scope=str(status.get("resolved_context_scope")),
        context_binding_sha256=status.get("context_binding_sha256"),
        expected_rating_candidate_count=expected_rating_count,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, sealed)
    candidate_sha256 = sha256_file(output)
    attempts = load_attempts(root, RESEARCH_EVIDENCE_STEP)
    research_preflight = _research_evidence_runtime_attestation(root, output)
    preflight_blockers = sorted({
        str(value)
        for value in research_preflight.get("blockers", [])
        if str(value).strip()
    })
    if preflight_blockers:
        host_search_repair = any(
            blocker.startswith("host_web_search:")
            for blocker in preflight_blockers
        )
        unresolved = [
            f"research_evidence:{blocker}"
            for blocker in preflight_blockers
        ]
        attempt = {
            "status": "recheck_only",
            "step_id": RESEARCH_EVIDENCE_STEP,
            "execution_count": len(attempts),
            "candidate_sha256": candidate_sha256,
            "blocker_codes": unresolved,
            "unresolved_blockers": unresolved,
            "required_action": (
                "execute_missing_host_web_searches_then_finalize"
                if host_search_repair
                else "modify_research_draft_then_finalize"
            ),
            "note": (
                "The sealed research candidate failed deterministic preflight, "
                "so no candidate execution was counted. Execute every missing "
                "exact host WebSearch reported in the blockers, inspect the "
                "returned sources, then rerun research-finalize with the "
                "repaired draft."
                if host_search_repair
                else (
                    "The sealed research candidate failed deterministic "
                    "preflight, so no candidate execution was counted. Repair "
                    "every listed structural, coverage, source-ledger, handoff, "
                    "and rating-research blocker before rerunning research-"
                    "finalize."
                )
            ),
        }
        return {
            "schema_version": 1,
            "artifact_type": "research_finalize_result",
            "sealed_candidate": str(output),
            "sealed_candidate_sha256": candidate_sha256,
            "attempt": attempt,
            "next_action": next_action(root),
        }
    host_attestation = research_preflight.get(
        "host_web_search_telemetry", {}
    )
    host_telemetry_sha256 = (
        host_attestation.get("telemetry_sha256")
        if isinstance(host_attestation, dict)
        else None
    )
    attempt = _unchanged_research_recheck(
        attempts,
        candidate_sha256,
        host_telemetry_sha256=host_telemetry_sha256,
    )
    if attempt is not None:
        return {
            "schema_version": 1,
            "artifact_type": "research_finalize_result",
            "sealed_candidate": str(output),
            "sealed_candidate_sha256": candidate_sha256,
            "attempt": attempt,
            "next_action": next_action(root),
        }
    producer = _issue_automatic_execution_identity(
        root, "producer", label="research-finalize:producer"
    )
    checker = _issue_automatic_execution_identity(
        root, "checker", label="research-finalize:checker"
    )
    attempt = record_step_attempt(
        root,
        RESEARCH_EVIDENCE_STEP,
        producer["execution_id"],
        output,
        {
            "checker_run_id": checker["execution_id"],
            "candidate_sha256": candidate_sha256,
            "agent_verdict": agent_verdict,
            "independent": True,
            "deterministic_verdict": "pass",
            "unresolved_blockers": [],
            "runtime_sealed": True,
        },
        producer_identity_token=producer["token"],
        checker_identity_token=checker["token"],
    )
    return {
        "schema_version": 1,
        "artifact_type": "research_finalize_result",
        "sealed_candidate": str(output),
        "sealed_candidate_sha256": candidate_sha256,
        "attempt": attempt,
        "next_action": next_action(root),
    }


def _writer_preparation_path(root: Path, execution_number: int) -> Path:
    return (
        root
        / "steps"
        / WRITE_CONTENT_STEP
        / "working"
        / f"writer-preparation-{execution_number}.json"
    )


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str):
        compact = re.sub(r"\s+", "", value)
        if compact.isdigit():
            parsed = int(compact)
            return parsed if parsed > 0 else None
    return None


def _request_text_leaves(value: Any, path: str) -> list[tuple[str, str]]:
    leaves: list[tuple[str, str]] = []
    if isinstance(value, str) and value.strip():
        leaves.append((path, value.strip()))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            leaves.extend(_request_text_leaves(item, f"{path}[{index}]"))
    elif isinstance(value, dict):
        for key, item in value.items():
            leaves.extend(_request_text_leaves(item, f"{path}.{key}"))
    return leaves


def _requested_rating_candidate_count(
    request: dict[str, Any],
) -> dict[str, Any] | None:
    if "rating_candidate_count" in request:
        raw = request.get("rating_candidate_count")
        count = _positive_int(raw)
        return {
            "count": count if count is not None and 2 <= count <= 100 else None,
            "source": "request.rating_candidate_count",
            "raw": raw,
            "extraction": "structured_field",
            "valid": count is not None and 2 <= count <= 100,
        }

    text_leaves = []
    for field in ("constraints", "topic"):
        if field in request:
            text_leaves.extend(
                _request_text_leaves(request[field], f"request.{field}")
            )
    for source, raw in text_leaves:
        for extraction, pattern in (
            ("top_number", RATING_COUNT_TOP_RE),
            ("digit_before_candidate_noun", RATING_COUNT_DIGIT_RE),
        ):
            match = pattern.search(raw)
            if match:
                count = int(match.group(1))
                if 2 <= count <= 100:
                    return {
                        "count": count,
                        "source": source,
                        "raw": raw,
                        "extraction": extraction,
                        "valid": True,
                    }
        word_match = RATING_COUNT_WORD_RE.search(raw)
        if word_match:
            count = RATING_COUNT_WORDS[word_match.group(1).casefold()]
            return {
                "count": count,
                "source": source,
                "raw": raw,
                "extraction": "number_word_before_candidate_noun",
                "valid": True,
            }
    return None


def _rating_objective_runtime_attestation(
    root: Path,
    candidate_path: Path,
) -> dict[str, Any]:
    blockers: list[str] = []
    request_path = root / "request.yaml"
    request = read_data(request_path)
    requested = _requested_rating_candidate_count(request)
    if requested is not None and requested.get("valid") is not True:
        blockers.append("requested_rating_candidate_count_invalid")

    try:
        calculation = read_data(candidate_path)
    except Exception as exc:
        calculation = {}
        blockers.append(f"rating_calculation_unreadable:{type(exc).__name__}")
    if not isinstance(calculation, dict):
        calculation = {}
        blockers.append("rating_calculation_object_required")
    if calculation.get("schema_version") != 2:
        blockers.append("rating_calculation_schema_version_invalid")
    if calculation.get("artifact_type") != "rating_calculation":
        blockers.append("rating_calculation_artifact_type_invalid")

    claimed_hash = calculation.get("calculation_sha256")
    unhashed = dict(calculation)
    unhashed.pop("calculation_sha256", None)
    if not isinstance(claimed_hash, str) or claimed_hash != stable_hash(unhashed):
        blockers.append("rating_calculation_hash_mismatch")
    if calculation.get("status") != "pass":
        blockers.append("rating_calculation_status_not_pass")
    if calculation.get("blockers") != []:
        blockers.append("rating_calculation_blockers_present")

    count_fields: dict[str, int | None] = {}
    for field in ("candidate_universe_count", "eligible_count", "excluded_count"):
        value = calculation.get(field)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            blockers.append(f"rating_{field}_invalid")
            count_fields[field] = None
        else:
            count_fields[field] = value
    actual = count_fields["candidate_universe_count"]
    eligible = count_fields["eligible_count"]
    excluded = count_fields["excluded_count"]
    if (
        actual is not None
        and eligible is not None
        and excluded is not None
        and eligible + excluded != actual
    ):
        blockers.append("rating_candidate_universe_partition_mismatch")
    ranking = calculation.get("ranking")
    ranking_count = len(ranking) if isinstance(ranking, list) else None
    if ranking_count is None:
        blockers.append("rating_ranking_invalid")
    elif eligible is not None and ranking_count != eligible:
        blockers.append("rating_ranking_eligible_count_mismatch")

    expected = requested.get("count") if requested is not None else None
    if isinstance(expected, int) and actual is not None and actual != expected:
        blockers.append(
            "requested_rating_candidate_count_mismatch:"
            f"expected={expected}:actual={actual}"
        )
    attestation = {
        "schema_version": 1,
        "artifact_type": "rating_objective_runtime_attestation",
        "generated_by": "super_uk_content.run_pack.record_step_attempt",
        "request_sha256": sha256_file(request_path),
        "candidate_sha256": sha256_file(candidate_path),
        "requested_candidate_count": expected,
        "requested_candidate_count_evidence": requested,
        "actual_candidate_universe_count": actual,
        "eligible_count": eligible,
        "excluded_count": excluded,
        "ranking_count": ranking_count,
        "status": "pass" if not blockers else "fail",
        "blockers": sorted(set(blockers)),
    }
    attestation["attestation_sha256"] = stable_hash(attestation)
    return attestation


def _explicit_word_count_constraints(root: Path) -> dict[str, Any] | None:
    request = read_data(root / "request.yaml")
    constraints = request.get("constraints", {})
    raw = constraints.get("word_count") if isinstance(constraints, dict) else None
    source = "request.constraints.word_count"
    if raw is None:
        for field in ("content_shape", "editorial_instructions"):
            value = request.get(field)
            values = value if isinstance(value, list) else [value]
            for item in values:
                if not isinstance(item, str):
                    continue
                match = WORD_COUNT_LABELED_RANGE_RE.search(item)
                if match:
                    raw = match.group(0)
                    source = f"request.{field}"
                    break
            if raw is not None:
                break
    minimum: int | None = None
    maximum: int | None = None
    if isinstance(raw, dict):
        minimum = _positive_int(raw.get("min_words") or raw.get("minimum") or raw.get("min"))
        maximum = _positive_int(raw.get("max_words") or raw.get("maximum") or raw.get("max"))
    elif isinstance(raw, int) and not isinstance(raw, bool):
        minimum = maximum = _positive_int(raw)
    elif isinstance(raw, str):
        match = WORD_COUNT_RANGE_RE.search(raw)
        if match:
            minimum = _positive_int(match.group(1))
            maximum = _positive_int(match.group(2))
        else:
            minimum_match = WORD_COUNT_MIN_RE.search(raw)
            maximum_match = WORD_COUNT_MAX_RE.search(raw)
            minimum = (
                _positive_int(minimum_match.group(1)) if minimum_match else None
            )
            maximum = (
                _positive_int(maximum_match.group(1)) if maximum_match else None
            )
    if minimum is None and maximum is None:
        return None
    if minimum is not None and maximum is not None and minimum > maximum:
        raise ValueError("request_word_count_range_invalid")
    result = {
        "source": source,
        "raw": raw,
        "min_words": minimum,
        "max_words": maximum,
    }
    if minimum is not None:
        target = (minimum * 105 + 99) // 100
        if maximum is not None:
            target = min(target, maximum)
        result["draft_target_min_words"] = target
        result["draft_margin_policy"] = "five_percent_when_range_allows"
    if request.get("operation") == "series":
        result["applies_to"] = "each_series_member"
    return result


def _normalized_series_heading(value: Any) -> str:
    return " ".join(str(value or "").casefold().split())


def _series_portfolio_sections(
    root: Path,
    text: str,
) -> tuple[dict[str, str], list[str]]:
    """Bind one portfolio Markdown document to exact Series Pack item titles."""

    series_info = _latest_passed_candidate_info(root, ("plan-content-series",))
    if series_info is None:
        return {}, ["series_objective_pack_missing"]
    _, series_path = series_info
    series_pack = read_data(series_path)
    items = series_pack.get("items") if isinstance(series_pack, dict) else None
    if not isinstance(items, list) or not items:
        return {}, ["series_objective_items_missing"]

    expected: dict[str, str] = {}
    expected_titles: dict[str, str] = {}
    blockers: list[str] = []
    for row in items:
        if not isinstance(row, dict):
            blockers.append("series_objective_item_invalid")
            continue
        item_id = str(row.get("id") or "").strip()
        title = str(row.get("title") or "").strip()
        normalized = _normalized_series_heading(title)
        if not item_id or not normalized:
            blockers.append("series_objective_item_identity_missing")
            continue
        if normalized in expected:
            blockers.append(f"series_objective_title_duplicate:{item_id}")
            continue
        expected[normalized] = item_id
        expected_titles[item_id] = title

    headings = list(re.finditer(r"(?m)^# (?!#)([^\n]+?)\s*$", text))
    if not headings:
        blockers.append("series_objective_h1_sections_missing")
        return {}, sorted(set(blockers))
    if text[: headings[0].start()].strip():
        blockers.append("series_objective_content_before_first_h1")

    sections: dict[str, str] = {}
    for index, match in enumerate(headings):
        heading = match.group(1).strip().rstrip("#").strip()
        item_id = expected.get(_normalized_series_heading(heading))
        if item_id is None:
            blockers.append(f"series_objective_unexpected_h1:{heading}")
            continue
        if item_id in sections:
            blockers.append(f"series_objective_duplicate_member:{item_id}")
            continue
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        sections[item_id] = text[match.start():end].strip() + "\n"

    for item_id in expected_titles:
        if item_id not in sections:
            blockers.append(f"series_objective_member_missing:{item_id}")
    return sections, sorted(set(blockers))


def _candidate_objective_report(root: Path, candidate: Path) -> dict[str, Any]:
    constraints = _explicit_word_count_constraints(root)
    request = read_data(root / "request.yaml")
    language = str(request.get("language") or "ru")
    text = candidate.read_bytes().decode("utf-8")
    completion = build_tz_completion_report(
        text,
        language=language,
    )
    actual_words = int(completion.get("actual_volume", {}).get("word_count", 0))
    blockers: list[str] = []
    member_reports: list[dict[str, Any]] = []
    if request.get("operation") == "series":
        sections, section_blockers = _series_portfolio_sections(root, text)
        blockers.extend(section_blockers)
        minimum = constraints.get("min_words") if constraints is not None else None
        maximum = constraints.get("max_words") if constraints is not None else None
        for item_id, section in sections.items():
            member_completion = build_tz_completion_report(
                section,
                language=language,
            )
            member_words = int(
                member_completion.get("actual_volume", {}).get("word_count", 0)
            )
            member_blockers: list[str] = []
            if isinstance(minimum, int) and member_words < minimum:
                member_blockers.append("word_count_below_minimum")
                blockers.append(
                    f"series_member_word_count_below_minimum:{item_id}:"
                    f"actual={member_words}:minimum={minimum}"
                )
            if isinstance(maximum, int) and member_words > maximum:
                member_blockers.append("word_count_above_maximum")
                blockers.append(
                    f"series_member_word_count_above_maximum:{item_id}:"
                    f"actual={member_words}:maximum={maximum}"
                )
            member_reports.append({
                "item_id": item_id,
                "actual_words": member_words,
                "status": "pass" if not member_blockers else "fail",
                "blockers": member_blockers,
            })
    elif constraints is not None:
        minimum = constraints.get("min_words")
        maximum = constraints.get("max_words")
        if isinstance(minimum, int) and actual_words < minimum:
            blockers.append("word_count_below_minimum")
        if isinstance(maximum, int) and actual_words > maximum:
            blockers.append("word_count_above_maximum")
    report = {
        "schema_version": 1,
        "artifact_type": "runtime_candidate_objective_report",
        "candidate_sha256": sha256_file(candidate),
        "word_count_method": "tz_completion_visible_text_including_examples_v2",
        "actual_words": actual_words,
        "constraints": constraints,
        "constraint_scope": (
            "each_series_member"
            if request.get("operation") == "series"
            else "whole_material"
        ),
        "series_members": member_reports,
        "status": "pass" if not blockers else "fail",
        "blockers": sorted(set(blockers)),
    }
    report["report_sha256"] = stable_hash(report)
    return report


def _raise_objective_failure(prefix: str, report: dict[str, Any]) -> None:
    if report.get("status") == "pass":
        return
    constraints = report.get("constraints") or {}
    details = (
        f"actual={report.get('actual_words')}:"
        f"min={constraints.get('min_words')}:"
        f"max={constraints.get('max_words')}"
    )
    raise ValueError(
        prefix
        + ":"
        + ",".join(str(value) for value in report.get("blockers", []))
        + ":"
        + details
    )


_WRITER_SEMANTIC_REQUIREMENT_FIELDS = (
    "item_id",
    "text",
    "item_type",
    "aspect_id",
    "target_blocks",
    "planned_action",
    "natural_use_rule",
    "semantic_concept",
    "semantic_role",
    "copywriting_scope",
    "optimization_tier",
    "coverage_target_ratio",
    "density_target_ratio",
    "recommended_occurrences",
    "delta",
    "importance",
)


def _compact_writer_semantic_requirement(
    row: Any,
    natural_rule_ids: dict[str, str] | None = None,
) -> dict[str, Any]:
    if not isinstance(row, dict):
        return {}
    compact = {
        field: row[field]
        for field in _WRITER_SEMANTIC_REQUIREMENT_FIELDS
        if field in row and row[field] is not None
    }
    rule = compact.get("natural_use_rule")
    if isinstance(rule, str) and rule and natural_rule_ids is not None:
        rule_id = natural_rule_ids.setdefault(
            rule,
            f"natural-rule-{len(natural_rule_ids) + 1:02d}",
        )
        compact.pop("natural_use_rule", None)
        compact["natural_use_rule_ref"] = rule_id
    return compact


def _compact_writer_query(row: Any) -> dict[str, Any]:
    if not isinstance(row, dict):
        return {}
    source_ids = [
        str(value)
        for value in row.get("source_item_ids", [])
        if isinstance(value, str) and value
    ]
    compact = {
        field: row[field]
        for field in ("query_id", "text", "intent")
        if field in row and row[field] not in (None, "")
    }
    if source_ids:
        compact["source_item_count"] = len(source_ids)
        compact["source_item_ids_sha256"] = stable_hash(sorted(source_ids))
    return compact


def _compact_writer_aspect(row: Any) -> dict[str, Any]:
    if not isinstance(row, dict):
        return {}
    source_ids = [
        str(value)
        for value in row.get("source_item_ids", [])
        if isinstance(value, str) and value
    ]
    compact = {
        field: row[field]
        for field in (
            "aspect_id",
            "name",
            "reader_job",
            "main_claim",
            "new_information",
            "research_question",
        )
        if field in row and row[field] not in (None, "")
    }
    if source_ids:
        compact["source_item_count"] = len(source_ids)
        compact["source_item_ids_sha256"] = stable_hash(sorted(source_ids))
    return compact


def _factor_writer_requirement_rows(
    phrases: list[dict[str, Any]],
    zonal_lemmas: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, str]]]:
    """Intern repeated defaults and target block labels for model context."""

    block_refs: dict[str, str] = {}
    for rows in (phrases, zonal_lemmas):
        for row in rows:
            text = str(row.get("text") or "").strip()
            concept = str(row.get("semantic_concept") or "").strip()
            if concept and " ".join(concept.casefold().split()) == " ".join(
                text.casefold().split()
            ):
                row.pop("semantic_concept", None)
            target_blocks = row.pop("target_blocks", [])
            if isinstance(target_blocks, list) and target_blocks:
                row["target_block_refs"] = [
                    block_refs.setdefault(
                        str(value),
                        f"block-{len(block_refs) + 1:02d}",
                    )
                    for value in target_blocks
                    if str(value).strip()
                ]

    defaults: dict[str, dict[str, Any]] = {}
    for name, rows in (("phrases", phrases), ("zonal_lemmas", zonal_lemmas)):
        row_defaults: dict[str, Any] = {}
        for field in (
            "item_type",
            "planned_action",
            "copywriting_scope",
            "semantic_role",
            "natural_use_rule_ref",
        ):
            values = [row.get(field) for row in rows]
            if rows and values[0] is not None and all(
                value == values[0] for value in values
            ):
                row_defaults[field] = values[0]
                for row in rows:
                    row.pop(field, None)
        if row_defaults:
            defaults[name] = row_defaults
    registry = [
        {"block_ref": block_ref, "title": title}
        for title, block_ref in block_refs.items()
    ]
    return defaults, registry


def _build_writer_semantic_projection(
    pack: dict[str, Any],
    full_pack_sha256: str,
) -> dict[str, Any]:
    """Return the model-facing subset while the runtime retains the full pack."""

    directives_by_parent: dict[str, list[dict[str, Any]]] = {}
    natural_rule_ids: dict[str, str] = {}
    unparented_directives: list[dict[str, Any]] = []
    for directive in pack.get("zone_directives", []):
        if not isinstance(directive, dict):
            continue
        compact = {
            field: directive[field]
            for field in (
                "item_id",
                "text",
                "zone",
                "delta",
                "planned_action",
                "copywriting_scope",
            )
            if field in directive and directive[field] is not None
        }
        parent_id = str(directive.get("parent_item_id") or "").strip()
        if parent_id:
            directives_by_parent.setdefault(parent_id, []).append(compact)
        else:
            unparented_directives.append(compact)

    zonal_lemmas: list[dict[str, Any]] = []
    for row in pack.get("zonal_lemmas", []):
        compact = _compact_writer_semantic_requirement(row, natural_rule_ids)
        if not compact:
            continue
        zones = directives_by_parent.pop(str(compact.get("item_id", "")), [])
        if zones:
            compact["zone_requirements"] = zones
        zonal_lemmas.append(compact)
    for rows in directives_by_parent.values():
        unparented_directives.extend(rows)

    phrases = [
        compact
        for compact in (
            _compact_writer_semantic_requirement(row, natural_rule_ids)
            for row in pack.get("phrases", [])
        )
        if compact
    ]
    strategy_exclusions = pack.get("strategy_exclusions", [])
    excluded_ids = sorted(
        str(row.get("item_id"))
        for row in strategy_exclusions
        if isinstance(row, dict) and str(row.get("item_id") or "").strip()
    )
    compact_queries = [
        compact
        for compact in (_compact_writer_query(row) for row in pack.get("queries", []))
        if compact
    ]
    compact_aspects = [
        compact
        for compact in (_compact_writer_aspect(row) for row in pack.get("aspects", []))
        if compact
    ]
    natural_rules = [
        {"rule_id": rule_id, "instruction": instruction}
        for instruction, rule_id in natural_rule_ids.items()
    ]
    requirement_defaults, target_block_registry = (
        _factor_writer_requirement_rows(phrases, zonal_lemmas)
    )
    projection: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "writer_semantic_projection",
        "status": "ready",
        "source_writer_ready_semantic_pack_sha256": full_pack_sha256,
        "instruction": (
            "Use only the listed phrases, zonal lemmas, zone requirements and "
            "volume guidance as writing obligations. Resolve natural_use_rule_ref "
            "through natural_use_rules, apply requirement_defaults to each row, "
            "and resolve target_block_refs through target_block_registry. The "
            "omitted full inventory and source ID "
            "lists are planning or exclusion provenance retained by the runtime."
        ),
        "projection_policy": {
            "full_pack_is_immutable_sidecar": True,
            "source_item_id_arrays_are_hash_summarized": True,
            "repeated_natural_use_rules_are_interned": True,
            "raw_tz_and_exclusion_inventory_forbidden": True,
        },
        "task_context": pack.get("task_context", {}),
        "semantic_strategy": pack.get("semantic_strategy", {}),
        "delivery_semantic_budget": pack.get("delivery_semantic_budget", {}),
        "phrase_realization_policy": pack.get("phrase_realization_policy", {}),
        "zonal_lemma_realization_policy": pack.get(
            "zonal_lemma_realization_policy", {}
        ),
        "semantic_sequence": pack.get("semantic_sequence", []),
        "queries": compact_queries,
        "aspects": compact_aspects,
        "sibling_exclusions": pack.get("sibling_exclusions", []),
        "natural_use_rules": natural_rules,
        "requirement_defaults": requirement_defaults,
        "target_block_registry": target_block_registry,
        "phrases": phrases,
        "zonal_lemmas": zonal_lemmas,
        "unparented_zone_directives": unparented_directives,
        "volume_guidance": pack.get("volume_guidance", []),
        "source_inventory_summary": {
            "reviewed_item_count": pack.get("reviewed_item_count", 0),
            "keep_item_count": pack.get("keep_item_count", 0),
            "rejected_item_count": pack.get("rejected_item_count", 0),
            "writer_phrase_count": len(phrases),
            "writer_zonal_lemma_count": len(zonal_lemmas),
            "writer_zone_directive_count": sum(
                len(row.get("zone_requirements", [])) for row in zonal_lemmas
            )
            + len(unparented_directives),
            "excluded_item_count": len(excluded_ids),
            "excluded_item_ids_sha256": stable_hash(excluded_ids),
        },
    }
    projection["projection_sha256"] = stable_hash(projection)
    return projection


def _materialize_writer_semantic_projection(
    root: Path,
    semantic_path: Path,
    semantic_hash: str,
) -> tuple[Path, str]:
    pack = read_data(semantic_path)
    if pack.get("artifact_type") != "writer_ready_semantic_pack":
        return semantic_path, sha256_file(semantic_path)
    projection = _build_writer_semantic_projection(pack, semantic_hash)
    projection_path = root / "work" / "writer-semantic-projection.json"
    write_json(projection_path, projection)
    return projection_path, sha256_file(projection_path)


def _semantic_term_lock_path(root: Path) -> Path:
    return root / "inputs" / "semantic-term-lock.json"


def _term_lock_transition_for_candidate(
    root: Path,
    manifest: dict[str, Any],
    candidate_text: str,
    report_path: Path,
) -> dict[str, Any]:
    """Reuse a hash-bound deterministic scan instead of repeating morphology."""

    manifest_sha256 = str(manifest.get("manifest_sha256") or "")
    candidate_sha256 = sha256_bytes(candidate_text.encode("utf-8"))
    report_dir = root / "checks" / "semantic-term-lock"
    if report_dir.is_dir():
        for cached_path in sorted(report_dir.glob("*.json"), reverse=True):
            if cached_path == report_path:
                continue
            try:
                cached = read_data(cached_path)
            except Exception:
                continue
            if not isinstance(cached, dict):
                continue
            unhashed = dict(cached)
            claimed_hash = unhashed.pop("transition_sha256", None)
            if (
                cached.get("artifact_type") == "semantic_term_lock_transition"
                and cached.get("status") == "pass"
                and cached.get("baseline_manifest_sha256") == manifest_sha256
                and cached.get("candidate_content_sha256") == candidate_sha256
                and claimed_hash == stable_hash(unhashed)
            ):
                reused = dict(cached)
                reused["deterministic_rescan_reused"] = True
                reused["reused_from"] = cached_path.relative_to(root).as_posix()
                reused.pop("transition_sha256", None)
                reused["transition_sha256"] = stable_hash(reused)
                write_json(report_path, reused)
                return reused

    transition = validate_term_lock_transition(manifest, candidate_text)
    transition["deterministic_rescan_reused"] = False
    transition.pop("transition_sha256", None)
    transition["transition_sha256"] = stable_hash(transition)
    write_json(report_path, transition)
    return transition


def _semantic_term_lock_requirements(root: Path) -> list[dict[str, Any]]:
    semantic_info = _latest_passed_candidate_info(
        root,
        (SEMANTIC_STRATEGY_STEP,),
    )
    if semantic_info is None:
        return []
    semantic_pack = read_data(semantic_info[1])
    if semantic_pack.get("artifact_type") != "writer_ready_semantic_pack":
        return []
    return writer_pack_coverage_requirements(semantic_pack)


def _validate_semantic_term_lock_candidate(
    root: Path,
    step_id: str,
    candidate: Path,
    execution_number: int,
) -> dict[str, Any] | None:
    term_lock_path = _semantic_term_lock_path(root)
    if not term_lock_path.is_file():
        return None
    report_path = (
        root
        / "checks"
        / "semantic-term-lock"
        / f"{step_id}-{execution_number}.json"
    )
    transition = _term_lock_transition_for_candidate(
        root,
        read_data(term_lock_path),
        candidate.read_text(encoding="utf-8-sig"),
        report_path,
    )
    if transition.get("status") != "pass":
        raise ValueError(
            f"{step_id}_semantic_term_lock_violation:"
            + ",".join(transition.get("lost_item_ids", []))
        )
    return transition


def _term_lock_promotion_applies(root: Path, step_id: str) -> bool:
    return step_id in {EDIT_CONTENT_STEP, SEMANTIC_OUTPUT_STEP}


def _promote_accepted_content_term_lock(
    root: Path,
    step_id: str,
    candidate: Path,
    validated_transition: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if not _term_lock_promotion_applies(root, step_id):
        return None
    term_lock_path = _semantic_term_lock_path(root)
    previous = read_data(term_lock_path) if term_lock_path.is_file() else None
    requirements = _semantic_term_lock_requirements(root)
    if previous is None and not requirements:
        return None
    request = read_data(root / "request.yaml")
    accepted_semantic_rows: list[dict[str, Any]] = []
    if step_id == SEMANTIC_OUTPUT_STEP:
        candidate_sha256 = sha256_file(candidate)
        reports = sorted(
            (root / "steps" / SEMANTIC_OUTPUT_STEP / "working").glob(
                "tz-completion-report-*.json"
            )
        )
        for report_path in reversed(reports):
            report = read_data(report_path)
            if report.get("final_content_sha256") == candidate_sha256:
                accepted_semantic_rows = [
                    row for row in report.get("items", [])
                    if isinstance(row, dict)
                ]
                break
    promoted = promote_term_lock_manifest(
        candidate.read_text(encoding="utf-8-sig"),
        requirements,
        previous,
        str(request.get("language") or "ru"),
        promoted_after_step_id=step_id,
        previous_transition=validated_transition,
        accepted_semantic_rows=accepted_semantic_rows,
    )
    if previous is None and promoted.get("lock_count") == 0:
        return None

    previous_ids = {
        str(row.get("item_id") or "")
        for row in (previous or {}).get("locks", [])
        if isinstance(row, dict)
    }
    promoted_ids = {
        str(row.get("item_id") or "")
        for row in promoted.get("locks", [])
        if isinstance(row, dict)
    }
    revision = int(promoted["lock_revision"])
    history_path = (
        root
        / "checks"
        / "semantic-term-lock"
        / "manifests"
        / f"lock-revision-{revision:04d}.json"
    )
    if history_path.is_file():
        existing = validate_term_lock_manifest(read_data(history_path))
        if existing.get("manifest_sha256") != promoted.get("manifest_sha256"):
            raise ValueError("semantic_term_lock_history_collision")
    else:
        write_json(history_path, promoted)
    write_json(term_lock_path, promoted)
    receipt = {
        "schema_version": 1,
        "artifact_type": "semantic_term_lock_promotion_receipt",
        "promoted_after_step_id": step_id,
        "lock_revision": revision,
        "lock_count": promoted["lock_count"],
        "added_item_ids": sorted(promoted_ids - previous_ids),
        "manifest_ref": term_lock_path.relative_to(root).as_posix(),
        "manifest_sha256": promoted["manifest_sha256"],
        "history_ref": history_path.relative_to(root).as_posix(),
    }
    receipt["promotion_sha256"] = stable_hash(receipt)
    return receipt


def _writer_required_inputs(root: Path) -> tuple[dict[str, str], dict[str, str]]:
    required: dict[str, tuple[str, ...]] = {
        "content_blueprint": (BLUEPRINT_STEP,),
        "task_business_context": (
            APPLY_BUSINESS_CONTEXT_STEP,
            "apply-standalone-context",
        ),
        "research_evidence": (RESEARCH_EVIDENCE_STEP,),
        "writer_policy_bundle": (WRITER_POLICY_STEP,),
    }
    input_paths: dict[str, str] = {}
    input_hashes: dict[str, str] = {}
    for name, step_ids in required.items():
        info = _latest_passed_candidate_info(root, step_ids)
        if info is None:
            raise ValueError(f"writer_required_input_missing:{name}")
        attempt, path = info
        input_paths[name] = str(path)
        input_hashes[name] = str(attempt.get("candidate_sha256"))

    if "plan-content-series" in _active_run_steps(root):
        series_info = _latest_passed_candidate_info(root, ("plan-content-series",))
        if series_info is None:
            raise ValueError("writer_required_input_missing:series_pack")
        series_attempt, series_path = series_info
        input_paths["series_pack"] = str(series_path)
        input_hashes["series_pack"] = str(
            series_attempt.get("candidate_sha256")
        )

    semantic_info = _latest_passed_candidate_info(
        root, ("design-semantic-strategy",)
    )
    semantic_hash, _, semantic_blockers = _semantic_strategy_runtime_binding(root)
    if semantic_blockers or not semantic_hash:
        raise ValueError(
            "writer_semantic_strategy_missing:"
            + ",".join(semantic_blockers or ["hash_missing"])
        )
    if semantic_info is not None:
        _, semantic_path = semantic_info
    else:
        route_info = _latest_passed_candidate_info(root, ("classify-and-route",))
        semantic_path = route_info[1] if route_info is not None else root / "route-card.yaml"
    writer_semantic_path, writer_semantic_sha256 = (
        _materialize_writer_semantic_projection(
            root,
            semantic_path,
            semantic_hash,
        )
    )
    input_paths["semantic_strategy"] = str(writer_semantic_path)
    input_hashes["semantic_strategy"] = writer_semantic_sha256
    input_hashes["semantic_strategy_full"] = semantic_hash

    policy_bundle = read_data(Path(input_paths["writer_policy_bundle"]))
    policy_validation = validate_writer_policy_bundle(policy_bundle)
    if policy_validation.get("status") != "pass":
        raise ValueError(
            "writer_policy_bundle_invalid:"
            + ",".join(policy_validation.get("blockers", []))
        )
    bundle_sha256 = policy_bundle.get("bundle_sha256")
    if not isinstance(bundle_sha256, str):
        raise ValueError("writer_policy_bundle_hash_missing")
    input_hashes["writer_policy_bundle"] = bundle_sha256

    optimization_source = _optimization_source_snapshot(root)
    term_lock_path = _semantic_term_lock_path(root)
    if optimization_source is not None:
        semantic_pack = read_data(semantic_path)
        if semantic_pack.get("artifact_type") != "writer_ready_semantic_pack":
            raise ValueError("optimization_writer_semantic_pack_required")
        source_text = optimization_source.read_text(encoding="utf-8")
        source_sha256 = sha256_bytes(source_text.encode("utf-8"))
        if term_lock_path.is_file():
            term_lock = validate_term_lock_manifest(read_data(term_lock_path))
            origin_sha256 = term_lock.get(
                "origin_content_sha256",
                term_lock.get("baseline_content_sha256"),
            )
            if origin_sha256 != source_sha256:
                raise ValueError("optimization_term_lock_baseline_mismatch")
            if term_lock.get("baseline_content_sha256") == source_sha256:
                baseline_validation = validate_term_lock_transition(
                    term_lock,
                    source_text,
                )
                if baseline_validation.get("status") != "pass":
                    raise ValueError("optimization_term_lock_invalid")
        else:
            term_lock = build_term_lock_manifest(
                source_text,
                writer_pack_coverage_requirements(semantic_pack),
                str(read_data(root / "request.yaml").get("language") or "ru"),
                promoted_after_step_id="optimization-baseline",
            )
            write_json(term_lock_path, term_lock)
        input_paths["current_content_snapshot"] = str(optimization_source)
        input_hashes["current_content_snapshot"] = sha256_file(
            optimization_source
        )
        preservation_manifest = build_update_preservation_manifest(source_text)
        preservation_path = root / "inputs" / "update-preservation-baseline.json"
        write_json(preservation_path, preservation_manifest)
        input_paths["update_preservation_baseline"] = str(preservation_path)
        input_hashes["update_preservation_baseline"] = str(
            preservation_manifest["manifest_sha256"]
        )
    if term_lock_path.is_file():
        term_lock = validate_term_lock_manifest(read_data(term_lock_path))
        input_paths["semantic_term_lock"] = str(term_lock_path)
        input_hashes["semantic_term_lock"] = str(term_lock["manifest_sha256"])
    return input_paths, input_hashes


def _optimization_source_snapshot(root: Path) -> Path | None:
    route = read_data(root / "route-card.yaml")
    if route.get("optimization_mode") != "optimize_existing":
        return None
    manifest = read_data(root / "inputs" / "source-input-manifest.json")
    matches = [
        row
        for row in manifest.get("entries", [])
        if isinstance(row, dict)
        and row.get("field") in {
            "current_content",
            "current_content_snapshot_ref",
        }
        and row.get("snapshot_status") == "snapshotted"
    ]
    if len(matches) == 1:
        source = _safe_relative_file(
            root,
            matches[0].get("snapshot_ref"),
            role="optimization_current_content",
        )
        _captured_content_payload(source)
        return source
    if len(matches) > 1:
        raise ValueError("optimization_current_content_snapshot_ambiguous")

    captured = _latest_passed_candidate_info(
        root,
        ("capture-current-content",),
    )
    if captured is None:
        raise ValueError("optimization_current_content_snapshot_required")
    _, captured_path = captured
    text, suffix = _captured_content_payload(captured_path)
    snapshot = root / "work" / f"captured-current-content{suffix}"
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(snapshot, (text + "\n").encode("utf-8"))
    return snapshot


def _validate_writer_preparation(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("writer_preparation_object_required")
    expected = value.get("preparation_sha256")
    if not isinstance(expected, str) or expected != stable_hash({
        key: item for key, item in value.items() if key != "preparation_sha256"
    }):
        raise ValueError("writer_preparation_hash_mismatch")
    if value.get("artifact_type") != "writer_generation_preparation":
        raise ValueError("writer_preparation_type_invalid")
    return value


def _writer_preparation_projection(value: dict[str, Any]) -> dict[str, Any]:
    registered_final_repair = value.get("registered_final_repair") is True
    registered_semantic_repair = value.get("registered_semantic_repair") is True
    registered_post_failure_repair = (
        value.get("registered_post_failure_repair") is True
    )
    registered_repair = (
        registered_final_repair
        or registered_semantic_repair
        or registered_post_failure_repair
    )
    result = {
        "schema_version": 1,
        "artifact_type": "writer_generation_prepared",
        "step_id": WRITE_CONTENT_STEP,
        "execution_number": value["execution_number"],
        "candidate": value["candidate"],
        "input_paths": value["input_paths"],
        "input_hashes": value["input_hashes"],
        "objective_constraints": value.get("objective_constraints"),
        "hard_gate_summary": value.get("hard_gate_summary"),
        "punctuation_repair": value.get("punctuation_repair"),
        "update_editable_seeded": value.get("update_editable_seeded") is True,
        "update_seed_source_sha256": value.get("update_seed_source_sha256"),
        "update_preservation_policy": value.get("update_preservation_policy"),
        "registered_final_repair": registered_final_repair,
        "registered_semantic_repair": registered_semantic_repair,
        "registered_post_failure_repair": registered_post_failure_repair,
        "next_required_action": (
            "finalize_registered_repair_candidate"
            if registered_repair
            else "write_candidate_from_exact_inputs"
        ),
        "instruction": (
            "The candidate was already repaired after these exact inputs were "
            "prepared and registered. Re-read the returned input_paths, do not "
            "change the candidate merely to satisfy the command, and run "
            "writer-finalize. Do not issue identities, build a receipt, or call "
            "record-step manually."
            if registered_repair
            else "Read only the returned input_paths, write or repair the candidate, "
            "then run writer-finalize. Meet objective_constraints using the runtime "
            "word-count method. Do not issue identities, build a receipt, or call "
            "record-step manually."
        ),
        "after_write_command": (
            "writer-finalize --run-root RUN_ROOT --candidate CANDIDATE"
        ),
    }
    result["host_telemetry_contract"] = {
        "record_command": "telemetry-record --run-root RUN_ROOT --event EVENT_JSON",
        "event_types": ["model_call", "subagent", "deterministic_step"],
        "required_fields": [
            "step_id",
            "call_id",
            "started_at",
            "finished_at",
        ],
        "optional_host_fields": [
            "model",
            "reasoning_effort",
            "context_bytes",
            "tokens.input",
            "tokens.cache_read",
            "tokens.output",
            "subagent_ids",
            "retry_number",
            "retry_reason",
        ],
        "unreported_token_values": "unavailable",
        "fabricated_usage_forbidden": True,
    }
    if "series_pack" in value.get("input_paths", {}):
        result["series_candidate_contract"] = {
            "source_input": "series_pack",
            "one_h1_per_item": True,
            "member_order": "series_pack.items order",
            "h1_rule": "Use each exact series_pack.items[].title as its H1.",
        }
    if "semantic_term_lock" in value.get("input_paths", {}):
        result["optimization_contract"] = {
            "mode": "optimize_existing",
            "current_content_input": "current_content_snapshot",
            "term_lock_input": "semantic_term_lock",
            "edit_existing_content_instead_of_replacing_it": True,
            "preserve_every_locked_semantic_item": True,
            "full_deterministic_term_rescan_after_write": True,
            "model_review_scope_after_local_edits": "changed_blocks_only",
            "baseline_preservation_input": "update_preservation_baseline",
            "whole_page_rewrite_forbidden": True,
            "ordered_local_edits_and_new_blocks_allowed": True,
        }
        result["instruction"] += (
            " This is an optimization task. The candidate is already populated "
            "from current_content_snapshot when update_editable_seeded=true. "
            "Edit that candidate directly, preserve every item in semantic_term_lock, "
            "and do not trade an already covered term for a newly added one. "
            "Do not replace the page, create a parallel candidate, or call "
            "writer-prepare again after editing."
        )
    return result


def _writer_hard_gate_summary(root: Path) -> dict[str, Any] | None:
    try:
        language_profile, _, blockers = _resolved_content_policies(root)
        if blockers:
            return None
        resolved = resolve_typography_policy(language_profile)
    except (FileNotFoundError, KeyError, TypeError, ValueError):
        return None
    if not isinstance(resolved, dict):
        return None
    usage = resolved.get("punctuation_usage") or {}
    definition = usage.get("definition") or {}
    acceptance = definition.get("acceptance") or {}
    return {
        "punctuation_mode": usage.get("mode"),
        "enforcement": definition.get("enforcement"),
        "maximum_restricted_unit_ratio": acceptance.get(
            "maximum_restricted_unit_ratio"
        ),
        "maximum_restricted_construction_ratio": acceptance.get(
            "maximum_restricted_construction_ratio"
        ),
        "minimum_allowed_units": acceptance.get("minimum_allowed_units"),
        "minimum_allowed_constructions": acceptance.get(
            "minimum_allowed_constructions"
        ),
        "instruction": (
            "These ratios are hard first-draft acceptance gates. Rebuild "
            "sentence syntax when patterns repeat; do not mechanically remove "
            "or substitute punctuation glyphs."
        ),
    }


def _writer_punctuation_repair_context(
    root: Path,
) -> dict[str, Any] | None:
    attempts = load_attempts(root, WRITE_CONTENT_STEP)
    if not attempts:
        return None
    latest = attempts[-1]
    blockers = [
        str(value)
        for value in latest.get("decision", {}).get("blocker_codes", [])
    ]
    if not any("typography_strict_" in value for value in blockers):
        return None
    candidate_ref = latest.get("candidate_ref")
    candidate = (root / str(candidate_ref or "")).resolve()
    if (
        not candidate_ref
        or root not in candidate.parents
        or not candidate.is_file()
        or _path_contains_symlink(candidate, root)
    ):
        return None
    report = latest.get("checker", {}).get(
        "runtime_content_policy_attestation",
        {},
    ).get("language_report", {}).get("typography_report", {})
    return {
        "required": True,
        "previous_candidate": str(candidate),
        "previous_candidate_sha256": sha256_file(candidate),
        "previous_restricted_construction_count": int(
            report.get("restricted_construction_count") or 0
        ),
        "blocker_codes": sorted({
            value for value in blockers if "typography_strict_" in value
        }),
        "strategy": "rebuild_affected_sentences",
        "mechanical_deletion_or_glyph_substitution_forbidden": True,
        "quality_requirements": [
            "rewrite syntax around repeated punctuation patterns",
            "preserve grammatical sentence boundaries and capitalization",
            "preserve facts, semantic terms, citations and rhetorical intent",
            "do not replace a colon or dash with a period, comma or space alone",
        ],
    }


def _lexical_edit_count(before: str, after: str) -> tuple[int, float]:
    before_tokens = [value.casefold() for value in LEXICAL_TOKEN_RE.findall(before)]
    after_tokens = [value.casefold() for value in LEXICAL_TOKEN_RE.findall(after)]
    matcher = SequenceMatcher(None, before_tokens, after_tokens, autojunk=False)
    changed = sum(
        max(before_end - before_start, after_end - after_start)
        for tag, before_start, before_end, after_start, after_end in matcher.get_opcodes()
        if tag != "equal"
    )
    return changed, matcher.ratio()


def _validate_writer_punctuation_repair(
    root: Path,
    candidate: Path,
    repair: dict[str, Any],
) -> None:
    previous = Path(str(repair.get("previous_candidate") or "")).resolve()
    if (
        root not in previous.parents
        or not previous.is_file()
        or sha256_file(previous) != repair.get("previous_candidate_sha256")
    ):
        raise ValueError("writer_punctuation_repair_baseline_changed")
    before = previous.read_text(encoding="utf-8-sig")
    after = candidate.read_text(encoding="utf-8-sig")
    language_profile, _, profile_blockers = _resolved_content_policies(root)
    if profile_blockers:
        raise ValueError(
            "writer_punctuation_repair_profile_invalid:"
            + ",".join(profile_blockers)
        )
    current_report = deterministic_language_check(
        after,
        language_profile,
    ).get("typography_report", {})
    previous_count = int(
        repair.get("previous_restricted_construction_count") or 0
    )
    current_count = int(
        current_report.get("restricted_construction_count") or 0
    )
    resolved_count = max(0, previous_count - current_count)
    lexical_edits, lexical_similarity = _lexical_edit_count(before, after)
    previous_bad_boundaries = len(LOWERCASE_SENTENCE_START_RE.findall(before))
    current_bad_boundaries = len(LOWERCASE_SENTENCE_START_RE.findall(after))
    blockers: list[str] = []
    if current_bad_boundaries > previous_bad_boundaries:
        blockers.append("new_lowercase_sentence_boundaries")
    if (
        resolved_count >= 5
        and lexical_similarity >= 0.985
        and lexical_edits < resolved_count
    ):
        blockers.append("insufficient_lexical_syntactic_change")
    if blockers:
        raise ValueError(
            "writer_punctuation_repair_not_syntactic:"
            + ",".join(blockers)
            + f";resolved={resolved_count};lexical_edits={lexical_edits}"
            + f";similarity={lexical_similarity:.4f}"
        )


def _runtime_owned_automatic_step_ids(root: Path) -> set[str]:
    steps = set(RUNTIME_OWNED_AUTOMATIC_STEPS)
    route_path = root / "route-card.yaml"
    if route_path.is_file():
        route = read_data(route_path)
        steps.update(
            str(value)
            for value in route.get("resolved_tz_parser_steps", [])
            if isinstance(value, str) and value
        )
        if _supplied_tz_fast_route_active(root):
            steps.update({SEMANTIC_QUERY_STEP, SEMANTIC_STRATEGY_STEP})
    return steps


def _normalize_task_business_contract_candidate(
    root: Path,
    candidate: Path,
) -> Path:
    """Bind runtime-owned context and contract hashes without editing host output."""

    payload = read_data(candidate)
    if not isinstance(payload, dict):
        return candidate
    binding = read_data(root / "inputs" / "project-pack-binding.json")
    context_path = _safe_relative_file(
        root,
        binding.get("business_generation_context_ref"),
        role="business_generation_context",
    )
    context = read_data(context_path)
    normalized = dict(payload)
    normalized["business_generation_context_sha256"] = context.get(
        "context_sha256"
    )
    normalized.pop("contract_sha256", None)
    normalized["contract_sha256"] = stable_hash(normalized)
    destination = root / "work" / "runtime-managed" / "task-business-contract.json"
    write_json(destination, normalized)
    return destination


def finalize_current_step(
    run_root: str | Path,
    candidate_path: str | Path,
    *,
    agent_verdict: str = "pass",
) -> dict[str, Any]:
    """Record an ordinary current step with runtime-owned lineage and hashes."""

    if agent_verdict not in {"pass", "fail", "blocked"}:
        raise ValueError("step_finalize_agent_verdict_invalid")
    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    step_id = str(status.get("current_step") or "")
    if step_id in _runtime_owned_automatic_step_ids(root):
        raise PermissionError(
            "step_finalize_runtime_owned_step_use_advance_until_model"
        )
    contracts = load_skill_contracts()
    contract = contracts.get(step_id)
    if not isinstance(contract, dict):
        raise ValueError("step_finalize_current_contract_missing")
    verifier = contract.get("verifier", {})
    verifier_type = verifier.get("type")
    if verifier_type not in {"agent", "deterministic", "hybrid"}:
        raise ValueError("step_finalize_verifier_type_unsupported")
    if verifier.get("dedicated_subagent") is True:
        raise PermissionError("step_finalize_dedicated_reviewer_required")
    specialized = {
        SEMANTIC_QUERY_STEP,
        SEMANTIC_FITNESS_STEP,
        SEMANTIC_STRATEGY_STEP,
        RESEARCH_EVIDENCE_STEP,
        BLUEPRINT_STEP,
        WRITE_CONTENT_STEP,
        SEMANTIC_OUTPUT_STEP,
        FINAL_QUALITY_STEP,
        "plan-content-visuals",
        "verify-content-visuals",
        "render-delivery-html",
        "build-material-report",
        "reflect-on-run",
    }
    if step_id in specialized:
        raise PermissionError("step_finalize_specialized_command_required")
    candidate = Path(candidate_path)
    if not candidate.is_absolute():
        candidate = root.parent.parent / candidate
    candidate = candidate.resolve()
    if step_id == APPLY_BUSINESS_CONTEXT_STEP:
        candidate = _normalize_task_business_contract_candidate(root, candidate)
    producer = _issue_automatic_execution_identity(
        root,
        "producer",
        label=f"step-finalize:{step_id}:producer",
    )
    checker_identity = _issue_automatic_execution_identity(
        root,
        "checker",
        label=f"step-finalize:{step_id}:checker",
    )
    checker: dict[str, Any] = {
        "checker_run_id": checker_identity["execution_id"],
        "candidate_sha256": sha256_file(candidate),
        "unresolved_blockers": [],
        "runtime_managed": True,
    }
    if verifier_type in {"agent", "hybrid"}:
        checker.update({
            "agent_verdict": agent_verdict,
            "independent": True,
        })
    if verifier_type in {"deterministic", "hybrid"}:
        checker["deterministic_verdict"] = agent_verdict
    attempt = record_step_attempt(
        root,
        step_id,
        producer["execution_id"],
        candidate,
        checker,
        producer_identity_token=producer["token"],
        checker_identity_token=checker_identity["token"],
    )
    return {
        "schema_version": 1,
        "artifact_type": "step_finalize_result",
        "step_id": step_id,
        "attempt": attempt,
        "next_action": next_action(root),
    }


def _supplied_tz_fast_route_active(root: Path) -> bool:
    route_path = root / "route-card.yaml"
    if not route_path.is_file():
        return False
    route = read_data(route_path)
    policy = route.get("seomeat_tz_fast_route")
    return bool(
        isinstance(policy, dict)
        and policy.get("active") is True
        and route.get("route_kind") == "canonical"
        and route.get("route_profile") == "compact"
    )


def _deterministic_supplied_tz_query_draft(
    projection: dict[str, Any],
) -> dict[str, Any]:
    """Build bounded context queries without inventing new SEO requirements."""

    items = [
        row
        for row in projection.get("semantic_items", [])
        if isinstance(row, dict) and str(row.get("item_id") or "").strip()
    ]
    if not items:
        raise ValueError("fast_tz_query_semantic_items_required")
    task = projection.get("task_intent")
    task = task if isinstance(task, dict) else {}
    topic = str(task.get("topic") or task.get("primary_topic") or "").strip()
    if not topic:
        raise ValueError("fast_tz_query_topic_required")
    intent = str(
        task.get("primary_intent")
        or task.get("reader_job")
        or task.get("page_function")
        or topic
    ).strip()
    query_count = min(8, len(items))
    chunk_size = (len(items) + query_count - 1) // query_count
    queries: list[dict[str, Any]] = []
    for offset in range(0, len(items), chunk_size):
        chunk = items[offset:offset + chunk_size]
        concepts = list(dict.fromkeys(
            str(row.get("semantic_concept") or row.get("text") or "").strip()
            for row in chunk
            if str(row.get("semantic_concept") or row.get("text") or "").strip()
        ))
        query_number = len(queries) + 1
        context = " ".join(concepts[:3])
        query_text = " ".join(
            value for value in (topic, context) if value
        ).strip()
        queries.append({
            "query_id": f"q-fast-{query_number:02d}",
            "text": query_text,
            "intent": intent,
            "reader_job": str(task.get("reader_job") or intent).strip(),
            "source_item_ids": [str(row["item_id"]) for row in chunk],
        })
    return {
        "schema_version": 1,
        "artifact_type": "semantic_query_draft",
        "generation_mode": "runtime_bound_supplied_tz_context",
        "seo_inventory_expansion": False,
        "query_set": queries,
    }


def _complete_automatic_supplied_tz_query_step(root: Path) -> dict[str, Any]:
    """Record a compact query set for a closed supplied-TZ route."""

    if not _supplied_tz_fast_route_active(root):
        raise ValueError("fast_tz_query_route_not_active")
    projection = prepare_semantic_query_step(root)
    work = root / "work"
    work.mkdir(parents=True, exist_ok=True)
    projection_path = work / "fast-tz-semantic-query-projection.json"
    draft_path = work / "fast-tz-semantic-query-draft.json"
    write_json(projection_path, projection)
    write_json(
        draft_path,
        _deterministic_supplied_tz_query_draft(projection),
    )
    result = finalize_semantic_query_step(
        root,
        projection_path,
        draft_path,
        agent_verdict="pass",
    )
    result["runtime_generated"] = True
    result["seo_inventory_expansion"] = False
    return result


def _complete_automatic_semantic_strategy_step(root: Path) -> dict[str, Any]:
    """Finalize the deterministic writer handoff after accepted architecture."""

    if not _supplied_tz_fast_route_active(root):
        raise ValueError("fast_tz_strategy_route_not_active")
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SEMANTIC_STRATEGY_STEP:
        raise ValueError("fast_tz_strategy_current_step_required")
    active_steps = _active_run_steps(root)
    intake, _, source_blockers = _latest_semantic_fitness_source(
        root,
        active_steps,
    )
    architecture_info = _latest_passed_candidate_info(
        root,
        (SEMANTIC_ARCHITECTURE_STEP,),
    )
    if source_blockers or architecture_info is None:
        raise ValueError(
            "fast_tz_strategy_inputs_blocked:"
            + ",".join(source_blockers or ["semantic_architecture_missing"])
        )
    _, architecture_path = architecture_info
    candidate = root / "work" / "writer-ready-semantic-pack.json"
    write_json(
        candidate,
        build_writer_ready_semantic_export(
            intake,
            read_data(architecture_path),
            run_root=root,
        ),
    )
    prepare_semantic_strategy_review(root, candidate)
    result = finalize_semantic_strategy_step(root, candidate)
    result["runtime_generated"] = True
    result["semantic_fitness_reopened"] = False
    result["strategy_model_call_count"] = 0
    return result


def advance_until_model(
    run_root: str | Path,
    *,
    max_transitions: int = 32,
) -> dict[str, Any]:
    """Advance runtime-owned work and stop at the next host/model boundary."""

    if not isinstance(max_transitions, int) or max_transitions < 1:
        raise ValueError("max_transitions_must_be_positive")
    root = Path(run_root).resolve()
    auto_completed: list[dict[str, Any]] = []
    navigation: dict[str, Any] | None = None
    for _ in range(max_transitions):
        navigation = next_action(root)
        completed = navigation.get("runtime_auto_completed", [])
        if isinstance(completed, list):
            auto_completed.extend(
                row for row in completed if isinstance(row, dict)
            )
        if navigation.get("terminal") is True:
            stop_reason = "terminal"
            break
        if navigation.get("action") in {"repair_integrity", "repair_status"}:
            stop_reason = "runtime_blocker"
            break
        if navigation.get("verifier_type") == "deterministic":
            step_id = str(navigation.get("next_step") or "")
            route_path = root / "route-card.yaml"
            route = read_data(route_path) if route_path.is_file() else {}
            try:
                attempt = _complete_current_runtime_owned_step(
                    root,
                    step_id,
                    route,
                )
            except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
                navigation = _runtime_auto_failure_navigation(root, step_id, exc)
                stop_reason = "runtime_auto_step_failed"
                break
            if attempt is not None:
                auto_completed.append({
                    "step_id": step_id,
                    "attempt_sha256": attempt.get("attempt_sha256"),
                    "decision": attempt.get("decision", {}).get("status"),
                })
                if attempt.get("decision", {}).get("status") != "passed":
                    navigation = next_action(root)
                    stop_reason = "deterministic_auto_step_requires_repair"
                    break
                continue
            stop_reason = "deterministic_step_requires_declared_inputs"
            break
        stop_reason = "model_or_host_tool_required"
        break
    else:
        raise RuntimeError("advance_until_model_transition_limit_exhausted")
    assert navigation is not None
    return {
        "schema_version": 1,
        "artifact_type": "advance_until_model_result",
        "run_root": str(root),
        "stop_reason": stop_reason,
        "runtime_auto_completed": auto_completed,
        "next_action": navigation,
    }


def _complete_automatic_tz_parser_step(
    root: Path,
    step_id: str,
) -> dict[str, Any]:
    """Import snapshotted SEOMEAT workbooks and record their parser step."""

    manifest = read_data(root / "inputs" / "source-input-manifest.json")
    source_paths = [
        _safe_relative_file(
            root,
            row.get("snapshot_ref"),
            role="automatic_tz_source",
        )
        for row in manifest.get("entries", [])
        if isinstance(row, dict)
        and row.get("field") == "source_tz"
        and row.get("snapshot_status") == "snapshotted"
    ]
    if not source_paths:
        raise ValueError("automatic_tz_parser_source_missing")
    bundle_root = root / "work" / "automatic-seo-tz"
    bundle_root.mkdir(parents=True, exist_ok=True)
    candidate = bundle_root / "seo-tz-manifest.json"
    if not candidate.is_file():
        write_seomeat_tz_bundle(source_paths, candidate)
    else:
        load_seomeat_tz_bundle(candidate, hydrate=False)
    producer = _issue_automatic_execution_identity(
        root,
        "producer",
        label=f"automatic-{step_id}:producer",
    )
    checker = _issue_automatic_execution_identity(
        root,
        "checker",
        label=f"automatic-{step_id}:checker",
    )
    return record_step_attempt(
        root,
        step_id,
        producer["execution_id"],
        candidate,
        {
            "checker_run_id": checker["execution_id"],
            "candidate_sha256": sha256_file(candidate),
            "deterministic_verdict": "pass",
            "unresolved_blockers": [],
            "runtime_generated": True,
        },
        producer_identity_token=producer["token"],
        checker_identity_token=checker["token"],
    )


def _complete_automatic_file_step(
    root: Path,
    step_id: str,
    candidate: Path,
) -> dict[str, Any]:
    """Record a runtime-generated deterministic candidate without host work."""

    producer = _issue_automatic_execution_identity(
        root,
        "producer",
        label=f"automatic-{step_id}:producer",
    )
    checker = _issue_automatic_execution_identity(
        root,
        "checker",
        label=f"automatic-{step_id}:checker",
    )
    return record_step_attempt(
        root,
        step_id,
        producer["execution_id"],
        candidate,
        {
            "checker_run_id": checker["execution_id"],
            "candidate_sha256": sha256_file(candidate),
            "deterministic_verdict": "pass",
            "unresolved_blockers": [],
            "runtime_generated": True,
        },
        producer_identity_token=producer["token"],
        checker_identity_token=checker["token"],
    )


def _complete_automatic_tz_normalization_step(root: Path) -> dict[str, Any]:
    """Bind the preferred parsed Contract v2 bundle without host bookkeeping."""

    route = read_data(root / "route-card.yaml")
    parser_steps = tuple(
        str(value)
        for value in route.get("resolved_tz_parser_steps", [])
        if isinstance(value, str) and value
    )
    source = _latest_passed_candidate_info(root, parser_steps)
    if source is None:
        raise ValueError("automatic_tz_normalization_source_missing")
    _, candidate = source
    producer = _issue_automatic_execution_identity(
        root,
        "producer",
        label="automatic-normalize-seo-tz-contract:producer",
    )
    checker = _issue_automatic_execution_identity(
        root,
        "checker",
        label="automatic-normalize-seo-tz-contract:checker",
    )
    return record_step_attempt(
        root,
        "normalize-seo-tz-contract",
        producer["execution_id"],
        candidate,
        {
            "checker_run_id": checker["execution_id"],
            "candidate_sha256": sha256_file(candidate),
            "unresolved_blockers": [],
            "deterministic_verdict": "pass",
            "runtime_managed": True,
        },
        producer_identity_token=producer["token"],
        checker_identity_token=checker["token"],
    )


def _complete_automatic_change_impact_step(root: Path) -> dict[str, Any]:
    """Bind an existing-page edit to its captured baseline and downstream route."""

    route = read_data(root / "route-card.yaml")
    request = read_data(root / "request.yaml")
    capture = _latest_passed_candidate_info(root, ("capture-current-content",))
    if capture is None:
        raise ValueError("automatic_change_impact_source_missing")
    capture_attempt, capture_path = capture
    _captured_content_payload(capture_path)
    active_steps = [
        str(row.get("id"))
        for row in route.get("steps", [])
        if isinstance(row, dict)
        and row.get("id")
        and row.get("status") not in {"not_applicable", "deferred"}
    ]
    try:
        position = active_steps.index("change-impact-analysis")
    except ValueError as exc:
        raise ValueError("automatic_change_impact_route_step_missing") from exc
    payload = {
        "schema_version": 1,
        "artifact_type": "change_impact",
        "operation": "update_existing_page",
        "optimization_mode": route.get("optimization_mode"),
        "source_snapshot_ref": capture_attempt.get("candidate_ref"),
        "source_snapshot_sha256": capture_attempt.get("candidate_sha256"),
        "request_sha256": sha256_file(root / "request.yaml"),
        "requested_change": str(
            request.get("task")
            or request.get("request")
            or request.get("topic")
            or "optimize the supplied existing material"
        ).strip(),
        "affected_steps": active_steps[position + 1:],
        "stale_outputs": [],
        "rerun_scope": "current_run_downstream_only",
        "preservation_contract": {
            "edit_existing_content_instead_of_replacing_it": True,
            "signed_recommendations_are_baseline_deltas": True,
            "preserve_existing_facts_structure_offer_and_semantic_coverage": True,
            "protect_previous_term_coverage": True,
            "model_recheck_scope_after_local_edits": "changed_blocks_only",
            "full_deterministic_semantic_rescan_after_write": True,
        },
        "publication_allowed": False,
    }
    payload["change_impact_sha256"] = stable_hash(payload)
    candidate = root / "work" / "change-impact-analysis.json"
    write_json(candidate, payload)
    return _complete_automatic_file_step(
        root,
        "change-impact-analysis",
        candidate,
    )


def direct_step_action(
    run_root: str | Path,
    step_id: str,
) -> dict[str, Any]:
    """Expose one step contract without pretending the whole route advanced."""

    root = Path(run_root).resolve()
    if not root.is_dir():
        raise ValueError(f"run_root_missing:{root}")
    contracts = load_skill_contracts()
    if step_id not in contracts:
        raise ValueError(f"unknown_step:{step_id}")
    if step_id in {"build-material-report", "reflect-on-run"}:
        raise ValueError(f"automatic_only_step:{step_id}")
    route = read_data(root / "route-card.yaml")
    status = read_data(root / "status.yaml")
    route_rows = [
        row for row in route.get("steps", []) if isinstance(row, dict)
    ]
    route_by_id = {
        str(row.get("id")): row for row in route_rows if row.get("id")
    }
    active_ids = [
        str(row.get("id"))
        for row in route_rows
        if row.get("status") not in {"not_applicable", "deferred"}
    ]
    route_step = route_by_id.get(step_id, {
        "id": step_id,
        "status": "ad_hoc",
        "execution_policy": "direct_user_invocation",
        "verifier_type": contracts[step_id].get("verifier", {}).get("type"),
        "dedicated_subagent_required": contracts[step_id]
        .get("verifier", {})
        .get("dedicated_subagent") is True,
    })
    unmet: list[str] = []
    if step_id in active_ids:
        for dependency in active_ids[:active_ids.index(step_id)]:
            status_path = _attempt_dir(root, dependency) / "status.yaml"
            if not status_path.is_file() or read_data(status_path).get("status") != "passed":
                unmet.append(dependency)
    contract = contracts[step_id]
    guide = _agent_step_guide(
        contract,
        route_step,
        seo_tz_active=bool(route.get("supplied_seo_tz_policy", {}).get("active")),
        semantic_query_bootstrap=False,
    )
    executable_in_current_run = (
        step_id in active_ids
        and step_id == status.get("current_step")
        and not unmet
    )
    return {
        "schema_version": 1,
        "artifact_type": "direct_step_action",
        "step_id": step_id,
        "in_active_route": step_id in active_ids,
        "eligible": executable_in_current_run,
        "preview_available": True,
        "execution_mode": (
            "current_route_step" if executable_in_current_run else "preview_only"
        ),
        "unmet_route_dependencies": unmet,
        "required_explicit_inputs": list(contract.get("inputs", [])),
        "completion_scope": (
            "current_route_step" if executable_in_current_run else "preview_only"
        ),
        "route_status_mutated": False,
        "may_claim_material_complete": False,
        "step_guide": guide,
        "instruction": (
            "Execute this current route step with its managed finalizer; do not "
            "claim the material complete."
            if executable_in_current_run
            else "Preview only. This runtime does not expose an ad-hoc finalizer; "
            "add the step through a validated custom route before execution."
        ),
    }


def _migrate_writer_series_input(
    root: Path,
    preparation: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    """Add the omitted Series Pack binding to an unfinished preparation."""

    if "plan-content-series" not in _active_run_steps(root):
        return preparation, False
    current_paths, current_hashes = _writer_required_inputs(root)
    if "series_pack" not in current_paths:
        return preparation, False
    existing_paths = preparation.get("input_paths")
    existing_hashes = preparation.get("input_hashes")
    if not isinstance(existing_paths, dict) or not isinstance(existing_hashes, dict):
        raise ValueError("writer_preparation_inputs_invalid")
    if "series_pack" in existing_paths or "series_pack" in existing_hashes:
        if (
            existing_paths.get("series_pack") != current_paths["series_pack"]
            or existing_hashes.get("series_pack") != current_hashes["series_pack"]
        ):
            raise ValueError("writer_preparation_series_binding_mismatch")
        return preparation, False
    updated = dict(preparation)
    updated["input_paths"] = dict(existing_paths)
    updated["input_hashes"] = dict(existing_hashes)
    updated["input_paths"]["series_pack"] = current_paths["series_pack"]
    updated["input_hashes"]["series_pack"] = current_hashes["series_pack"]
    updated["series_input_migrated"] = True
    updated.pop("preparation_sha256", None)
    updated["preparation_sha256"] = stable_hash(updated)
    return updated, True


def _adopt_post_failure_writer_repair(
    root: Path,
    candidate: Path,
    preparation: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    """Register a repair made after a failed attempt but before a new prepare."""

    if any(
        preparation.get(key) is True
        for key in (
            "registered_final_repair",
            "registered_semantic_repair",
            "registered_post_failure_repair",
        )
    ):
        return preparation, False
    attempts = load_attempts(root, WRITE_CONTENT_STEP)
    if not attempts or not candidate.is_file():
        return preparation, False
    latest = attempts[-1]
    if latest.get("decision", {}).get("status") == "passed":
        return preparation, False
    previous_sha256 = str(latest.get("candidate_sha256") or "")
    current_sha256 = sha256_file(candidate)
    if (
        not SHA256_RE.fullmatch(previous_sha256)
        or current_sha256 == previous_sha256
        or preparation.get("candidate_sha256_before") != current_sha256
    ):
        return preparation, False
    updated = dict(preparation)
    updated["candidate_sha256_before"] = previous_sha256
    updated["registered_candidate_sha256"] = current_sha256
    updated["registered_post_failure_repair"] = True
    updated["post_failure_attempt_sha256"] = latest.get("attempt_sha256")
    updated.pop("preparation_sha256", None)
    updated["preparation_sha256"] = stable_hash(updated)
    return updated, True


def prepare_writer_step(
    run_root: str | Path,
    candidate_path: str | Path,
) -> dict[str, Any]:
    """Bind all writer inputs before candidate generation or repair."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != WRITE_CONTENT_STEP:
        raise ValueError("writer_prepare_requires_current_write_step")
    execution_number = len(load_attempts(root, WRITE_CONTENT_STEP)) + 1
    if execution_number > 3:
        raise RuntimeError("write-content is blocked after three executions")

    workspace = root.parent.parent
    candidate = Path(candidate_path)
    if not candidate.is_absolute():
        candidate = workspace / candidate
    candidate = candidate.resolve()
    if workspace not in candidate.parents or _path_contains_symlink(
        candidate, workspace
    ):
        raise ValueError("writer_candidate_outside_workspace")

    preparation_path = _writer_preparation_path(root, execution_number)
    if preparation_path.is_file():
        existing = _validate_writer_preparation(read_data(preparation_path))
        if existing.get("candidate") != str(candidate):
            raise ValueError(
                "writer_preparation_candidate_mismatch:"
                f"expected_candidate={existing.get('candidate')};"
                f"provided_candidate={candidate}"
            )
        existing, migrated = _migrate_writer_series_input(root, existing)
        existing, repair_adopted = _adopt_post_failure_writer_repair(
            root,
            candidate,
            existing,
        )
        if migrated or repair_adopted:
            write_json(preparation_path, existing)
        return _writer_preparation_projection(existing)

    registered_repair = _matching_final_repair_registration(root, candidate)
    if registered_repair is not None:
        registration, repair_preparation = registered_repair
        current_paths, current_hashes = _writer_required_inputs(root)
        if current_paths != registration.get("input_paths"):
            raise ValueError("writer_registered_repair_input_paths_changed")
        if current_hashes != registration.get("input_hashes"):
            raise ValueError("writer_registered_repair_input_hashes_changed")
        producer = repair_preparation["producer"]
        preparation = {
            "schema_version": 1,
            "artifact_type": "writer_generation_preparation",
            "step_id": WRITE_CONTENT_STEP,
            "execution_number": execution_number,
            "candidate": str(candidate),
            "candidate_ref": candidate.relative_to(workspace).as_posix(),
            "candidate_sha256_before": registration[
                "baseline_candidate_sha256"
            ],
            "registered_candidate_sha256": registration["candidate_sha256"],
            "registered_final_repair": True,
            "final_repair_registration_sha256": registration[
                "registration_sha256"
            ],
            "producer_run_id": producer["execution_id"],
            "producer_identity_token": producer["token"],
            "input_paths": current_paths,
            "input_hashes": current_hashes,
            "objective_constraints": registration["objective_report"].get(
                "constraints"
            ),
            "prepared_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        }
        preparation["preparation_sha256"] = stable_hash(preparation)
        write_json(preparation_path, preparation)
        return _writer_preparation_projection(preparation)

    registered_semantic_repair = _matching_semantic_repair_revision(
        root,
        candidate,
    )
    if registered_semantic_repair is not None:
        current_paths, current_hashes = _writer_required_inputs(root)
        producer = _issue_automatic_execution_identity(
            root,
            "producer",
            label=f"writer-semantic-repair:{execution_number}",
        )
        preparation = {
            "schema_version": 1,
            "artifact_type": "writer_generation_preparation",
            "step_id": WRITE_CONTENT_STEP,
            "execution_number": execution_number,
            "candidate": str(candidate),
            "candidate_ref": candidate.relative_to(workspace).as_posix(),
            "candidate_sha256_before": registered_semantic_repair[
                "baseline_candidate_sha256"
            ],
            "registered_candidate_sha256": registered_semantic_repair[
                "candidate_sha256"
            ],
            "registered_semantic_repair": True,
            "semantic_repair_content_revision": registered_semantic_repair[
                "content_revision"
            ],
            "semantic_repair_status_ref": registered_semantic_repair[
                "semantic_repair_status_ref"
            ],
            "content_revision_state_sha256": registered_semantic_repair[
                "content_revision_state_sha256"
            ],
            "producer_run_id": producer["execution_id"],
            "producer_identity_token": producer["token"],
            "input_paths": current_paths,
            "input_hashes": current_hashes,
            "objective_constraints": _explicit_word_count_constraints(root),
            "prepared_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        }
        preparation["preparation_sha256"] = stable_hash(preparation)
        write_json(preparation_path, preparation)
        return _writer_preparation_projection(preparation)

    if execution_number == 1 and candidate.is_file():
        raise ValueError(
            "writer_initial_candidate_must_not_exist_before_prepare"
        )

    input_paths, input_hashes = _writer_required_inputs(root)
    update_editable_seeded = False
    update_seed_source_sha256: str | None = None
    update_preservation_policy: dict[str, Any] | None = None
    current_content_path = input_paths.get("current_content_snapshot")
    if execution_number == 1 and isinstance(current_content_path, str):
        source_text = Path(current_content_path).read_text(encoding="utf-8-sig")
        editable_seed = build_update_editable_seed(source_text)
        if not editable_seed:
            raise ValueError("optimization_editable_seed_empty")
        candidate.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(candidate, (editable_seed + "\n").encode("utf-8"))
        update_editable_seeded = True
        update_seed_source_sha256 = sha256_bytes(source_text.encode("utf-8"))
        seed_preservation = evaluate_update_preservation(source_text, editable_seed)
        if seed_preservation.get("status") != "pass":
            raise ValueError(
                "optimization_editable_seed_preservation_failed:"
                + ",".join(seed_preservation.get("blockers", []))
            )
        update_preservation_policy = seed_preservation.get("policy")

    producer = _issue_automatic_execution_identity(
        root,
        "producer",
        label=f"writer-prepare:{execution_number}",
    )
    preparation = {
        "schema_version": 1,
        "artifact_type": "writer_generation_preparation",
        "step_id": WRITE_CONTENT_STEP,
        "execution_number": execution_number,
        "candidate": str(candidate),
        "candidate_ref": candidate.relative_to(workspace).as_posix(),
        "candidate_sha256_before": (
            sha256_file(candidate) if candidate.is_file() else None
        ),
        "producer_run_id": producer["execution_id"],
        "producer_identity_token": producer["token"],
        "input_paths": input_paths,
        "input_hashes": input_hashes,
        "objective_constraints": _explicit_word_count_constraints(root),
        "update_editable_seeded": update_editable_seeded,
        "update_seed_source_sha256": update_seed_source_sha256,
        "update_preservation_policy": update_preservation_policy,
        "prepared_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    punctuation_repair = _writer_punctuation_repair_context(root)
    if punctuation_repair is not None:
        preparation["punctuation_repair"] = punctuation_repair
    preparation["hard_gate_summary"] = _writer_hard_gate_summary(root)
    preparation, _ = _adopt_post_failure_writer_repair(
        root,
        candidate,
        preparation,
    )
    preparation.pop("preparation_sha256", None)
    preparation["preparation_sha256"] = stable_hash(preparation)
    write_json(preparation_path, preparation)
    return _writer_preparation_projection(preparation)


def finalize_writer_step(
    run_root: str | Path,
    candidate_path: str | Path,
) -> dict[str, Any]:
    """Create the trusted writer receipt and record one writer attempt."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != WRITE_CONTENT_STEP:
        raise ValueError("writer_finalize_requires_current_write_step")
    execution_number = len(load_attempts(root, WRITE_CONTENT_STEP)) + 1
    preparation_path = _writer_preparation_path(root, execution_number)
    if not preparation_path.is_file():
        raise ValueError("writer_preparation_missing")
    preparation = _validate_writer_preparation(read_data(preparation_path))

    workspace = root.parent.parent
    candidate = Path(candidate_path)
    if not candidate.is_absolute():
        candidate = workspace / candidate
    candidate = candidate.resolve()
    if str(candidate) != preparation.get("candidate"):
        raise ValueError("writer_finalize_candidate_mismatch")
    if not candidate.is_file() or _path_contains_symlink(candidate, workspace):
        raise ValueError("writer_candidate_missing_or_unsafe")
    candidate_sha256 = sha256_file(candidate)
    registered_repair = (
        preparation.get("registered_final_repair") is True
        or preparation.get("registered_semantic_repair") is True
        or preparation.get("registered_post_failure_repair") is True
    )
    if (
        candidate_sha256 == preparation.get("candidate_sha256_before")
        and not registered_repair
    ):
        raise ValueError("writer_candidate_unchanged_since_prepare")
    if (
        registered_repair
        and candidate_sha256 != preparation.get("registered_candidate_sha256")
    ):
        raise ValueError("writer_registered_repair_candidate_changed")
    punctuation_repair = preparation.get("punctuation_repair")
    if isinstance(punctuation_repair, dict):
        _validate_writer_punctuation_repair(
            root,
            candidate,
            punctuation_repair,
        )
    candidate_text = candidate.read_text(encoding="utf-8-sig")
    prose_shape_report = evaluate_prose_shape(candidate_text)
    prose_shape_path = (
        root / "checks" / "prose-shape" / f"writer-{execution_number}.json"
    )
    write_json(prose_shape_path, prose_shape_report)
    if prose_shape_report.get("status") != "pass":
        raise ValueError(
            "writer_prose_shape_failed:"
            + ",".join(prose_shape_report.get("blockers", []))
        )
    update_preservation_report: dict[str, Any] | None = None
    update_preservation_ref: str | None = None
    current_content_path = preparation.get("input_paths", {}).get(
        "current_content_snapshot"
    )
    if isinstance(current_content_path, str):
        baseline_text = Path(current_content_path).read_text(encoding="utf-8-sig")
        update_preservation_report = evaluate_update_preservation(
            baseline_text,
            candidate_text,
        )
        update_preservation_path = (
            root
            / "checks"
            / "update-preservation"
            / f"writer-{execution_number}.json"
        )
        write_json(update_preservation_path, update_preservation_report)
        update_preservation_ref = update_preservation_path.relative_to(root).as_posix()
        if update_preservation_report.get("status") != "pass":
            metrics = update_preservation_report.get("metrics", {})
            raise ValueError(
                "writer_update_preservation_failed:"
                + ",".join(update_preservation_report.get("blockers", []))
                + f";report={update_preservation_ref}"
                + ";preserved_block_ratio="
                + str(metrics.get("preserved_block_ratio"))
                + ";preserved_character_ratio="
                + str(metrics.get("preserved_character_ratio"))
                + ";heading_retention_ratio="
                + str(metrics.get("heading_retention_ratio"))
                + ";repair=restore_the_source_baseline_then_apply_only_local_edits"
            )
    objective_report = _candidate_objective_report(root, candidate)
    _raise_objective_failure(
        "writer_objective_constraints_failed",
        objective_report,
    )

    term_lock_transition: dict[str, Any] | None = None
    term_lock_ref = preparation.get("input_paths", {}).get("semantic_term_lock")
    if isinstance(term_lock_ref, str):
        lock_report_path = (
            root
            / "checks"
            / "semantic-term-lock"
            / f"writer-{execution_number}.json"
        )
        term_lock_transition = _term_lock_transition_for_candidate(
            root,
            read_data(Path(term_lock_ref)),
            candidate.read_text(encoding="utf-8-sig"),
            lock_report_path,
        )
        if term_lock_transition.get("status") != "pass":
            raise ValueError(
                "writer_semantic_term_lock_violation:"
                + ",".join(term_lock_transition.get("lost_item_ids", []))
            )

    hashes = preparation["input_hashes"]
    receipt = {
        "schema_version": 2,
        "artifact_type": "writer_policy_consumption_receipt",
        "producer_run_id": preparation["producer_run_id"],
        "task_business_contract_sha256": hashes["task_business_context"],
        "semantic_strategy_sha256": hashes.get(
            "semantic_strategy_full",
            hashes["semantic_strategy"],
        ),
        "research_evidence_sha256": hashes["research_evidence"],
        "writer_policy_bundle_sha256": hashes["writer_policy_bundle"],
        "draft_candidate_sha256": candidate_sha256,
        "consumed_before_generation": True,
    }
    receipt_path = preparation_path.with_name(
        f"writer-consumption-receipt-{execution_number}.json"
    )
    write_json(receipt_path, receipt)
    checker = _issue_automatic_execution_identity(
        root,
        "checker",
        label=f"writer-finalize:{execution_number}",
    )
    attempt = record_step_attempt(
        root,
        WRITE_CONTENT_STEP,
        preparation["producer_run_id"],
        candidate,
        {
            "checker_run_id": checker["execution_id"],
            "candidate_sha256": candidate_sha256,
            "deterministic_verdict": "pass",
            "unresolved_blockers": [],
            "writer_policy_consumption_receipt": receipt,
            "objective_report": objective_report,
            "prose_shape_report": prose_shape_report,
            "prose_shape_report_ref": prose_shape_path.relative_to(root).as_posix(),
            "update_preservation_report": update_preservation_report,
            "update_preservation_report_ref": update_preservation_ref,
            "semantic_term_lock_transition": term_lock_transition,
        },
        producer_identity_token=preparation["producer_identity_token"],
        checker_identity_token=checker["token"],
    )
    if attempt.get("decision", {}).get("status") == "passed":
        content_revision = register_content_revision(
            root,
            candidate,
            invalidated_steps_override=_post_writer_revision_invalidations(
                _active_run_steps(root)
            ),
        )
        term_lock_promotion = attempt.get("semantic_term_lock_promotion")
    else:
        content_revision = {
            "status": "not_registered",
            "reason": "writer_attempt_not_passed",
            "candidate_sha256": candidate_sha256,
        }
        term_lock_promotion = None
    return {
        "schema_version": 1,
        "artifact_type": "writer_finalize_result",
        "consumption_receipt": str(receipt_path),
        "semantic_term_lock_transition": term_lock_transition,
        "semantic_term_lock_promotion": term_lock_promotion,
        "content_revision": content_revision,
        "attempt": attempt,
        "next_action": next_action(root),
    }


def _tz_completion_runtime_blockers(completion: Any) -> list[str]:
    """Return compact, truthful blockers for the runtime attempt ledger."""

    if not isinstance(completion, dict) or completion.get("status") == "pass":
        return []
    summary = completion.get("summary")
    unsatisfied_count = (
        summary.get("unsatisfied_item_count")
        if isinstance(summary, dict)
        else None
    )
    declared = [
        str(value)
        for value in completion.get("blockers", [])
        if isinstance(value, str) and value.strip()
    ]
    blocker_families = sorted({value.split(":", 1)[0] for value in declared})
    blockers = [
        "tz_completion_report_failed:unsatisfied_item_count="
        + (str(unsatisfied_count) if isinstance(unsatisfied_count, int) else "unknown"),
        f"tz_completion_report_failed:blocker_count={len(declared)}",
    ]
    if blocker_families:
        blockers.append(
            "tz_completion_report_failed:blocker_families="
            + ",".join(blocker_families)
        )
    if declared:
        blockers.append(
            "tz_completion_report_failed:blocker_examples="
            + "|".join(declared[:8])
        )
    return blockers


def finalize_semantic_output_step(
    run_root: str | Path,
    candidate_path: str | Path,
) -> dict[str, Any]:
    """Build and record the exact no-TZ completion report deterministically."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SEMANTIC_OUTPUT_STEP:
        raise ValueError("semantic_finalize_requires_current_semantic_output_step")
    route = read_data(root / "route-card.yaml")
    active_steps = {
        str(step.get("id"))
        for step in route.get("steps", [])
        if isinstance(step, dict)
        and step.get("status") not in {"not_applicable", "deferred"}
    }
    tz_steps = {
        "generate-seo-task",
        "parse-seomeat-general-report",
        "parse-seomeat-competitor-tz",
        "parse-seomeat-recommended-phrases",
        "parse-seomeat-zone-semantic-report",
        "normalize-seo-tz-contract",
    }
    if active_steps & tz_steps:
        return _finalize_tz_semantic_output_step(root, candidate_path)

    workspace = root.parent.parent
    candidate = Path(candidate_path)
    if not candidate.is_absolute():
        candidate = workspace / candidate
    candidate = candidate.resolve()
    if not candidate.is_file() or workspace not in candidate.parents:
        raise ValueError("semantic_finalize_candidate_missing_or_outside_workspace")
    writer_info = _latest_passed_candidate_info(root, (WRITE_CONTENT_STEP,))
    if writer_info is None:
        raise ValueError("semantic_finalize_writer_attempt_missing")
    writer_attempt, _ = writer_info
    candidate_sha256 = sha256_file(candidate)
    if candidate_sha256 != writer_attempt.get("candidate_sha256"):
        raise ValueError("semantic_finalize_candidate_writer_hash_mismatch")

    text = candidate.read_bytes().decode("utf-8")
    report = build_tz_completion_report(text, language="ru")
    validation = validate_tz_completion_report(report, text, language="ru")
    if validation.get("status") != "pass":
        raise ValueError(
            "semantic_finalize_report_invalid:"
            + ",".join(validation.get("blockers", []))
        )
    if report.get("mode") != "no_tz" or report.get("status") != "pass":
        raise ValueError("semantic_finalize_no_tz_report_not_passed")

    execution_number = len(load_attempts(root, SEMANTIC_OUTPUT_STEP)) + 1
    output = (
        root
        / "steps"
        / SEMANTIC_OUTPUT_STEP
        / "working"
        / f"tz-completion-report-{execution_number}.json"
    )
    write_json(output, report)
    producer = _issue_automatic_execution_identity(
        root,
        "producer",
        label=f"semantic-finalize:{execution_number}:producer",
    )
    checker = _issue_automatic_execution_identity(
        root,
        "checker",
        label=f"semantic-finalize:{execution_number}:checker",
    )
    attempt = record_step_attempt(
        root,
        SEMANTIC_OUTPUT_STEP,
        producer["execution_id"],
        candidate,
        {
            "checker_run_id": checker["execution_id"],
            "candidate_sha256": candidate_sha256,
            "agent_verdict": "pass",
            "independent": True,
            "deterministic_verdict": "pass",
            "unresolved_blockers": [],
            "final_content_sha256": candidate_sha256,
            "runtime_generated_completion_report": True,
            "tz_completion_report": {
                "ref": output.relative_to(root).as_posix(),
                "file_sha256": sha256_file(output),
                "report_sha256": report["report_sha256"],
                "status": report["status"],
            },
        },
        producer_identity_token=producer["token"],
        checker_identity_token=checker["token"],
    )
    return {
        "schema_version": 1,
        "artifact_type": "semantic_finalize_result",
        "completion_report": str(output),
        "completion_report_sha256": report.get("report_sha256"),
        "attempt": attempt,
        "next_action": next_action(root),
    }


def _semantic_output_managed_paths(
    root: Path,
    execution_number: int,
) -> dict[str, Path]:
    working = root / "steps" / SEMANTIC_OUTPUT_STEP / "working"
    return {
        "state": working / f"managed-preparation-{execution_number}.json",
        "normalized_intake": working / f"normalized-intake-{execution_number}.json",
        "base_coverage": working / f"base-coverage-{execution_number}.json",
        "reviewed_coverage": working / f"reviewed-coverage-{execution_number}.json",
        "rebuilt_coverage": working / f"rebuilt-coverage-{execution_number}.json",
        "reconciliation": working / f"reconciliation-{execution_number}.json",
        "completion": working / f"tz-completion-report-{execution_number}.json",
    }


def _materialize_semantic_output_intake(
    root: Path,
    execution_number: int,
    intake: dict[str, Any],
    source_path: Path | None = None,
) -> Path:
    """Persist the canonical intake and its Contract v2 ledger bundle."""

    path = _semantic_output_managed_paths(root, execution_number)[
        "normalized_intake"
    ]
    if path.is_symlink():
        raise ValueError("semantic_output_normalized_intake_symlink_forbidden")
    if intake.get("schema_version") != 2:
        if path.is_file():
            existing = read_data(path)
            if existing != intake:
                raise ValueError("semantic_output_normalized_intake_changed")
            return path
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, intake)
        return path

    if source_path is None:
        raise ValueError("semantic_output_contract_v2_source_required")
    source = source_path.resolve()
    if (
        not source.is_file()
        or root not in source.parents
        or _path_contains_symlink(source, root)
    ):
        raise ValueError("semantic_output_contract_v2_source_invalid")
    source_manifest = read_data(source)
    if (
        not isinstance(source_manifest, dict)
        or source_manifest.get("schema_version") != 2
        or source_manifest.get("artifact_type") != NORMALIZED_INTAKE
    ):
        raise ValueError("semantic_output_contract_v2_manifest_invalid")
    try:
        source_hydrated = load_seomeat_tz_bundle(source, hydrate=True)
    except (ValueError, FileNotFoundError, OSError) as exc:
        raise ValueError(
            "semantic_output_contract_v2_source_bundle_invalid:"
            + type(exc).__name__
        ) from exc
    if source_hydrated != intake:
        raise ValueError("semantic_output_contract_v2_source_changed")

    target_manifest: dict[str, Any]
    if path.is_file():
        existing = read_data(path)
        if not isinstance(existing, dict):
            raise ValueError("semantic_output_normalized_intake_changed")
        try:
            existing_hydrated = load_seomeat_tz_bundle(path, hydrate=True)
        except (ValueError, FileNotFoundError, OSError):
            if existing != source_manifest and existing != intake:
                raise ValueError("semantic_output_normalized_intake_changed")
            if existing == intake and existing != source_manifest:
                path = path.with_name(
                    f"{path.stem}-bundle{path.suffix}"
                )
                if path.is_symlink():
                    raise ValueError(
                        "semantic_output_normalized_intake_symlink_forbidden"
                    )
                if path.is_file():
                    try:
                        recovered = load_seomeat_tz_bundle(
                            path,
                            hydrate=True,
                        )
                    except (ValueError, FileNotFoundError, OSError) as exc:
                        raise ValueError(
                            "semantic_output_contract_v2_recovery_changed"
                        ) from exc
                    if recovered != intake:
                        raise ValueError(
                            "semantic_output_contract_v2_recovery_changed"
                        )
                    return path
                atomic_write_bytes(path, source.read_bytes())
                target_manifest = source_manifest
            else:
                target_manifest = existing
        else:
            if existing_hydrated != intake:
                raise ValueError("semantic_output_normalized_intake_changed")
            return path
    else:
        atomic_write_bytes(path, source.read_bytes())
        target_manifest = source_manifest

    if target_manifest.get("ledgers") != source_manifest.get("ledgers"):
        raise ValueError("semantic_output_contract_v2_ledger_manifest_changed")
    for ledger_name in (ROW_LEDGER, ITEM_LEDGER):
        descriptor = source_manifest.get("ledgers", {}).get(ledger_name, {})
        relative = Path(str(descriptor.get("path") or ""))
        if (
            relative.is_absolute()
            or not relative.parts
            or ".." in relative.parts
        ):
            raise ValueError(
                f"semantic_output_contract_v2_ledger_path_invalid:{ledger_name}"
            )
        source_ledger = (source.parent / relative).resolve()
        target_ledger = (path.parent / relative).resolve()
        if (
            source.parent not in source_ledger.parents
            or path.parent not in target_ledger.parents
            or not source_ledger.is_file()
            or _path_contains_symlink(source_ledger, root)
        ):
            raise ValueError(
                f"semantic_output_contract_v2_ledger_source_invalid:{ledger_name}"
            )
        expected_sha = descriptor.get("sha256")
        expected_size = descriptor.get("size")
        if (
            sha256_file(source_ledger) != expected_sha
            or source_ledger.stat().st_size != expected_size
        ):
            raise ValueError(
                f"semantic_output_contract_v2_ledger_source_changed:{ledger_name}"
            )
        if target_ledger.is_file():
            if (
                sha256_file(target_ledger) != expected_sha
                or target_ledger.stat().st_size != expected_size
            ):
                raise ValueError(
                    f"semantic_output_contract_v2_ledger_target_changed:{ledger_name}"
                )
        else:
            atomic_write_bytes(target_ledger, source_ledger.read_bytes())
        if (
            sha256_file(target_ledger) != expected_sha
            or target_ledger.stat().st_size != expected_size
        ):
            raise RuntimeError(
                f"semantic_output_contract_v2_ledger_copy_failed:{ledger_name}"
            )
    try:
        materialized = load_seomeat_tz_bundle(path, hydrate=True)
    except (ValueError, FileNotFoundError, OSError) as exc:
        raise ValueError(
            "semantic_output_contract_v2_materialization_invalid:"
            + type(exc).__name__
        ) from exc
    if materialized != intake:
        raise ValueError("semantic_output_contract_v2_materialization_changed")
    return path


def _validate_semantic_output_managed_state(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("semantic_output_managed_state_object_required")
    if value.get("schema_version") != 1:
        raise ValueError("semantic_output_managed_state_schema_invalid")
    if value.get("artifact_type") != "semantic_output_managed_preparation":
        raise ValueError("semantic_output_managed_state_type_invalid")
    claimed = value.get("preparation_sha256")
    payload = dict(value)
    payload.pop("preparation_sha256", None)
    if not isinstance(claimed, str) or stable_hash(payload) != claimed:
        raise ValueError("semantic_output_managed_state_hash_invalid")
    return value


def _semantic_output_candidate(root: Path, candidate_path: str | Path) -> Path:
    workspace = root.parent.parent
    candidate = Path(candidate_path)
    if not candidate.is_absolute():
        candidate = workspace / candidate
    candidate = candidate.resolve()
    if not candidate.is_file() or workspace not in candidate.parents:
        raise ValueError("semantic_output_candidate_missing_or_outside_workspace")
    writer_info = _latest_passed_candidate_info(root, (WRITE_CONTENT_STEP,))
    if writer_info is None:
        raise ValueError("semantic_output_writer_attempt_missing")
    writer_attempt, _ = writer_info
    if sha256_file(candidate) != writer_attempt.get("candidate_sha256"):
        raise ValueError("semantic_output_candidate_writer_hash_mismatch")
    return candidate


def _semantic_output_dependencies(root: Path) -> dict[str, Any]:
    active_steps = _active_run_steps(root)
    intake, source_binding, source_blockers = _latest_semantic_fitness_source(
        root,
        active_steps,
    )
    if source_blockers:
        raise ValueError(
            "semantic_output_intake_blocked:" + ",".join(source_blockers)
        )
    design_info = _latest_passed_candidate_info(
        root,
        (SEMANTIC_ARCHITECTURE_STEP,),
    )
    if design_info is None:
        raise ValueError("semantic_output_design_attempt_missing")
    design_attempt, design_path = design_info
    design = read_data(design_path)
    design_validation = validate_semantic_design(intake, design)
    if design_validation.get("status") != "pass":
        raise ValueError(
            "semantic_output_design_invalid:"
            + ",".join(design_validation.get("blockers", []))
        )
    writer_info = _latest_passed_candidate_info(
        root,
        (SEMANTIC_STRATEGY_STEP,),
    )
    if writer_info is None:
        raise ValueError("semantic_output_writer_pack_attempt_missing")
    writer_attempt, writer_path = writer_info
    writer_pack = read_data(writer_path)
    writer_validation = validate_writer_ready_semantic_pack(
        writer_pack,
        intake=intake,
        design=design,
    )
    if writer_validation.get("status") != "pass":
        raise ValueError(
            "semantic_output_writer_pack_invalid:"
            + ",".join(writer_validation.get("blockers", []))
        )
    intake_path = _safe_relative_file(
        root,
        source_binding.get("source_candidate_ref"),
        role="semantic_output_intake_candidate",
    )
    return {
        "intake": intake,
        "intake_path": intake_path,
        "intake_sha256": source_binding.get("source_candidate_sha256"),
        "design": design,
        "design_path": design_path,
        "design_sha256": design_attempt.get("candidate_sha256"),
        "writer_pack": writer_pack,
        "writer_pack_path": writer_path,
        "writer_pack_sha256": writer_attempt.get("candidate_sha256"),
    }


def _semantic_concept_key(row: dict[str, Any]) -> str:
    """Return a stable grouping key without topic-specific dictionaries."""

    source = str(row.get("semantic_concept") or row.get("text") or "")
    return " ".join(re.findall(r"[\w]+", source.casefold(), flags=re.UNICODE))


def _semantic_output_review_groups(
    phrase_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Collapse equal semantic concepts while retaining every source item ID."""

    grouped: dict[str, list[dict[str, Any]]] = {}
    order: list[str] = []
    for row in phrase_rows:
        key = _semantic_concept_key(row) or f"item:{row.get('item_id')}"
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(row)
    return [
        {"representative": grouped[key][0], "members": grouped[key]}
        for key in order
    ]


def _apply_deterministic_phrase_closures(
    coverage: dict[str, Any],
) -> set[str]:
    """Close every phrase backed by deterministic sentence-level evidence."""

    closed: set[str] = set()
    for row in coverage.get("rows", []):
        if not isinstance(row, dict) or row.get("status") != "needs_semantic_review":
            continue
        if row.get("match_method") not in {
            "exact_literal",
            "casefold_literal",
            "morphology_contiguous",
            "bounded_morphology_ordered",
            "bounded_morphology_unordered",
            "sentence_lemma_unordered",
        }:
            continue
        evidence = row.get("primary_evidence")
        quote = evidence.get("matched_text") if isinstance(evidence, dict) else None
        item_id = str(row.get("item_id") or "")
        if not item_id or not isinstance(quote, str) or not quote.strip():
            continue
        row["status"] = "covered"
        row["deterministic_role"] = "phrase_hard_gate"
        row["deterministic_phrase_closure"] = {
            "status": "covered",
            "method": row["match_method"],
            "evidence_quote": quote.strip(),
        }
        closed.add(item_id)
    return closed


def _reusable_semantic_output_reviews(
    root: Path,
    *,
    text: str,
    writer_pack_sha256: str,
) -> dict[str, dict[str, Any]]:
    """Reuse passed reviews only while the bound evidence quote still exists."""

    reusable: dict[str, dict[str, Any]] = {}
    state_paths = list(
        (root / "steps" / SEMANTIC_OUTPUT_STEP / "working").glob(
            "managed-preparation-*.json"
        )
    ) + list(
        (root / "steps" / "_invalidated").glob(
            "*/verify-semantic-output/working/managed-preparation-*.json"
        )
    )
    for state_path in sorted(state_paths):
        try:
            state = _validate_semantic_output_managed_state(read_data(state_path))
        except (OSError, TypeError, ValueError):
            continue
        if state.get("writer_pack_sha256") != writer_pack_sha256:
            continue
        reviewed_path = state_path.parent / (
            f"reviewed-coverage-{state.get('execution_number')}.json"
        )
        if not reviewed_path.is_file():
            continue
        try:
            reviewed = read_data(reviewed_path)
        except (OSError, TypeError, ValueError):
            continue
        for row in reviewed.get("rows", []):
            if not isinstance(row, dict):
                continue
            item_id = str(row.get("item_id") or "")
            quote = row.get("semantic_evidence_quote")
            if (
                item_id
                and row.get("semantic_review_verdict") == "COVERED"
                and row.get("semantic_review_independent") is True
                and isinstance(quote, str)
                and quote.strip()
                and quote in text
            ):
                reusable[item_id] = {
                    field: row[field]
                    for field in (
                        "semantic_review_verdict",
                        "semantic_review_independent",
                        "semantic_reviewer_run_id",
                        "semantic_evidence_quote",
                        "semantic_evidence_section_id",
                        "semantic_evidence_occurrence",
                    )
                    if field in row
                }
    return reusable


def _semantic_output_preparation_result(
    root: Path,
    state: dict[str, Any],
    *,
    already_prepared: bool = False,
) -> dict[str, Any]:
    chunks: list[dict[str, Any]] = []
    for chunk in state.get("chunks", []):
        projection = (root / chunk["projection_ref"]).resolve()
        review_output = (root / chunk["review_output_ref"]).resolve()
        prompt = (
            "Act as a fresh independent semantic coverage reviewer for one "
            "closed chunk. Read only the exact projection at "
            f"{projection}. Compare every semantic_concept with the exact "
            "final_content embedded in that projection. For every item, write "
            "item_id, verdict, and a non-empty reviewer_note that briefly "
            "explains the decision. For COVERED, also copy a short exact "
            "contiguous evidence_quote from final_content; the runtime rejects "
            "paraphrased or absent quotes. Use MISSING when the idea is not "
            "actually expressed. Do not edit the article, other chunks, or "
            "Run Pack receipts. Write exactly one compact JSON object with the "
            "projection's reviewer_run_id and an items array to "
            f"{review_output}; include every projected item exactly once and "
            "no other item. Write it as one complete file operation; if you "
            "use apply_patch, target that file only once in the call."
        )
        chunks.append({
            "chunk_id": chunk["chunk_id"],
            "item_count": chunk["item_count"],
            "projection": str(projection),
            "projection_sha256": chunk["projection_sha256"],
            "review_output": str(review_output),
            "reviewer_run_id": chunk["reviewer_run_id"],
            "spawn_agent_call": {
                "fork_turns": "none",
                "message": prompt,
                "task_name": _managed_reviewer_task_name(
                    "semantic_output_review",
                    state,
                    f"{chunk['chunk_index']:03d}",
                ),
            },
        })
    result: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "semantic_output_managed_prepared",
        "execution_number": state["execution_number"],
        "candidate": state["candidate"],
        "candidate_sha256": state["candidate_sha256"],
        "phrase_item_count": state["phrase_item_count"],
        "deterministic_closed_item_count": state.get(
            "deterministic_closed_item_count", 0
        ),
        "reused_review_item_count": state.get("reused_review_item_count", 0),
        "model_review_concept_count": state.get("model_review_concept_count", 0),
        "already_prepared": already_prepared,
        "reviewed_coverage_output": str(
            (root / state["reviewed_coverage_ref"]).resolve()
        ),
        "finalize_command": (
            "semantic-finalize --run-root RUN_ROOT --candidate FINAL_CONTENT"
        ),
    }
    if not chunks:
        result.update({
            "review_mode": "not_applicable_no_keep_phrases",
            "next_required_action": "run_semantic_finalize",
        })
        return result
    result.update({
        "main_agent_must_not_write_chunk_reviews": True,
        "required_host_recipient": "functions.collaboration.spawn_agent",
        "next_required_action": "spawn_reviewers_wait_merge_then_finalize",
        "review_orchestration": {
            "review_mode": "fresh_subagent_chunks",
            "max_concurrency": SEMANTIC_REVIEW_CHUNK_MAX_CONCURRENCY,
            "chunks": chunks,
            "merge_command": "semantic-output-chunks-merge --run-root RUN_ROOT",
            "orchestration_instruction": (
                "Call every chunk spawn_agent_call directly through "
                "functions.collaboration.spawn_agent, with at most three "
                "active at once. Wait until every child is terminal and every "
                "review_output exists. The parent must not author or repair a "
                "chunk review. Then run merge_command followed by "
                "finalize_command."
            ),
        },
    })
    return result


def prepare_semantic_output_step(
    run_root: str | Path,
    candidate_path: str | Path,
) -> dict[str, Any]:
    """Prepare closed independent-review chunks for final semantic coverage."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SEMANTIC_OUTPUT_STEP:
        raise ValueError("semantic_output_prepare_requires_current_step")
    execution_number = len(load_attempts(root, SEMANTIC_OUTPUT_STEP)) + 1
    if execution_number > 3:
        raise RuntimeError("semantic output is blocked after three executions")
    paths = _semantic_output_managed_paths(root, execution_number)
    candidate = _semantic_output_candidate(root, candidate_path)
    candidate_sha256 = sha256_file(candidate)
    if paths["state"].is_file():
        state = _validate_semantic_output_managed_state(read_data(paths["state"]))
        if (
            state.get("candidate") != str(candidate)
            or state.get("candidate_sha256") != candidate_sha256
        ):
            raise ValueError("semantic_output_prepared_candidate_changed")
        for field in ("base_coverage",):
            path = (root / state[f"{field}_ref"]).resolve()
            if not path.is_file() or sha256_file(path) != state[f"{field}_sha256"]:
                raise ValueError(f"semantic_output_prepared_{field}_changed")
        return _semantic_output_preparation_result(
            root,
            state,
            already_prepared=True,
        )

    dependencies = _semantic_output_dependencies(root)
    writer_pack = dependencies["writer_pack"]
    normalized_intake_path = _materialize_semantic_output_intake(
        root,
        execution_number,
        dependencies["intake"],
        dependencies["intake_path"],
    )
    text = candidate.read_bytes().decode("utf-8")
    coverage = check_semantic_coverage(
        text,
        writer_pack_coverage_requirements(writer_pack),
        "ru",
    )
    deterministic_closed_ids = _apply_deterministic_phrase_closures(coverage)
    reusable_reviews = _reusable_semantic_output_reviews(
        root,
        text=text,
        writer_pack_sha256=str(dependencies["writer_pack_sha256"]),
    )
    coverage_by_id = {
        str(row.get("item_id") or ""): row
        for row in coverage.get("rows", [])
        if isinstance(row, dict)
    }
    for item_id, review_fields in reusable_reviews.items():
        row = coverage_by_id.get(item_id)
        if row is not None and item_id not in deterministic_closed_ids:
            row.update(review_fields)
            row["status"] = "covered"
            row["review_reused_after_content_revision"] = True
    paths["state"].parent.mkdir(parents=True, exist_ok=True)
    write_json(paths["base_coverage"], coverage)
    all_phrase_rows = [
        row for row in writer_pack.get("phrases", []) if isinstance(row, dict)
    ]
    phrase_ids = [str(row.get("item_id", "")) for row in all_phrase_rows]
    if (
        any(not item_id for item_id in phrase_ids)
        or len(phrase_ids) != len(set(phrase_ids))
    ):
        raise ValueError("semantic_output_phrase_inventory_invalid")
    phrase_rows = [
        row
        for row in all_phrase_rows
        if str(row.get("item_id") or "") not in deterministic_closed_ids
        and str(row.get("item_id") or "") not in reusable_reviews
    ]
    review_groups = _semantic_output_review_groups(phrase_rows)
    chunks: list[dict[str, Any]] = []
    chunk_count = (
        len(review_groups) + SEMANTIC_OUTPUT_REVIEW_CHUNK_SIZE - 1
    ) // SEMANTIC_OUTPUT_REVIEW_CHUNK_SIZE
    for offset in range(0, len(review_groups), SEMANTIC_OUTPUT_REVIEW_CHUNK_SIZE):
        index = offset // SEMANTIC_OUTPUT_REVIEW_CHUNK_SIZE + 1
        chunk_id = f"semantic-output-{index:03d}"
        projection_path = (
            paths["state"].parent
            / f"review-chunk-{index:03d}-projection-{execution_number}.json"
        )
        review_output = (
            paths["state"].parent
            / f"review-chunk-{index:03d}-result-{execution_number}.json"
        )
        reviewer = _issue_automatic_execution_identity(
            root,
            "checker",
            label=f"semantic-output-review:{execution_number}:{index}",
        )
        selected_groups = review_groups[
            offset : offset + SEMANTIC_OUTPUT_REVIEW_CHUNK_SIZE
        ]
        projection: dict[str, Any] = {
            "schema_version": 1,
            "artifact_type": "semantic_coverage_review_chunk_projection",
            "chunk_id": chunk_id,
            "chunk_index": index,
            "chunk_count": chunk_count,
            "candidate_sha256": candidate_sha256,
            "writer_ready_semantic_pack_sha256": writer_pack.get("export_sha256"),
            "reviewer_run_id": reviewer["execution_id"],
            "final_content": text,
            "items": [
                {
                    "item_id": str(group["representative"].get("item_id", "")),
                    "member_item_ids": [
                        str(row.get("item_id", "")) for row in group["members"]
                    ],
                    "source_text": group["representative"].get("text"),
                    "semantic_concept": group["representative"].get("semantic_concept"),
                    "semantic_role": group["representative"].get("semantic_role"),
                    "target_blocks": sorted({
                        str(block)
                        for row in group["members"]
                        for block in row.get("target_blocks", [])
                    }),
                }
                for group in selected_groups
            ],
            "review_contract": {
                "verdict": "COVERED|MISSING",
                "covered_requires_exact_contiguous_evidence_quote": True,
                "missing_requires_item_specific_reviewer_note": True,
                "every_projected_item_exactly_once": True,
                "parent_must_not_author_or_repair_review": True,
            },
        }
        projection["projection_sha256"] = stable_hash(projection)
        write_json(projection_path, projection)
        chunks.append({
            "chunk_id": chunk_id,
            "chunk_index": index,
            "item_count": len(selected_groups),
            "source_item_count": sum(
                len(group["members"]) for group in selected_groups
            ),
            "projection_ref": projection_path.relative_to(root).as_posix(),
            "projection_sha256": sha256_file(projection_path),
            "review_output_ref": review_output.relative_to(root).as_posix(),
            "reviewer_run_id": reviewer["execution_id"],
        })
    if not chunks:
        write_json(paths["reviewed_coverage"], coverage)
    state: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "semantic_output_managed_preparation",
        "execution_number": execution_number,
        "candidate": str(candidate),
        "candidate_sha256": candidate_sha256,
        "intake_ref": normalized_intake_path.relative_to(root).as_posix(),
        "intake_sha256": dependencies["intake_sha256"],
        "intake_file_sha256": sha256_file(normalized_intake_path),
        "design_ref": dependencies["design_path"].relative_to(root).as_posix(),
        "design_sha256": dependencies["design_sha256"],
        "writer_pack_ref": dependencies["writer_pack_path"].relative_to(root).as_posix(),
        "writer_pack_sha256": dependencies["writer_pack_sha256"],
        "base_coverage_ref": paths["base_coverage"].relative_to(root).as_posix(),
        "base_coverage_sha256": sha256_file(paths["base_coverage"]),
        "reviewed_coverage_ref": paths["reviewed_coverage"].relative_to(root).as_posix(),
        "phrase_item_count": len(all_phrase_rows),
        "deterministic_closed_item_count": len(deterministic_closed_ids),
        "reused_review_item_count": len(reusable_reviews),
        "model_review_concept_count": len(review_groups),
        "chunks": chunks,
    }
    state["preparation_sha256"] = stable_hash(state)
    write_json(paths["state"], state)
    return _semantic_output_preparation_result(root, state)


def merge_semantic_output_review_chunks(
    run_root: str | Path,
) -> dict[str, Any]:
    """Validate child reviews and attach them to deterministic coverage rows."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SEMANTIC_OUTPUT_STEP:
        raise ValueError("semantic_output_chunk_merge_requires_current_step")
    execution_number = len(load_attempts(root, SEMANTIC_OUTPUT_STEP)) + 1
    paths = _semantic_output_managed_paths(root, execution_number)
    if not paths["state"].is_file():
        raise ValueError("semantic_output_chunk_merge_preparation_missing")
    state = _validate_semantic_output_managed_state(read_data(paths["state"]))
    candidate = Path(state["candidate"])
    if not candidate.is_file() or sha256_file(candidate) != state["candidate_sha256"]:
        raise ValueError("semantic_output_chunk_merge_candidate_changed")
    text = candidate.read_bytes().decode("utf-8")
    coverage = read_data(root / state["base_coverage_ref"])
    coverage_by_id = {
        str(row.get("item_id", "")): row
        for row in coverage.get("rows", [])
        if isinstance(row, dict)
    }
    reviewed_ids: set[str] = set()
    review_errors: dict[str, list[str]] = {
        "invalid_verdict": [],
        "missing_reviewer_note": [],
        "invalid_evidence_quote": [],
    }
    for chunk in state.get("chunks", []):
        projection_path = (root / chunk["projection_ref"]).resolve()
        if (
            not projection_path.is_file()
            or sha256_file(projection_path) != chunk["projection_sha256"]
        ):
            raise ValueError(
                f"semantic_output_chunk_projection_changed:{chunk['chunk_id']}"
            )
        projection = read_data(projection_path)
        review_path = (root / chunk["review_output_ref"]).resolve()
        if not review_path.is_file():
            raise ValueError(
                f"semantic_output_chunk_review_missing:{chunk['chunk_id']}"
            )
        review = read_data(review_path)
        if not isinstance(review, dict) or review.get("reviewer_run_id") != chunk[
            "reviewer_run_id"
        ]:
            raise ValueError(
                f"semantic_output_chunk_reviewer_invalid:{chunk['chunk_id']}"
            )
        output_items = review.get("items")
        if not isinstance(output_items, list) or any(
            not isinstance(item, dict) for item in output_items
        ):
            raise ValueError(
                f"semantic_output_chunk_items_required:{chunk['chunk_id']}"
            )
        expected_ids = [item["item_id"] for item in projection["items"]]
        actual_ids = [str(item.get("item_id", "")) for item in output_items]
        if (
            any(not item_id for item_id in actual_ids)
            or len(actual_ids) != len(set(actual_ids))
            or set(actual_ids) != set(expected_ids)
        ):
            raise ValueError(
                f"semantic_output_chunk_inventory_invalid:{chunk['chunk_id']}"
            )
        output_by_id = {str(item["item_id"]): item for item in output_items}
        projection_by_id = {
            str(item["item_id"]): item for item in projection["items"]
        }
        for item_id in expected_ids:
            decision = output_by_id[item_id]
            verdict = decision.get("verdict")
            note = decision.get("reviewer_note")
            if verdict not in {"COVERED", "MISSING"}:
                review_errors["invalid_verdict"].append(item_id)
            if not isinstance(note, str) or not note.strip():
                review_errors["missing_reviewer_note"].append(item_id)
            quote = decision.get("evidence_quote")
            if verdict == "COVERED":
                if not isinstance(quote, str) or not quote.strip() or quote not in text:
                    review_errors["invalid_evidence_quote"].append(item_id)
            if any(item_id in item_ids for item_ids in review_errors.values()):
                continue
            member_ids = projection_by_id[item_id].get(
                "member_item_ids", [item_id]
            )
            for member_id in member_ids:
                row = coverage_by_id.get(str(member_id))
                if row is None:
                    raise ValueError(
                        f"semantic_output_coverage_row_missing:{member_id}"
                    )
                row["semantic_review_verdict"] = verdict
                row["semantic_review_independent"] = True
                row["semantic_reviewer_run_id"] = chunk["reviewer_run_id"]
                row["semantic_review_representative_item_id"] = item_id
                if verdict == "COVERED":
                    row["semantic_evidence_quote"] = quote.strip()
                    row["semantic_evidence_occurrence"] = text.count(quote)
                reviewed_ids.add(str(member_id))
    active_review_errors = {
        error_type: sorted(set(item_ids))
        for error_type, item_ids in review_errors.items()
        if item_ids
    }
    if active_review_errors:
        error_report = {
            "schema_version": 1,
            "artifact_type": "semantic_output_review_merge_errors",
            "execution_number": execution_number,
            "error_count": sum(
                len(item_ids) for item_ids in active_review_errors.values()
            ),
            "errors": active_review_errors,
        }
        error_report["report_sha256"] = stable_hash(error_report)
        error_path = (
            root
            / "steps"
            / SEMANTIC_OUTPUT_STEP
            / "working"
            / f"review-merge-errors-{execution_number}.json"
        )
        write_json(error_path, error_report)
        relative_error_path = error_path.relative_to(root).as_posix()
        counts = ",".join(
            f"{error_type}={len(item_ids)}"
            for error_type, item_ids in active_review_errors.items()
        )
        raise ValueError(
            "semantic_output_review_batch_invalid:"
            f"{counts}:read={relative_error_path}"
        )
    expected_review_ids = {
        str(member_id)
        for chunk in state.get("chunks", [])
        for item in read_data(root / chunk["projection_ref"])["items"]
        for member_id in item.get("member_item_ids", [item["item_id"]])
    }
    if reviewed_ids != expected_review_ids:
        raise ValueError("semantic_output_review_inventory_incomplete")
    coverage.pop("report_sha256", None)
    coverage["report_sha256"] = stable_hash(coverage)
    write_json(paths["reviewed_coverage"], coverage)
    return {
        "schema_version": 1,
        "artifact_type": "semantic_output_chunk_merge_result",
        "chunk_count": len(state.get("chunks", [])),
        "item_count": len(reviewed_ids),
        "reviewed_coverage": str(paths["reviewed_coverage"]),
        "reviewed_coverage_sha256": sha256_file(paths["reviewed_coverage"]),
        "next_required_action": "run_semantic_finalize",
        "finalize_command": (
            "semantic-finalize --run-root RUN_ROOT --candidate FINAL_CONTENT"
        ),
    }


def _finalize_tz_semantic_output_step(
    root: Path,
    candidate_path: str | Path,
) -> dict[str, Any]:
    candidate = _semantic_output_candidate(root, candidate_path)
    candidate_sha256 = sha256_file(candidate)
    execution_number = len(load_attempts(root, SEMANTIC_OUTPUT_STEP)) + 1
    paths = _semantic_output_managed_paths(root, execution_number)
    if not paths["state"].is_file():
        raise ValueError("semantic_output_finalize_preparation_missing")
    state = _validate_semantic_output_managed_state(read_data(paths["state"]))
    if (
        state.get("candidate") != str(candidate)
        or state.get("candidate_sha256") != candidate_sha256
    ):
        raise ValueError("semantic_output_finalize_candidate_changed")
    if not paths["reviewed_coverage"].is_file():
        raise ValueError("semantic_output_finalize_reviewed_coverage_missing")
    dependencies = _semantic_output_dependencies(root)
    expected_dependency_hashes = {
        "intake_sha256": dependencies["intake_sha256"],
        "design_sha256": dependencies["design_sha256"],
        "writer_pack_sha256": dependencies["writer_pack_sha256"],
    }
    for field, expected in expected_dependency_hashes.items():
        if state.get(field) != expected:
            raise ValueError(f"semantic_output_finalize_dependency_changed:{field}")
    normalized_intake_path = _materialize_semantic_output_intake(
        root,
        execution_number,
        dependencies["intake"],
        dependencies["intake_path"],
    )
    text = candidate.read_bytes().decode("utf-8")
    reviewed_coverage = read_data(paths["reviewed_coverage"])
    rebuilt_coverage = rebuild_final_coverage_from_text(
        text,
        dependencies["writer_pack"],
        reviewed_coverage,
        candidate_sha256,
    )
    write_json(paths["rebuilt_coverage"], rebuilt_coverage)
    reconciliation = build_final_semantic_reconciliation(
        dependencies["intake"],
        dependencies["design"],
        dependencies["writer_pack"],
        rebuilt_coverage,
        candidate_sha256,
    )
    reconciliation_validation = validate_final_semantic_reconciliation(
        reconciliation,
        intake=dependencies["intake"],
        design=dependencies["design"],
        writer_pack=dependencies["writer_pack"],
        coverage_report=rebuilt_coverage,
        final_content_sha256=candidate_sha256,
    )
    if reconciliation_validation.get("status") != "pass":
        raise ValueError(
            "semantic_output_reconciliation_invalid:"
            + ",".join(reconciliation_validation.get("blockers", []))
        )
    write_json(paths["reconciliation"], reconciliation)
    completion = build_tz_completion_report(
        text,
        writer_ready_semantic_pack=dependencies["writer_pack"],
        final_semantic_reconciliation=reconciliation,
        normalized_intake=dependencies["intake"],
        semantic_design=dependencies["design"],
        semantic_coverage_report=rebuilt_coverage,
        language="ru",
    )
    completion_validation = validate_tz_completion_report(
        completion,
        text,
        writer_ready_semantic_pack=dependencies["writer_pack"],
        final_semantic_reconciliation=reconciliation,
        normalized_intake=dependencies["intake"],
        semantic_design=dependencies["design"],
        semantic_coverage_report=rebuilt_coverage,
        language="ru",
    )
    if completion_validation.get("status") != "pass":
        raise ValueError(
            "semantic_output_completion_invalid:"
            + ",".join(completion_validation.get("blockers", []))
        )
    write_json(paths["completion"], completion)
    passed = (
        reconciliation.get("status") == "pass"
        and completion.get("status") == "pass"
    )
    unresolved_blockers = _tz_completion_runtime_blockers(completion)
    producer = _issue_automatic_execution_identity(
        root,
        "producer",
        label=f"semantic-output-finalize:{execution_number}:producer",
    )
    checker = _issue_automatic_execution_identity(
        root,
        "checker",
        label=f"semantic-output-finalize:{execution_number}:checker",
    )
    attempt = record_step_attempt(
        root,
        SEMANTIC_OUTPUT_STEP,
        producer["execution_id"],
        candidate,
        {
            "checker_run_id": checker["execution_id"],
            "candidate_sha256": candidate_sha256,
            "agent_verdict": "pass" if passed else "fail",
            "independent": True,
            "deterministic_verdict": "pass" if passed else "fail",
            "unresolved_blockers": unresolved_blockers,
            "final_content_sha256": candidate_sha256,
            "runtime_generated_completion_report": True,
            "tz_completion_report": {
                "ref": paths["completion"].relative_to(root).as_posix(),
                "file_sha256": sha256_file(paths["completion"]),
                "report_sha256": completion["report_sha256"],
                "status": completion["status"],
            },
            "semantic_completion_dependencies": {
                "writer_pack_ref": state["writer_pack_ref"],
                "reconciliation_ref": paths["reconciliation"].relative_to(root).as_posix(),
                "intake_ref": normalized_intake_path.relative_to(root).as_posix(),
                "design_ref": state["design_ref"],
                "coverage_report_ref": paths["rebuilt_coverage"].relative_to(root).as_posix(),
            },
        },
        producer_identity_token=producer["token"],
        checker_identity_token=checker["token"],
    )
    return {
        "schema_version": 1,
        "artifact_type": "semantic_finalize_result",
        "reviewed_coverage": str(paths["reviewed_coverage"]),
        "rebuilt_coverage": str(paths["rebuilt_coverage"]),
        "reconciliation": str(paths["reconciliation"]),
        "completion_report": str(paths["completion"]),
        "completion_report_sha256": completion.get("report_sha256"),
        "attempt": attempt,
        "next_action": next_action(root),
    }


def _blueprint_review_working_paths(
    root: Path,
    execution_number: int,
) -> dict[str, Path]:
    working = root / "steps" / BLUEPRINT_STEP / "working"
    return {
        "candidate_snapshot_base": working / f"prepared-candidate-{execution_number}",
        "state": working / f"review-preparation-{execution_number}.json",
        "task": working / f"redundancy-task-{execution_number}.json",
        "review": working / f"independent-review-{execution_number}.json",
        "report": working / f"redundancy-report-{execution_number}.json",
        "submission": working / f"review-submission-{execution_number}.json",
        "evidence": working / f"evidence-manifest-{execution_number}.json",
    }


def _validate_blueprint_review_state(state: Any) -> dict[str, Any]:
    if not isinstance(state, dict):
        raise ValueError("blueprint_review_preparation_object_required")
    if state.get("schema_version") != 1:
        raise ValueError("blueprint_review_preparation_schema_invalid")
    if state.get("artifact_type") != "blueprint_review_preparation":
        raise ValueError("blueprint_review_preparation_type_invalid")
    claimed = state.get("preparation_sha256")
    unhashed = dict(state)
    unhashed.pop("preparation_sha256", None)
    if claimed != stable_hash(unhashed):
        raise ValueError("blueprint_review_preparation_hash_mismatch")
    return state


def _direct_spawn_contract(
    subagent_prompt: str,
    *,
    task_name: str,
) -> dict[str, Any]:
    accepted_handle_fields = [
        "task_name",
        "agent_path",
        "agent_thread_id",
        "thread_id",
    ]
    return {
        "next_required_action": "call_functions.collaboration.spawn_agent",
        "required_host_recipient": "functions.collaboration.spawn_agent",
        "spawn_agent_call": {
            "fork_turns": "none",
            "message": subagent_prompt,
            "task_name": task_name,
        },
        "spawn_receipt_required": True,
        "telemetry_contract": {
            "direct_spawn_tool_call_required": True,
            "required_tool": "functions.collaboration.spawn_agent",
            "nonempty_reviewer_handle_required": True,
            "parent_authored_review_forbidden": True,
            "review_submission_required_before_finalize": True,
        },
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
        "orchestration_instruction": (
            "No reviewer exists yet: preparation is not a spawn receipt. Make "
            "exactly one direct tool call now to recipient "
            "functions.collaboration.spawn_agent with spawn_agent_call as its "
            "arguments. Do not route it through functions.exec and do not call "
            "any other tool before the spawn receipt. Do not call "
            "functions.collaboration.wait or describe the reviewer as active "
            "until spawn returns a non-empty reviewer handle in task_name, "
            "agent_path, agent_thread_id or thread_id. Preserve that exact "
            "handle and wait or resume only it. An exported wait event may show "
            "an empty receiver_thread_ids list even when a v2 task_name handle "
            "was used, so telemetry alone does not prove spawn failure. Report "
            "independent_reviewer_spawn_unavailable only when the direct spawn "
            "call fails or returns no accepted non-empty handle. After spawn, "
            "wait on that handle with a long timeout (120000 ms when supported). "
            "If wait times out while the reviewer is still running, wait again "
            "in the same parent turn. Do not end the parent turn, return a "
            "progress-only final response or start a new CLI resume while the "
            "reviewer is running; continue until it is terminal or needs attention."
            " If a preserved reviewer handle is terminal or aborted without its "
            "required submission, call functions.collaboration.followup_task once "
            "on that exact handle with the original subagent prompt, then repeat "
            "the long wait in the same parent turn. Do not report spawn unavailable "
            "for a handle that was successfully spawned. If that recovery also "
            "finishes without a submission, report "
            "independent_reviewer_submission_missing."
        ),
    }


def _managed_reviewer_task_name(
    prefix: str,
    state: dict[str, Any],
    *suffixes: str,
) -> str:
    """Return a retry-stable handle that cannot collide across preparations."""

    fingerprint = str(
        state.get("preparation_sha256")
        or state.get("candidate_sha256")
        or stable_hash(state)
    )[:10]
    parts = [
        prefix,
        str(state.get("execution_number", "x")),
        fingerprint,
        *suffixes,
    ]
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", "_".join(parts))[:96]


def _managed_preparation_candidate(
    root: Path,
    state: dict[str, Any],
    *,
    role: str,
) -> Path:
    raw_ref = state.get("candidate_ref")
    expected_sha256 = state.get("candidate_sha256")
    if not isinstance(raw_ref, str) or not raw_ref.strip():
        raise ValueError(f"{role}_preparation_candidate_ref_missing")
    if not isinstance(expected_sha256, str):
        raise ValueError(f"{role}_preparation_candidate_hash_missing")

    workspace = root.parent.parent.resolve()
    reference = Path(raw_ref)
    candidates: list[Path] = []
    if reference.is_absolute():
        candidates.append(reference)
        parts = reference.parts
        for index in range(len(parts) - 1):
            if parts[index:index + 2] == ("runs", root.name):
                candidates.append(workspace.joinpath(*parts[index:]))
                break
    else:
        candidates.extend((workspace / reference, root / reference))

    seen: set[Path] = set()
    for value in candidates:
        candidate = value.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if (
            candidate.is_file()
            and workspace in candidate.parents
            and not _path_contains_symlink(candidate, workspace)
            and sha256_file(candidate) == expected_sha256
        ):
            return candidate
    raise ValueError(f"{role}_preparation_candidate_unavailable")


def _managed_preparation_source_candidate(
    root: Path,
    state: dict[str, Any],
    *,
    role: str,
) -> Path:
    """Resolve the signed source path without requiring its bytes to stay frozen."""

    raw_ref = state.get("candidate_ref")
    if not isinstance(raw_ref, str) or not raw_ref.strip():
        raise ValueError(f"{role}_preparation_candidate_ref_missing")

    workspace = root.parent.parent.resolve()
    reference = Path(raw_ref)
    candidates: list[Path] = []
    if reference.is_absolute():
        candidates.append(reference)
        parts = reference.parts
        for index in range(len(parts) - 1):
            if parts[index:index + 2] == ("runs", root.name):
                candidates.append(workspace.joinpath(*parts[index:]))
                break
    else:
        candidates.extend((workspace / reference, root / reference))

    seen: set[Path] = set()
    for value in candidates:
        candidate = value.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if (
            candidate.is_file()
            and workspace in candidate.parents
            and not _path_contains_symlink(candidate, workspace)
        ):
            return candidate
    raise ValueError(f"{role}_preparation_source_candidate_unavailable")


def _review_candidate_snapshot_path(base: Path, candidate: Path) -> Path:
    suffix = "".join(candidate.suffixes) or ".bin"
    return base.parent / f"{base.name}{suffix}"


def _managed_review_candidate_snapshot(
    root: Path,
    state: dict[str, Any],
    paths: dict[str, Path],
    *,
    role: str,
) -> Path:
    """Resolve the immutable reviewed bytes, with an h81 compatibility bridge."""

    expected_sha256 = state.get("candidate_sha256")
    if not isinstance(expected_sha256, str):
        raise ValueError(f"{role}_preparation_candidate_hash_missing")
    snapshot_ref = state.get("candidate_snapshot_ref")
    if isinstance(snapshot_ref, str) and snapshot_ref:
        snapshot = (root / snapshot_ref).resolve()
    else:
        source = _managed_preparation_candidate(root, state, role=role)
        snapshot = _review_candidate_snapshot_path(
            paths["candidate_snapshot_base"],
            source,
        )
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        if not snapshot.exists():
            shutil.copy2(source, snapshot)
    if (
        not snapshot.is_file()
        or root not in snapshot.parents
        or _path_contains_symlink(snapshot, root)
        or sha256_file(snapshot) != expected_sha256
    ):
        raise ValueError(f"{role}_preparation_candidate_snapshot_unavailable")
    return snapshot


def _strategy_review_working_paths(
    root: Path,
    execution_number: int,
) -> dict[str, Path]:
    working = root / "steps" / SEMANTIC_STRATEGY_STEP / "working"
    return {
        "state": working / f"review-preparation-{execution_number}.json",
        "projection": working / f"strategy-review-projection-{execution_number}.json",
        "review": working / f"independent-review-{execution_number}.json",
        "validation": working / f"review-validation-{execution_number}.json",
        "submission": working / f"review-submission-{execution_number}.json",
    }


def _validate_strategy_review_state(state: Any) -> dict[str, Any]:
    if not isinstance(state, dict):
        raise ValueError("strategy_review_preparation_object_required")
    if state.get("schema_version") != 1:
        raise ValueError("strategy_review_preparation_schema_invalid")
    if state.get("artifact_type") != "strategy_review_preparation":
        raise ValueError("strategy_review_preparation_type_invalid")
    claimed = state.get("preparation_sha256")
    unhashed = dict(state)
    unhashed.pop("preparation_sha256", None)
    if claimed != stable_hash(unhashed):
        raise ValueError("strategy_review_preparation_hash_mismatch")
    return state


def _strategy_review_public_result(
    root: Path,
    candidate: Path,
    state: dict[str, Any],
) -> dict[str, Any]:
    projection = (root / state["projection_ref"]).resolve()
    review = (root / state["review_ref"]).resolve()
    submission = (root / state["submission_ref"]).resolve()
    reviewer_run_id = state["checker"]["execution_id"]
    cli_path = runtime_cli_entrypoint(__file__)
    result = {
        "schema_version": 1,
        "artifact_type": "strategy_review_prepared",
        "candidate": str(candidate),
        "candidate_sha256": state["candidate_sha256"],
        "review_projection": str(projection),
        "review_output": str(review),
        "review_submission": str(submission),
        "reviewer_run_id": reviewer_run_id,
        "main_agent_must_not_write_review": True,
        "spawn_unavailable_blocker": "independent_reviewer_spawn_unavailable",
        "subagent_skill": "content-semantic-analysis",
        "subagent_scope_contract": {
            "read_paths": [str(projection), str(review)],
            "write_paths": [str(review), str(submission)],
            "runtime_entrypoint": str(cli_path),
            "full_candidate_read_forbidden": True,
            "sibling_run_reads_forbidden": True,
            "prior_review_example_discovery_forbidden": True,
        },
        "subagent_prompt": (
            "Use $content-semantic-analysis as one dedicated fresh-context "
            "semantic_strategy_reviewer. Your evidence scope is closed: read only "
            f"the compact strategy projection at {projection}, the prefilled review "
            f"scaffold at {review}, and the installed runtime entrypoint used by the "
            "exact submit command. Do not read the full writer-ready candidate, "
            "sibling runs, scenarios, prior reviews or submission examples. Do not "
            "ask the parent for semantic judgments and do not let the parent author "
            "or repair your review. The projection is a bounded risk audit selected "
            "after complete semantic-fitness coverage. Review every projected active "
            "item and every existing exclusion in the exact scaffold order against "
            "task_context and binding editorial_instructions. For each active item "
            "set verdict to REQUIRED or "
            "EXCLUDE and write a task-specific reason. EXCLUDE also requires exactly "
            "one allowed category from projection.review_policy. For each existing "
            "exclusion set verdict to APPROVE or RESTORE and write a task-specific "
            "reason. Keep all prefilled item_id values and their order unchanged; "
            "do not add or remove rows. Write the review as one complete file "
            "operation; if you use apply_patch, target the review file only "
            "once in the call. When complete, run exactly: "
            f"python3 {cli_path} semantic-strategy-review-submit --run-root {root} "
            f"--review {review}. If submission rejects the protocol, repair only "
            "your review and rerun the same command. Stop only after it creates the "
            f"submission receipt at {submission}."
        ),
        "after_subagent_command": (
            "semantic-strategy-finalize --run-root RUN_ROOT "
            "--candidate WRITER_READY_SEMANTIC_PACK_JSON"
        ),
    }
    result.update(
        _direct_spawn_contract(
            result["subagent_prompt"],
            task_name=_managed_reviewer_task_name(
                "semantic_strategy_review",
                state,
            ),
        )
    )
    if submission.is_file():
        for field in (
            "spawn_agent_call",
            "subagent_prompt",
            "subagent_scope_contract",
            "spawn_unavailable_blocker",
            "subagent_skill",
            "main_agent_must_not_write_review",
            "telemetry_contract",
            "accepted_spawn_receipt_fields",
            "wait_contract",
            "reviewer_recovery_contract",
        ):
            result.pop(field, None)
        result.update({
            "next_required_action": "run_semantic_strategy_finalize",
            "required_host_recipient": None,
            "spawn_receipt_required": False,
            "reviewer_spawn_state": "not_required",
            "strategy_review_mode": "deterministic_distribution_validation",
            "orchestration_instruction": (
                "Semantic Fitness already owns relevance. The runtime validated "
                "the complete distribution and exclusion inventory without "
                "reopening it. Run after_subagent_command now."
            ),
        })
    return result


def prepare_semantic_strategy_review(
    run_root: str | Path,
    candidate_path: str | Path,
) -> dict[str, Any]:
    """Validate strategy distribution without rechecking phrase relevance."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SEMANTIC_STRATEGY_STEP:
        raise ValueError("strategy_review_prepare_requires_current_strategy_step")
    attempts = load_attempts(root, SEMANTIC_STRATEGY_STEP)
    if len(attempts) >= 3:
        raise RuntimeError("step is blocked after three executions")
    execution_number = len(attempts) + 1
    paths = _strategy_review_working_paths(root, execution_number)
    if paths["state"].is_file():
        state = _validate_strategy_review_state(read_data(paths["state"]))
        prepared_candidate = _managed_preparation_candidate(
            root,
            state,
            role="semantic_strategy_review",
        )
        if not paths["submission"].is_file():
            try:
                submit_semantic_strategy_review(root, paths["review"])
            except (FileNotFoundError, TypeError, ValueError):
                pass
        return _strategy_review_public_result(root, prepared_candidate, state)

    candidate = Path(candidate_path).resolve()
    workspace_root = root.parent.parent.resolve()
    if (
        workspace_root not in candidate.parents
        or _path_contains_symlink(candidate, workspace_root)
    ):
        raise ValueError("strategy_candidate_outside_workspace")
    if not candidate.is_file():
        raise FileNotFoundError(candidate)
    pack = read_data(candidate)
    validation = validate_writer_ready_semantic_pack(pack)
    if validation.get("status") != "pass":
        raise ValueError(
            "strategy_candidate_invalid:" + ",".join(validation.get("blockers", []))
        )
    projection = pack.get("strategy_review_projection")
    if not isinstance(projection, dict):
        raise ValueError("strategy_review_projection_missing")

    producer = _issue_automatic_execution_identity(
        root,
        "producer",
        label=f"semantic-strategy-review:{execution_number}:producer",
    )
    checker = _issue_automatic_execution_identity(
        root,
        "checker",
        label=f"semantic-strategy-distribution:{execution_number}:checker",
    )
    paths["projection"].parent.mkdir(parents=True, exist_ok=True)
    write_json(paths["projection"], projection)
    review_scaffold = {
        "schema_version": 1,
        "artifact_type": "writer_ready_strategy_review",
        "projection_sha256": projection.get("projection_sha256"),
        "reviewer_run_id": checker["execution_id"],
        "independent": True,
        "execution_mode": "runtime_deterministic_distribution",
        "fresh_context": False,
        "active_items": [
            {
                "item_id": str(row.get("item_id", "")),
                "verdict": "REQUIRED",
                "category": None,
                "reason": "Retained by the accepted Semantic Fitness decision.",
            }
            for row in projection.get("active_items", [])
            if isinstance(row, dict)
        ],
        "existing_exclusions": [
            {
                "item_id": str(row.get("item_id", "")),
                "verdict": "APPROVE",
                "reason": "Preserved from the accepted strategy exclusion set.",
            }
            for row in projection.get("existing_exclusions", [])
            if isinstance(row, dict)
        ],
    }
    write_json(paths["review"], review_scaffold)
    state: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "strategy_review_preparation",
        "step_id": SEMANTIC_STRATEGY_STEP,
        "execution_number": execution_number,
        "candidate_ref": candidate.relative_to(workspace_root).as_posix(),
        "candidate_sha256": sha256_file(candidate),
        "projection_ref": paths["projection"].relative_to(root).as_posix(),
        "projection_file_sha256": sha256_file(paths["projection"]),
        "projection_sha256": projection.get("projection_sha256"),
        "review_ref": paths["review"].relative_to(root).as_posix(),
        "validation_ref": paths["validation"].relative_to(root).as_posix(),
        "submission_ref": paths["submission"].relative_to(root).as_posix(),
        "producer": producer,
        "checker": checker,
        "strategy_review_mode": "deterministic_distribution_validation",
    }
    state["preparation_sha256"] = stable_hash(state)
    write_json(paths["state"], state)
    submit_semantic_strategy_review(root, paths["review"])
    return _strategy_review_public_result(root, candidate, state)


def submit_semantic_strategy_review(
    run_root: str | Path,
    review_path: str | Path,
) -> dict[str, Any]:
    """Canonicalize one child review and emit a hash-bound submission."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SEMANTIC_STRATEGY_STEP:
        raise ValueError("strategy_review_submit_requires_current_strategy_step")
    execution_number = len(load_attempts(root, SEMANTIC_STRATEGY_STEP)) + 1
    paths = _strategy_review_working_paths(root, execution_number)
    if not paths["state"].is_file():
        raise ValueError("strategy_review_prepare_required")
    state = _validate_strategy_review_state(read_data(paths["state"]))
    review = Path(review_path).resolve()
    expected_review = (root / state["review_ref"]).resolve()
    if review != expected_review or root not in review.parents:
        raise ValueError("strategy_review_path_mismatch")
    if not review.is_file() or _path_contains_symlink(review, root):
        raise ValueError("strategy_review_missing_or_unsafe")
    candidate = _managed_preparation_candidate(
        root,
        state,
        role="semantic_strategy_review",
    )
    pack = read_data(candidate)
    checker = state["checker"]
    normalized = normalize_writer_strategy_review_draft(
        pack,
        read_data(review),
        checker_run_id=checker["execution_id"],
    )
    validation = validate_writer_strategy_review(
        pack,
        normalized,
        checker_run_id=checker["execution_id"],
    )
    protocol_blockers = _writer_strategy_review_shape_blockers(validation)
    if protocol_blockers:
        raise ValueError(
            "strategy_review_protocol_invalid:" + ",".join(protocol_blockers)
        )
    write_json(review, normalized)
    validation_path = (root / state["validation_ref"]).resolve()
    write_json(validation_path, validation)
    submission: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "strategy_review_submission",
        "step_id": SEMANTIC_STRATEGY_STEP,
        "execution_number": execution_number,
        "preparation_sha256": state["preparation_sha256"],
        "candidate_sha256": state["candidate_sha256"],
        "projection_sha256": state["projection_sha256"],
        "reviewer_run_id": checker["execution_id"],
        "review_ref": state["review_ref"],
        "review_file_sha256": sha256_file(review),
        "review_sha256": normalized["review_sha256"],
        "validation_ref": state["validation_ref"],
        "validation_file_sha256": sha256_file(validation_path),
        "validation_sha256": validation["validation_sha256"],
        "protocol_status": "pass",
        "semantic_status": (
            "pass"
            if validation.get("status") == "pass"
            else "pass_with_runtime_exclusions"
        ),
        "submitted_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    submission["submission_sha256"] = stable_hash(submission)
    submission_path = (root / state["submission_ref"]).resolve()
    write_json(submission_path, submission)
    return {
        **submission,
        "submission_ref": str(submission_path),
        "next_required_action": "return_to_parent_for_semantic_strategy_finalize",
    }


def _load_strategy_review_submission(
    root: Path,
    state: dict[str, Any],
) -> dict[str, Any]:
    submission_path = (root / state["submission_ref"]).resolve()
    if not submission_path.is_file():
        review_path = (root / state["review_ref"]).resolve()
        try:
            submit_semantic_strategy_review(root, review_path)
        except (FileNotFoundError, TypeError, ValueError) as exc:
            raise ValueError(
                "strategy_review_submission_missing:" + str(exc)
            ) from exc
    submission = read_data(submission_path)
    if not isinstance(submission, dict):
        raise ValueError("strategy_review_submission_object_required")
    claimed = submission.get("submission_sha256")
    unhashed = dict(submission)
    unhashed.pop("submission_sha256", None)
    if claimed != stable_hash(unhashed):
        raise ValueError("strategy_review_submission_hash_mismatch")
    if submission.get("preparation_sha256") != state.get("preparation_sha256"):
        raise ValueError("strategy_review_submission_preparation_mismatch")
    if submission.get("candidate_sha256") != state.get("candidate_sha256"):
        raise ValueError("strategy_review_submission_candidate_mismatch")
    if submission.get("reviewer_run_id") != state["checker"]["execution_id"]:
        raise ValueError("strategy_review_submission_reviewer_mismatch")
    if submission.get("protocol_status") != "pass":
        raise ValueError("strategy_review_submission_protocol_not_passed")
    review_path = (root / state["review_ref"]).resolve()
    validation_path = (root / state["validation_ref"]).resolve()
    if not review_path.is_file() or sha256_file(review_path) != submission.get(
        "review_file_sha256"
    ):
        raise ValueError("strategy_review_submission_review_hash_mismatch")
    if not validation_path.is_file() or sha256_file(validation_path) != submission.get(
        "validation_file_sha256"
    ):
        raise ValueError("strategy_review_submission_validation_hash_mismatch")
    return submission


def finalize_semantic_strategy_step(
    run_root: str | Path,
    candidate_path: str | Path,
) -> dict[str, Any]:
    """Record one strategy candidate only after a submitted child review."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    candidate = Path(candidate_path).resolve()
    if status.get("current_step") != SEMANTIC_STRATEGY_STEP:
        attempts = load_attempts(root, SEMANTIC_STRATEGY_STEP)
        latest = attempts[-1] if attempts else None
        execution_number = (
            latest.get("execution_number") if isinstance(latest, dict) else None
        )
        paths = (
            _strategy_review_working_paths(root, execution_number)
            if isinstance(execution_number, int) and execution_number > 0
            else None
        )
        if (
            isinstance(latest, dict)
            and latest.get("decision", {}).get("status") == "passed"
            and paths is not None
            and paths["state"].is_file()
        ):
            state = _validate_strategy_review_state(read_data(paths["state"]))
            prepared_candidate = _managed_preparation_candidate(
                root,
                state,
                role="semantic_strategy_review",
            )
            if (
                candidate == prepared_candidate
                and candidate.is_file()
                and sha256_file(candidate) == latest.get("candidate_sha256")
            ):
                submission = _load_strategy_review_submission(root, state)
                review_path = (root / state["review_ref"]).resolve()
                review = read_data(review_path)
                return {
                    "schema_version": 1,
                    "artifact_type": "semantic_strategy_finalize_result",
                    "resolved_review": str(review_path),
                    "review_sha256": review.get("review_sha256"),
                    "review_submission": str(
                        (root / state["submission_ref"]).resolve()
                    ),
                    "submission_sha256": submission.get("submission_sha256"),
                    "attempt": latest,
                    "already_finalized": True,
                    "next_action": next_action(root),
                }
        raise ValueError("strategy_finalize_requires_current_strategy_step")
    execution_number = len(load_attempts(root, SEMANTIC_STRATEGY_STEP)) + 1
    paths = _strategy_review_working_paths(root, execution_number)
    if not paths["state"].is_file():
        raise ValueError("strategy_review_prepare_required")
    state = _validate_strategy_review_state(read_data(paths["state"]))
    prepared_candidate = _managed_preparation_candidate(
        root,
        state,
        role="semantic_strategy_review",
    )
    if candidate != prepared_candidate:
        raise ValueError("strategy_candidate_path_mismatch")
    if not candidate.is_file() or sha256_file(candidate) != state.get(
        "candidate_sha256"
    ):
        raise ValueError("strategy_candidate_changed_after_review_prepare")
    submission = _load_strategy_review_submission(root, state)
    review_path = (root / state["review_ref"]).resolve()
    validation_path = (root / state["validation_ref"]).resolve()
    review = read_data(review_path)
    validation = read_data(validation_path)
    if review.get("review_sha256") != submission.get("review_sha256"):
        raise ValueError("strategy_review_submission_content_mismatch")
    if validation.get("validation_sha256") != submission.get("validation_sha256"):
        raise ValueError("strategy_review_validation_content_mismatch")
    producer = state["producer"]
    checker = state["checker"]
    protocol_blockers = _writer_strategy_review_shape_blockers(validation)
    if protocol_blockers:
        raise ValueError(
            "strategy_review_protocol_invalid:" + ",".join(protocol_blockers)
        )
    applied_exclusions = list(validation.get("requested_exclusions", []))
    applied_restores = list(validation.get("restore_item_ids", []))
    recorded_candidate = candidate
    recorded_review = review
    recorded_validation = validation
    if applied_exclusions or applied_restores:
        original_pack = read_data(candidate)
        repaired_pack = _rebuild_semantic_strategy_candidate_from_review(
            root,
            original_pack,
            review,
        )
        recorded_candidate = (
            root
            / "steps"
            / SEMANTIC_STRATEGY_STEP
            / "working"
            / f"one-pass-candidate-{execution_number}.json"
        )
        write_json(recorded_candidate, repaired_pack)
        recorded_review = _applied_one_pass_strategy_review(
            repaired_pack,
            review,
            checker_run_id=checker["execution_id"],
        )
        recorded_validation = validate_writer_strategy_review(
            repaired_pack,
            recorded_review,
            checker_run_id=checker["execution_id"],
        )
        if recorded_validation.get("status") != "pass":
            raise ValueError(
                "one_pass_strategy_application_invalid:"
                + ",".join(recorded_validation.get("blockers", []))
            )
    recorded_candidate_sha256 = sha256_file(recorded_candidate)
    attempt = record_step_attempt(
        root,
        SEMANTIC_STRATEGY_STEP,
        producer["execution_id"],
        recorded_candidate,
        {
            "checker_run_id": checker["execution_id"],
            "candidate_sha256": recorded_candidate_sha256,
            "deterministic_verdict": "pass",
            "unresolved_blockers": [],
            "writer_strategy_review": recorded_review,
            "source_writer_strategy_review": review,
            "source_strategy_validation_sha256": validation.get(
                "validation_sha256"
            ),
            "one_pass_strategy_exclusions": applied_exclusions,
            "one_pass_strategy_restore_item_ids": applied_restores,
            "semantic_fitness_reopened": False,
            "strategy_second_review_required": False,
            "runtime_managed": True,
            "fresh_subagent_review_attested": False,
            "strategy_review_mode": "deterministic_distribution_validation",
            "strategy_review_preparation_sha256": state["preparation_sha256"],
            "strategy_review_submission_sha256": submission["submission_sha256"],
        },
        producer_identity_token=producer["token"],
        checker_identity_token=checker["token"],
        _managed_semantic_strategy=True,
    )
    return {
        "schema_version": 1,
        "artifact_type": "semantic_strategy_finalize_result",
        "candidate": str(recorded_candidate),
        "candidate_sha256": recorded_candidate_sha256,
        "resolved_review": str(review_path),
        "review_sha256": review.get("review_sha256"),
        "one_pass_strategy_exclusions": applied_exclusions,
        "semantic_fitness_reopened": False,
        "strategy_second_review_required": False,
        "review_submission": str((root / state["submission_ref"]).resolve()),
        "submission_sha256": submission.get("submission_sha256"),
        "attempt": attempt,
        "next_action": next_action(root),
    }


def _blueprint_review_public_result(
    root: Path,
    candidate: Path,
    state: dict[str, Any],
) -> dict[str, Any]:
    paths = _blueprint_review_working_paths(root, int(state["execution_number"]))
    candidate_snapshot = _managed_review_candidate_snapshot(
        root,
        state,
        paths,
        role="blueprint_review",
    )
    task = (root / state["task_ref"]).resolve()
    review = (root / state["review_ref"]).resolve()
    submission = (root / state["submission_ref"]).resolve()
    reviewer_run_id = state["checker"]["execution_id"]
    previous_report_ref = state.get("previous_report_ref")
    previous_report = (
        str((root / previous_report_ref).resolve())
        if isinstance(previous_report_ref, str)
        else None
    )
    cli_path = runtime_cli_entrypoint(__file__)
    scope_read_paths = [str(task), str(review)]
    if previous_report is not None:
        scope_read_paths.append(previous_report)
    result = {
        "schema_version": 1,
        "artifact_type": "blueprint_review_prepared",
        "candidate": str(candidate),
        "candidate_snapshot": str(candidate_snapshot),
        "candidate_sha256": state["candidate_sha256"],
        "review_task": str(task),
        "review_output": str(review),
        "review_submission": str(submission),
        "previous_report": previous_report,
        "reviewer_run_id": reviewer_run_id,
        "main_agent_must_not_write_review": True,
        "spawn_unavailable_blocker": "independent_reviewer_spawn_unavailable",
        "subagent_skill": "content-semantic-redundancy-review",
        "subagent_scope_contract": {
            "read_paths": scope_read_paths,
            "write_paths": [str(review), str(submission)],
            "runtime_entrypoint": str(cli_path),
            "sibling_run_reads_forbidden": True,
            "prior_review_example_discovery_forbidden": True,
        },
        "subagent_prompt": (
            "Use $content-semantic-redundancy-review as a dedicated fresh-context "
            f"semantic_redundancy_reviewer. Read the complete prepared task at {task}. "
            "Your evidence scope is closed: read only the exact paths named in this "
            "prompt and the installed runtime entrypoint used by the exact submit "
            "command. Do not run find, rg or any recursive discovery outside this "
            "Run Pack; do not inspect sibling runs, scenarios, workspaces, previous "
            "materials or review/submission examples. The task and scaffold are the "
            "complete protocol. "
            "Do not edit the candidate and do not ask the parent agent for judgments. "
            f"Edit the prefilled review scaffold at {review}; keep every prefilled "
            "identity, hash, pair_id, left_id and right_id unchanged. For every pair, "
            "replace null classification with exactly one of harmful_duplicate, "
            "partial_overlap, useful_progression, allowed_recap, distinct, contradiction "
            "and write a non-empty rationale. Add semantic_delta for useful_progression, "
            "recap_policy_ref for allowed_recap, and repair_action for every blocking "
            "classification. Remove fields that remain null. Write the completed "
            "review as one complete file operation. If you use apply_patch, target "
            "this review path exactly once in each call; never place multiple Add, "
            "Update or Delete operations for the same path in one patch."
            + (
                f" Read the previous report at {previous_report}. Preserve every "
                "prefilled repair_lineage.previous_pair_id and fill its resolution "
                "with removed, merged, differentiated or corrected, add a non-empty "
                "explanation, and list any surviving current_unit_ids."
                if previous_report is not None
                else " Keep repair_lineage as an empty array."
            )
            + " When the JSON is complete, run exactly: "
            f"python3 {cli_path} blueprint-review-submit --run-root {root} "
            f"--review {review}. If that command rejects the protocol, repair only the "
            "review and rerun it until it exits successfully. Stop only after it creates "
            f"the submission receipt at {submission}."
        ),
        "after_subagent_command": (
            "blueprint-finalize --run-root RUN_ROOT --candidate CONTENT_BLUEPRINT_JSON "
            "--agent-verdict pass"
        ),
    }
    result.update(
        _direct_spawn_contract(
            result["subagent_prompt"],
            task_name=_managed_reviewer_task_name(
                "blueprint_review",
                state,
            ),
        )
    )
    if submission.is_file():
        result.pop("spawn_agent_call", None)
        result.update({
            "next_required_action": "run_blueprint_finalize",
            "required_host_recipient": None,
            "spawn_receipt_required": False,
            "reviewer_spawn_state": "submission_present",
            "orchestration_instruction": (
                "The hash-bound review submission already exists. Do not spawn "
                "or resume a reviewer; run after_subagent_command now."
            ),
        })
    return result


def prepare_blueprint_review(
    run_root: str | Path,
    candidate_path: str | Path,
) -> dict[str, Any]:
    """Prepare one hash-bound blueprint task for a real host subagent."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != BLUEPRINT_STEP:
        raise ValueError("blueprint_review_prepare_requires_current_blueprint_step")
    attempts = load_attempts(root, BLUEPRINT_STEP)
    if len(attempts) >= 3:
        raise RuntimeError("step is blocked after three executions")
    execution_number = len(attempts) + 1
    paths = _blueprint_review_working_paths(root, execution_number)
    if paths["state"].is_file():
        state = _validate_blueprint_review_state(read_data(paths["state"]))
        prepared_candidate = _managed_preparation_source_candidate(
            root,
            state,
            role="blueprint_review",
        )
        _managed_review_candidate_snapshot(
            root,
            state,
            paths,
            role="blueprint_review",
        )
        if not paths["submission"].is_file():
            try:
                submit_blueprint_review(root, paths["review"])
            except (FileNotFoundError, TypeError, ValueError):
                pass
        return _blueprint_review_public_result(root, prepared_candidate, state)

    candidate = Path(candidate_path).resolve()
    workspace_root = root.parent.parent
    if (
        workspace_root not in candidate.parents
        or _path_contains_symlink(candidate, workspace_root)
    ):
        raise ValueError("blueprint_candidate_outside_workspace")
    if not candidate.is_file():
        raise FileNotFoundError(candidate)
    candidate_sha256 = sha256_file(candidate)
    paths["task"].parent.mkdir(parents=True, exist_ok=True)
    candidate_snapshot = _review_candidate_snapshot_path(
        paths["candidate_snapshot_base"],
        candidate,
    )
    shutil.copy2(candidate, candidate_snapshot)
    if sha256_file(candidate_snapshot) != candidate_sha256:
        raise RuntimeError("blueprint_review_candidate_snapshot_hash_mismatch")

    candidate_payload = read_data(candidate_snapshot)
    # Validate the complete block inventory before identities are issued.
    prepare_redundancy_task(
        phase="blueprint",
        producer_run_id="blueprint-review-preflight",
        raw_units=candidate_payload,
    )
    producer = _issue_automatic_execution_identity(
        root, "producer", label="blueprint-review:producer"
    )
    checker = _issue_automatic_execution_identity(
        root, "checker", label="blueprint-review:checker"
    )
    task = prepare_redundancy_task(
        phase="blueprint",
        producer_run_id=producer["execution_id"],
        raw_units=candidate_payload,
    )
    write_json(paths["task"], task)
    previous_report_path = _latest_blueprint_redundancy_report_path(root)
    previous_report = (
        read_data(previous_report_path)
        if previous_report_path is not None
        else None
    )
    review_scaffold = {
        "artifact_type": "semantic_redundancy_review",
        "task_sha256": task["task_sha256"],
        "candidate_sha256": task["candidate_sha256"],
        "execution_mode": "dedicated_host_subagent",
        "reviewer_role": "semantic_redundancy_reviewer",
        "fresh_context": True,
        "full_candidate_received": True,
        "reviewer_run_id": checker["execution_id"],
        "independent": True,
        "global_review": {
            "all_units_reviewed": True,
            "shortlist_only": False,
            "missed_pair_scan_performed": True,
        },
        "judgments": [{
            "pair_id": row["pair_id"],
            "left_id": row["left_id"],
            "right_id": row["right_id"],
            "classification": None,
            "rationale": None,
            "semantic_delta": None,
            "recap_policy_ref": None,
            "repair_action": None,
        } for row in task["required_pairs"]],
        "repair_lineage": build_repair_lineage_scaffold(previous_report),
    }
    write_json(paths["review"], review_scaffold)
    state: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "blueprint_review_preparation",
        "step_id": BLUEPRINT_STEP,
        "execution_number": execution_number,
        "candidate_ref": candidate.relative_to(workspace_root).as_posix(),
        "candidate_sha256": candidate_sha256,
        "candidate_snapshot_ref": candidate_snapshot.relative_to(root).as_posix(),
        "candidate_snapshot_file_sha256": sha256_file(candidate_snapshot),
        "task_ref": paths["task"].relative_to(root).as_posix(),
        "task_sha256": task["task_sha256"],
        "review_ref": paths["review"].relative_to(root).as_posix(),
        "report_ref": paths["report"].relative_to(root).as_posix(),
        "submission_ref": paths["submission"].relative_to(root).as_posix(),
        "evidence_ref": paths["evidence"].relative_to(root).as_posix(),
        "producer": producer,
        "checker": checker,
    }
    if previous_report_path is not None:
        state["previous_report_ref"] = previous_report_path.relative_to(root).as_posix()
    state["preparation_sha256"] = stable_hash(state)
    write_json(paths["state"], state)
    return _blueprint_review_public_result(root, candidate, state)


def _latest_blueprint_redundancy_report_path(root: Path) -> Path | None:
    for attempt in reversed(load_attempts(root, BLUEPRINT_STEP)):
        manifest_ref = attempt.get("evidence_manifest_ref")
        if not isinstance(manifest_ref, str):
            continue
        manifest_path = (root / manifest_ref).resolve()
        if root not in manifest_path.parents or not manifest_path.is_file():
            continue
        manifest = read_data(manifest_path)
        row = manifest.get("redundancy_reports", {}).get("structure", {})
        report_ref = row.get("ref") if isinstance(row, dict) else None
        if not isinstance(report_ref, str):
            continue
        report_path = (root / report_ref).resolve()
        if root in report_path.parents and report_path.is_file():
            return report_path
    return None


def _latest_blueprint_redundancy_report(root: Path) -> dict[str, Any] | None:
    report_path = _latest_blueprint_redundancy_report_path(root)
    if report_path is None:
        return None
    report = read_data(report_path)
    return report if isinstance(report, dict) else None


def submit_blueprint_review(
    run_root: str | Path,
    review_path: str | Path,
) -> dict[str, Any]:
    """Validate one completed subagent review and emit an atomic receipt."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != BLUEPRINT_STEP:
        raise ValueError("blueprint_review_submit_requires_current_blueprint_step")
    execution_number = len(load_attempts(root, BLUEPRINT_STEP)) + 1
    paths = _blueprint_review_working_paths(root, execution_number)
    if not paths["state"].is_file():
        raise ValueError("blueprint_review_prepare_required")
    state = _validate_blueprint_review_state(read_data(paths["state"]))
    review = Path(review_path).resolve()
    expected_review = (root / state["review_ref"]).resolve()
    if review != expected_review or root not in review.parents:
        raise ValueError("blueprint_review_path_mismatch")
    if not review.is_file() or _path_contains_symlink(review, root):
        raise ValueError("blueprint_review_missing_or_unsafe")
    review_payload = read_data(review)
    checker = state["checker"]
    if review_payload.get("reviewer_run_id") != checker.get("execution_id"):
        raise ValueError("blueprint_reviewer_identity_mismatch")
    task = read_data((root / state["task_ref"]).resolve())
    report = verify_redundancy_review(
        task,
        review_payload,
        previous_report=_latest_blueprint_redundancy_report(root),
    )
    protocol_blockers = [
        blocker
        for blocker in report.get("blockers", [])
        if not str(blocker).startswith("semantic_redundancy_unresolved:")
    ]
    if protocol_blockers:
        raise ValueError(
            "blueprint_review_protocol_invalid:" + ",".join(protocol_blockers)
        )
    report_path = (root / state["report_ref"]).resolve()
    write_json(report_path, report)
    submission: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "blueprint_review_submission",
        "step_id": BLUEPRINT_STEP,
        "execution_number": execution_number,
        "preparation_sha256": state["preparation_sha256"],
        "candidate_sha256": state["candidate_sha256"],
        "reviewer_run_id": checker["execution_id"],
        "review_ref": state["review_ref"],
        "review_file_sha256": sha256_file(review),
        "report_ref": state["report_ref"],
        "report_file_sha256": sha256_file(report_path),
        "report_sha256": report["report_sha256"],
        "protocol_status": "pass",
        "semantic_status": "pass" if report.get("status") == "pass" else "repair_required",
        "submitted_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    submission["submission_sha256"] = stable_hash(submission)
    submission_path = (root / state["submission_ref"]).resolve()
    write_json(submission_path, submission)
    return {
        **submission,
        "submission_ref": str(submission_path),
        "next_required_action": "return_to_parent_for_blueprint_finalize",
    }


def _wait_for_blueprint_review_submission(
    root: Path,
    state: dict[str, Any],
    *,
    timeout_seconds: float = 0.0,
) -> dict[str, Any]:
    submission_path = (root / state["submission_ref"]).resolve()
    if not submission_path.is_file():
        review_path = (root / state["review_ref"]).resolve()
        try:
            submit_blueprint_review(root, review_path)
        except (FileNotFoundError, TypeError, ValueError) as exc:
            raise ValueError(
                "blueprint_review_submission_missing:" + str(exc)
            ) from exc
    submission = read_data(submission_path)
    if not isinstance(submission, dict):
        raise ValueError("blueprint_review_submission_object_required")
    claimed = submission.get("submission_sha256")
    unhashed = dict(submission)
    unhashed.pop("submission_sha256", None)
    if claimed != stable_hash(unhashed):
        raise ValueError("blueprint_review_submission_hash_mismatch")
    if submission.get("preparation_sha256") != state.get("preparation_sha256"):
        raise ValueError("blueprint_review_submission_preparation_mismatch")
    if submission.get("candidate_sha256") != state.get("candidate_sha256"):
        raise ValueError("blueprint_review_submission_candidate_mismatch")
    if submission.get("reviewer_run_id") != state["checker"]["execution_id"]:
        raise ValueError("blueprint_review_submission_reviewer_mismatch")
    if submission.get("protocol_status") != "pass":
        raise ValueError("blueprint_review_submission_protocol_not_passed")
    report_path = (root / state["report_ref"]).resolve()
    if not report_path.is_file() or sha256_file(report_path) != submission.get(
        "report_file_sha256"
    ):
        raise ValueError("blueprint_review_submission_report_hash_mismatch")
    return submission


def finalize_blueprint_step(
    run_root: str | Path,
    candidate_path: str | Path,
    *,
    agent_verdict: str,
) -> dict[str, Any]:
    """Verify a fresh subagent review, snapshot evidence, and record blueprint."""

    if agent_verdict not in {"pass", "fail", "blocked"}:
        raise ValueError("blueprint_agent_verdict_invalid")
    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != BLUEPRINT_STEP:
        raise ValueError("blueprint_finalize_requires_current_blueprint_step")
    attempts = load_attempts(root, BLUEPRINT_STEP)
    execution_number = len(attempts) + 1
    paths = _blueprint_review_working_paths(root, execution_number)
    if not paths["state"].is_file():
        raise ValueError("blueprint_review_prepare_required")
    state = _validate_blueprint_review_state(read_data(paths["state"]))
    prepared_candidate = _managed_preparation_source_candidate(
        root,
        state,
        role="blueprint_review",
    )
    candidate_snapshot = _managed_review_candidate_snapshot(
        root,
        state,
        paths,
        role="blueprint_review",
    )
    candidate = Path(candidate_path).resolve()
    if candidate != prepared_candidate:
        raise ValueError("blueprint_candidate_path_mismatch")
    task = read_data((root / state["task_ref"]).resolve())
    if task.get("task_sha256") != state.get("task_sha256"):
        raise ValueError("blueprint_review_task_hash_mismatch")
    submission = _wait_for_blueprint_review_submission(root, state)
    checker = state["checker"]
    report_path = (root / state["report_ref"]).resolve()
    report = read_data(report_path)
    if report.get("report_sha256") != submission.get("report_sha256"):
        raise ValueError("blueprint_review_submission_report_content_mismatch")
    evidence = {
        "schema_version": 1,
        "artifact_type": "step_evidence_manifest",
        "redundancy_reports": {
            "structure": {"ref": str(report_path)},
        },
    }
    evidence_path = (root / state["evidence_ref"]).resolve()
    write_json(evidence_path, evidence)
    report_passed = report.get("status") == "pass"
    producer = state["producer"]
    attempt = record_step_attempt(
        root,
        BLUEPRINT_STEP,
        producer["execution_id"],
        candidate_snapshot,
        {
            "checker_run_id": checker["execution_id"],
            "candidate_sha256": state["candidate_sha256"],
            "agent_verdict": agent_verdict,
            "independent": True,
            "deterministic_verdict": "pass" if report_passed else "fail",
            "unresolved_blockers": [],
            "evidence_manifest": evidence,
            "fresh_subagent_review_attested": True,
        },
        producer_identity_token=producer["token"],
        checker_identity_token=checker["token"],
    )
    return {
        "schema_version": 1,
        "artifact_type": "blueprint_finalize_result",
        "report": str(report_path),
        "report_sha256": report.get("report_sha256"),
        "report_status": report.get("status"),
        "attempt": attempt,
        "next_action": next_action(root),
    }


def _series_review_working_paths(
    root: Path,
    execution_number: int,
) -> dict[str, Path]:
    working = root / "steps" / SERIES_VERIFY_STEP / "working"
    return {
        "candidate_snapshot_base": (
            working / f"prepared-portfolio-{execution_number}"
        ),
        "state": working / f"review-preparation-{execution_number}.json",
        "members": working / f"members-{execution_number}",
        "matrix": working / f"portfolio-candidate-{execution_number}.json",
        "review": working / f"independent-review-{execution_number}.json",
        "report": working / f"portfolio-report-{execution_number}.json",
        "structure": working / f"structure-report-{execution_number}.json",
        "binding": working / f"report-binding-{execution_number}.json",
        "submission": working / f"review-submission-{execution_number}.json",
    }


def _validate_series_review_state(state: Any) -> dict[str, Any]:
    if not isinstance(state, dict):
        raise ValueError("series_review_preparation_object_required")
    if state.get("schema_version") != 1:
        raise ValueError("series_review_preparation_schema_invalid")
    if state.get("artifact_type") != "series_portfolio_review_preparation":
        raise ValueError("series_review_preparation_type_invalid")
    claimed = state.get("preparation_sha256")
    unhashed = dict(state)
    unhashed.pop("preparation_sha256", None)
    if claimed != stable_hash(unhashed):
        raise ValueError("series_review_preparation_hash_mismatch")
    return state


def _latest_writer_source_candidate(root: Path) -> tuple[dict[str, Any], Path]:
    writer_info = _latest_passed_candidate_info(root, (WRITE_CONTENT_STEP,))
    if writer_info is None:
        raise ValueError("series_writer_candidate_missing")
    attempt, immutable = writer_info
    preparation_path = _writer_preparation_path(
        root,
        int(attempt.get("execution_number", 0)),
    )
    candidate = immutable
    if preparation_path.is_file():
        preparation = _validate_writer_preparation(read_data(preparation_path))
        source = Path(str(preparation.get("candidate") or "")).resolve()
        workspace = root.parent.parent
        if (
            source.is_file()
            and workspace in source.parents
            and not _path_contains_symlink(source, workspace)
            and sha256_file(source) == attempt.get("candidate_sha256")
        ):
            candidate = source
    return attempt, candidate


def _prepared_writer_repair_candidate(
    root: Path,
    attempt: dict[str, Any],
) -> tuple[Path, Path]:
    execution_number = int(attempt.get("execution_number", 0))
    preparation_path = _writer_preparation_path(root, execution_number)
    if not preparation_path.is_file():
        raise ValueError("series_writer_preparation_missing")
    preparation = _validate_writer_preparation(read_data(preparation_path))
    workspace = root.parent.parent
    candidate = Path(str(preparation.get("candidate") or ""))
    if not candidate.is_absolute():
        candidate = workspace / candidate
    candidate = candidate.resolve(strict=False)
    if (
        candidate.is_symlink()
        or workspace not in candidate.parents
        or candidate.suffix.casefold() not in TEXT_ARTIFACT_SUFFIXES
    ):
        raise ValueError("series_writer_repair_candidate_unsafe")
    try:
        expected_ref = candidate.relative_to(workspace).as_posix()
    except ValueError as exc:
        raise ValueError("series_writer_repair_candidate_outside_workspace") from exc
    if preparation.get("candidate_ref") != expected_ref:
        raise ValueError("series_writer_repair_candidate_ref_mismatch")

    immutable = _safe_relative_file(
        root,
        attempt.get("candidate_ref"),
        role="series_writer_accepted_candidate",
    )
    if sha256_file(immutable) != attempt.get("candidate_sha256"):
        raise ValueError("series_writer_accepted_candidate_changed")
    return candidate, immutable


def _validated_current_series_state(
    root: Path,
    series_id: str,
) -> tuple[dict[str, Any], Path, dict[str, Any]]:
    root = root.resolve()
    workspace = root.parent.parent.resolve()
    series_parent = (workspace / "series").resolve()
    series_root = (series_parent / series_id).resolve()
    if series_parent not in series_root.parents:
        raise ValueError("current_series_state_path_unsafe")
    pointer_path = series_root / "current.json"
    if not pointer_path.is_file() or _path_contains_symlink(pointer_path, workspace):
        raise ValueError("current_series_state_missing_or_unsafe")
    pointer = read_data(pointer_path)
    if not isinstance(pointer, dict):
        raise ValueError("current_series_state_pointer_invalid")
    pointer_claim = pointer.get("pointer_sha256")
    pointer_unhashed = dict(pointer)
    pointer_unhashed.pop("pointer_sha256", None)
    if pointer_claim != stable_hash(pointer_unhashed):
        raise ValueError("current_series_state_pointer_hash_mismatch")
    if pointer.get("series_id") != series_id:
        raise ValueError("current_series_state_series_id_mismatch")

    state_ref = pointer.get("state_ref")
    if not isinstance(state_ref, str) or not state_ref.strip():
        raise ValueError("current_series_state_ref_invalid")
    lexical_revision = series_root / state_ref
    revision = lexical_revision.resolve()
    if (
        series_root not in revision.parents
        or not revision.is_dir()
        or _path_contains_symlink(lexical_revision, workspace)
    ):
        raise ValueError("current_series_state_revision_missing_or_unsafe")
    manifest_path = revision / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError("current_series_state_manifest_missing")
    manifest = read_data(manifest_path)
    if not isinstance(manifest, dict):
        raise ValueError("current_series_state_manifest_invalid")
    manifest_claim = manifest.get("manifest_sha256")
    manifest_unhashed = dict(manifest)
    manifest_unhashed.pop("manifest_sha256", None)
    if manifest_claim != stable_hash(manifest_unhashed):
        raise ValueError("current_series_state_manifest_hash_mismatch")
    if (
        manifest.get("series_id") != series_id
        or manifest.get("state_sha256") != pointer.get("state_sha256")
        or manifest_claim != pointer.get("manifest_sha256")
        or revision.name != pointer.get("state_sha256")
    ):
        raise ValueError("current_series_state_pointer_manifest_mismatch")

    pack_ref = manifest.get("series_pack_ref")
    if not isinstance(pack_ref, str) or not pack_ref.strip():
        raise ValueError("current_series_state_pack_ref_invalid")
    lexical_pack_path = revision / pack_ref
    pack_path = lexical_pack_path.resolve()
    if (
        revision not in pack_path.parents
        or not pack_path.is_file()
        or _path_contains_symlink(lexical_pack_path, workspace)
    ):
        raise ValueError("current_series_state_pack_missing_or_unsafe")
    pack = read_data(pack_path)
    if not isinstance(pack, dict):
        raise ValueError("current_series_state_pack_invalid")
    if stable_hash(pack) != manifest.get("series_pack_sha256"):
        raise ValueError("current_series_state_pack_hash_mismatch")
    blockers = validate_series_pack(pack)
    if blockers:
        raise ValueError(
            "current_series_state_pack_blocked:" + ",".join(blockers)
        )
    if (
        shared_structure_sha256(pack) != manifest.get("structure_sha256")
        or shared_structure_approval_sha256(pack)
        != manifest.get("structure_approval_sha256")
    ):
        raise ValueError("current_series_state_structure_hash_mismatch")

    member_ids = [
        str(item.get("producer_run_id") or "").strip()
        for item in pack.get("items", [])
        if isinstance(item, dict)
    ]
    if member_ids != manifest.get("member_run_ids"):
        raise ValueError("current_series_state_member_bindings_mismatch")
    if manifest.get("member_binding_count") != len(member_ids):
        raise ValueError("current_series_state_member_binding_count_mismatch")
    item_ids_by_member = {
        str(item.get("producer_run_id") or "").strip(): item.get("id")
        for item in pack.get("items", [])
        if isinstance(item, dict)
    }
    binding_hashes = manifest.get("member_binding_sha256")
    if not isinstance(binding_hashes, dict) or set(binding_hashes) != set(
        member_ids
    ):
        raise ValueError("current_series_state_member_binding_manifest_invalid")
    bindings_root = revision / "run-pack-bindings"
    for member_id in member_ids:
        lexical_binding = bindings_root / f"{member_id}.json"
        binding_path = lexical_binding.resolve()
        if (
            bindings_root.resolve() not in binding_path.parents
            or not binding_path.is_file()
            or _path_contains_symlink(lexical_binding, workspace)
        ):
            raise ValueError(
                f"current_series_state_member_binding_missing:{member_id}"
            )
        member_binding = read_data(binding_path)
        if not isinstance(member_binding, dict):
            raise ValueError(
                f"current_series_state_member_binding_invalid:{member_id}"
            )
        member_claim = member_binding.get("binding_sha256")
        member_unhashed = dict(member_binding)
        member_unhashed.pop("binding_sha256", None)
        if (
            member_claim != stable_hash(member_unhashed)
            or member_claim != binding_hashes.get(member_id)
            or member_binding.get("series_id") != series_id
            or member_binding.get("producer_run_id") != member_id
            or member_binding.get("item_id") != item_ids_by_member.get(member_id)
            or member_binding.get("series_state_sha256")
            != pointer.get("state_sha256")
            or member_binding.get("shared_structure_sha256")
            != manifest.get("structure_sha256")
            or member_binding.get("shared_structure_approval_sha256")
            != manifest.get("structure_approval_sha256")
            or member_binding.get("local_redundancy_report_count") != 0
            or member_binding.get("shared_redundancy_report_count") != 2
        ):
            raise ValueError(
                f"current_series_state_member_binding_hash_mismatch:{member_id}"
            )

    snapshot = (
        root
        / "checks"
        / "series-state"
        / str(pointer.get("state_sha256"))
        / "series-pack.json"
    )
    if snapshot.is_file():
        snapshot_payload = read_data(snapshot)
        if not isinstance(snapshot_payload, dict) or stable_hash(
            snapshot_payload
        ) != stable_hash(pack):
            raise ValueError("current_series_state_snapshot_collision")
    else:
        write_json(snapshot, pack)
    binding = {
        "schema_version": 1,
        "artifact_type": "series_atomic_state_binding",
        "series_id": series_id,
        "state_sha256": pointer.get("state_sha256"),
        "manifest_sha256": manifest_claim,
        "series_pack_sha256": manifest.get("series_pack_sha256"),
        "snapshot_ref": snapshot.relative_to(root).as_posix(),
        "snapshot_file_sha256": sha256_file(snapshot),
    }
    binding["binding_sha256"] = stable_hash(binding)
    return pack, snapshot, binding


def _legacy_series_plan_matches_atomic_state(
    candidate: dict[str, Any],
    current: dict[str, Any],
) -> bool:
    candidate_owners = candidate.get("canonical_owners", {})
    current_owners = current.get("canonical_owners", {})
    if not isinstance(candidate_owners, dict) or not isinstance(
        current_owners, dict
    ):
        return False
    if any(
        candidate_owners.get(scope) != owner
        for scope, owner in current_owners.items()
    ):
        return False
    known_ids = {
        str(item.get("id"))
        for item in candidate.get("items", [])
        if isinstance(item, dict) and item.get("id")
    }
    extra_owners = {
        scope: owner
        for scope, owner in candidate_owners.items()
        if scope not in current_owners
    }
    if any(
        not isinstance(scope, str)
        or not scope.strip()
        or not isinstance(owner, str)
        or not owner.strip()
        or owner in known_ids
        for scope, owner in extra_owners.items()
    ):
        return False

    candidate_items = candidate.get("items", [])
    current_items = current.get("items", [])
    if not isinstance(candidate_items, list) or not isinstance(current_items, list):
        return False
    if [item.get("id") for item in candidate_items if isinstance(item, dict)] != [
        item.get("id") for item in current_items if isinstance(item, dict)
    ]:
        return False
    reconciled = deepcopy(candidate)
    reconciled["canonical_owners"] = deepcopy(current_owners)
    for candidate_item, current_item in zip(
        reconciled.get("items", []), current_items
    ):
        if not isinstance(candidate_item, dict) or not isinstance(current_item, dict):
            return False
        candidate_binding = candidate_item.get("producer_run_id")
        current_binding = current_item.get("producer_run_id")
        if candidate_binding not in {None, current_binding}:
            return False
        if candidate_binding is None and current_binding is not None:
            candidate_item["producer_run_id"] = current_binding
    return stable_hash(reconciled) == stable_hash(current)


def _series_pack_for_run(
    root: Path,
) -> tuple[dict[str, Any], Path, dict[str, Any], dict[str, Any]]:
    info = _latest_passed_candidate_info(root, (SERIES_PLAN_STEP,))
    if info is None:
        raise ValueError("series_pack_attempt_missing")
    attempt, path = info
    payload = read_data(path)
    if not isinstance(payload, dict):
        raise ValueError("series_pack_object_required")
    series_id = str(payload.get("series_id") or "").strip()
    if not series_id:
        raise ValueError("series_pack_series_id_missing")
    try:
        current, snapshot, atomic_binding = _validated_current_series_state(
            root,
            series_id,
        )
    except ValueError as exc:
        if validate_series_pack(payload):
            raise
        return payload, path, attempt, {
            "schema_version": 1,
            "artifact_type": "series_atomic_state_binding",
            "status": "legacy_unbound",
            "reason": str(exc),
            "recovered_legacy_plan": False,
        }

    if stable_hash(payload) == stable_hash(current):
        return current, snapshot, attempt, {
            **atomic_binding,
            "status": "bound",
            "accepted_plan_candidate_sha256": attempt.get("candidate_sha256"),
            "recovered_legacy_plan": False,
        }
    if _legacy_series_plan_matches_atomic_state(payload, current):
        return current, snapshot, attempt, {
            **atomic_binding,
            "status": "recovered",
            "accepted_plan_candidate_sha256": attempt.get("candidate_sha256"),
            "recovered_legacy_plan": True,
            "recovery_reason": (
                "accepted_plan_drift_limited_to_external_owner_entries_and_"
                "missing_atomic_producer_bindings"
            ),
        }
    raise ValueError("series_plan_atomic_state_mismatch")


def _series_plan_runtime_attestation(
    root: Path,
    candidate: Path,
) -> dict[str, Any]:
    payload = read_data(candidate)
    blockers: list[str] = []
    if not isinstance(payload, dict):
        blockers.append("series_pack_object_required")
        payload = {}
    blockers.extend(
        f"series_pack:{blocker}" for blocker in validate_series_pack(payload)
    )
    atomic_binding: dict[str, Any] | None = None
    series_id = str(payload.get("series_id") or "").strip()
    if series_id:
        try:
            current, _, atomic_binding = _validated_current_series_state(
                root,
                series_id,
            )
            if stable_hash(payload) != stable_hash(current):
                blockers.append("series_pack_not_current_atomic_revision")
        except (OSError, TypeError, ValueError) as exc:
            blockers.append("atomic_series_state:" + str(exc))
    else:
        blockers.append("atomic_series_state:series_id_missing")
    attestation = {
        "schema_version": 1,
        "artifact_type": "series_plan_runtime_attestation",
        "candidate_sha256": sha256_file(candidate),
        "series_pack_sha256": stable_hash(payload),
        "atomic_state_binding": atomic_binding,
        "status": "pass" if not blockers else "fail",
        "blockers": sorted(set(blockers)),
    }
    attestation["attestation_sha256"] = stable_hash(attestation)
    return attestation


def _series_review_member_contents(
    root: Path,
    state: dict[str, Any],
) -> dict[str, str]:
    contents: dict[str, str] = {}
    refs = state.get("member_snapshot_refs")
    hashes = state.get("member_snapshot_sha256")
    if not isinstance(refs, dict) or not isinstance(hashes, dict):
        raise ValueError("series_review_member_snapshots_missing")
    for item_id, ref in refs.items():
        path = (root / str(ref or "")).resolve()
        if root not in path.parents or not path.is_file():
            raise ValueError(f"series_review_member_snapshot_missing:{item_id}")
        if sha256_file(path) != hashes.get(item_id):
            raise ValueError(f"series_review_member_snapshot_hash_mismatch:{item_id}")
        contents[str(item_id)] = path.read_text(encoding="utf-8")
    return contents


def _series_review_public_result(
    root: Path,
    candidate: Path,
    state: dict[str, Any],
) -> dict[str, Any]:
    paths = _series_review_working_paths(root, int(state["execution_number"]))
    candidate_snapshot = _managed_review_candidate_snapshot(
        root,
        state,
        paths,
        role="series_review",
    )
    matrix = (root / state["matrix_ref"]).resolve()
    review = (root / state["review_ref"]).resolve()
    submission = (root / state["submission_ref"]).resolve()
    member_paths = {
        item_id: str((root / ref).resolve())
        for item_id, ref in state["member_snapshot_refs"].items()
    }
    result = {
        "schema_version": 1,
        "artifact_type": "series_portfolio_review_prepared",
        "candidate": str(candidate),
        "candidate_snapshot": str(candidate_snapshot),
        "candidate_sha256": state["candidate_sha256"],
        "portfolio_candidate": str(matrix),
        "portfolio_candidate_sha256": state["portfolio_candidate_sha256"],
        "series_atomic_state_binding": state.get(
            "series_atomic_state_binding"
        ),
        "member_snapshots": member_paths,
        "review_output": str(review),
        "review_submission": str(submission),
        "reviewer_run_id": state["checker"]["execution_id"],
        "deterministic_status": state["deterministic_status"],
        "deterministic_blockers": list(state["deterministic_blockers"]),
        "main_agent_must_not_write_review": True,
        "spawn_unavailable_blocker": "independent_reviewer_spawn_unavailable",
        "after_subagent_command": (
            "series-finalize --run-root RUN_ROOT --candidate OUTPUT_PATH"
        ),
    }
    if state["deterministic_status"] == "fail":
        result.update({
            "next_required_action": "run_series_finalize",
            "required_host_recipient": None,
            "spawn_receipt_required": False,
            "reviewer_spawn_state": "not_required_for_deterministic_failure",
            "orchestration_instruction": (
                "The deterministic portfolio matrix has blockers. Do not spawn "
                "a reviewer. Run after_subagent_command once so runtime records "
                "the repair-required attempt and opens the writer repair handoff."
            ),
        })
        return result

    cli_path = runtime_cli_entrypoint(__file__)
    result.update({
        "subagent_skill": "content-semantic-redundancy-review",
        "subagent_scope_contract": {
            "read_paths": [str(matrix), str(review), *member_paths.values()],
            "write_paths": [str(review), str(submission)],
            "runtime_entrypoint": str(cli_path),
            "sibling_run_reads_forbidden": True,
            "prior_review_example_discovery_forbidden": True,
        },
        "subagent_prompt": (
            "Use $content-semantic-redundancy-review as one dedicated fresh-context "
            "series portfolio checker. Read the immutable portfolio matrix at "
            f"{matrix}, every exact member snapshot in this map: {member_paths}, "
            f"and the prefilled review scaffold at {review}. Your evidence scope "
            "is closed: read only those paths and the installed runtime entrypoint "
            "used by the submit command. Do not inspect sibling runs or prior "
            "reviews and do not edit any content. Keep every prefilled identity, "
            "hash, item ID, pair_id, left_id and right_id unchanged. For every "
            "within_page_judgment and cross_page_judgment, set classification to "
            "exactly one of distinct, useful_progression, allowed_recap, "
            "harmful_duplicate, partial_overlap or contradiction and add a unique "
            "pair_specific_note of at least 16 characters. Add semantic_delta for "
            "useful_progression and repair_action for harmful_duplicate, "
            "partial_overlap or contradiction. Remove optional fields that remain "
            "null. Set agent_verdict to pass only when unresolved_blockers is empty; "
            "otherwise use fail or blocked and list concrete blockers. Write the "
            "completed review as one complete file operation. Then run exactly: "
            f"python3 {cli_path} series-review-submit --run-root {root} "
            f"--review {review}. Repair only protocol errors and stop only after "
            f"the submission receipt exists at {submission}."
        ),
    })
    result.update(
        _direct_spawn_contract(
            result["subagent_prompt"],
            task_name=_managed_reviewer_task_name("series_review", state),
        )
    )
    if submission.is_file():
        result.pop("spawn_agent_call", None)
        result.update({
            "next_required_action": "run_series_finalize",
            "required_host_recipient": None,
            "spawn_receipt_required": False,
            "reviewer_spawn_state": "submission_present",
            "orchestration_instruction": (
                "The hash-bound portfolio submission already exists. Do not "
                "spawn or resume a reviewer; run after_subagent_command now."
            ),
        })
    return result


def _series_retry_uses_unchanged_writer_candidate(
    attempts: list[dict[str, Any]],
    candidate_sha256: str | None,
) -> bool:
    if not attempts or not isinstance(candidate_sha256, str):
        return False
    latest = attempts[-1]
    checker = latest.get("checker")
    return bool(
        latest.get("decision", {}).get("status") == "repair_required"
        and isinstance(checker, dict)
        and checker.get("portfolio_document_sha256") == candidate_sha256
    )


def _series_atomic_state_review_retry(
    root: Path,
    attempt: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not isinstance(attempt, dict):
        return None
    decision = attempt.get("decision")
    checker = attempt.get("checker")
    if not isinstance(decision, dict) or not isinstance(checker, dict):
        return None
    unresolved = checker.get("unresolved_blockers")
    if (
        decision.get("status") != "repair_required"
        or not isinstance(unresolved, list)
        or not unresolved
        or any(
            not isinstance(blocker, str)
            or not (
                blocker.startswith("canonical_owner_registry_invalid:")
                or blocker
                == "series_report_binding:series_final_portfolio_report_not_pass"
            )
            for blocker in unresolved
        )
    ):
        return None
    try:
        series_pack, _, _, binding = _series_pack_for_run(root)
        if binding.get("status") != "recovered":
            return None
        writer_attempt, candidate = _latest_writer_source_candidate(root)
        candidate_sha256 = sha256_file(candidate)
        if (
            candidate_sha256 != writer_attempt.get("candidate_sha256")
            or candidate_sha256 != checker.get("portfolio_document_sha256")
        ):
            return None
        objective_report = _candidate_objective_report(root, candidate)
        if (
            objective_report.get("status") != "pass"
            or objective_report.get("blockers")
        ):
            return None
        sections, section_blockers = _series_portfolio_sections(
            root,
            candidate.read_text(encoding="utf-8"),
        )
        if section_blockers:
            return None
        report = verify_content_series(series_pack, sections)
        if (
            report.get("status") != "needs_independent_review"
            or report.get("blockers")
        ):
            return None
    except (OSError, TypeError, ValueError):
        return None
    return {
        "schema_version": 1,
        "artifact_type": "series_atomic_state_review_retry",
        "status": "ready",
        "reason": "legacy_series_plan_recovered_from_atomic_state",
        "candidate_sha256": candidate_sha256,
        "candidate_change_required": False,
        "portfolio_reviewer_relaunch_required": True,
        "series_atomic_state_binding": binding,
        "superseded_blockers": list(unresolved),
    }


def prepare_series_review(
    run_root: str | Path,
    candidate_path: str | Path,
) -> dict[str, Any]:
    """Prepare one immutable whole-series matrix for a fresh reviewer."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SERIES_VERIFY_STEP:
        raise ValueError("series_review_prepare_requires_current_series_step")
    attempts = load_attempts(root, SERIES_VERIFY_STEP)
    workspace = root.parent.parent
    candidate = Path(candidate_path)
    if not candidate.is_absolute():
        candidate = workspace / candidate
    candidate = candidate.resolve()
    atomic_state_retry = _series_atomic_state_review_retry(
        root,
        attempts[-1] if attempts else None,
    )
    if _series_retry_uses_unchanged_writer_candidate(
        attempts,
        sha256_file(candidate) if candidate.is_file() else None,
    ) and atomic_state_retry is None:
        return {
            "schema_version": 1,
            "artifact_type": "series_portfolio_writer_repair_required",
            "candidate": str(candidate),
            "candidate_sha256": sha256_file(candidate),
            "next_required_action": "follow_runtime_repair_handoff",
            "unchanged_series_attempt_recorded": False,
            "next_action": next_action(root),
        }
    if len(attempts) >= 3:
        raise RuntimeError("step is blocked after three executions")
    execution_number = len(attempts) + 1
    paths = _series_review_working_paths(root, execution_number)
    if paths["state"].is_file():
        state = _validate_series_review_state(read_data(paths["state"]))
        prepared_candidate = _managed_preparation_source_candidate(
            root,
            state,
            role="series_review",
        )
        _managed_review_candidate_snapshot(
            root,
            state,
            paths,
            role="series_review",
        )
        if (
            state["deterministic_status"] != "fail"
            and not paths["submission"].is_file()
        ):
            try:
                submit_series_review(root, paths["review"])
            except (FileNotFoundError, TypeError, ValueError):
                pass
        return _series_review_public_result(root, prepared_candidate, state)

    if (
        not candidate.is_file()
        or workspace not in candidate.parents
        or _path_contains_symlink(candidate, workspace)
    ):
        raise ValueError("series_review_candidate_missing_or_outside_workspace")
    writer_attempt, _ = _latest_writer_source_candidate(root)
    candidate_sha256 = sha256_file(candidate)
    if candidate_sha256 != writer_attempt.get("candidate_sha256"):
        raise ValueError("series_review_candidate_writer_hash_mismatch")
    objective_report = _candidate_objective_report(root, candidate)

    paths["state"].parent.mkdir(parents=True, exist_ok=True)
    candidate_snapshot = _review_candidate_snapshot_path(
        paths["candidate_snapshot_base"],
        candidate,
    )
    shutil.copy2(candidate, candidate_snapshot)
    if sha256_file(candidate_snapshot) != candidate_sha256:
        raise RuntimeError("series_review_candidate_snapshot_hash_mismatch")
    sections, section_blockers = _series_portfolio_sections(
        root,
        candidate_snapshot.read_text(encoding="utf-8"),
    )
    paths["members"].mkdir(parents=True, exist_ok=True)
    member_refs: dict[str, str] = {}
    member_hashes: dict[str, str] = {}
    for item_id, text in sections.items():
        member_path = paths["members"] / f"{item_id}.md"
        member_path.write_text(text, encoding="utf-8")
        member_refs[item_id] = member_path.relative_to(root).as_posix()
        member_hashes[item_id] = sha256_file(member_path)

    series_pack, series_path, series_attempt, series_state_binding = (
        _series_pack_for_run(root)
    )
    matrix = verify_content_series(series_pack, sections)
    preparation_blockers = sorted(set([
        *section_blockers,
        *objective_report.get("blockers", []),
    ]))
    if preparation_blockers:
        matrix["blockers"] = sorted(set([
            *matrix.get("blockers", []),
            *preparation_blockers,
        ]))
        matrix["status"] = "fail"
        if isinstance(matrix.get("series_state"), dict):
            matrix["series_state"]["computed_final_status"] = "fail"
        matrix.pop("report_sha256", None)
        matrix["report_sha256"] = stable_hash(matrix)
    if matrix.get("status") not in {"fail", "needs_independent_review"}:
        raise RuntimeError("series_review_matrix_unexpected_status")
    write_json(paths["matrix"], matrix)
    producer = _issue_automatic_execution_identity(
        root,
        "producer",
        label=f"series-review:{execution_number}:producer",
    )
    checker = _issue_automatic_execution_identity(
        root,
        "checker",
        label=f"series-review:{execution_number}:checker",
    )
    review = {
        "checker_run_id": checker["execution_id"],
        "candidate_sha256": matrix["final_portfolio_candidate_sha256"],
        "independent": True,
        "unresolved_blockers": [],
        "reviewed_item_ids": list(matrix.get("item_ids", [])),
        "producer_run_ids": sorted(set(
            matrix.get("producer_run_ids_by_item", {}).values()
        )),
        "within_page_judgments": [{
            "pair_id": row["pair_id"],
            "left_id": row["left_id"],
            "right_id": row["right_id"],
            "classification": None,
            "pair_specific_note": None,
            "semantic_delta": None,
            "repair_action": None,
        } for row in matrix.get("within_page_h2_pairs", [])],
        "cross_page_judgments": [{
            "pair_id": row["pair_id"],
            "left_id": row["left_id"],
            "right_id": row["right_id"],
            "classification": None,
            "pair_specific_note": None,
            "semantic_delta": None,
            "repair_action": None,
        } for row in matrix.get("cross_page_differentiation_pairs", [])],
        "agent_verdict": None,
    }
    write_json(paths["review"], review)
    state: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "series_portfolio_review_preparation",
        "step_id": SERIES_VERIFY_STEP,
        "execution_number": execution_number,
        "candidate_ref": candidate.relative_to(workspace).as_posix(),
        "candidate_sha256": candidate_sha256,
        "candidate_snapshot_ref": candidate_snapshot.relative_to(root).as_posix(),
        "candidate_snapshot_file_sha256": sha256_file(candidate_snapshot),
        "series_pack_ref": series_path.relative_to(root).as_posix(),
        "series_pack_candidate_sha256": series_attempt.get("candidate_sha256"),
        "series_pack_effective_sha256": stable_hash(series_pack),
        "series_atomic_state_binding": series_state_binding,
        "member_snapshot_refs": member_refs,
        "member_snapshot_sha256": member_hashes,
        "matrix_ref": paths["matrix"].relative_to(root).as_posix(),
        "matrix_file_sha256": sha256_file(paths["matrix"]),
        "portfolio_candidate_sha256": matrix[
            "final_portfolio_candidate_sha256"
        ],
        "review_ref": paths["review"].relative_to(root).as_posix(),
        "report_ref": paths["report"].relative_to(root).as_posix(),
        "structure_report_ref": paths["structure"].relative_to(root).as_posix(),
        "binding_ref": paths["binding"].relative_to(root).as_posix(),
        "submission_ref": paths["submission"].relative_to(root).as_posix(),
        "deterministic_status": matrix["status"],
        "deterministic_blockers": list(matrix.get("blockers", [])),
        "objective_report": objective_report,
        "producer": producer,
        "checker": checker,
    }
    state["preparation_sha256"] = stable_hash(state)
    write_json(paths["state"], state)
    return _series_review_public_result(root, candidate, state)


def submit_series_review(
    run_root: str | Path,
    review_path: str | Path,
) -> dict[str, Any]:
    """Validate the dedicated portfolio checker and seal its submission."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SERIES_VERIFY_STEP:
        raise ValueError("series_review_submit_requires_current_series_step")
    execution_number = len(load_attempts(root, SERIES_VERIFY_STEP)) + 1
    paths = _series_review_working_paths(root, execution_number)
    if not paths["state"].is_file():
        raise ValueError("series_review_prepare_required")
    state = _validate_series_review_state(read_data(paths["state"]))
    if state["deterministic_status"] == "fail":
        raise ValueError("series_review_not_allowed_for_deterministic_failure")
    review = Path(review_path).resolve()
    expected_review = (root / state["review_ref"]).resolve()
    if review != expected_review or root not in review.parents:
        raise ValueError("series_review_path_mismatch")
    if not review.is_file() or _path_contains_symlink(review, root):
        raise ValueError("series_review_missing_or_unsafe")
    payload = read_data(review)
    if not isinstance(payload, dict):
        raise ValueError("series_review_object_required")
    checker = state["checker"]
    if payload.get("checker_run_id") != checker["execution_id"]:
        raise ValueError("series_reviewer_identity_mismatch")
    series_pack = read_data((root / state["series_pack_ref"]).resolve())
    contents = _series_review_member_contents(root, state)
    report = verify_content_series(
        series_pack,
        contents,
        independent_review=payload,
    )
    validation_blockers = report.get("independent_review", {}).get(
        "validation_blockers",
        [],
    )
    if validation_blockers:
        raise ValueError(
            "series_review_protocol_invalid:"
            + ",".join(sorted(set(validation_blockers)))
        )
    report["portfolio_document_sha256"] = state["candidate_sha256"]
    report.pop("report_sha256", None)
    report["report_sha256"] = stable_hash(report)
    report_path = (root / state["report_ref"]).resolve()
    write_json(report_path, report)
    submission: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "series_portfolio_review_submission",
        "step_id": SERIES_VERIFY_STEP,
        "execution_number": execution_number,
        "preparation_sha256": state["preparation_sha256"],
        "candidate_sha256": state["candidate_sha256"],
        "portfolio_candidate_sha256": state["portfolio_candidate_sha256"],
        "reviewer_run_id": checker["execution_id"],
        "review_ref": state["review_ref"],
        "review_file_sha256": sha256_file(review),
        "report_ref": state["report_ref"],
        "report_file_sha256": sha256_file(report_path),
        "report_sha256": report["report_sha256"],
        "protocol_status": "pass",
        "portfolio_status": report["status"],
        "portfolio_blockers": list(report.get("blockers", [])),
        "submitted_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    submission["submission_sha256"] = stable_hash(submission)
    submission_path = (root / state["submission_ref"]).resolve()
    write_json(submission_path, submission)
    return {
        **submission,
        "submission_ref": str(submission_path),
        "next_required_action": "return_to_parent_for_series_finalize",
    }


def finalize_series_review(
    run_root: str | Path,
    candidate_path: str | Path,
) -> dict[str, Any]:
    """Record one deterministic or independently reviewed portfolio report."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SERIES_VERIFY_STEP:
        raise ValueError("series_finalize_requires_current_series_step")
    execution_number = len(load_attempts(root, SERIES_VERIFY_STEP)) + 1
    paths = _series_review_working_paths(root, execution_number)
    if not paths["state"].is_file():
        raise ValueError("series_review_prepare_required")
    state = _validate_series_review_state(read_data(paths["state"]))
    prepared_candidate = _managed_preparation_source_candidate(
        root,
        state,
        role="series_review",
    )
    _managed_review_candidate_snapshot(
        root,
        state,
        paths,
        role="series_review",
    )
    candidate = Path(candidate_path).resolve()
    if candidate != prepared_candidate:
        raise ValueError("series_finalize_candidate_path_mismatch")
    previous_attempts = load_attempts(root, SERIES_VERIFY_STEP)
    if _series_retry_uses_unchanged_writer_candidate(
        previous_attempts,
        state.get("candidate_sha256"),
    ) and _series_atomic_state_review_retry(
        root,
        previous_attempts[-1] if previous_attempts else None,
    ) is None:
        raise ValueError(
            "series_finalize_unchanged_writer_candidate_forbidden:"
            "follow_next_action_runtime_repair_handoff"
        )

    if state["deterministic_status"] == "fail":
        report = read_data((root / state["matrix_ref"]).resolve())
        report["portfolio_document_sha256"] = state["candidate_sha256"]
        report.pop("report_sha256", None)
        report["report_sha256"] = stable_hash(report)
        report_path = (root / state["report_ref"]).resolve()
        write_json(report_path, report)
        review_attested = False
    else:
        submission_path = (root / state["submission_ref"]).resolve()
        if not submission_path.is_file():
            try:
                submit_series_review(root, (root / state["review_ref"]).resolve())
            except (FileNotFoundError, TypeError, ValueError) as exc:
                raise ValueError(
                    "series_review_submission_missing:" + str(exc)
                ) from exc
        submission = read_data(submission_path)
        claimed = submission.get("submission_sha256")
        unhashed = dict(submission)
        unhashed.pop("submission_sha256", None)
        if claimed != stable_hash(unhashed):
            raise ValueError("series_review_submission_hash_mismatch")
        if submission.get("preparation_sha256") != state["preparation_sha256"]:
            raise ValueError("series_review_submission_preparation_mismatch")
        report_path = (root / state["report_ref"]).resolve()
        if sha256_file(report_path) != submission.get("report_file_sha256"):
            raise ValueError("series_review_submission_report_hash_mismatch")
        report = read_data(report_path)
        review_attested = True

    series_pack = read_data((root / state["series_pack_ref"]).resolve())
    structure_report = verify_series_structure(series_pack)
    write_json(paths["structure"], structure_report)
    binding = build_series_report_binding(
        series_pack,
        structure_report,
        report,
    )
    write_json(paths["binding"], binding)
    unresolved = list(report.get("blockers", []))
    if binding.get("status") != "pass":
        unresolved.extend(
            f"series_report_binding:{blocker}"
            for blocker in binding.get("blockers", [])
        )
    report_passed = report.get("status") == "pass" and not unresolved
    producer = state["producer"]
    checker = state["checker"]
    attempt = record_step_attempt(
        root,
        SERIES_VERIFY_STEP,
        producer["execution_id"],
        report_path,
        {
            "checker_run_id": checker["execution_id"],
            "candidate_sha256": sha256_file(report_path),
            "agent_verdict": "pass" if report_passed else "fail",
            "independent": True,
            "deterministic_verdict": "pass" if report_passed else "fail",
            "unresolved_blockers": sorted(set(unresolved)),
            "portfolio_document_sha256": state["candidate_sha256"],
            "series_portfolio_report_sha256": report.get("report_sha256"),
            "series_structure_report": structure_report,
            "series_report_binding": binding,
            "fresh_subagent_review_attested": review_attested,
        },
        producer_identity_token=producer["token"],
        checker_identity_token=checker["token"],
    )
    return {
        "schema_version": 1,
        "artifact_type": "series_finalize_result",
        "portfolio_report": str(report_path),
        "portfolio_report_sha256": report.get("report_sha256"),
        "portfolio_status": report.get("status"),
        "structure_report": str(paths["structure"]),
        "report_binding": str(paths["binding"]),
        "attempt": attempt,
        "next_action": next_action(root),
    }


def _final_review_working_paths(
    root: Path,
    execution_number: int,
) -> dict[str, Path]:
    working = root / "steps" / FINAL_QUALITY_STEP / "working"
    return {
        "candidate_snapshot_base": working / f"prepared-candidate-{execution_number}",
        "state": working / f"review-preparation-{execution_number}.json",
        "task": working / f"redundancy-task-{execution_number}.json",
        "review": working / f"independent-review-{execution_number}.json",
        "report": working / f"redundancy-report-{execution_number}.json",
        "submission": working / f"review-submission-{execution_number}.json",
        "evidence": working / f"evidence-manifest-{execution_number}.json",
    }


def _validate_final_review_state(state: Any) -> dict[str, Any]:
    if not isinstance(state, dict):
        raise ValueError("final_review_preparation_object_required")
    if state.get("schema_version") != 1:
        raise ValueError("final_review_preparation_schema_invalid")
    if state.get("artifact_type") != "final_review_preparation":
        raise ValueError("final_review_preparation_type_invalid")
    claimed = state.get("preparation_sha256")
    unhashed = dict(state)
    unhashed.pop("preparation_sha256", None)
    if claimed != stable_hash(unhashed):
        raise ValueError("final_review_preparation_hash_mismatch")
    return state


def _latest_final_redundancy_report_path(root: Path) -> Path | None:
    for attempt in reversed(load_attempts(root, FINAL_QUALITY_STEP)):
        manifest_ref = attempt.get("evidence_manifest_ref")
        if not isinstance(manifest_ref, str):
            continue
        manifest_path = (root / manifest_ref).resolve()
        if root not in manifest_path.parents or not manifest_path.is_file():
            continue
        manifest = read_data(manifest_path)
        row = manifest.get("redundancy_reports", {}).get("final", {})
        report_ref = row.get("ref") if isinstance(row, dict) else None
        if not isinstance(report_ref, str):
            continue
        report_path = (root / report_ref).resolve()
        if root in report_path.parents and report_path.is_file():
            return report_path
    return None


def _latest_final_redundancy_report(root: Path) -> dict[str, Any] | None:
    report_path = _latest_final_redundancy_report_path(root)
    if report_path is None:
        return None
    report = read_data(report_path)
    return report if isinstance(report, dict) else None


def _final_repair_paths(root: Path, repair_number: int) -> dict[str, Path]:
    repair_root = root / "repairs" / FINAL_QUALITY_STEP
    return {
        "preparation": repair_root / f"repair-preparation-{repair_number}.json",
        "registration": repair_root / f"repair-registration-{repair_number}.json",
    }


def _validate_final_repair_preparation(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("final_repair_preparation_object_required")
    if value.get("schema_version") != 1:
        raise ValueError("final_repair_preparation_schema_invalid")
    if value.get("artifact_type") != "final_quality_repair_preparation":
        raise ValueError("final_repair_preparation_type_invalid")
    claimed = value.get("preparation_sha256")
    unhashed = dict(value)
    unhashed.pop("preparation_sha256", None)
    if claimed != stable_hash(unhashed):
        raise ValueError("final_repair_preparation_hash_mismatch")
    return value


def _validate_final_repair_registration(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("final_repair_registration_object_required")
    if value.get("schema_version") != 1:
        raise ValueError("final_repair_registration_schema_invalid")
    if value.get("artifact_type") != "final_quality_repair_registration":
        raise ValueError("final_repair_registration_type_invalid")
    claimed = value.get("registration_sha256")
    unhashed = dict(value)
    unhashed.pop("registration_sha256", None)
    if claimed != stable_hash(unhashed):
        raise ValueError("final_repair_registration_hash_mismatch")
    return value


def _final_repair_public_result(
    root: Path,
    state: dict[str, Any],
) -> dict[str, Any]:
    candidate = Path(state["candidate"])
    report = (root / state["final_report_ref"]).resolve()
    return {
        "schema_version": 1,
        "artifact_type": "final_quality_repair_prepared",
        "repair_number": state["repair_number"],
        "candidate": str(candidate),
        "baseline_candidate_sha256": state["baseline_candidate_sha256"],
        "final_report": str(report),
        "full_material_verdict": state["full_material_verdict"],
        "full_material_rationale": state["full_material_rationale"],
        "full_material_blockers": state["full_material_blockers"],
        "input_paths": state["input_paths"],
        "input_hashes": state["input_hashes"],
        "objective_constraints": state.get("objective_constraints"),
        "next_required_action": "repair_candidate_then_register",
        "instruction": (
            "Read the final_report and every exact input_path before editing. "
            "Repair only the listed blockers, preserve supported factual claims, "
            "and do not add new claims merely to increase length. Then run "
            "final-repair-register; do not rerun final-review-prepare on the old "
            "candidate and do not edit Run Pack receipts manually."
        ),
        "after_write_command": (
            "final-repair-register --run-root RUN_ROOT --candidate OUTPUT_PATH"
        ),
    }


def prepare_final_repair(
    run_root: str | Path,
    candidate_path: str | Path,
) -> dict[str, Any]:
    """Bind failed final review evidence and writer inputs before a repair."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != FINAL_QUALITY_STEP:
        raise ValueError("final_repair_prepare_requires_current_final_step")
    attempts = load_attempts(root, FINAL_QUALITY_STEP)
    if not attempts or attempts[-1].get("decision", {}).get("status") != "repair_required":
        raise ValueError("final_repair_prepare_requires_repair_required_attempt")
    latest_attempt = attempts[-1]
    workspace = root.parent.parent
    candidate = Path(candidate_path)
    if not candidate.is_absolute():
        candidate = workspace / candidate
    candidate = candidate.resolve()
    if (
        not candidate.is_file()
        or workspace not in candidate.parents
        or _path_contains_symlink(candidate, workspace)
    ):
        raise ValueError("final_repair_candidate_missing_or_outside_workspace")
    candidate_sha256 = sha256_file(candidate)
    if candidate_sha256 != latest_attempt.get("candidate_sha256"):
        raise ValueError("final_repair_candidate_changed_before_prepare")

    repair_root = root / "repairs" / FINAL_QUALITY_STEP
    existing = sorted(repair_root.glob("repair-preparation-*.json"))
    if existing:
        latest_state = _validate_final_repair_preparation(read_data(existing[-1]))
        latest_paths = _final_repair_paths(root, int(latest_state["repair_number"]))
        if (
            not latest_paths["registration"].is_file()
            and latest_state.get("final_attempt_sha256")
            == latest_attempt.get("attempt_sha256")
            and latest_state.get("baseline_candidate_sha256") == candidate_sha256
        ):
            return _final_repair_public_result(root, latest_state)
    repair_number = len(existing) + 1
    if repair_number > 3:
        raise RuntimeError("final repair is blocked after three registered cycles")

    report_path = _latest_final_redundancy_report_path(root)
    if report_path is None:
        raise ValueError("final_repair_report_missing")
    report = read_data(report_path)
    verdict = report.get("full_material_verdict")
    blockers = report.get("full_material_blockers")
    rationale = report.get("full_material_rationale")
    if verdict not in {"fail", "blocked"}:
        raise ValueError("final_repair_failed_verdict_required")
    if not isinstance(blockers, list) or not blockers:
        raise ValueError("final_repair_blockers_missing")
    if not isinstance(rationale, str) or not rationale.strip():
        raise ValueError("final_repair_rationale_missing")

    input_paths, input_hashes = _writer_required_inputs(root)
    producer = _issue_automatic_execution_identity(
        root,
        "producer",
        label=f"final-repair:{repair_number}:writer",
    )
    paths = _final_repair_paths(root, repair_number)
    state = {
        "schema_version": 1,
        "artifact_type": "final_quality_repair_preparation",
        "repair_number": repair_number,
        "candidate": str(candidate),
        "baseline_candidate_sha256": candidate_sha256,
        "final_attempt_sha256": latest_attempt["attempt_sha256"],
        "final_report_ref": report_path.relative_to(root).as_posix(),
        "final_report_file_sha256": sha256_file(report_path),
        "full_material_verdict": verdict,
        "full_material_rationale": rationale.strip(),
        "full_material_blockers": list(blockers),
        "input_paths": input_paths,
        "input_hashes": input_hashes,
        "objective_constraints": _explicit_word_count_constraints(root),
        "producer": producer,
        "prepared_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    state["preparation_sha256"] = stable_hash(state)
    paths["preparation"].parent.mkdir(parents=True, exist_ok=True)
    write_json(paths["preparation"], state)
    return _final_repair_public_result(root, state)


def register_final_repair(
    run_root: str | Path,
    candidate_path: str | Path,
) -> dict[str, Any]:
    """Register one prepared content repair and reopen its dependent checks."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != FINAL_QUALITY_STEP:
        raise ValueError("final_repair_register_requires_current_final_step")
    repair_root = root / "repairs" / FINAL_QUALITY_STEP
    preparations = sorted(repair_root.glob("repair-preparation-*.json"))
    if not preparations:
        raise ValueError("final_repair_prepare_required")
    preparation_path = preparations[-1]
    state = _validate_final_repair_preparation(read_data(preparation_path))
    paths = _final_repair_paths(root, int(state["repair_number"]))
    if paths["registration"].is_file():
        registration = _validate_final_repair_registration(
            read_data(paths["registration"])
        )
        return {**registration, "next_action": next_action(root)}

    candidate = Path(candidate_path).resolve()
    if str(candidate) != state.get("candidate"):
        raise ValueError("final_repair_candidate_path_mismatch")
    workspace = root.parent.parent
    if (
        not candidate.is_file()
        or workspace not in candidate.parents
        or _path_contains_symlink(candidate, workspace)
    ):
        raise ValueError("final_repair_candidate_missing_or_unsafe")
    candidate_sha256 = sha256_file(candidate)
    if candidate_sha256 == state.get("baseline_candidate_sha256"):
        raise ValueError("final_repair_candidate_unchanged")
    objective_report = _candidate_objective_report(root, candidate)
    _raise_objective_failure(
        "final_repair_objective_constraints_failed",
        objective_report,
    )

    route = read_data(root / "route-card.yaml")
    active_steps = [
        str(step.get("id"))
        for step in route.get("steps", [])
        if isinstance(step, dict)
        and step.get("status") not in {"not_applicable", "deferred"}
    ]
    if WRITE_CONTENT_STEP not in active_steps:
        raise ValueError("final_repair_write_step_not_active")
    revision = register_content_revision(
        root,
        candidate,
    )
    if revision.get("status") != "registered":
        raise RuntimeError("final_repair_content_revision_not_registered")
    if revision.get("document_sha256") != candidate_sha256:
        raise RuntimeError("final_repair_content_revision_hash_mismatch")
    registration = {
        "schema_version": 1,
        "artifact_type": "final_quality_repair_registration",
        "repair_number": state["repair_number"],
        "preparation_ref": preparation_path.relative_to(root).as_posix(),
        "preparation_sha256": state["preparation_sha256"],
        "candidate": str(candidate),
        "baseline_candidate_sha256": state["baseline_candidate_sha256"],
        "candidate_sha256": candidate_sha256,
        "producer": state["producer"],
        "input_paths": state["input_paths"],
        "input_hashes": state["input_hashes"],
        "objective_report": objective_report,
        "content_revision": int(revision["revision"]),
        "content_revision_state_sha256": revision["state_sha256"],
        "invalidated_steps": list(revision["invalidated_steps"]),
        "registered_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    registration["registration_sha256"] = stable_hash(registration)
    write_json(paths["registration"], registration)
    return {**registration, "next_action": next_action(root)}


def _matching_final_repair_registration(
    root: Path,
    candidate: Path,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    repair_root = root / "repairs" / FINAL_QUALITY_STEP
    for registration_path in reversed(
        sorted(repair_root.glob("repair-registration-*.json"))
    ):
        registration = _validate_final_repair_registration(
            read_data(registration_path)
        )
        if (
            registration.get("candidate") != str(candidate)
            or registration.get("candidate_sha256") != sha256_file(candidate)
        ):
            continue
        state_path = root / "inputs" / "content-revision-state.json"
        if not state_path.is_file():
            raise ValueError("final_repair_content_revision_state_missing")
        revision_state = read_data(state_path)
        state_blockers = _validate_content_revision_state(root, revision_state)
        if state_blockers:
            raise ValueError(
                "final_repair_content_revision_state_invalid:"
                + ",".join(state_blockers)
            )
        if (
            revision_state.get("state_sha256")
            != registration.get("content_revision_state_sha256")
            or revision_state.get("document_sha256")
            != registration.get("candidate_sha256")
        ):
            continue
        preparation_path = root / str(registration.get("preparation_ref") or "")
        if not preparation_path.is_file() or root not in preparation_path.resolve().parents:
            raise ValueError("final_repair_preparation_ref_invalid")
        preparation = _validate_final_repair_preparation(
            read_data(preparation_path)
        )
        if preparation.get("preparation_sha256") != registration.get(
            "preparation_sha256"
        ):
            raise ValueError("final_repair_preparation_registration_mismatch")
        return registration, preparation
    return None


def _matching_semantic_repair_revision(
    root: Path,
    candidate: Path,
) -> dict[str, Any] | None:
    """Recover a registered semantic repair after its failed QA was archived."""

    status = read_data(root / "status.yaml")
    if status.get("current_step") != WRITE_CONTENT_STEP:
        return None
    state_path = root / "inputs" / "content-revision-state.json"
    if not state_path.is_file():
        return None
    revision_state = read_data(state_path)
    state_blockers = _validate_content_revision_state(root, revision_state)
    if state_blockers:
        raise ValueError(
            "semantic_repair_content_revision_state_invalid:"
            + ",".join(state_blockers)
        )
    if (
        WRITE_CONTENT_STEP not in revision_state.get("invalidated_steps", [])
        or not candidate.is_file()
        or sha256_file(candidate) != revision_state.get("document_sha256")
    ):
        return None

    archived_statuses: list[tuple[int, Path]] = []
    invalidated_root = root / "steps" / "_invalidated"
    for revision_root in invalidated_root.glob("content-revision-*"):
        match = re.fullmatch(r"content-revision-([0-9]+)", revision_root.name)
        if match is None or int(match.group(1)) < 1:
            continue
        semantic_status = revision_root / SEMANTIC_OUTPUT_STEP / "status.yaml"
        if semantic_status.is_file() and not semantic_status.is_symlink():
            archived_statuses.append((int(match.group(1)), semantic_status))
    if not archived_statuses:
        return None
    repair_revision, repair_status_path = max(
        archived_statuses,
        key=lambda value: value[0],
    )
    repair_status = read_data(repair_status_path)
    if (
        repair_status.get("status") != "repair_required"
        or repair_revision > int(revision_state.get("revision", 0))
        or (root / "steps" / SEMANTIC_OUTPUT_STEP).exists()
    ):
        return None

    repair_step_root = repair_status_path.parent
    candidate_artifacts: list[tuple[int, Path]] = []
    for path in (repair_step_root / "artifacts").glob("candidate-*"):
        match = re.fullmatch(r"candidate-([1-9][0-9]*)(?:\.[^.]+)?", path.name)
        if (
            match is not None
            and path.is_file()
            and not path.is_symlink()
        ):
            candidate_artifacts.append((int(match.group(1)), path))
    if not candidate_artifacts:
        return None
    _, baseline_candidate = max(candidate_artifacts, key=lambda value: value[0])
    baseline_candidate_sha256 = sha256_file(baseline_candidate)
    candidate_sha256 = sha256_file(candidate)
    if (
        baseline_candidate_sha256 == candidate_sha256
        or not isinstance(baseline_candidate_sha256, str)
    ):
        return None
    return {
        "candidate": str(candidate),
        "baseline_candidate_sha256": baseline_candidate_sha256,
        "candidate_sha256": candidate_sha256,
        "content_revision": int(revision_state["revision"]),
        "content_revision_state_sha256": revision_state["state_sha256"],
        "semantic_repair_revision": repair_revision,
        "semantic_repair_status_ref": repair_status_path.relative_to(root).as_posix(),
    }


def _passed_step_evidence_path(
    root: Path,
    checker: dict[str, Any],
    field: str,
    *,
    evidence_kind: str,
    directory: bool = False,
) -> str:
    value = checker.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"final_review_{evidence_kind}_evidence_binding_missing:{field}"
        )
    path = Path(value)
    if not path.is_absolute():
        path = root / path
    path = path.resolve()
    exists = path.is_dir() if directory else path.is_file()
    if (
        not exists
        or (path != root and root not in path.parents)
        or _path_contains_symlink(path, root)
    ):
        raise ValueError(
            f"final_review_{evidence_kind}_evidence_path_invalid:{field}"
        )
    return str(path)


def _final_review_semantic_intake_dependency(
    root: Path,
    semantic_attempt: dict[str, Any],
    dependencies: dict[str, Any],
) -> Path:
    intake_path = _safe_relative_file(
        root,
        dependencies.get("intake_ref"),
        role="final_review_semantic_intake",
    )
    intake_payload = read_data(intake_path)
    if (
        isinstance(intake_payload, dict)
        and intake_payload.get("artifact_type") == NORMALIZED_INTAKE
    ):
        if intake_payload.get("schema_version") != 2:
            return intake_path
        try:
            load_seomeat_tz_bundle(intake_path, hydrate=True)
        except (ValueError, FileNotFoundError, OSError):
            canonical = _semantic_output_dependencies(root)
            bound_paths = {
                "design": _safe_relative_file(
                    root,
                    dependencies.get("design_ref"),
                    role="final_review_semantic_design",
                ),
                "writer_pack": _safe_relative_file(
                    root,
                    dependencies.get("writer_pack_ref"),
                    role="final_review_semantic_writer_pack",
                ),
            }
            for key in ("design", "writer_pack"):
                canonical_path = Path(canonical[f"{key}_path"]).resolve()
                if sha256_file(bound_paths[key]) != sha256_file(canonical_path):
                    raise ValueError(
                        "final_review_semantic_intake_migration_dependency_changed:"
                        + key
                    )
            execution_number = semantic_attempt.get("execution_number")
            if not isinstance(execution_number, int) or execution_number < 1:
                raise ValueError("final_review_semantic_execution_number_invalid")
            expected_path = _semantic_output_managed_paths(
                root,
                execution_number,
            )["normalized_intake"].resolve()
            if intake_path != expected_path:
                raise ValueError(
                    "final_review_semantic_intake_migration_path_invalid"
                )
            return _materialize_semantic_output_intake(
                root,
                execution_number,
                canonical["intake"],
                Path(canonical["intake_path"]),
            )
        return intake_path
    if not (
        isinstance(intake_payload, dict)
        and intake_payload.get("artifact_type") == "generated_seo_task"
    ):
        raise ValueError("final_review_semantic_intake_type_invalid")

    canonical = _semantic_output_dependencies(root)
    bound_paths = {
        "intake": intake_path,
        "design": _safe_relative_file(
            root,
            dependencies.get("design_ref"),
            role="final_review_semantic_design",
        ),
        "writer_pack": _safe_relative_file(
            root,
            dependencies.get("writer_pack_ref"),
            role="final_review_semantic_writer_pack",
        ),
    }
    for key in ("intake", "design", "writer_pack"):
        canonical_path = Path(canonical[f"{key}_path"]).resolve()
        if sha256_file(bound_paths[key]) != sha256_file(canonical_path):
            raise ValueError(
                f"final_review_semantic_intake_migration_dependency_changed:{key}"
            )
    execution_number = semantic_attempt.get("execution_number")
    if not isinstance(execution_number, int) or execution_number < 1:
        raise ValueError("final_review_semantic_execution_number_invalid")
    return _materialize_semantic_output_intake(
        root,
        execution_number,
        canonical["intake"],
        Path(canonical["intake_path"]),
    )


def _final_review_evidence_inputs(
    root: Path,
    candidate: Path,
) -> dict[str, str]:
    structure_report = _latest_blueprint_redundancy_report_path(root)
    if structure_report is None:
        raise ValueError("final_review_structure_report_missing")
    semantic_info = _latest_passed_candidate_info(
        root, (SEMANTIC_OUTPUT_STEP,)
    )
    if semantic_info is None:
        raise ValueError("final_review_semantic_completion_missing")
    semantic_attempt, _ = semantic_info
    if semantic_attempt.get("candidate_sha256") != sha256_file(candidate):
        raise ValueError("final_review_semantic_completion_candidate_mismatch")
    checker = semantic_attempt.get("checker", {})
    report_binding = (
        checker.get("tz_completion_report") if isinstance(checker, dict) else None
    )
    if not isinstance(report_binding, dict):
        raise ValueError("final_review_semantic_completion_binding_missing")
    semantic_report = (root / str(report_binding.get("ref") or "")).resolve()
    if root not in semantic_report.parents or not semantic_report.is_file():
        raise ValueError("final_review_semantic_completion_report_missing")
    if sha256_file(semantic_report) != report_binding.get("file_sha256"):
        raise ValueError("final_review_semantic_completion_report_file_mismatch")
    semantic_payload = read_data(semantic_report)
    if not isinstance(semantic_payload, dict):
        raise ValueError("final_review_semantic_completion_report_invalid")
    if semantic_payload.get("report_sha256") != report_binding.get("report_sha256"):
        raise ValueError("final_review_semantic_completion_report_hash_mismatch")
    if semantic_payload.get("status") != "pass" or report_binding.get("status") != "pass":
        raise ValueError("final_review_semantic_completion_report_not_passed")
    if semantic_payload.get("final_content_sha256") != sha256_file(candidate):
        raise ValueError("final_review_semantic_completion_candidate_mismatch")
    evidence_inputs = {
        "structure_report": str(structure_report),
        "semantic_completion_report": str(semantic_report),
    }
    writer_policy_info = _latest_passed_candidate_info(root, (WRITER_POLICY_STEP,))
    business_context_info = _latest_passed_candidate_info(
        root,
        (APPLY_BUSINESS_CONTEXT_STEP, "apply-standalone-context"),
    )
    if writer_policy_info is None or business_context_info is None:
        raise ValueError("final_review_policy_evidence_missing")
    evidence_inputs.update({
        "writer_policy_bundle": str(writer_policy_info[1]),
        "task_business_context": str(business_context_info[1]),
    })
    writer_info = _latest_passed_candidate_info(root, (WRITE_CONTENT_STEP,))
    if writer_info is not None:
        writer_checker = writer_info[0].get("checker", {})
        for field, evidence_key in (
            ("prose_shape_report_ref", "prose_shape_report"),
            ("update_preservation_report_ref", "update_preservation_report"),
        ):
            reference = writer_checker.get(field) if isinstance(writer_checker, dict) else None
            if not isinstance(reference, str) or not reference:
                continue
            path = (root / reference).resolve()
            if root not in path.parents or not path.is_file():
                raise ValueError(f"final_review_writer_evidence_invalid:{field}")
            evidence_inputs[evidence_key] = str(path)
    if semantic_payload.get("mode") == "tz":
        dependencies = checker.get("semantic_completion_dependencies")
        if not isinstance(dependencies, dict):
            raise ValueError("final_review_semantic_dependencies_missing")
        normalized_intake_path = _final_review_semantic_intake_dependency(
            root,
            semantic_attempt,
            dependencies,
        )
        dependency_keys = {
            "writer_pack_ref": "semantic_writer_pack",
            "reconciliation_ref": "semantic_reconciliation",
            "design_ref": "semantic_design",
            "coverage_report_ref": "semantic_coverage_report",
        }
        for field, evidence_key in dependency_keys.items():
            dependency = (root / str(dependencies.get(field) or "")).resolve()
            if root not in dependency.parents or not dependency.is_file():
                raise ValueError(f"final_review_semantic_dependency_invalid:{field}")
            evidence_inputs[evidence_key] = str(dependency)
        evidence_inputs["semantic_intake"] = str(normalized_intake_path)
    elif semantic_payload.get("mode") != "no_tz":
        raise ValueError("final_review_semantic_completion_mode_invalid")

    route = read_data(root / "route-card.yaml")
    active_steps = {
        str(step.get("id"))
        for step in route.get("steps", [])
        if isinstance(step, dict)
        and step.get("status") not in {"not_applicable", "deferred"}
    }
    if "verify-content-visuals" in active_steps:
        visual_info = _latest_passed_candidate_info(
            root, ("verify-content-visuals",)
        )
        if visual_info is None:
            raise ValueError("final_review_visual_step_not_passed")
        visual_checker = visual_info[0].get("checker")
        if not isinstance(visual_checker, dict):
            raise ValueError("final_review_visual_checker_missing")
        evidence_inputs.update({
            "visual_manifest": _passed_step_evidence_path(
                root,
                visual_checker,
                "visual_manifest_ref",
                evidence_kind="visual",
            ),
            "visual_qa_report": _passed_step_evidence_path(
                root,
                visual_checker,
                "visual_qa_report_ref",
                evidence_kind="visual",
            ),
            "visual_base_dir": _passed_step_evidence_path(
                root,
                visual_checker,
                "visual_base_dir_ref",
                evidence_kind="visual",
                directory=True,
            ),
        })
    if "render-delivery-html" in active_steps:
        html_info = _latest_passed_candidate_info(root, ("render-delivery-html",))
        if html_info is None:
            raise ValueError("final_review_html_step_not_passed")
        html_checker = html_info[0].get("checker")
        if not isinstance(html_checker, dict):
            raise ValueError("final_review_html_checker_missing")
        evidence_inputs.update({
            "delivery_html": _passed_step_evidence_path(
                root,
                html_checker,
                "delivery_html_ref",
                evidence_kind="html",
            ),
            "delivery_html_manifest": _passed_step_evidence_path(
                root,
                html_checker,
                "delivery_html_manifest_ref",
                evidence_kind="html",
            ),
        })
    if route.get("delivery_target", "review_ready") == "release_ready":
        raise ValueError("final_review_release_persistence_requires_managed_inputs")
    return evidence_inputs


def finalize_series_final_quality(
    run_root: str | Path,
    candidate_path: str | Path,
) -> dict[str, Any]:
    """Bind the passed portfolio checker without launching a second reviewer."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    blocked_recovery: dict[str, Any] | None = None
    if status.get("current_step") != FINAL_QUALITY_STEP:
        attempts = load_attempts(root, FINAL_QUALITY_STEP)
        if (
            status.get("status") == "blocked"
            and status.get("blocked_steps") == [FINAL_QUALITY_STEP]
            and attempts
        ):
            blocked_recovery = _series_final_quality_evidence_recovery(
                root,
                attempts[-1],
            )
        if blocked_recovery is None:
            raise ValueError("series_final_quality_requires_current_final_step")
    if SERIES_VERIFY_STEP not in _active_run_steps(root):
        raise ValueError("series_final_quality_requires_active_series_step")
    candidate = Path(candidate_path).resolve()
    writer_attempt, _ = _latest_writer_source_candidate(root)
    workspace = root.parent.parent
    if (
        not candidate.is_file()
        or workspace not in candidate.parents
        or _path_contains_symlink(candidate, workspace)
    ):
        raise ValueError("series_final_quality_candidate_missing_or_unsafe")
    candidate_sha256 = sha256_file(candidate)
    if candidate_sha256 != writer_attempt.get("candidate_sha256"):
        raise ValueError("series_final_quality_writer_hash_mismatch")
    objective_report = _candidate_objective_report(root, candidate)
    _raise_objective_failure(
        "series_final_quality_objective_constraints_failed",
        objective_report,
    )

    series_info = _latest_passed_candidate_info(root, (SERIES_VERIFY_STEP,))
    if series_info is None:
        raise ValueError("series_final_quality_portfolio_report_missing")
    series_attempt, series_report_path = series_info
    report = read_data(series_report_path)
    blockers: list[str] = []
    if not isinstance(report, dict):
        blockers.append("series_portfolio_report_object_required")
        report = {}
    if report.get("artifact_type") != "series_final_portfolio_report":
        blockers.append("series_portfolio_report_type_invalid")
    if report.get("schema_version") != 3:
        blockers.append("series_portfolio_report_schema_invalid")
    claimed = report.get("report_sha256")
    unhashed = dict(report)
    unhashed.pop("report_sha256", None)
    if claimed != stable_hash(unhashed):
        blockers.append("series_portfolio_report_hash_mismatch")
    if report.get("status") != "pass" or report.get("blockers") != []:
        blockers.append("series_portfolio_report_not_passed")
    if report.get("portfolio_document_sha256") != candidate_sha256:
        blockers.append("series_portfolio_document_hash_mismatch")
    topology = report.get("report_topology", {})
    if (
        not isinstance(topology, dict)
        or topology.get("actual_series_report_count") != 2
        or topology.get("individual_member_report_count") != 0
        or topology.get("within_and_cross_page_checks_combined_in_report_2")
        is not True
    ):
        blockers.append("series_portfolio_topology_invalid")
    independent = report.get("independent_review", {})
    if (
        not isinstance(independent, dict)
        or independent.get("accepted") is not True
        or independent.get("validation_blockers") != []
    ):
        blockers.append("series_portfolio_independent_review_not_accepted")
    portfolio_checker = str(independent.get("checker_run_id") or "").strip()
    attempt_checker = str(
        series_attempt.get("checker", {}).get("checker_run_id") or ""
    ).strip()
    if not portfolio_checker or portfolio_checker != attempt_checker:
        blockers.append("series_portfolio_checker_binding_mismatch")

    sections, section_blockers = _series_portfolio_sections(
        root,
        candidate.read_text(encoding="utf-8"),
    )
    blockers.extend(section_blockers)
    expected_content_hashes = {
        item_id: sha256_bytes(text.encode("utf-8"))
        for item_id, text in sections.items()
    }
    if report.get("content_sha256") != expected_content_hashes:
        blockers.append("series_portfolio_member_content_hash_mismatch")
    if blockers:
        raise ValueError(
            "series_final_quality_portfolio_invalid:"
            + ",".join(sorted(set(blockers)))
        )

    evidence_inputs = _final_review_evidence_inputs(root, candidate)
    evidence = {
        "schema_version": 1,
        "artifact_type": "step_evidence_manifest",
        "accepted_content_ref": str(candidate),
        "accepted_content_sha256": candidate_sha256,
        "redundancy_reports": {
            "structure": {"ref": evidence_inputs["structure_report"]},
        },
        "series_portfolio_report": {
            "ref": str(series_report_path),
            "portfolio_document_sha256": candidate_sha256,
        },
        "semantic_completion": {
            "report_ref": evidence_inputs["semantic_completion_report"],
        },
    }
    semantic_dependency_fields = {
        "semantic_writer_pack": "writer_pack_ref",
        "semantic_reconciliation": "reconciliation_ref",
        "semantic_intake": "intake_ref",
        "semantic_design": "design_ref",
        "semantic_coverage_report": "coverage_report_ref",
        "semantic_volume_requirements": "volume_requirements_ref",
    }
    for input_key, evidence_field in semantic_dependency_fields.items():
        if input_key in evidence_inputs:
            evidence["semantic_completion"][evidence_field] = evidence_inputs[
                input_key
            ]
    if "visual_manifest" in evidence_inputs:
        evidence["visual_acceptance"] = {
            "manifest_ref": evidence_inputs["visual_manifest"],
            "qa_report_ref": evidence_inputs["visual_qa_report"],
            "base_dir_ref": Path(
                evidence_inputs["visual_base_dir"]
            ).relative_to(root).as_posix(),
        }
    if "delivery_html" in evidence_inputs:
        evidence["delivery_html"] = {
            "html_ref": evidence_inputs["delivery_html"],
            "manifest_ref": evidence_inputs["delivery_html_manifest"],
        }

    execution_number = len(load_attempts(root, FINAL_QUALITY_STEP)) + 1
    producer = _issue_automatic_execution_identity(
        root,
        "producer",
        label=f"series-final-quality:{execution_number}:producer",
    )
    checker = _issue_automatic_execution_identity(
        root,
        "checker",
        label=f"series-final-quality:{execution_number}:checker",
    )
    attempt = record_step_attempt(
        root,
        FINAL_QUALITY_STEP,
        producer["execution_id"],
        candidate,
        {
            "checker_run_id": checker["execution_id"],
            "candidate_sha256": candidate_sha256,
            "agent_verdict": "pass",
            "independent": True,
            "deterministic_verdict": "pass",
            "unresolved_blockers": [],
            "full_material_verdict": "pass",
            "full_material_blockers": [],
            "series_portfolio_reuse_attested": True,
            "series_portfolio_checker_run_id": portfolio_checker,
            "series_portfolio_report_sha256": report["report_sha256"],
            "objective_report": objective_report,
            "evidence_manifest": evidence,
        },
        producer_identity_token=producer["token"],
        checker_identity_token=checker["token"],
    )
    return {
        "schema_version": 1,
        "artifact_type": "series_final_quality_finalize_result",
        "portfolio_report": str(series_report_path),
        "portfolio_report_sha256": report["report_sha256"],
        "portfolio_checker_run_id": portfolio_checker,
        "second_independent_content_reviewer_launched": False,
        "attempt": attempt,
        "next_action": next_action(root),
    }


def _final_review_public_result(
    root: Path,
    candidate: Path,
    state: dict[str, Any],
) -> dict[str, Any]:
    paths = _final_review_working_paths(root, int(state["execution_number"]))
    candidate_snapshot = _managed_review_candidate_snapshot(
        root,
        state,
        paths,
        role="final_review",
    )
    task = (root / state["task_ref"]).resolve()
    review = (root / state["review_ref"]).resolve()
    submission = (root / state["submission_ref"]).resolve()
    evidence_inputs = {
        key: str((root / value).resolve())
        for key, value in state["evidence_input_refs"].items()
    }
    previous_report_ref = state.get("previous_report_ref")
    previous_report = (
        str((root / previous_report_ref).resolve())
        if isinstance(previous_report_ref, str)
        else None
    )
    cli_path = runtime_cli_entrypoint(__file__)
    scope_read_paths = [
        str(candidate_snapshot),
        str(task),
        str(review),
        *evidence_inputs.values(),
    ]
    if previous_report is not None:
        scope_read_paths.append(previous_report)
    result = {
        "schema_version": 1,
        "artifact_type": "final_review_prepared",
        "candidate": str(candidate),
        "candidate_snapshot": str(candidate_snapshot),
        "candidate_sha256": state["candidate_sha256"],
        "review_task": str(task),
        "review_output": str(review),
        "review_submission": str(submission),
        "evidence_inputs": evidence_inputs,
        "previous_report": previous_report,
        "reviewer_run_id": state["checker"]["execution_id"],
        "main_agent_must_not_write_review": True,
        "spawn_unavailable_blocker": "independent_reviewer_spawn_unavailable",
        "subagent_skill": "content-quality-control+content-semantic-redundancy-review",
        "subagent_scope_contract": {
            "read_paths": scope_read_paths,
            "write_paths": [str(review), str(submission)],
            "runtime_entrypoint": str(cli_path),
            "sibling_run_reads_forbidden": True,
            "prior_review_example_discovery_forbidden": True,
        },
        "subagent_prompt": (
            "Use $content-quality-control and $content-semantic-redundancy-review "
            "as one dedicated fresh-context final checker. Read the exact candidate "
            f"snapshot at {candidate_snapshot}, the complete repetition task at {task}, and every exact "
            f"evidence input in this map: {evidence_inputs}. "
            "Your evidence scope is closed: read only the exact paths named in this "
            "prompt and the installed runtime entrypoint used by the exact submit "
            "command. Do not run find, rg or any recursive discovery outside this "
            "Run Pack; do not inspect sibling runs, scenarios, workspaces, previous "
            "materials or review/submission examples. The task and scaffold are the "
            "complete protocol. Do not edit the candidate "
            "and do not ask the parent agent for judgments. Edit the prefilled review "
            f"scaffold at {review}; keep every prefilled identity, hash, pair_id, "
            "left_id and right_id unchanged. For every pair, replace null "
            "classification with exactly one of harmful_duplicate, partial_overlap, "
            "useful_progression, allowed_recap, distinct, contradiction and add a "
            "non-empty rationale. Add semantic_delta for useful_progression, "
            "recap_policy_ref for allowed_recap, and repair_action for blocking "
            "classifications. Remove fields that remain null. Set full_material_verdict "
            "to pass, fail, or blocked; add a non-empty full_material_rationale; keep "
            "unresolved_blockers empty only for pass and list concrete blockers for "
            "fail or blocked. As part of that same verdict, inspect whether the "
            "opening reaches the user's task without a generic preamble and whether "
            "neighboring sentences and paragraphs form a clearly monotonous rhythm. "
            "Treat a material problem as blocking, but do not invent length quotas "
            "or demand mechanical alternation. Keep optional non-blocking notes in "
            "advisory_findings. Review every prefilled obligation_reviews row. "
            "Keep its instruction_id unchanged, set status to pass or fail, add a "
            "candidate evidence_quote for pass, and explain the decision. Review "
            "the prefilled conversion_action_review when it is an object: do not "
            "accept invented actions, destinations or forms absent from its supplied "
            "actions. A failed obligation or conversion review must make the full "
            "material verdict fail and appear in unresolved_blockers. "
            "Write the completed review as one complete file operation. If you use "
            "apply_patch, target this review path exactly once in each call; never "
            "place multiple Add, Update or Delete operations for the same path in "
            "one patch."
            + (
                f" Read the previous report at {previous_report}. Preserve every "
                "prefilled repair_lineage.previous_pair_id and fill its resolution "
                "with removed, merged, differentiated or corrected, add a non-empty "
                "explanation, and list any surviving current_unit_ids."
                if previous_report is not None
                else " Keep repair_lineage as an empty array."
            )
            + " When the JSON is complete, run exactly: "
            f"python3 {cli_path} final-review-submit --run-root {root} "
            f"--review {review}. If the command rejects the protocol, repair only "
            "the review and rerun it until it exits successfully. Stop only after it "
            f"creates the submission receipt at {submission}."
        ),
        "after_subagent_command": (
            "final-finalize --run-root RUN_ROOT --candidate OUTPUT_PATH"
        ),
    }
    result.update(
        _direct_spawn_contract(
            result["subagent_prompt"],
            task_name=_managed_reviewer_task_name(
                "final_review",
                state,
            ),
        )
    )
    if submission.is_file():
        result.pop("spawn_agent_call", None)
        result.update({
            "next_required_action": "run_final_finalize",
            "required_host_recipient": None,
            "spawn_receipt_required": False,
            "reviewer_spawn_state": "submission_present",
            "orchestration_instruction": (
                "The hash-bound review submission already exists. Do not spawn "
                "or resume a reviewer; run after_subagent_command now."
            ),
        })
    return result


def prepare_final_review(
    run_root: str | Path,
    candidate_path: str | Path,
) -> dict[str, Any]:
    """Prepare one coordinated final review for a real fresh-context checker."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != FINAL_QUALITY_STEP:
        raise ValueError("final_review_prepare_requires_current_final_step")
    if SERIES_VERIFY_STEP in _active_run_steps(root):
        raise ValueError(
            "final_review_prepare_forbidden_for_series_use_"
            "series_final_quality_finalize"
        )
    attempts = load_attempts(root, FINAL_QUALITY_STEP)
    if len(attempts) >= 3:
        raise RuntimeError("step is blocked after three executions")
    execution_number = len(attempts) + 1
    paths = _final_review_working_paths(root, execution_number)
    if paths["state"].is_file():
        state = _validate_final_review_state(read_data(paths["state"]))
        prepared_candidate = _managed_preparation_source_candidate(
            root,
            state,
            role="final_review",
        )
        _managed_review_candidate_snapshot(
            root,
            state,
            paths,
            role="final_review",
        )
        if not paths["submission"].is_file():
            try:
                submit_final_review(root, paths["review"])
            except (FileNotFoundError, TypeError, ValueError):
                pass
        return _final_review_public_result(root, prepared_candidate, state)

    workspace = root.parent.parent
    candidate = Path(candidate_path)
    if not candidate.is_absolute():
        candidate = workspace / candidate
    candidate = candidate.resolve()
    if (
        not candidate.is_file()
        or workspace not in candidate.parents
        or _path_contains_symlink(candidate, workspace)
    ):
        raise ValueError("final_review_candidate_missing_or_outside_workspace")
    candidate_sha256 = sha256_file(candidate)
    writer_info = _latest_passed_candidate_info(root, (WRITE_CONTENT_STEP,))
    if writer_info is None or writer_info[0].get("candidate_sha256") != candidate_sha256:
        raise ValueError("final_review_candidate_writer_hash_mismatch")
    if (
        attempts
        and attempts[-1].get("decision", {}).get("status") == "repair_required"
        and attempts[-1].get("candidate_sha256") == candidate_sha256
    ):
        raise ValueError("final_review_repair_prepare_required")
    objective_report = _candidate_objective_report(root, candidate)
    _raise_objective_failure(
        "final_review_objective_constraints_failed",
        objective_report,
    )

    evidence_inputs = _final_review_evidence_inputs(root, candidate)
    paths["task"].parent.mkdir(parents=True, exist_ok=True)
    candidate_snapshot = _review_candidate_snapshot_path(
        paths["candidate_snapshot_base"],
        candidate,
    )
    shutil.copy2(candidate, candidate_snapshot)
    if sha256_file(candidate_snapshot) != candidate_sha256:
        raise RuntimeError("final_review_candidate_snapshot_hash_mismatch")
    producer = _issue_automatic_execution_identity(
        root, "producer", label=f"final-review:{execution_number}:producer"
    )
    checker = _issue_automatic_execution_identity(
        root, "checker", label=f"final-review:{execution_number}:checker"
    )
    task = prepare_redundancy_task(
        phase="final",
        producer_run_id=producer["execution_id"],
        text_path=candidate_snapshot,
    )
    write_json(paths["task"], task)
    previous_report_path = _latest_final_redundancy_report_path(root)
    previous_report = (
        read_data(previous_report_path)
        if previous_report_path is not None
        else None
    )
    review_scaffold = {
        "artifact_type": "semantic_redundancy_review",
        "task_sha256": task["task_sha256"],
        "candidate_sha256": task["candidate_sha256"],
        "execution_mode": "dedicated_host_subagent",
        "reviewer_role": "semantic_redundancy_reviewer",
        "fresh_context": True,
        "full_candidate_received": True,
        "reviewer_run_id": checker["execution_id"],
        "independent": True,
        "global_review": {
            "all_units_reviewed": True,
            "shortlist_only": False,
            "missed_pair_scan_performed": True,
        },
        "judgments": [{
            "pair_id": row["pair_id"],
            "left_id": row["left_id"],
            "right_id": row["right_id"],
            "classification": None,
            "rationale": None,
            "semantic_delta": None,
            "recap_policy_ref": None,
            "repair_action": None,
        } for row in task["required_pairs"]],
        "repair_lineage": build_repair_lineage_scaffold(previous_report),
        "full_material_verdict": None,
        "full_material_rationale": None,
        "unresolved_blockers": [],
        "advisory_findings": [],
    }
    writer_policy = read_data(Path(evidence_inputs["writer_policy_bundle"]))
    required_instruction_ids = list(
        writer_policy.get("application", {}).get(
            "required_editorial_instruction_ids",
            [],
        )
    )
    instruction_by_id = {
        str(row.get("instruction_id")): row
        for row in writer_policy.get("editorial_instructions", [])
        if isinstance(row, dict)
    }
    review_scaffold["obligation_reviews"] = [
        {
            "instruction_id": instruction_id,
            "instruction": instruction_by_id.get(instruction_id, {}).get("text"),
            "status": None,
            "evidence_quote": None,
            "rationale": None,
        }
        for instruction_id in required_instruction_ids
    ]
    route = read_data(root / "route-card.yaml")
    business_context = read_data(Path(evidence_inputs["task_business_context"]))
    supplied_conversion_actions = business_context.get("facts", {}).get(
        "conversion_actions",
        [],
    )
    review_scaffold["conversion_action_review"] = (
        {
            "supplied_actions": supplied_conversion_actions,
            "policy": (
                "Only supplied conversion actions may be presented as real actions. "
                "When the list is empty, do not invent a URL, form, registration, "
                "purchase or contact path."
            ),
            "status": None,
            "evidence_quote": None,
            "rationale": None,
        }
        if route.get("family") == "commercial"
        else None
    )
    write_json(paths["review"], review_scaffold)
    state: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "final_review_preparation",
        "step_id": FINAL_QUALITY_STEP,
        "execution_number": execution_number,
        "candidate_ref": candidate.relative_to(workspace).as_posix(),
        "candidate_sha256": candidate_sha256,
        "candidate_snapshot_ref": candidate_snapshot.relative_to(root).as_posix(),
        "candidate_snapshot_file_sha256": sha256_file(candidate_snapshot),
        "task_ref": paths["task"].relative_to(root).as_posix(),
        "task_sha256": task["task_sha256"],
        "review_ref": paths["review"].relative_to(root).as_posix(),
        "report_ref": paths["report"].relative_to(root).as_posix(),
        "submission_ref": paths["submission"].relative_to(root).as_posix(),
        "evidence_ref": paths["evidence"].relative_to(root).as_posix(),
        "evidence_input_refs": {
            key: Path(value).relative_to(root).as_posix()
            for key, value in evidence_inputs.items()
        },
        "producer": producer,
        "checker": checker,
    }
    if previous_report is not None:
        state["previous_report_ref"] = previous_report_path.relative_to(
            root
        ).as_posix()
    state["preparation_sha256"] = stable_hash(state)
    write_json(paths["state"], state)
    return _final_review_public_result(root, candidate, state)


def submit_final_review(
    run_root: str | Path,
    review_path: str | Path,
) -> dict[str, Any]:
    """Validate one coordinated final checker response and seal its receipt."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != FINAL_QUALITY_STEP:
        raise ValueError("final_review_submit_requires_current_final_step")
    execution_number = len(load_attempts(root, FINAL_QUALITY_STEP)) + 1
    paths = _final_review_working_paths(root, execution_number)
    if not paths["state"].is_file():
        raise ValueError("final_review_prepare_required")
    state = _validate_final_review_state(read_data(paths["state"]))
    review = Path(review_path).resolve()
    expected_review = (root / state["review_ref"]).resolve()
    if review != expected_review or root not in review.parents:
        raise ValueError("final_review_path_mismatch")
    if not review.is_file() or _path_contains_symlink(review, root):
        raise ValueError("final_review_missing_or_unsafe")
    review_payload = read_data(review)
    if not isinstance(review_payload, dict):
        raise ValueError("final_review_object_required")
    checker = state["checker"]
    if review_payload.get("reviewer_run_id") != checker.get("execution_id"):
        raise ValueError("final_reviewer_identity_mismatch")
    verdict = review_payload.get("full_material_verdict")
    rationale = review_payload.get("full_material_rationale")
    unresolved = review_payload.get("unresolved_blockers")
    advisory = review_payload.get("advisory_findings")
    protocol_blockers: list[str] = []
    if verdict not in {"pass", "fail", "blocked"}:
        protocol_blockers.append("final_material_verdict_invalid")
    if not isinstance(rationale, str) or not rationale.strip():
        protocol_blockers.append("final_material_rationale_missing")
    if not isinstance(unresolved, list) or any(
        not isinstance(value, str) or not value.strip() for value in unresolved
    ):
        protocol_blockers.append("final_material_blockers_invalid")
        unresolved = []
    if not isinstance(advisory, list) or any(
        not isinstance(value, str) or not value.strip() for value in advisory
    ):
        protocol_blockers.append("final_material_advisory_invalid")
    if verdict == "pass" and unresolved:
        protocol_blockers.append("final_material_pass_has_blockers")
    if verdict in {"fail", "blocked"} and not unresolved:
        protocol_blockers.append("final_material_failure_blockers_missing")

    evidence_inputs = {
        key: (root / value).resolve()
        for key, value in state.get("evidence_input_refs", {}).items()
    }
    writer_policy = read_data(evidence_inputs["writer_policy_bundle"])
    required_instruction_ids = list(
        writer_policy.get("application", {}).get(
            "required_editorial_instruction_ids",
            [],
        )
    )
    instruction_by_id = {
        str(row.get("instruction_id")): row
        for row in writer_policy.get("editorial_instructions", [])
        if isinstance(row, dict)
    }
    obligation_reviews = review_payload.get("obligation_reviews")
    if not isinstance(obligation_reviews, list):
        obligation_reviews = []
        protocol_blockers.append("final_obligation_reviews_required")
    obligation_ids = [
        str(row.get("instruction_id", ""))
        for row in obligation_reviews
        if isinstance(row, dict)
    ]
    if obligation_ids != required_instruction_ids:
        protocol_blockers.append("final_obligation_review_binding_mismatch")
    candidate_snapshot = (root / state["candidate_snapshot_ref"]).resolve()
    candidate_text = candidate_snapshot.read_text(encoding="utf-8-sig")
    obligation_failures: list[str] = []
    for index, row in enumerate(obligation_reviews, start=1):
        if not isinstance(row, dict):
            protocol_blockers.append(f"final_obligation_review_invalid:{index}")
            continue
        instruction_id = str(row.get("instruction_id", ""))
        expected_instruction = instruction_by_id.get(instruction_id, {}).get("text")
        if row.get("instruction") != expected_instruction:
            protocol_blockers.append(
                f"final_obligation_instruction_changed:{instruction_id or index}"
            )
        status_value = row.get("status")
        if status_value not in {"pass", "fail"}:
            protocol_blockers.append(
                f"final_obligation_status_invalid:{instruction_id or index}"
            )
            continue
        if not isinstance(row.get("rationale"), str) or not row["rationale"].strip():
            protocol_blockers.append(
                f"final_obligation_rationale_missing:{instruction_id or index}"
            )
        evidence_quote = row.get("evidence_quote")
        if status_value == "pass" and (
            not isinstance(evidence_quote, str)
            or not evidence_quote.strip()
            or evidence_quote.strip().casefold() not in candidate_text.casefold()
        ):
            protocol_blockers.append(
                f"final_obligation_evidence_invalid:{instruction_id or index}"
            )
        if status_value == "fail":
            obligation_failures.append(instruction_id)

    business_context = read_data(evidence_inputs["task_business_context"])
    expected_conversion_review = (
        {
            "supplied_actions": business_context.get("facts", {}).get(
                "conversion_actions",
                [],
            ),
            "policy": (
                "Only supplied conversion actions may be presented as real actions. "
                "When the list is empty, do not invent a URL, form, registration, "
                "purchase or contact path."
            ),
            "status": None,
            "evidence_quote": None,
            "rationale": None,
        }
        if read_data(root / "route-card.yaml").get("family") == "commercial"
        else None
    )
    conversion_review = review_payload.get("conversion_action_review")
    conversion_failed = False
    if isinstance(expected_conversion_review, dict):
        if not isinstance(conversion_review, dict):
            protocol_blockers.append("final_conversion_action_review_required")
        else:
            for field in ("supplied_actions", "policy"):
                if conversion_review.get(field) != expected_conversion_review.get(field):
                    protocol_blockers.append(
                        f"final_conversion_action_review_binding_mismatch:{field}"
                    )
            if conversion_review.get("status") not in {"pass", "fail"}:
                protocol_blockers.append("final_conversion_action_review_status_invalid")
            if not isinstance(conversion_review.get("rationale"), str) or not conversion_review[
                "rationale"
            ].strip():
                protocol_blockers.append("final_conversion_action_review_rationale_missing")
            if conversion_review.get("status") == "fail":
                conversion_failed = True
            evidence_quote = conversion_review.get("evidence_quote")
            if (
                conversion_review.get("status") == "pass"
                and isinstance(evidence_quote, str)
                and evidence_quote.strip()
                and evidence_quote.strip().casefold() not in candidate_text.casefold()
            ):
                protocol_blockers.append("final_conversion_action_review_evidence_invalid")
    elif conversion_review is not None:
        protocol_blockers.append("final_conversion_action_review_forbidden")
    if verdict == "pass" and (obligation_failures or conversion_failed):
        protocol_blockers.append("final_material_pass_conflicts_with_required_obligations")

    task = read_data((root / state["task_ref"]).resolve())
    report = verify_redundancy_review(
        task,
        review_payload,
        previous_report=_latest_final_redundancy_report(root),
    )
    protocol_blockers.extend(
        blocker
        for blocker in report.get("blockers", [])
        if not str(blocker).startswith("semantic_redundancy_unresolved:")
    )
    if verdict == "pass" and report.get("status") != "pass":
        protocol_blockers.append("final_material_pass_conflicts_with_redundancy")
    if protocol_blockers:
        raise ValueError(
            "final_review_protocol_invalid:" + ",".join(sorted(set(protocol_blockers)))
        )
    report.pop("report_sha256", None)
    report.update({
        "full_material_verdict": verdict,
        "full_material_rationale": rationale.strip(),
        "full_material_blockers": list(unresolved),
        "advisory_findings": list(advisory),
        "obligation_reviews": obligation_reviews,
        "conversion_action_review": conversion_review,
    })
    report["report_sha256"] = stable_hash(report)
    report_path = (root / state["report_ref"]).resolve()
    write_json(report_path, report)
    submission: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "final_review_submission",
        "step_id": FINAL_QUALITY_STEP,
        "execution_number": execution_number,
        "preparation_sha256": state["preparation_sha256"],
        "candidate_sha256": state["candidate_sha256"],
        "reviewer_run_id": checker["execution_id"],
        "review_ref": state["review_ref"],
        "review_file_sha256": sha256_file(review),
        "report_ref": state["report_ref"],
        "report_file_sha256": sha256_file(report_path),
        "report_sha256": report["report_sha256"],
        "protocol_status": "pass",
        "full_material_verdict": verdict,
        "full_material_blockers": list(unresolved),
        "submitted_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    submission["submission_sha256"] = stable_hash(submission)
    submission_path = (root / state["submission_ref"]).resolve()
    write_json(submission_path, submission)
    return {
        **submission,
        "submission_ref": str(submission_path),
        "next_required_action": "return_to_parent_for_final_finalize",
    }


def _wait_for_final_review_submission(
    root: Path,
    state: dict[str, Any],
    *,
    timeout_seconds: float = 0.0,
) -> dict[str, Any]:
    submission_path = (root / state["submission_ref"]).resolve()
    if not submission_path.is_file():
        review_path = (root / state["review_ref"]).resolve()
        try:
            submit_final_review(root, review_path)
        except (FileNotFoundError, TypeError, ValueError) as exc:
            raise ValueError(
                "final_review_submission_missing:" + str(exc)
            ) from exc
    submission = read_data(submission_path)
    if not isinstance(submission, dict):
        raise ValueError("final_review_submission_object_required")
    claimed = submission.get("submission_sha256")
    unhashed = dict(submission)
    unhashed.pop("submission_sha256", None)
    if claimed != stable_hash(unhashed):
        raise ValueError("final_review_submission_hash_mismatch")
    if submission.get("preparation_sha256") != state.get("preparation_sha256"):
        raise ValueError("final_review_submission_preparation_mismatch")
    if submission.get("candidate_sha256") != state.get("candidate_sha256"):
        raise ValueError("final_review_submission_candidate_mismatch")
    if submission.get("reviewer_run_id") != state["checker"]["execution_id"]:
        raise ValueError("final_review_submission_reviewer_mismatch")
    if submission.get("protocol_status") != "pass":
        raise ValueError("final_review_submission_protocol_not_passed")
    report_path = (root / state["report_ref"]).resolve()
    if not report_path.is_file() or sha256_file(report_path) != submission.get(
        "report_file_sha256"
    ):
        raise ValueError("final_review_submission_report_hash_mismatch")
    return submission


def finalize_final_review(
    run_root: str | Path,
    candidate_path: str | Path,
) -> dict[str, Any]:
    """Record the coordinated final report, evidence, and material verdict."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != FINAL_QUALITY_STEP:
        raise ValueError("final_finalize_requires_current_final_step")
    execution_number = len(load_attempts(root, FINAL_QUALITY_STEP)) + 1
    paths = _final_review_working_paths(root, execution_number)
    if not paths["state"].is_file():
        raise ValueError("final_review_prepare_required")
    state = _validate_final_review_state(read_data(paths["state"]))
    prepared_candidate = _managed_preparation_source_candidate(
        root,
        state,
        role="final_review",
    )
    candidate_snapshot = _managed_review_candidate_snapshot(
        root,
        state,
        paths,
        role="final_review",
    )
    candidate = Path(candidate_path).resolve()
    if candidate != prepared_candidate:
        raise ValueError("final_candidate_path_mismatch")
    submission = _wait_for_final_review_submission(root, state)
    report_path = (root / state["report_ref"]).resolve()
    report = read_data(report_path)
    if report.get("report_sha256") != submission.get("report_sha256"):
        raise ValueError("final_review_submission_report_content_mismatch")
    inputs = {
        key: (root / value).resolve()
        for key, value in state["evidence_input_refs"].items()
    }
    evidence = {
        "schema_version": 1,
        "artifact_type": "step_evidence_manifest",
        "accepted_content_ref": str(candidate_snapshot),
        "accepted_content_sha256": state["candidate_sha256"],
        "redundancy_reports": {
            "structure": {"ref": str(inputs["structure_report"])},
            "final": {"ref": str(report_path)},
        },
        "semantic_completion": {
            "report_ref": str(inputs["semantic_completion_report"]),
        },
    }
    semantic_dependency_fields = {
        "semantic_writer_pack": "writer_pack_ref",
        "semantic_reconciliation": "reconciliation_ref",
        "semantic_intake": "intake_ref",
        "semantic_design": "design_ref",
        "semantic_coverage_report": "coverage_report_ref",
        "semantic_volume_requirements": "volume_requirements_ref",
    }
    for input_key, evidence_field in semantic_dependency_fields.items():
        if input_key in inputs:
            evidence["semantic_completion"][evidence_field] = str(
                inputs[input_key]
            )
    if "visual_manifest" in inputs:
        evidence["visual_acceptance"] = {
            "manifest_ref": str(inputs["visual_manifest"]),
            "qa_report_ref": str(inputs["visual_qa_report"]),
            "base_dir_ref": inputs["visual_base_dir"].relative_to(root).as_posix(),
        }
    if "delivery_html" in inputs:
        evidence["delivery_html"] = {
            "html_ref": str(inputs["delivery_html"]),
            "manifest_ref": str(inputs["delivery_html_manifest"]),
        }
    evidence_path = (root / state["evidence_ref"]).resolve()
    write_json(evidence_path, evidence)
    producer = state["producer"]
    checker = state["checker"]
    verdict = submission["full_material_verdict"]
    report_passed = report.get("status") == "pass"
    attempt = record_step_attempt(
        root,
        FINAL_QUALITY_STEP,
        producer["execution_id"],
        candidate_snapshot,
        {
            "checker_run_id": checker["execution_id"],
            "candidate_sha256": state["candidate_sha256"],
            "agent_verdict": verdict,
            "independent": True,
            "deterministic_verdict": "pass" if report_passed else "fail",
            "unresolved_blockers": submission["full_material_blockers"],
            "full_material_verdict": verdict,
            "full_material_report_sha256": report.get("report_sha256"),
            "evidence_manifest": evidence,
            "fresh_subagent_review_attested": True,
        },
        producer_identity_token=producer["token"],
        checker_identity_token=checker["token"],
    )
    return {
        "schema_version": 1,
        "artifact_type": "final_finalize_result",
        "report": str(report_path),
        "report_sha256": report.get("report_sha256"),
        "report_status": report.get("status"),
        "full_material_verdict": verdict,
        "attempt": attempt,
        "next_action": next_action(root),
    }


def _instruction_rows_from_value(prefix: str, value: Any) -> list[str]:
    if value is None or value == "" or value == [] or value == {}:
        return []
    if isinstance(value, dict):
        rows: list[str] = []
        for key, nested in value.items():
            nested_prefix = f"{prefix}.{key}" if prefix else str(key)
            rows.extend(_instruction_rows_from_value(nested_prefix, nested))
        return rows
    if isinstance(value, list):
        rows = []
        for item in value:
            rows.extend(_instruction_rows_from_value(prefix, item))
        return rows
    return [f"{prefix}: {value}" if prefix else str(value)]


def _automatic_writer_policy_payload(root: Path) -> dict[str, Any]:
    status = read_data(root / "status.yaml")
    request = read_data(root / "request.yaml")
    scope = status.get("resolved_context_scope")
    project_instructions: list[str] = []
    if scope == "standalone":
        capsule = read_data(root / "inputs" / "standalone-context.yaml")
        defaults = capsule.get("applied_defaults", {})
        style = defaults.get("style", {})
        language = defaults.get("language_profile", {})
        humanization = defaults.get("humanization", {})
        author = {
            "allowed_authors": [],
            "first_person_policy": "forbidden_without_confirmed_author",
            "business_safety": defaults.get("business_safety", {}),
        }
        refs = {
            "style": "inputs/standalone-context.yaml#applied_defaults.style",
            "language": "inputs/standalone-context.yaml#applied_defaults.language_profile",
            "humanization": "inputs/standalone-context.yaml#applied_defaults.humanization",
            "author": "inputs/standalone-context.yaml#applied_defaults.business_safety",
            "direct_user_and_project_instructions": "request.yaml#constraints",
        }
    elif scope == "project":
        project_root = root.parent.parent
        pack = project_root / "project-pack"
        style = read_data(pack / "profiles" / "style" / "default.yaml")
        language = read_data(pack / "profiles" / "language" / "default.yaml")
        humanization = read_data(
            pack / "profiles" / "humanization" / "default.yaml"
        )
        author = read_data(pack / "authors.yaml")
        business = read_data(pack / "business-profile.yaml")
        project_instructions = _instruction_rows_from_value(
            "project.editorial_intents", business.get("editorial_intents")
        )
        refs = {
            "style": "project-pack/profiles/style/default.yaml",
            "language": "project-pack/profiles/language/default.yaml",
            "humanization": "project-pack/profiles/humanization/default.yaml",
            "author": "project-pack/authors.yaml",
            "direct_user_and_project_instructions": "request.yaml#constraints",
        }
    else:
        raise ValueError("writer_policy_context_scope_invalid")
    instructions = {
        "direct_user_instructions": _instruction_rows_from_value(
            "request.constraints", request.get("constraints")
        ),
        "project_instructions": project_instructions,
    }
    return build_writer_policy_bundle(
        style,
        language,
        humanization,
        author,
        instructions,
        source_refs=refs,
    )


def _complete_automatic_writer_policy_step(root: Path) -> dict[str, Any]:
    candidate = root / "artifacts" / "writer-policy.runtime.json"
    write_json(candidate, _automatic_writer_policy_payload(root))
    candidate_sha256 = sha256_file(candidate)
    producer = _issue_automatic_execution_identity(
        root, "producer", label="writer-policy-runtime:producer"
    )
    checker = _issue_automatic_execution_identity(
        root, "checker", label="writer-policy-runtime:checker"
    )
    return record_step_attempt(
        root,
        WRITER_POLICY_STEP,
        producer["execution_id"],
        candidate,
        {
            "checker_run_id": checker["execution_id"],
            "candidate_sha256": candidate_sha256,
            "deterministic_verdict": "pass",
            "unresolved_blockers": [],
            "runtime_generated": True,
        },
        producer_identity_token=producer["token"],
        checker_identity_token=checker["token"],
    )


def resolve_run_visual_branch(
    run_root: str | Path,
    *,
    decision: str,
    decision_reason: str,
    visual_formats: list[str] | None = None,
) -> dict[str, Any]:
    """Persist the deferred visual decision after an accepted blueprint."""

    root = Path(run_root).resolve()
    integrity = verify_run_integrity(root)
    if integrity.get("status") != "pass":
        raise RuntimeError(
            "Run Pack integrity failed: "
            + ",".join(integrity.get("blockers", []))
        )
    route_path = root / "route-card.yaml"
    route = read_data(route_path)
    if route.get("visual_branch_state") != "deferred":
        raise ValueError("visual branch is not deferred")
    blueprint_attempts = load_attempts(root, "build-content-blueprint")
    if not blueprint_attempts:
        raise RuntimeError("accepted blueprint is required before visual decision")
    blueprint = blueprint_attempts[-1]
    if blueprint.get("decision", {}).get("status") != "passed":
        raise RuntimeError("latest blueprint has not passed")
    blueprint_sha256 = str(blueprint.get("candidate_sha256", ""))
    resolved = resolve_deferred_visual_branch(
        route,
        blueprint_sha256=blueprint_sha256,
        decision=decision,
        visual_formats=visual_formats,
        decision_reason=decision_reason,
    )
    route_resolution_path = root / "inputs" / "route-resolution.json"
    route_resolution = read_data(route_resolution_path)
    route_resolution["resolved_visual_formats"] = resolved.get(
        "resolved_visual_formats", []
    )
    route_resolution["visual_branch_state"] = resolved.get(
        "visual_branch_state"
    )
    route_resolution["visual_branch_decision_sha256"] = resolved.get(
        "visual_branch_decision", {}
    ).get("decision_sha256")
    route_resolution.pop("resolution_sha256", None)
    route_resolution["resolution_sha256"] = stable_hash(route_resolution)
    status_path = root / "status.yaml"
    status = read_data(status_path)
    status["route_plan_sha256"] = resolved["plan_sha256"]
    status["route_resolution_sha256"] = route_resolution["resolution_sha256"]
    status["visual_branch_state"] = resolved["visual_branch_state"]
    write_yaml(route_path, resolved)
    write_json(route_resolution_path, route_resolution)
    write_yaml(status_path, status)
    _refresh_run_status(root)
    post = verify_run_integrity(root)
    if post.get("status") != "pass":
        raise RuntimeError(
            "resolved visual branch failed integrity: "
            + ",".join(post.get("blockers", []))
        )
    return {
        "status": "resolved",
        "visual_branch_state": resolved["visual_branch_state"],
        "resolved_visual_formats": resolved["resolved_visual_formats"],
        "visual_branch_decision": resolved["visual_branch_decision"],
        "route_plan_sha256": resolved["plan_sha256"],
        "route_resolution_sha256": route_resolution["resolution_sha256"],
    }


def finalize_noop_visual_plan(
    run_root: str | Path,
    *,
    decision_reason: str,
) -> dict[str, Any]:
    """Resolve and record a no-visual plan without manual identity ceremony."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != "plan-content-visuals":
        raise ValueError("visual_plan_finalize_requires_current_visual_plan_step")
    if not isinstance(decision_reason, str) or not decision_reason.strip():
        raise ValueError("visual_plan_finalize_reason_required")
    route = read_data(root / "route-card.yaml")
    state = route.get("visual_branch_state")
    if state == "deferred":
        resolve_run_visual_branch(
            root,
            decision="not_applicable",
            decision_reason=decision_reason,
            visual_formats=[],
        )
        route = read_data(root / "route-card.yaml")
    elif state != "not_applicable":
        raise ValueError("visual_plan_finalize_active_visual_branch_requires_plan")

    blueprint_info = _latest_passed_candidate_info(root, (BLUEPRINT_STEP,))
    if blueprint_info is None:
        raise ValueError("visual_plan_finalize_blueprint_missing")
    blueprint_attempt, _ = blueprint_info
    decision = route.get("visual_branch_decision", {})
    if not isinstance(decision, dict) or decision.get("decision") != "not_applicable":
        raise ValueError("visual_plan_finalize_decision_binding_missing")
    execution_number = len(load_attempts(root, "plan-content-visuals")) + 1
    candidate = (
        root
        / "steps"
        / "plan-content-visuals"
        / "working"
        / f"visual-plan-{execution_number}.json"
    )
    payload = {
        "schema_version": 1,
        "artifact_type": "visual_plan",
        "decision": "not_applicable",
        "decision_reason": decision.get("decision_reason") or decision_reason.strip(),
        "blueprint_sha256": blueprint_attempt.get("candidate_sha256"),
        "visual_branch_decision_sha256": decision.get("decision_sha256"),
        "resolved_visual_formats": [],
        "visuals": [],
        "visual_to_content_matrix": [],
    }
    payload["plan_sha256"] = stable_hash(payload)
    write_json(candidate, payload)
    producer = _issue_automatic_execution_identity(
        root,
        "producer",
        label=f"visual-plan-finalize:{execution_number}:producer",
    )
    checker = _issue_automatic_execution_identity(
        root,
        "checker",
        label=f"visual-plan-finalize:{execution_number}:checker",
    )
    attempt = record_step_attempt(
        root,
        "plan-content-visuals",
        producer["execution_id"],
        candidate,
        {
            "checker_run_id": checker["execution_id"],
            "candidate_sha256": sha256_file(candidate),
            "agent_verdict": "pass",
            "independent": True,
            "deterministic_verdict": "pass",
            "unresolved_blockers": [],
            "runtime_noop_visual_plan": True,
        },
        producer_identity_token=producer["token"],
        checker_identity_token=checker["token"],
    )
    return {
        "schema_version": 1,
        "artifact_type": "visual_plan_finalize_result",
        "candidate": str(candidate),
        "candidate_sha256": sha256_file(candidate),
        "attempt": attempt,
        "next_action": next_action(root),
    }


def _normalized_generated_seo_task_intake(
    generated_task: dict[str, Any],
    *,
    source_candidate_sha256: str,
) -> dict[str, Any]:
    """Project a sealed generated SEO task into the canonical intake shape."""

    if generated_task.get("artifact_type") != "generated_seo_task":
        raise ValueError("generated_seo_task_contract_invalid")
    version = generated_task.get("version")
    legacy_v1_shape = version is None and generated_task.get("schema_version") == 1
    if version != 1 and not legacy_v1_shape:
        raise ValueError("generated_seo_task_contract_invalid")
    if generated_task.get("blockers") not in (None, []):
        raise ValueError("generated_seo_task_declares_blockers")
    requirements = generated_task.get("requirements")
    if not isinstance(requirements, list) or not requirements:
        raise ValueError("generated_seo_task_requirements_required")

    inventory: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    requirement_ids: set[str] = set()
    for index, requirement in enumerate(requirements):
        if not isinstance(requirement, dict):
            raise ValueError(
                f"generated_seo_task_requirement_object_required:{index}"
            )
        requirement_id = str(
            requirement.get("id")
            or (requirement.get("requirement_id") if legacy_v1_shape else "")
            or ""
        ).strip()
        topic = str(
            requirement.get("topic")
            or (requirement.get("text") if legacy_v1_shape else "")
            or ""
        ).strip()
        intent = str(
            requirement.get("intent")
            or (generated_task.get("intent") if legacy_v1_shape else "")
            or ""
        ).strip()
        if not requirement_id or not topic or not intent:
            raise ValueError(
                f"generated_seo_task_requirement_identity_required:{index}"
            )
        if requirement_id in requirement_ids:
            raise ValueError("generated_seo_task_requirement_ids_duplicate")
        requirement_ids.add(requirement_id)
        constraints = requirement.get("constraints", [])
        if not isinstance(constraints, list) or any(
            not isinstance(value, str) or not value.strip()
            for value in constraints
        ):
            raise ValueError(
                f"generated_seo_task_constraints_invalid:{requirement_id}"
            )
        volume = requirement.get("volume_guidance")
        if volume is not None and (
            not isinstance(volume, str) or not volume.strip()
        ):
            raise ValueError(
                f"generated_seo_task_volume_invalid:{requirement_id}"
            )

        parts = [topic, f"Intent: {intent}"]
        if constraints:
            parts.append(
                "Requirements: " + "; ".join(value.strip() for value in constraints)
            )
        if isinstance(volume, str) and volume.strip():
            parts.append(f"Volume guidance: {volume.strip()}")
        text = ". ".join(parts)
        item_id = "generated-" + stable_hash({
            "source_candidate_sha256": source_candidate_sha256,
            "source_order": index,
            "requirement_id": requirement_id,
        })[:24]
        inventory.append({
            "item_id": item_id,
            "source_sheet": "generated_seo_task",
            "source_row": index + 1,
            "source_column": "requirements",
            "source_line": 1,
            "source_order": index,
            "item_type": "thematic_phrase",
            "text": text,
            "priority": "important",
            "planned_action": "implement_or_improve",
            "reason": "generated_seo_requirement",
            "generated_requirement_id": requirement_id,
        })
        rows.append({
            "sheet": "generated_seo_task",
            "row": index + 1,
            "classification": "data",
            "raw_values": [text],
            "atom_ids": [item_id],
            "atom_count": 1,
        })

    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": NORMALIZED_INTAKE,
        "source_mode": "generated_seo_task_projection",
        "source_candidate_sha256": source_candidate_sha256,
        "source_row_inventory": rows,
        "full_input_inventory": inventory,
        "term_disposition_seed": [
            {"item_id": item["item_id"]} for item in inventory
        ],
        "inventory_is_truncated": False,
        "reconciliation": {
            "non_header_source_rows": len(rows),
            "raw_atoms": len(inventory),
            "normalized_items": len(inventory),
            "disposition_rows": len(inventory),
            "unaccounted_rows": [],
        },
        "blockers": [],
    }
    payload["contract_sha256"] = stable_hash(payload)
    return payload


def _latest_semantic_fitness_source(
    run_root: Path,
    active_steps: list[str],
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    blockers: list[str] = []
    source_step = next(
        (step for step in SEMANTIC_FITNESS_SOURCE_STEPS if step in active_steps),
        None,
    )
    if source_step is None:
        return {}, {}, ["semantic_fitness_source_step_missing"]
    attempts = load_attempts(run_root, source_step)
    if not attempts:
        return {}, {"source_step_id": source_step}, [
            "semantic_fitness_source_attempt_missing"
        ]
    latest = attempts[-1]
    candidate_ref = str(latest.get("candidate_ref", ""))
    bundle_artifacts = latest.get("candidate_bundle_artifacts")
    metadata = {
        "source_step_id": source_step,
        "source_attempt_sha256": latest.get("attempt_sha256"),
        "source_candidate_ref": candidate_ref,
        "source_candidate_sha256": latest.get("candidate_sha256"),
        "source_candidate_bundle_sha256": latest.get(
            "candidate_bundle_sha256"
        ),
        "source_candidate_bundle_artifacts": bundle_artifacts,
    }
    if bundle_artifacts is not None and (
        not isinstance(bundle_artifacts, list)
        or latest.get("candidate_bundle_sha256") != stable_hash(bundle_artifacts)
    ):
        blockers.append("semantic_fitness_source_bundle_binding_hash_mismatch")
    try:
        source_path = _safe_relative_file(
            run_root,
            candidate_ref,
            role="semantic_fitness_source_candidate",
        )
    except ValueError as exc:
        blockers.append("semantic_fitness_source_candidate_missing")
        blockers.append(str(exc))
        return {}, metadata, blockers
    actual_sha256 = sha256_file(source_path)
    metadata["source_candidate_file_sha256"] = actual_sha256
    if actual_sha256 != latest.get("candidate_sha256"):
        blockers.append("semantic_fitness_source_candidate_hash_mismatch")
    try:
        payload = read_data(source_path)
    except Exception as exc:
        blockers.append(
            f"semantic_fitness_source_candidate_unreadable:{type(exc).__name__}"
        )
        payload = {}
    if not isinstance(payload, dict):
        blockers.append("semantic_fitness_source_candidate_object_required")
        payload = {}
    elif (
        source_step == "generate-seo-task"
        and payload.get("artifact_type") == "generated_seo_task"
    ):
        try:
            payload = _normalized_generated_seo_task_intake(
                payload,
                source_candidate_sha256=actual_sha256,
            )
            metadata["source_mode"] = "generated_seo_task_projection"
            metadata["generated_intake_contract_sha256"] = payload.get(
                "contract_sha256"
            )
        except ValueError as exc:
            blockers.append(f"semantic_fitness_generated_source_invalid:{exc}")
            payload = {}
    elif (
        payload.get("artifact_type") == NORMALIZED_INTAKE
        and payload.get("schema_version") == 2
    ):
        if not isinstance(bundle_artifacts, list):
            blockers.append("semantic_fitness_source_bundle_binding_missing")
        try:
            payload = load_seomeat_tz_bundle(source_path, hydrate=True)
        except Exception as exc:
            blockers.append(
                f"semantic_fitness_source_bundle_invalid:{type(exc).__name__}"
            )
            payload = {}
    return payload, metadata, blockers


def semantic_fitness_task_context_from_run(
    run_root: str | Path,
    active_steps: list[str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    run_root = Path(run_root).resolve()
    request_path = run_root / "request.yaml"
    metadata = {"task_context_ref": "request.yaml"}
    if not request_path.is_file():
        return {}, metadata, ["semantic_fitness_task_context_request_missing"]
    metadata["task_context_file_sha256"] = sha256_file(request_path)
    try:
        payload = read_data(request_path)
    except Exception as exc:
        return {}, metadata, [
            f"semantic_fitness_task_context_unreadable:{type(exc).__name__}"
        ]
    if not isinstance(payload, dict):
        return {}, metadata, ["semantic_fitness_task_context_object_required"]
    merged_context = dict(payload)
    blockers: list[str] = []

    context_binding_path = run_root / "inputs" / "context-binding.json"
    if context_binding_path.is_file():
        try:
            context_binding = read_data(context_binding_path)
        except Exception as exc:
            context_binding = {}
            blockers.append(
                f"semantic_fitness_context_binding_unreadable:{type(exc).__name__}"
            )
        if isinstance(context_binding, dict):
            metadata["context_binding_file_sha256"] = sha256_file(
                context_binding_path
            )
            merged_context["resolved_context_scope"] = context_binding.get(
                "resolved_scope", ""
            )
            merged_context["context_binding"] = {
                key: context_binding.get(key)
                for key in (
                    "binding_sha256",
                    "requested_scope",
                    "resolved_scope",
                    "context_resolution_sha256",
                    "source_input_manifest_sha256",
                    "context_snapshot_ref",
                    "context_snapshot_sha256",
                    "project_pack_binding_sha256",
                )
            }

    if active_steps is None:
        route_path = run_root / "route-card.yaml"
        if route_path.is_file():
            route = read_data(route_path)
            active = [
                str(step.get("id", ""))
                for step in route.get("steps", [])
                if isinstance(step, dict)
                and step.get("status") not in {"not_applicable", "deferred"}
            ]
        else:
            active = []
    else:
        active = active_steps
    context_step = next(
        (
            step_id
            for step_id in ("apply-business-context", "apply-standalone-context")
            if step_id in active
        ),
        None,
    )
    if context_step is not None:
        # Record the dependency before inspecting attempts so callers can
        # explain the missing prerequisite without weakening the gate.
        metadata["material_context_step_id"] = context_step
        attempts = load_attempts(run_root, context_step)
        if not attempts:
            blockers.append("semantic_fitness_material_context_attempt_missing")
        else:
            latest = attempts[-1]
            candidate_ref = str(latest.get("candidate_ref", ""))
            candidate_path = (run_root / candidate_ref).resolve()
            metadata["material_context_attempt_sha256"] = latest.get(
                "attempt_sha256"
            )
            metadata["material_context_candidate_ref"] = candidate_ref
            if run_root not in candidate_path.parents or not candidate_path.is_file():
                blockers.append("semantic_fitness_material_context_candidate_missing")
            else:
                candidate_sha256 = sha256_file(candidate_path)
                metadata["material_context_candidate_file_sha256"] = candidate_sha256
                if candidate_sha256 != latest.get("candidate_sha256"):
                    blockers.append(
                        "semantic_fitness_material_context_candidate_hash_mismatch"
                    )
                try:
                    material_context = read_data(candidate_path)
                except Exception as exc:
                    material_context = None
                    blockers.append(
                        "semantic_fitness_material_context_unreadable:"
                        f"{type(exc).__name__}"
                    )
                if isinstance(material_context, (dict, list, str)):
                    merged_context["material_context"] = {
                        "source_step_id": context_step,
                        "candidate_sha256": candidate_sha256,
                        "contract": material_context,
                    }
                else:
                    blockers.append("semantic_fitness_material_context_invalid")
    return merged_context, metadata, blockers


def _semantic_fitness_runtime_attestation(
    run_root: Path,
    active_steps: list[str],
    producer_run_id: str,
    candidate_path: Path,
    checker_run_id: Any,
    review: Any,
) -> dict[str, Any]:
    intake, source_binding, blockers = _latest_semantic_fitness_source(
        run_root,
        active_steps,
    )
    task_context, task_context_binding, task_context_blockers = (
        semantic_fitness_task_context_from_run(run_root, active_steps)
    )
    source_binding.update(task_context_binding)
    blockers.extend(task_context_blockers)
    validation = validate_semantic_fitness_review(
        intake,
        producer_run_id,
        review,
        task_context,
    )
    blockers.extend(validation["blockers"])

    try:
        submitted_candidate = read_data(candidate_path)
    except Exception as exc:
        submitted_candidate = None
        blockers.append(
            f"semantic_fitness_candidate_unreadable:{type(exc).__name__}"
        )
    try:
        expected_candidate = build_semantic_fitness_candidate(
            intake,
            producer_run_id,
            task_context,
        )
    except Exception as exc:
        expected_candidate = None
        blockers.append(
            f"semantic_fitness_candidate_rebuild_failed:{type(exc).__name__}"
        )
    if expected_candidate is not None and submitted_candidate != expected_candidate:
        blockers.append("semantic_fitness_candidate_payload_mismatch")

    normalized_checker_run_id = str(checker_run_id or "").strip()
    independent_required = (
        validation.get("independent_review_gate", {}).get(
            "independent_review_required"
        )
        is True
    )
    independent_reviewer_run_id = str(
        validation.get("independent_reviewer_run_id") or ""
    ).strip()
    if independent_required:
        if independent_reviewer_run_id != normalized_checker_run_id:
            blockers.append("semantic_fitness_checker_reviewer_identity_mismatch")
    else:
        if independent_reviewer_run_id:
            blockers.append("semantic_fitness_unneeded_independent_reviewer")
        if normalized_checker_run_id:
            blockers.append("semantic_fitness_low_path_checker_forbidden")

    attestation: dict[str, Any] = {
        "schema_version": 2,
        "artifact_type": "semantic_fitness_runtime_attestation",
        "generated_by": "super_uk_content.run_pack.record_step_attempt",
        "status": "pass" if not blockers else "fail",
        "producer_run_id": producer_run_id,
        "checker_run_id": (
            normalized_checker_run_id if independent_required else None
        ),
        "primary_reviewer_run_id": validation.get("primary_reviewer_run_id"),
        "primary_reviewer_identity": validation.get("primary_reviewer_identity"),
        "primary_review_sha256": validation.get("primary_review_sha256"),
        "independent_review_gate": validation.get("independent_review_gate"),
        "independent_review_status": validation.get("independent_review_status"),
        "independent_reviewer_run_id": validation.get(
            "independent_reviewer_run_id"
        ),
        "independent_reviewer_identity": validation.get(
            "independent_reviewer_identity"
        ),
        "independent_review_sha256": validation.get(
            "independent_review_sha256"
        ),
        "independent": independent_required,
        "source_binding": source_binding,
        "source_intake_sha256": validation.get("source_intake_sha256"),
        "semantic_candidate_sha256": validation.get("candidate_sha256"),
        "task_context_sha256": validation.get("task_context_sha256"),
        "context_scope": task_context.get("resolved_context_scope")
        or task_context.get("context_scope")
        or "",
        "evaluation_policy_version": validation.get(
            "evaluation_policy_version"
        ),
        "submitted_candidate_file_sha256": sha256_file(candidate_path),
        "review_sha256": validation.get("review_sha256"),
        "candidate_item_count": validation.get("candidate_item_count"),
        "reviewed_item_count": validation.get("reviewed_item_count"),
        "summary": validation.get("summary"),
        "validation_sha256": validation.get("validation_sha256"),
        "blockers": sorted(set(blockers)),
    }
    attestation["attestation_sha256"] = stable_hash(attestation)
    return attestation


def _semantic_design_runtime_attestation(
    run_root: Path,
    active_steps: list[str],
    candidate_path: Path,
    *,
    verify_recorded_fitness: bool = True,
) -> dict[str, Any]:
    intake, source_binding, blockers = _latest_semantic_fitness_source(
        run_root,
        active_steps,
    )
    try:
        candidate = read_data(candidate_path)
    except Exception as exc:
        candidate = {}
        blockers.append(
            f"semantic_design_candidate_unreadable:{type(exc).__name__}"
        )
    validation = validate_semantic_design(
        intake,
        candidate,
        run_root=run_root if verify_recorded_fitness else None,
    )
    blockers.extend(validation.get("blockers", []))
    attestation: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "semantic_design_runtime_attestation",
        "generated_by": "super_uk_content.run_pack.record_step_attempt",
        "candidate_sha256": sha256_file(candidate_path),
        "source_binding": source_binding,
        "source_intake_sha256": validation.get("source_intake_sha256"),
        "inventory_item_count": validation.get("inventory_item_count"),
        "coverage_item_count": validation.get("coverage_item_count"),
        "research_unit_count": validation.get("research_unit_count"),
        "status": "pass" if not blockers else "fail",
        "blockers": sorted(set(blockers)),
    }
    attestation["attestation_sha256"] = stable_hash(attestation)
    return attestation


def _writer_ready_semantic_pack_runtime_attestation(
    run_root: Path,
    active_steps: list[str],
    candidate_path: Path,
) -> dict[str, Any]:
    """Validate the canonical writer handoff against the recorded design."""

    intake, source_binding, blockers = _latest_semantic_fitness_source(
        run_root,
        active_steps,
    )
    design_binding: dict[str, Any] = {
        "source_step_id": SEMANTIC_ARCHITECTURE_STEP,
    }
    design_info = _latest_passed_candidate_info(
        run_root,
        (SEMANTIC_ARCHITECTURE_STEP,),
    )
    if design_info is None:
        blockers.append("writer_ready_semantic_pack_design_attempt_missing")
        design = {}
    else:
        design_attempt, design_path = design_info
        design_binding.update({
            "source_attempt_sha256": design_attempt.get("attempt_sha256"),
            "source_candidate_ref": design_attempt.get("candidate_ref"),
            "source_candidate_sha256": design_attempt.get("candidate_sha256"),
            "source_candidate_file_sha256": sha256_file(design_path),
        })
        try:
            design = read_data(design_path)
        except Exception as exc:
            blockers.append(
                "writer_ready_semantic_pack_design_unreadable:"
                f"{type(exc).__name__}"
            )
            design = {}
    try:
        candidate = read_data(candidate_path)
    except Exception as exc:
        blockers.append(
            "writer_ready_semantic_pack_candidate_unreadable:"
            f"{type(exc).__name__}"
        )
        candidate = {}
    validation = validate_writer_ready_semantic_pack(
        candidate,
        intake=intake,
        design=design,
    )
    blockers.extend(validation.get("blockers", []))
    attestation: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "writer_ready_semantic_pack_runtime_attestation",
        "generated_by": "super_uk_content.run_pack.record_step_attempt",
        "candidate_sha256": sha256_file(candidate_path),
        "source_binding": source_binding,
        "semantic_design_binding": design_binding,
        "source_intake_sha256": validation.get("source_intake_sha256"),
        "semantic_design_sha256": validation.get("semantic_design_sha256"),
        "semantic_fitness_review_sha256": validation.get(
            "semantic_fitness_review_sha256"
        ),
        "semantic_item_count": validation.get("semantic_item_count"),
        "status": "pass" if not blockers else "fail",
        "blockers": sorted(set(blockers)),
    }
    attestation["attestation_sha256"] = stable_hash(attestation)
    return attestation


def _active_run_steps(root: Path) -> list[str]:
    route = read_data(root / "route-card.yaml")
    return [
        str(step.get("id", ""))
        for step in route.get("steps", [])
        if isinstance(step, dict)
        and step.get("status") not in {"not_applicable", "deferred"}
    ]


def _managed_workspace_input(
    root: Path,
    path: str | Path,
    *,
    role: str,
) -> Path:
    source = Path(path).resolve()
    workspace = root.parent.parent
    if (
        not source.is_file()
        or workspace not in source.parents
        or _path_contains_symlink(source, workspace)
    ):
        raise ValueError(f"{role}_missing_or_outside_workspace")
    return source


def _request_bootstrap_semantic_query_projection(
    root: Path,
    declaration_file: Path,
) -> dict[str, Any]:
    """Build the pre-generated-TZ query projection from immutable run inputs."""

    declaration = read_data(declaration_file)
    if not isinstance(declaration, dict):
        raise ValueError("semantic_query_bootstrap_declaration_object_required")
    allowed_fields = {
        "schema_version",
        "artifact_type",
        "material_id",
        "topic",
        "semantic_requirements",
        "source_item_count",
        "source_item_ids_sha256",
        "intake_status",
    }
    if set(declaration) - allowed_fields:
        raise ValueError("semantic_query_bootstrap_declaration_fields_forbidden")
    status = read_data(root / "status.yaml")
    request_path = root / "request.yaml"
    request = read_data(request_path)
    if not isinstance(request, dict):
        raise ValueError("semantic_query_bootstrap_request_object_required")
    if (
        declaration.get("schema_version") != 2
        or declaration.get("artifact_type") != "semantic_query_projection"
        or declaration.get("intake_status") != "no_seo_tz_supplied"
        or declaration.get("semantic_requirements") != []
        or declaration.get("source_item_count") != 0
        or declaration.get("source_item_ids_sha256")
        not in {None, sha256_bytes(b"")}
    ):
        raise ValueError("semantic_query_bootstrap_declaration_invalid")
    material_id = str(status.get("material_id") or root.name)
    if declaration.get("material_id") not in {None, material_id}:
        raise ValueError("semantic_query_bootstrap_material_id_mismatch")
    if declaration.get("topic") not in {None, request.get("topic")}:
        raise ValueError("semantic_query_bootstrap_topic_mismatch")

    context_binding_path = root / "inputs" / "context-binding.json"
    context_binding_sha256 = (
        sha256_file(context_binding_path) if context_binding_path.is_file() else None
    )
    task_intent = {
        field: request[field]
        for field in (
            "family",
            "operation",
            "topic",
            "content_shape",
            "page_function",
            "language",
            "editorial_instructions",
            "constraints",
        )
        if field in request
    }
    projection: dict[str, Any] = {
        "schema_version": 2,
        "artifact_type": "semantic_query_projection",
        "source_mode": SEMANTIC_QUERY_BOOTSTRAP_SOURCE_MODE,
        "source_request_sha256": sha256_file(request_path),
        "context_binding_file_sha256": context_binding_sha256,
        "bootstrap_declaration_sha256": sha256_file(declaration_file),
        "task_intent": task_intent,
        "projection_policy": {
            "version": 1,
            "mode": SEMANTIC_QUERY_BOOTSTRAP_SOURCE_MODE,
            "semantic_source": "generated_seo_task_after_query_research",
            "raw_source_rows_allowed": False,
            "model_authors_queries_only": True,
        },
        "semantic_items": [],
        "context_items": [],
        "blocking_dispositions": [],
        "summarized_dispositions": [],
        "reconciliation": {
            "source_item_count": 0,
            "model_item_count": 0,
            "context_item_count": 0,
            "blocking_item_count": 0,
            "summarized_item_count": 0,
            "reconciled_item_count": 0,
        },
    }
    projection["projection_sha256"] = stable_hash(projection)
    return projection


def prepare_semantic_query_step(run_root: str | Path) -> dict[str, Any]:
    """Prepare the query projection without requiring a future SEO-TZ artifact."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SEMANTIC_QUERY_STEP:
        raise ValueError("semantic_query_prepare_requires_current_query_step")
    active_steps = _active_run_steps(root)
    intake, _, source_blockers = _latest_semantic_fitness_source(
        root,
        active_steps,
    )
    request_bootstrap = (
        "generate-seo-task" in active_steps
        and "normalize-seo-tz-contract" not in active_steps
        and set(source_blockers) == {"semantic_fitness_source_attempt_missing"}
    )
    if request_bootstrap:
        request = read_data(root / "request.yaml")
        if not isinstance(request, dict):
            raise ValueError("semantic_query_prepare_request_object_required")
        return {
            "schema_version": 2,
            "artifact_type": "semantic_query_projection",
            "material_id": str(status.get("material_id") or root.name),
            "topic": request.get("topic"),
            "semantic_requirements": [],
            "source_item_count": 0,
            "source_item_ids_sha256": sha256_bytes(b""),
            "intake_status": "no_seo_tz_supplied",
        }
    if source_blockers:
        raise ValueError(
            "semantic_query_prepare_source_blocked:"
            + ",".join(source_blockers)
        )
    task_context, _, task_blockers = semantic_fitness_task_context_from_run(
        root,
        active_steps,
    )
    if task_blockers:
        raise ValueError(
            "semantic_query_prepare_context_blocked:"
            + ",".join(task_blockers)
        )
    return build_semantic_query_projection(intake, task_context)


def finalize_semantic_query_step(
    run_root: str | Path,
    projection_path: str | Path,
    draft_path: str | Path,
    *,
    agent_verdict: str,
) -> dict[str, Any]:
    """Bind, validate, and record one compact semantic query draft."""

    if agent_verdict not in {"pass", "fail", "blocked"}:
        raise ValueError("semantic_query_agent_verdict_invalid")
    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SEMANTIC_QUERY_STEP:
        raise ValueError("semantic_query_finalize_requires_current_query_step")
    projection_declaration_file = _managed_workspace_input(
        root,
        projection_path,
        role="semantic_query_projection",
    )
    draft_file = _managed_workspace_input(
        root,
        draft_path,
        role="semantic_query_draft",
    )
    active_steps = _active_run_steps(root)
    intake, source_binding, source_blockers = _latest_semantic_fitness_source(
        root,
        active_steps,
    )
    request_bootstrap = (
        source_binding.get("source_step_id") == "generate-seo-task"
        and set(source_blockers) == {"semantic_fitness_source_attempt_missing"}
        and "normalize-seo-tz-contract" not in active_steps
    )
    execution_number = len(load_attempts(root, SEMANTIC_QUERY_STEP)) + 1
    if request_bootstrap:
        projection = _request_bootstrap_semantic_query_projection(
            root,
            projection_declaration_file,
        )
        projection_file = (
            root
            / "steps"
            / SEMANTIC_QUERY_STEP
            / "working"
            / f"request-bootstrap-projection-{execution_number}.json"
        )
        write_json(projection_file, projection)
        source_intake = None
    elif source_blockers:
        raise ValueError(
            "semantic_query_finalize_source_blocked:"
            + ",".join(source_blockers)
        )
    else:
        projection_file = projection_declaration_file
        projection = read_data(projection_file)
        projection_validation = validate_semantic_stage_projection(
            projection,
            expected_artifact_type="semantic_query_projection",
            source_intake=intake,
        )
        if projection_validation.get("status") != "pass":
            raise ValueError(
                "semantic_query_finalize_projection_invalid:"
                + ",".join(projection_validation.get("blockers", []))
            )
        source_intake = intake
    candidate_payload = build_bound_semantic_query_set(
        projection,
        read_data(draft_file),
        source_intake=source_intake,
    )
    validation = validate_bound_semantic_query_set(
        projection,
        candidate_payload,
    )
    if validation.get("status") != "pass":
        raise ValueError(
            "semantic_query_finalize_candidate_invalid:"
            + ",".join(validation.get("blockers", []))
        )
    candidate = (
        root
        / "steps"
        / SEMANTIC_QUERY_STEP
        / "working"
        / f"query-set-{execution_number}.json"
    )
    candidate.parent.mkdir(parents=True, exist_ok=True)
    write_json(candidate, candidate_payload)
    producer = _issue_automatic_execution_identity(
        root,
        "producer",
        label=f"semantic-query-finalize:{execution_number}:producer",
    )
    checker = _issue_automatic_execution_identity(
        root,
        "checker",
        label=f"semantic-query-finalize:{execution_number}:checker",
    )
    attempt = record_step_attempt(
        root,
        SEMANTIC_QUERY_STEP,
        producer["execution_id"],
        candidate,
        {
            "checker_run_id": checker["execution_id"],
            "candidate_sha256": sha256_file(candidate),
            "agent_verdict": agent_verdict,
            "independent": True,
            "deterministic_verdict": "pass",
            "unresolved_blockers": [],
            "semantic_query_set_validation": validation,
            "runtime_bound": True,
        },
        producer_identity_token=producer["token"],
        checker_identity_token=checker["token"],
    )
    return {
        "schema_version": 1,
        "artifact_type": "semantic_query_finalize_result",
        "candidate": str(candidate),
        "candidate_sha256": sha256_file(candidate),
        "source_mode": projection.get("source_mode", "normalized_intake"),
        "projection": str(projection_file),
        "projection_sha256": sha256_file(projection_file),
        "validation": validation,
        "attempt": attempt,
        "next_action": next_action(root),
    }


def _semantic_fitness_managed_paths(
    root: Path,
    execution_number: int,
) -> dict[str, Path]:
    working = root / "steps" / SEMANTIC_FITNESS_STEP / "working"
    return {
        "state": working / f"managed-preparation-{execution_number}.json",
        "candidate": working / f"candidate-{execution_number}.json",
        "primary_projection": working / f"primary-projection-{execution_number}.json",
        "primary_draft": working / f"primary-draft-{execution_number}.json",
        "primary_review": working / f"primary-review-{execution_number}.json",
        "independent_projection": (
            working / f"independent-projection-{execution_number}.json"
        ),
        "independent_review": working / f"independent-review-{execution_number}.json",
        "resolved_review": working / f"resolved-review-{execution_number}.json",
    }


def _validate_semantic_fitness_managed_state(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("semantic_fitness_managed_state_object_required")
    if value.get("schema_version") != 1:
        raise ValueError("semantic_fitness_managed_state_schema_invalid")
    if value.get("artifact_type") != "semantic_fitness_managed_preparation":
        raise ValueError("semantic_fitness_managed_state_type_invalid")
    claimed = value.get("preparation_sha256")
    payload = dict(value)
    payload.pop("preparation_sha256", None)
    if not isinstance(claimed, str) or stable_hash(payload) != claimed:
        raise ValueError("semantic_fitness_managed_state_hash_invalid")
    return value


def _semantic_review_chunk_plan(
    root: Path,
    state: dict[str, Any],
    projection: dict[str, Any],
    *,
    review_kind: str,
) -> list[dict[str, Any]]:
    if review_kind not in {"primary", "independent"}:
        raise ValueError("semantic_fitness_chunk_review_kind_invalid")
    items = projection.get("items")
    if not isinstance(items, list):
        raise ValueError("semantic_fitness_chunk_projection_items_required")
    if len(items) < SEMANTIC_REVIEW_CHUNK_THRESHOLD:
        return []
    item_ids = [
        item.get("item_id") if isinstance(item, dict) else None
        for item in items
    ]
    if (
        any(not isinstance(item_id, str) or not item_id for item_id in item_ids)
        or len(item_ids) != len(set(item_ids))
    ):
        raise ValueError("semantic_fitness_chunk_projection_item_ids_invalid")
    parent_sha256 = projection.get("projection_sha256")
    if not isinstance(parent_sha256, str) or len(parent_sha256) != 64:
        raise ValueError("semantic_fitness_chunk_parent_hash_invalid")
    execution_number = state["execution_number"]
    chunk_count = (
        len(items) + SEMANTIC_REVIEW_CHUNK_SIZE - 1
    ) // SEMANTIC_REVIEW_CHUNK_SIZE
    shared_context = {
        key: value
        for key, value in projection.items()
        if key not in {"items", "item_count", "projection_sha256"}
    }
    allowed_verdicts = (
        ("KEEP", "REJECT")
        if review_kind == "independent"
        else ("KEEP", "REVIEW", "REJECT")
    )
    working = root / "steps" / SEMANTIC_FITNESS_STEP / "working"
    plans: list[dict[str, Any]] = []
    for offset in range(0, len(items), SEMANTIC_REVIEW_CHUNK_SIZE):
        index = offset // SEMANTIC_REVIEW_CHUNK_SIZE + 1
        chunk_id = f"{review_kind}-{index:03d}"
        chunk_items = items[offset : offset + SEMANTIC_REVIEW_CHUNK_SIZE]
        projection_path = (
            working
            / f"{review_kind}-chunk-{index:03d}-projection-{execution_number}.json"
        )
        output_path = (
            working
            / f"{review_kind}-chunk-{index:03d}-review-{execution_number}.json"
        )
        chunk_projection = {
            "schema_version": 1,
            "artifact_type": (
                f"semantic_fitness_{review_kind}_chunk_projection"
            ),
            "review_kind": review_kind,
            "chunk_id": chunk_id,
            "chunk_index": index,
            "chunk_count": chunk_count,
            "parent_projection_sha256": parent_sha256,
            "item_count": len(chunk_items),
            "context": shared_context,
            "items": chunk_items,
            "draft_contract": {
                "item_id": "every projected item_id exactly once",
                "verdict": "|".join(allowed_verdicts),
                "reason_codes": "one or more exact allowed codes for that verdict",
                "allowed_reason_codes_by_verdict": {
                    verdict: sorted(codes)
                    for verdict, codes in (
                        SEMANTIC_FITNESS_REASON_CODES_BY_VERDICT.items()
                    )
                    if verdict in allowed_verdicts
                },
                "semantic_concept": (
                    "required for KEEP; null for REJECT; when the source is a "
                    "recoverable fragment, reconstruct its complete idea instead "
                    "of copying the source text"
                ),
                "reviewer_note": (
                    "required concise item-specific rationale explaining reader "
                    "value, target intent, ambiguity or rejection"
                ),
                "reviewer_note_must_reference_this_item": True,
                "decision_must_be_semantic_not_surface_form": True,
            },
        }
        chunk_projection["chunk_projection_sha256"] = stable_hash(
            chunk_projection
        )
        if projection_path.is_file():
            if read_data(projection_path) != chunk_projection:
                raise ValueError(
                    f"semantic_fitness_{review_kind}_chunk_projection_changed:"
                    f"{chunk_id}"
                )
        else:
            write_json(projection_path, chunk_projection)
        terminal_rule = (
            "Every independent decision must be terminal: use only KEEP or "
            "REJECT; REVIEW is forbidden. A high REJECT share is acceptable "
            "when the evidence warrants it. "
            if review_kind == "independent"
            else (
                "A high REVIEW or REJECT share is acceptable when the "
                "evidence warrants it. "
            )
        )
        prompt = (
            "Act as a fresh semantic reviewer for one closed chunk. Read only "
            f"the exact chunk projection at {projection_path}. The task context "
            "and allowed output contract are embedded there. Judge the "
            "recoverable meaning of every item against that context. Do not "
            "invent reason codes: copy only an exact code listed under the "
            "selected verdict in allowed_reason_codes_by_verdict. Supply a "
            "concise item-specific reviewer_note that explains reader value, "
            "target intent, ambiguity or rejection. For KEEP, supply a complete "
            "semantic_concept; a recoverable fragment must be reconstructed, not "
            "copied unchanged. Spend review effort on the semantic decision. "
            "Do not use a regex classifier, bulk script, phrase-echo template bank, "
            "row numbers, IDs, hashes or synthetic markers to manufacture "
            "decisions. "
            f"{terminal_rule}"
            "Write exactly one compact JSON object with "
            f"an items array to {output_path}; include every chunk item once "
            "and no other item. Write it as one complete file operation; if "
            "you use apply_patch, target that file only once in the call. Do "
            "not inspect sibling chunks or runs and do "
            "not edit any Run Pack receipt."
        )
        plans.append({
            "chunk_id": chunk_id,
            "item_count": len(chunk_items),
            "projection": str(projection_path.resolve()),
            "projection_sha256": chunk_projection["chunk_projection_sha256"],
            "review_output": str(output_path.resolve()),
            "spawn_agent_call": {
                "fork_turns": "none",
                "message": prompt,
                "task_name": _managed_reviewer_task_name(
                    f"semantic_fitness_{review_kind}",
                    state,
                    f"{index:03d}",
                ),
            },
        })
    return plans


def _semantic_review_chunk_orchestration(
    root: Path,
    state: dict[str, Any],
    projection: dict[str, Any],
    *,
    review_kind: str,
) -> dict[str, Any] | None:
    chunks = _semantic_review_chunk_plan(
        root,
        state,
        projection,
        review_kind=review_kind,
    )
    if not chunks:
        return None
    return {
        "review_mode": "fresh_subagent_chunks",
        "main_agent_must_not_write_chunk_reviews": True,
        "required_host_recipient": "functions.collaboration.spawn_agent",
        "max_concurrency": SEMANTIC_REVIEW_CHUNK_MAX_CONCURRENCY,
        "chunks": chunks,
        "next_required_action": (
            "spawn_chunk_reviewers_wait_for_all_then_merge"
        ),
        "merge_command": (
            "semantic-fitness-chunks-merge --run-root RUN_ROOT "
            f"--review-kind {review_kind}"
        ),
        "orchestration_instruction": (
            "Call each chunk's spawn_agent_call directly through "
            "functions.collaboration.spawn_agent. Run no more than three at "
            "once. Preserve every returned non-empty handle and wait with a "
            "long timeout until all chunk reviewers are terminal. If a child "
            "finishes without its review_output, follow up that same handle "
            "once with the original chunk message and wait again. The parent "
            "must not write or repair a child review. After every output "
            "exists, run merge_command; then use the merged path in the normal "
            "semantic-fitness-finalize command."
        ),
    }


def merge_semantic_fitness_review_chunks(
    run_root: str | Path,
    review_kind: str,
) -> dict[str, Any]:
    root = Path(run_root).resolve()
    if review_kind not in {"primary", "independent"}:
        raise ValueError("semantic_fitness_chunk_review_kind_invalid")
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SEMANTIC_FITNESS_STEP:
        raise ValueError("semantic_fitness_chunk_merge_requires_current_step")
    execution_number = len(load_attempts(root, SEMANTIC_FITNESS_STEP)) + 1
    paths = _semantic_fitness_managed_paths(root, execution_number)
    if not paths["state"].is_file():
        raise ValueError("semantic_fitness_chunk_merge_preparation_missing")
    state = _validate_semantic_fitness_managed_state(read_data(paths["state"]))
    projection_ref = (
        state["primary_projection_ref"]
        if review_kind == "primary"
        else state["independent_projection_ref"]
    )
    target_ref = (
        state["primary_draft_ref"]
        if review_kind == "primary"
        else state["independent_review_ref"]
    )
    projection_path = (root / projection_ref).resolve()
    if not projection_path.is_file():
        raise ValueError(
            f"semantic_fitness_{review_kind}_chunk_parent_projection_missing"
        )
    projection = read_data(projection_path)
    chunks = _semantic_review_chunk_plan(
        root,
        state,
        projection,
        review_kind=review_kind,
    )
    if not chunks:
        raise ValueError(
            f"semantic_fitness_{review_kind}_chunk_merge_not_required"
        )
    combined_by_id: dict[str, dict[str, Any]] = {}
    for chunk in chunks:
        output_path = Path(chunk["review_output"])
        if not output_path.is_file():
            raise ValueError(
                f"semantic_fitness_{review_kind}_chunk_output_missing:"
                f"{chunk['chunk_id']}"
            )
        output = read_data(output_path)
        output_items = output.get("items") if isinstance(output, dict) else None
        if not isinstance(output_items, list):
            raise ValueError(
                f"semantic_fitness_{review_kind}_chunk_items_required:"
                f"{chunk['chunk_id']}"
            )
        chunk_projection = read_data(chunk["projection"])
        expected_ids = [item["item_id"] for item in chunk_projection["items"]]
        actual_ids = [
            item.get("item_id") if isinstance(item, dict) else None
            for item in output_items
        ]
        if (
            any(not isinstance(item_id, str) or not item_id for item_id in actual_ids)
            or len(actual_ids) != len(set(actual_ids))
            or set(actual_ids) != set(expected_ids)
        ):
            raise ValueError(
                f"semantic_fitness_{review_kind}_chunk_inventory_invalid:"
                f"{chunk['chunk_id']}"
            )
        combined_by_id.update({item["item_id"]: item for item in output_items})
    parent_ids = [item["item_id"] for item in projection["items"]]
    if set(combined_by_id) != set(parent_ids):
        raise ValueError(
            f"semantic_fitness_{review_kind}_chunk_combined_inventory_invalid"
        )
    target_path = (root / target_ref).resolve()
    write_json(
        target_path,
        {"items": [combined_by_id[item_id] for item_id in parent_ids]},
    )
    return {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_chunk_merge_result",
        "review_kind": review_kind,
        "chunk_count": len(chunks),
        "item_count": len(parent_ids),
        "merged_review": str(target_path),
        "merged_review_sha256": sha256_file(target_path),
        "next_required_action": "run_semantic_fitness_finalize",
    }


def _semantic_fitness_preparation_result(
    root: Path,
    state: dict[str, Any],
    *,
    already_prepared: bool = False,
) -> dict[str, Any]:
    item_count = state.get("primary_item_count")
    result = {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_managed_prepared",
        "execution_number": state["execution_number"],
        "primary_projection": str((root / state["primary_projection_ref"]).resolve()),
        "primary_projection_sha256": state["primary_projection_sha256"],
        "primary_item_count": item_count,
        "projection_scope": (
            "residual_unique_recommended_and_thematic_phrases_only"
        ),
        "primary_draft_output": str((root / state["primary_draft_ref"]).resolve()),
        "already_prepared": already_prepared,
        "primary_draft_contract": {
            "items": [{
                "item_id": "<every projected item_id exactly once>",
                "verdict": "KEEP|REVIEW|REJECT",
                "reason_codes": ["<one or more exact allowed reason codes>"],
                "semantic_concept": (
                    "<required for KEEP; reconstruct a recoverable fragment>"
                ),
                "reviewer_note": (
                    "<required item-specific reader-value or rejection rationale>"
                ),
            }],
            "allowed_reason_codes_by_verdict": {
                verdict: sorted(codes)
                for verdict, codes in SEMANTIC_FITNESS_REASON_CODES_BY_VERDICT.items()
            },
            "row_numbers_or_item_ordinals_as_uniqueness_forbidden": True,
            "hashes_or_synthetic_markers_as_uniqueness_forbidden": True,
            "verdict_distribution_must_follow_semantics": True,
            "independent_review_gate_is_valid_not_failure": True,
            "runtime_may_normalize_wrapper_shape": True,
            "runtime_does_not_fill_model_fields": True,
        },
        "next_required_action": (
            "write_existing_primary_draft_then_finalize_do_not_prepare_again"
            if already_prepared
            else "write_primary_draft_then_finalize"
        ),
        "instruction": (
            f"Classify exactly {item_count} projected phrase items. Write the "
            "draft to primary_draft_output. Every row requires item_id, verdict, "
            "valid reason_codes and an item-specific reviewer_note. KEEP also "
            "requires a complete semantic_concept; reconstruct noisy fragments "
            "instead of copying them. Do not append row numbers, IDs, hashes or "
            "synthetic markers to make notes look unique. For a noisy export, "
            "interpret each idea and choose evidence-supported REVIEW or REJECT "
            "instead of defaulting to KEEP. A high non-KEEP share and the "
            "independent-review gate are valid outcomes. "
            "Then run "
            "finalize. Do not call "
            "semantic-fitness-run-prepare again for this execution."
        ),
        "finalize_command": (
            "semantic-fitness-finalize --run-root RUN_ROOT "
            "--primary-selection PRIMARY_DRAFT_JSON"
        ),
    }
    orchestration = None
    if (
        isinstance(item_count, int)
        and item_count >= SEMANTIC_REVIEW_CHUNK_THRESHOLD
    ):
        projection = read_data(root / state["primary_projection_ref"])
        orchestration = _semantic_review_chunk_orchestration(
            root,
            state,
            projection,
            review_kind="primary",
        )
    if orchestration is not None:
        result["primary_review_orchestration"] = orchestration
        result["main_agent_must_not_write_primary_draft"] = True
        result["next_required_action"] = orchestration["next_required_action"]
        result["instruction"] = (
            f"The {item_count}-item primary review is too large for one bulk "
            "classification. Follow primary_review_orchestration exactly: "
            "spawn the closed fresh-reviewer chunks with at most three active "
            "at once, wait for every output, run its merge_command, then pass "
            "the merged primary_draft_output to semantic-fitness-finalize. "
            "The parent must not classify rows, generate regex verdicts or "
            "write any chunk review."
        )
    return result


def prepare_semantic_fitness_step(run_root: str | Path) -> dict[str, Any]:
    """Create the exact model projection and runtime-owned primary identity."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SEMANTIC_FITNESS_STEP:
        raise ValueError("semantic_fitness_managed_prepare_requires_current_step")
    execution_number = len(load_attempts(root, SEMANTIC_FITNESS_STEP)) + 1
    if execution_number > 3:
        raise RuntimeError("semantic fitness is blocked after three executions")
    paths = _semantic_fitness_managed_paths(root, execution_number)
    if paths["state"].is_file():
        state = _validate_semantic_fitness_managed_state(
            read_data(paths["state"])
        )
        for role in ("candidate", "primary_projection"):
            path = (root / state[f"{role}_ref"]).resolve()
            if not path.is_file() or sha256_file(path) != state[f"{role}_sha256"]:
                raise ValueError(f"semantic_fitness_managed_{role}_changed")
        return _semantic_fitness_preparation_result(
            root,
            state,
            already_prepared=True,
        )

    active_steps = _active_run_steps(root)
    intake, source_binding, source_blockers = _latest_semantic_fitness_source(
        root,
        active_steps,
    )
    task_context, task_binding, task_blockers = (
        semantic_fitness_task_context_from_run(root, active_steps)
    )
    blockers = [*source_blockers, *task_blockers]
    if blockers:
        raise ValueError(
            "semantic_fitness_managed_prepare_context_blocked:"
            + ",".join(blockers)
        )
    producer = _issue_automatic_execution_identity(
        root,
        "producer",
        label=f"semantic-fitness-managed:{execution_number}:primary",
    )
    candidate = build_semantic_fitness_candidate(
        intake,
        producer["execution_id"],
        task_context,
    )
    projection = semantic_fitness_model_projection(candidate)
    paths["state"].parent.mkdir(parents=True, exist_ok=True)
    write_json(paths["candidate"], candidate)
    write_json(paths["primary_projection"], projection)
    state: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_managed_preparation",
        "execution_number": execution_number,
        "candidate_ref": paths["candidate"].relative_to(root).as_posix(),
        "candidate_sha256": sha256_file(paths["candidate"]),
        "primary_projection_ref": paths["primary_projection"].relative_to(root).as_posix(),
        "primary_projection_sha256": sha256_file(paths["primary_projection"]),
        "primary_item_count": projection.get("item_count"),
        "primary_draft_ref": paths["primary_draft"].relative_to(root).as_posix(),
        "primary_review_ref": paths["primary_review"].relative_to(root).as_posix(),
        "independent_projection_ref": paths["independent_projection"].relative_to(root).as_posix(),
        "independent_review_ref": paths["independent_review"].relative_to(root).as_posix(),
        "resolved_review_ref": paths["resolved_review"].relative_to(root).as_posix(),
        "producer": producer,
        "source_binding": source_binding,
        "task_context_binding": task_binding,
    }
    state["preparation_sha256"] = stable_hash(state)
    write_json(paths["state"], state)
    return _semantic_fitness_preparation_result(root, state)


def _semantic_fitness_independent_result(
    root: Path,
    state: dict[str, Any],
    projection: dict[str, Any],
) -> dict[str, Any]:
    projection_path = (root / state["independent_projection_ref"]).resolve()
    review_path = (root / state["independent_review_ref"]).resolve()
    result = {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_independent_review_required",
        "status": "independent_review_required",
        "independent_projection": str(projection_path),
        "independent_projection_sha256": projection.get("projection_sha256"),
        "independent_review_output": str(review_path),
        "independent_review_contract": {
            "items": [{
                "item_id": "<every projected item_id exactly once>",
                "verdict": "KEEP|REJECT",
                "reason_codes": ["<allowed reason code>"],
                "semantic_concept": "<required for KEEP; null for REJECT>",
                "reviewer_note": "<independent item-specific rationale>",
            }],
            "allowed_reason_codes_by_verdict": {
                verdict: sorted(SEMANTIC_FITNESS_REASON_CODES_BY_VERDICT[verdict])
                for verdict in ("KEEP", "REJECT")
            },
            "terminal_verdict_required": True,
            "review_verdict_forbidden": True,
            "hashes_or_synthetic_markers_as_uniqueness_forbidden": True,
            "reviewer_note_must_name_the_reviewed_concept": True,
            "dominant_blanket_verdict_with_reused_fragments_forbidden": True,
            "mixed_verdict_category_scaffolding_allowed": True,
            "large_template_bank_gate": {
                "minimum_total_items": 24,
                "minimum_repeated_template_items": 4,
                "blocked_combined_coverage": "70_percent_or_more",
            },
        },
        "main_agent_must_not_write_review": True,
        "spawn_unavailable_blocker": "independent_reviewer_spawn_unavailable",
        "subagent_scope_contract": {
            "read_paths": [str(projection_path)],
            "write_paths": [str(review_path)],
            "sibling_run_reads_forbidden": True,
            "prior_review_example_discovery_forbidden": True,
        },
        "subagent_prompt": (
            "Act as a fresh independent semantic reviewer. Read only the exact "
            f"projection at {projection_path}. "
            "The evidence scope is closed. Do not run find, rg or recursive "
            "discovery outside that projection; do not inspect sibling runs, "
            "scenarios, workspaces, previous materials or review examples. "
            "Resolve every supplied primary REVIEW item in task context. "
            "Primary KEEP and REJECT decisions are frozen and absent from this "
            "projection; do not reopen or reconstruct them. "
            "Close every projected item with a terminal KEEP or REJECT verdict; "
            "REVIEW is forbidden in the independent pass. "
            "Use one concise note that names the reviewed concept and its "
            "specific role. Do not use IDs, hashes or markers as artificial "
            "uniqueness; category scaffolding may repeat only across genuine "
            "mixed verdicts. For a large review, multiple repeated templates "
            "may not collectively cover most rows; interpret the actual role "
            f"of each flagged idea. Write the compact items "
            f"array to {review_path}. Do not edit "
            "the candidate, primary review, or Run Pack receipts."
        ),
        "finalize_command": (
            "semantic-fitness-finalize --run-root RUN_ROOT "
            "--primary-selection PRIMARY_DRAFT_JSON "
            "--independent-review INDEPENDENT_REVIEW_JSON"
        ),
    }
    orchestration = _semantic_review_chunk_orchestration(
        root,
        state,
        projection,
        review_kind="independent",
    )
    if orchestration is not None:
        result["independent_review_orchestration"] = orchestration
        result["next_required_action"] = orchestration["next_required_action"]
        result["required_host_recipient"] = orchestration[
            "required_host_recipient"
        ]
        result["orchestration_instruction"] = orchestration[
            "orchestration_instruction"
        ]
        result.pop("subagent_prompt", None)
        result.pop("subagent_scope_contract", None)
        return result
    result.update(
        _direct_spawn_contract(
            result["subagent_prompt"],
            task_name=_managed_reviewer_task_name(
                "semantic_fitness_review",
                state,
            ),
        )
    )
    return result


def finalize_semantic_fitness_step(
    run_root: str | Path,
    primary_selection_path: str | Path,
    *,
    independent_review_path: str | Path | None = None,
) -> dict[str, Any]:
    """Seal model decisions and atomically record semantic-fitness evidence."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SEMANTIC_FITNESS_STEP:
        raise ValueError("semantic_fitness_finalize_requires_current_step")
    execution_number = len(load_attempts(root, SEMANTIC_FITNESS_STEP)) + 1
    paths = _semantic_fitness_managed_paths(root, execution_number)
    if not paths["state"].is_file():
        raise ValueError("semantic_fitness_managed_prepare_required")
    state = _validate_semantic_fitness_managed_state(read_data(paths["state"]))
    candidate_path = (root / state["candidate_ref"]).resolve()
    if (
        not candidate_path.is_file()
        or sha256_file(candidate_path) != state["candidate_sha256"]
    ):
        raise ValueError("semantic_fitness_managed_candidate_changed")
    candidate = read_data(candidate_path)
    primary_draft_path = _managed_workspace_input(
        root,
        primary_selection_path,
        role="semantic_fitness_primary_draft",
    )
    primary_review = build_semantic_fitness_model_review_from_draft(
        candidate,
        read_data(primary_draft_path),
    )
    write_json(paths["primary_review"], primary_review)
    gate = build_semantic_fitness_review_gate(candidate, primary_review)

    independent_review: dict[str, Any] | None = None
    checker = state.get("checker")
    if gate.get("independent_review_required") is True:
        projection = semantic_fitness_independent_review_projection(
            candidate,
            primary_review,
        )
        write_json(paths["independent_projection"], projection)
        if not isinstance(checker, dict):
            checker = _issue_automatic_execution_identity(
                root,
                "checker",
                label=(
                    f"semantic-fitness-managed:{execution_number}:independent"
                ),
            )
            state["checker"] = checker
            state.pop("preparation_sha256", None)
            state["preparation_sha256"] = stable_hash(state)
            write_json(paths["state"], state)
        if independent_review_path is None:
            return _semantic_fitness_independent_result(
                root,
                state,
                projection,
            )
        independent_draft_path = _managed_workspace_input(
            root,
            independent_review_path,
            role="semantic_fitness_independent_draft",
        )
        independent_draft = read_data(independent_draft_path)
        unresolved_ids = [
            item.get("item_id")
            for item in independent_draft.get("items", [])
            if isinstance(item, dict) and item.get("verdict") == "REVIEW"
        ]
        if unresolved_ids:
            raise ValueError(
                "semantic_fitness_independent_review_terminal_verdict_required:"
                + ",".join(str(item_id) for item_id in unresolved_ids)
            )
        independent_review = (
            build_semantic_fitness_independent_review_from_draft(
                candidate,
                primary_review,
                independent_draft,
                reviewer_run_id=checker["execution_id"],
            )
        )
        write_json(paths["independent_review"], independent_review)
    elif independent_review_path is not None:
        raise ValueError("semantic_fitness_independent_review_not_required")

    review = build_resolved_semantic_fitness_review(
        candidate,
        primary_review,
        independent_review,
    )
    active_steps = _active_run_steps(root)
    intake, _, source_blockers = _latest_semantic_fitness_source(
        root,
        active_steps,
    )
    task_context, _, task_blockers = semantic_fitness_task_context_from_run(
        root,
        active_steps,
    )
    if source_blockers or task_blockers:
        raise ValueError(
            "semantic_fitness_finalize_context_blocked:"
            + ",".join([*source_blockers, *task_blockers])
        )
    validation = validate_semantic_fitness_review(
        intake,
        state["producer"]["execution_id"],
        review,
        task_context,
    )
    if validation.get("status") != "pass":
        raise ValueError(
            "semantic_fitness_finalize_review_invalid:"
            + ",".join(validation.get("blockers", []))
        )
    write_json(paths["resolved_review"], review)
    checker_payload: dict[str, Any] = {
        "candidate_sha256": sha256_file(candidate_path),
        "deterministic_verdict": "pass",
        "semantic_fitness_review": review,
        "unresolved_blockers": [],
        "runtime_managed": True,
    }
    checker_token: str | None = None
    if gate.get("independent_review_required") is True:
        checker_payload.update({
            "checker_run_id": checker["execution_id"],
            "agent_verdict": "pass",
            "independent": True,
        })
        checker_token = checker["token"]
    attempt = record_step_attempt(
        root,
        SEMANTIC_FITNESS_STEP,
        state["producer"]["execution_id"],
        candidate_path,
        checker_payload,
        producer_identity_token=state["producer"]["token"],
        checker_identity_token=checker_token,
    )
    return {
        "schema_version": 1,
        "artifact_type": "semantic_fitness_finalize_result",
        "candidate": str(candidate_path),
        "resolved_review": str(paths["resolved_review"]),
        "review_sha256": review.get("review_sha256"),
        "independent_review_required": gate.get("independent_review_required"),
        "attempt": attempt,
        "next_action": next_action(root),
    }


def _semantic_architecture_paths(root: Path) -> dict[str, Path]:
    work = root / "work"
    return {
        "state": work / "semantic-architecture-preparation.json",
        "projection": work / "semantic-architecture-projection.json",
        "draft": work / "semantic-architecture-draft.json",
        "output": work / "semantic-design.json",
    }


def prepare_semantic_architecture_step(
    run_root: str | Path,
) -> dict[str, Any]:
    """Build and bind the architecture projection from accepted run inputs."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SEMANTIC_ARCHITECTURE_STEP:
        raise ValueError("semantic_architecture_prepare_requires_current_step")
    if load_attempts(root, SEMANTIC_ARCHITECTURE_STEP):
        raise ValueError("semantic_architecture_prepare_fresh_attempt_required")

    active_steps = _active_run_steps(root)
    intake, source_binding, source_blockers = _latest_semantic_fitness_source(
        root,
        active_steps,
    )
    if source_blockers:
        raise ValueError(
            "semantic_architecture_prepare_intake_invalid:"
            + ",".join(source_blockers)
        )
    fitness_info = _latest_passed_candidate_info(
        root,
        (SEMANTIC_FITNESS_STEP,),
    )
    query_info = _latest_passed_candidate_info(root, (SEMANTIC_QUERY_STEP,))
    if fitness_info is None or query_info is None:
        raise ValueError("semantic_architecture_prepare_inputs_missing")
    fitness_attempt, _ = fitness_info
    query_attempt, query_path = query_info
    checker = fitness_attempt.get("checker", {})
    review = (
        checker.get("semantic_fitness_review")
        if isinstance(checker, dict)
        else None
    )
    if not isinstance(review, dict):
        raise ValueError("semantic_architecture_prepare_review_missing")

    competitor_pack: dict[str, Any] | None = None
    competitor_info = _latest_passed_candidate_info(
        root,
        ("research-semantic-competitors",),
    )
    if competitor_info is not None:
        _, competitor_path = competitor_info
        value = read_data(competitor_path)
        if isinstance(value, dict):
            competitor_pack = value

    projection = build_semantic_architecture_projection(
        intake,
        review,
        read_data(query_path),
        competitor_pack,
    )
    paths = _semantic_architecture_paths(root)
    paths["projection"].parent.mkdir(parents=True, exist_ok=True)
    write_json(paths["projection"], projection)
    state = {
        "schema_version": 1,
        "artifact_type": "semantic_architecture_preparation",
        "source_candidate_ref": source_binding.get("source_candidate_ref"),
        "source_candidate_sha256": source_binding.get("source_candidate_sha256"),
        "fitness_attempt_sha256": fitness_attempt.get("attempt_sha256"),
        "query_attempt_sha256": query_attempt.get("attempt_sha256"),
        "query_candidate_sha256": sha256_file(query_path),
        "projection_sha256": sha256_file(paths["projection"]),
    }
    state["preparation_sha256"] = stable_hash(state)
    write_json(paths["state"], state)
    return {
        "schema_version": 1,
        "artifact_type": "semantic_architecture_prepared",
        "projection": str(paths["projection"]),
        "projection_sha256": state["projection_sha256"],
        "draft": str(paths["draft"]),
        "output": str(paths["output"]),
        "next_required_action": "write_compact_architecture_draft",
        "after_write_command": (
            "semantic-architecture-run-finalize --run-root RUN_ROOT "
            "--draft ARCHITECTURE_DRAFT_JSON"
        ),
    }


def finalize_semantic_architecture_step(
    run_root: str | Path,
    draft_path: str | Path,
) -> dict[str, Any]:
    """Build, validate and record Semantic Design without host path assembly."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    if status.get("current_step") != SEMANTIC_ARCHITECTURE_STEP:
        raise ValueError("semantic_architecture_finalize_requires_current_step")
    paths = _semantic_architecture_paths(root)
    if not paths["state"].is_file() or not paths["projection"].is_file():
        raise ValueError("semantic_architecture_prepare_required")
    state = read_data(paths["state"])
    claimed = state.get("preparation_sha256")
    if claimed != stable_hash({
        key: value for key, value in state.items() if key != "preparation_sha256"
    }):
        raise ValueError("semantic_architecture_preparation_hash_mismatch")
    if sha256_file(paths["projection"]) != state.get("projection_sha256"):
        raise ValueError("semantic_architecture_projection_changed")

    active_steps = _active_run_steps(root)
    intake, source_binding, source_blockers = _latest_semantic_fitness_source(
        root,
        active_steps,
    )
    task_context, _, task_blockers = semantic_fitness_task_context_from_run(
        root,
        active_steps,
    )
    if source_blockers or task_blockers:
        raise ValueError(
            "semantic_architecture_finalize_context_invalid:"
            + ",".join([*source_blockers, *task_blockers])
        )
    if (
        source_binding.get("source_candidate_ref")
        != state.get("source_candidate_ref")
        or source_binding.get("source_candidate_sha256")
        != state.get("source_candidate_sha256")
    ):
        raise ValueError("semantic_architecture_source_changed")
    fitness_info = _latest_passed_candidate_info(
        root,
        (SEMANTIC_FITNESS_STEP,),
    )
    if fitness_info is None:
        raise ValueError("semantic_architecture_fitness_missing")
    fitness_attempt, _ = fitness_info
    review = fitness_attempt.get("checker", {}).get("semantic_fitness_review")
    if not isinstance(review, dict):
        raise ValueError("semantic_architecture_review_missing")

    draft = _managed_workspace_input(
        root,
        draft_path,
        role="semantic_architecture_draft",
    )
    design = build_semantic_design_from_draft(
        intake,
        review,
        read_data(paths["projection"]),
        task_context,
        read_data(draft),
    )
    validation = validate_semantic_design(intake, design, run_root=root)
    if validation.get("status") != "pass":
        raise ValueError(
            "semantic_architecture_finalize_run_validation_failed:"
            + ",".join(validation.get("blockers", []))
        )
    write_json(paths["output"], design)
    finalized = finalize_current_step(root, paths["output"])
    finalized.update({
        "artifact_type": "semantic_architecture_finalize_result",
        "projection": str(paths["projection"]),
        "draft": str(draft),
        "output": str(paths["output"]),
        "design_sha256": design.get("design_sha256"),
    })
    return finalized


def _unchanged_failed_semantic_strategy_repair(
    step_id: str,
    attempts: list[dict[str, Any]],
    *,
    same_candidate: bool,
    checker: dict[str, Any],
) -> bool:
    previous_checker = (
        attempts[-1].get("checker", {})
        if attempts and isinstance(attempts[-1].get("checker"), dict)
        else {}
    )
    previous_blockers = previous_checker.get("unresolved_blockers", [])
    candidate_change_required = bool(
        isinstance(previous_blockers, list)
        and any(
            "writer_strategy_review_exclusion_required:" in str(blocker)
            or "writer_strategy_review_restore_required:" in str(blocker)
            for blocker in previous_blockers
        )
    )
    return bool(
        same_candidate
        and step_id == SEMANTIC_STRATEGY_STEP
        and attempts
        and attempts[-1].get("decision", {}).get("status")
        == "repair_required"
        and (
            candidate_change_required
            or checker.get("agent_verdict") != "pass"
            or checker.get("deterministic_verdict") != "pass"
            or bool(checker.get("unresolved_blockers"))
        )
    )


def _writer_strategy_review_shape_blockers(
    validation: dict[str, Any],
) -> list[str]:
    candidate_change_prefixes = (
        "writer_strategy_review_exclusion_required:",
        "writer_strategy_review_restore_required:",
    )
    return sorted({
        str(blocker)
        for blocker in validation.get("blockers", [])
        if not str(blocker).startswith(candidate_change_prefixes)
    })


def repair_semantic_strategy_candidate(
    run_root: str | Path,
) -> dict[str, Any]:
    """Rebuild a strategy candidate from the latest accepted checker repair."""

    root = Path(run_root).resolve()
    integrity = verify_run_integrity(root)
    if integrity.get("status") != "pass":
        raise RuntimeError(
            "Run Pack integrity failed: " + ",".join(integrity.get("blockers", []))
        )
    attempts = load_attempts(root, SEMANTIC_STRATEGY_STEP)
    if (
        not attempts
        or attempts[-1].get("decision", {}).get("status") != "repair_required"
    ):
        raise ValueError("semantic_strategy_repair_attempt_required")
    latest = attempts[-1]
    candidate_ref = latest.get("candidate_ref")
    candidate_path = root / str(candidate_ref or "")
    if not candidate_ref or not candidate_path.is_file():
        raise ValueError("semantic_strategy_repair_candidate_missing")
    pack = read_data(candidate_path)
    checker = latest.get("checker", {})
    review = (
        checker.get("writer_strategy_review", {})
        if isinstance(checker, dict)
        else {}
    )
    return _rebuild_semantic_strategy_candidate_from_review(root, pack, review)


def _rebuild_semantic_strategy_candidate_from_review(
    root: Path,
    pack: dict[str, Any],
    review: dict[str, Any],
) -> dict[str, Any]:
    """Apply reviewed strategy exceptions without reopening Semantic Fitness."""

    exclusions = build_writer_strategy_exclusions_from_review(pack, review)

    architecture_info = _latest_passed_candidate_info(
        root,
        (SEMANTIC_ARCHITECTURE_STEP,),
    )
    if architecture_info is None:
        raise ValueError("semantic_strategy_repair_design_missing")
    _, architecture_path = architecture_info
    design = read_data(architecture_path)
    intake, _, source_blockers = _latest_semantic_fitness_source(
        root,
        _active_run_steps(root),
    )
    if source_blockers:
        raise ValueError(
            "semantic_strategy_repair_intake_invalid:"
            + ",".join(source_blockers)
        )
    repaired = build_writer_ready_semantic_export(
        intake,
        design,
        # The original pack is already bound to the passed fitness attempt.
        # Rebuilding a point-exclusion projection must not reopen that gate.
        run_root=None,
        strategy_exclusions=exclusions,
    )
    if repaired.get("export_sha256") == pack.get("export_sha256"):
        raise ValueError("semantic_strategy_repair_candidate_unchanged")
    return repaired


def _applied_one_pass_strategy_review(
    repaired_pack: dict[str, Any],
    original_review: dict[str, Any],
    *,
    checker_run_id: str,
) -> dict[str, Any]:
    """Project one reviewed exception list onto the deterministically rebuilt pack."""

    original_active = {
        str(row.get("item_id", "")): row
        for row in original_review.get("active_items", [])
        if isinstance(row, dict)
    }
    original_exclusions = {
        str(row.get("item_id", "")): row
        for row in original_review.get("existing_exclusions", [])
        if isinstance(row, dict)
    }
    projection = repaired_pack.get("strategy_review_projection", {})
    draft_active: list[dict[str, Any]] = []
    for row in projection.get("active_items", []):
        item_id = str(row.get("item_id", ""))
        source = original_active.get(item_id) or original_exclusions.get(item_id) or {}
        draft_active.append({
            "item_id": item_id,
            "verdict": "REQUIRED",
            "reason": str(source.get("reason") or "Retained after one-pass strategy audit"),
        })
    draft_exclusions: list[dict[str, Any]] = []
    for row in projection.get("existing_exclusions", []):
        item_id = str(row.get("item_id", ""))
        source = original_exclusions.get(item_id) or original_active.get(item_id) or {}
        draft_exclusions.append({
            "item_id": item_id,
            "verdict": "APPROVE",
            "reason": str(source.get("reason") or "Applied by one-pass strategy audit"),
        })
    return normalize_writer_strategy_review_draft(
        repaired_pack,
        {
            "active_items": draft_active,
            "existing_exclusions": draft_exclusions,
        },
        checker_run_id=checker_run_id,
    )


def record_step_attempt(
    run_root: str | Path,
    step_id: str,
    producer_run_id: str,
    candidate_path: str | Path,
    checker: dict[str, Any],
    *,
    producer_identity_token: str | None = None,
    checker_identity_token: str | None = None,
    _managed_semantic_strategy: bool = False,
) -> dict[str, Any]:
    root = Path(run_root).resolve()
    contracts = load_skill_contracts()
    integrity = verify_run_integrity(root)
    if integrity["status"] != "pass":
        raise RuntimeError(
            "Run Pack integrity failed: " + ",".join(integrity["blockers"])
        )
    if not str(producer_run_id).strip():
        raise ValueError("producer_run_id is required")
    if (
        step_id == SEMANTIC_STRATEGY_STEP
        and not _managed_semantic_strategy
        and _latest_passed_candidate_info(
            root,
            (SEMANTIC_ARCHITECTURE_STEP,),
        )
        is not None
    ):
        raise PermissionError(
            "semantic_strategy_manual_record_forbidden_use_managed_finalizer"
        )
    submitted_semantic_review = (
        checker.get("semantic_fitness_review", {})
        if step_id == SEMANTIC_FITNESS_STEP and isinstance(checker, dict)
        else {}
    )
    semantic_independent_required = (
        isinstance(submitted_semantic_review, dict)
        and submitted_semantic_review.get("independent_review_gate", {}).get(
            "independent_review_required"
        )
        is True
    )
    submitted_checker_envelope_sha256 = (
        semantic_checker_envelope_fingerprint(checker)
        if step_id == SEMANTIC_FITNESS_STEP
        else _checker_submission_fingerprint(checker)
    )
    if step_id == SEMANTIC_FITNESS_STEP and not semantic_independent_required:
        if "checker_run_id" in checker:
            raise ValueError(
                "semantic_fitness_low_path_checker_run_id_forbidden"
            )
        if checker_identity_token is not None:
            raise PermissionError(
                "semantic_fitness_low_path_checker_identity_token_forbidden"
            )
    identity_attestations = _attest_attempt_identities(
        root,
        producer_run_id=str(producer_run_id).strip(),
        producer_identity_token=producer_identity_token,
        checker_run_id=checker.get("checker_run_id"),
        checker_identity_token=checker_identity_token,
        checker_required=(
            step_id != SEMANTIC_FITNESS_STEP or semantic_independent_required
        ),
    )
    if step_id == SEMANTIC_FITNESS_STEP and identity_attestations is None:
        raise PermissionError(
            "semantic_fitness_execution_identity_ledger_required"
        )
    if step_id not in contracts:
        raise ValueError(f"unknown step: {step_id}")
    if step_id in {"build-material-report", "reflect-on-run"}:
        raise ValueError(f"terminal step is automatic-only: {step_id}")
    route = read_data(root / "route-card.yaml")
    active_steps = [
        step["id"]
        for step in route.get("steps", [])
        if step.get("status") not in {"not_applicable", "deferred"}
    ]
    if step_id not in active_steps:
        raise ValueError(f"step is not active in this route: {step_id}")
    candidate_source = Path(candidate_path)
    if candidate_source.is_symlink():
        raise ValueError("candidate_symlink_forbidden")
    candidate = candidate_source.resolve()
    if not candidate.is_file():
        raise FileNotFoundError(candidate)
    _validate_step_candidate_type(step_id, candidate)
    if (
        step_id == "final-quality-check"
        and candidate.suffix.casefold() in TEXT_ARTIFACT_SUFFIXES
    ):
        register_content_revision(root, candidate)
    for dependency in active_steps[: active_steps.index(step_id)]:
        dependency_status_path = _attempt_dir(root, dependency) / "status.yaml"
        if (
            not dependency_status_path.exists()
            or read_data(dependency_status_path).get("status") != "passed"
        ):
            raise RuntimeError(
                f"step is not eligible; dependency has not passed: {dependency}"
            )
    attempts = load_attempts(root, step_id)
    series_evidence_recovery: dict[str, Any] | None = None
    decision_prior_attempts = list(attempts)
    if step_id == FINAL_QUALITY_STEP and attempts:
        series_evidence_recovery = _series_final_quality_evidence_recovery(
            root,
            attempts[-1],
        )
        if series_evidence_recovery is not None:
            superseded = set(
                series_evidence_recovery.get(
                    "superseded_attempt_sha256s",
                    [],
                )
            )
            decision_prior_attempts = [
                attempt
                for attempt in attempts
                if attempt.get("attempt_sha256") not in superseded
            ]
    candidate_hash = sha256_file(candidate)
    checker_protocol_blockers = _checker_submission_protocol_blockers(
        contracts[step_id],
        str(producer_run_id).strip(),
        checker,
        candidate_hash,
    )
    if checker_protocol_blockers:
        return {
            "status": "recheck_only",
            "step_id": step_id,
            "execution_count": len(attempts),
            "candidate_sha256": candidate_hash,
            "blocker_codes": checker_protocol_blockers,
            "note": (
                "The checker submission envelope is incomplete or invalid, "
                "so no candidate execution was counted. Repair the checker "
                "envelope for the same candidate and rerun record-step."
            ),
        }
    if step_id == SEMANTIC_STRATEGY_STEP:
        candidate_payload = read_data(candidate)
        if (
            isinstance(candidate_payload, dict)
            and candidate_payload.get("artifact_type")
            == "writer_ready_semantic_pack"
        ):
            normalized_strategy_review = normalize_writer_strategy_review_draft(
                candidate_payload,
                checker.get("writer_strategy_review"),
                checker_run_id=str(checker.get("checker_run_id", "")).strip(),
            )
            review_preflight = validate_writer_strategy_review(
                candidate_payload,
                normalized_strategy_review,
                checker_run_id=str(checker.get("checker_run_id", "")).strip()
                or None,
            )
            review_shape_blockers = _writer_strategy_review_shape_blockers(
                review_preflight
            )
            if review_shape_blockers:
                return {
                    "status": "recheck_only",
                    "step_id": step_id,
                    "execution_count": len(attempts),
                    "candidate_sha256": candidate_hash,
                    "blocker_codes": sorted(set(review_shape_blockers)),
                    "note": (
                        "The independent strategy review is incomplete or "
                        "structurally invalid, so no candidate execution was "
                        "counted. Repair or rerun the checker response for the "
                        "same candidate; semantic-strategy-repair is only for "
                        "validated EXCLUDE or RESTORE decisions."
                    ),
                }
    same_candidate = (
        bool(attempts)
        and attempts[-1].get("candidate_sha256") == candidate_hash
    )
    same_review = True
    same_checker_envelope = True
    if same_candidate:
        previous_checker = attempts[-1].get("checker", {})
        previous_checker_envelope_sha256 = previous_checker.get(
            "submitted_checker_envelope_sha256"
        )
        if not isinstance(previous_checker_envelope_sha256, str):
            previous_checker_envelope_sha256 = (
                semantic_checker_envelope_fingerprint(previous_checker)
                if step_id == SEMANTIC_FITNESS_STEP
                else _checker_submission_fingerprint(previous_checker)
            )
        same_checker_envelope = (
            previous_checker_envelope_sha256
            == submitted_checker_envelope_sha256
        )
    if same_candidate and step_id == SEMANTIC_FITNESS_STEP:
        previous_review = (
            previous_checker.get("semantic_fitness_review", {})
            if isinstance(previous_checker, dict)
            else {}
        )
        submitted_review = checker.get("semantic_fitness_review", {})
        previous_review_hash = (
            previous_review.get("review_sha256")
            if isinstance(previous_review, dict)
            else None
        )
        submitted_review_hash = (
            submitted_review.get("review_sha256")
            if isinstance(submitted_review, dict)
            else None
        )
        same_review = previous_review_hash == submitted_review_hash
    if _unchanged_failed_semantic_strategy_repair(
        step_id,
        attempts,
        same_candidate=same_candidate,
        checker=checker,
    ):
        return {
            "status": "recheck_only",
            "execution_count": len(attempts),
            "candidate_sha256": candidate_hash,
            "note": (
                "The semantic-strategy repair candidate is byte-identical to "
                "the rejected attempt and was not counted. Build a changed "
                "candidate with semantic-writer-ready --strategy-exclusions "
                "using only checker-identified item IDs."
            ),
        }
    if same_candidate and same_review and same_checker_envelope:
        # A manifest hash alone is insufficient if a referenced ledger changed.
        _validated_v2_bundle(candidate)
        return {
            "status": "recheck_only",
            "execution_count": len(attempts),
            "candidate_sha256": candidate_hash,
            "note": (
                "The unchanged candidate, review, and checker envelope were not counted as another execution."
                if step_id == SEMANTIC_FITNESS_STEP
                else "The unchanged candidate was not counted as another execution."
            ),
        }
    if attempts and attempts[-1].get("decision", {}).get("status") == "passed":
        raise RuntimeError(
            "step already passed; invalidate the step and its downstream closure before rerun"
        )
    if len(decision_prior_attempts) >= 3:
        raise RuntimeError("step is blocked after three executions")
    execution_number = len(attempts) + 1
    term_lock_runtime_attestation = None
    if step_id in TERM_LOCK_GUARDED_RECORD_STEPS:
        term_lock_runtime_attestation = _validate_semantic_term_lock_candidate(
            root,
            step_id,
            candidate,
            execution_number,
        )
    target_dir = _attempt_dir(root, step_id)
    artifact_dir = target_dir / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    immutable_candidate, candidate_bundle_artifacts = _snapshot_candidate_artifact(
        candidate,
        artifact_dir,
        execution_number,
        root,
    )
    if sha256_file(immutable_candidate) != candidate_hash:
        raise RuntimeError("candidate snapshot hash mismatch")
    checker_payload = dict(checker)
    checker_payload.pop("submitted_checker_envelope_sha256", None)
    checker_payload.pop("semantic_term_lock_runtime_attestation", None)
    checker_payload["submitted_checker_envelope_sha256"] = (
        submitted_checker_envelope_sha256
    )
    if term_lock_runtime_attestation is not None:
        checker_payload["semantic_term_lock_runtime_attestation"] = (
            term_lock_runtime_attestation
        )
    if step_id == WRITE_CONTENT_STEP:
        checker_payload.pop("writer_policy_consumption_attestation", None)
        consumption_attestation = _writer_policy_consumption_attestation(
            root,
            producer_run_id=str(producer_run_id).strip(),
            candidate_path=immutable_candidate,
            receipt=checker_payload.get("writer_policy_consumption_receipt"),
        )
        checker_payload["writer_policy_consumption_attestation"] = (
            consumption_attestation
        )
        if consumption_attestation.get("blockers"):
            checker_payload["deterministic_verdict"] = "fail"
            unresolved = list(checker_payload.get("unresolved_blockers", []))
            unresolved.extend(
                f"writer_policy_consumption:{blocker}"
                for blocker in consumption_attestation["blockers"]
            )
            checker_payload["unresolved_blockers"] = sorted(set(unresolved))
    if step_id == RESEARCH_EVIDENCE_STEP:
        checker_payload.pop("research_evidence_runtime_attestation", None)
        research_attestation = _research_evidence_runtime_attestation(
            root, immutable_candidate
        )
        checker_payload["research_evidence_runtime_attestation"] = (
            research_attestation
        )
        if research_attestation.get("blockers"):
            checker_payload["deterministic_verdict"] = "fail"
            unresolved = list(checker_payload.get("unresolved_blockers", []))
            unresolved.extend(
                f"research_evidence:{blocker}"
                for blocker in research_attestation["blockers"]
            )
            checker_payload["unresolved_blockers"] = sorted(set(unresolved))
    if step_id == APPLY_BUSINESS_CONTEXT_STEP:
        checker_payload.pop("business_context_runtime_attestation", None)
        business_attestation = _business_context_runtime_attestation(
            root, immutable_candidate
        )
        checker_payload["business_context_runtime_attestation"] = (
            business_attestation
        )
        if business_attestation.get("blockers"):
            checker_payload["deterministic_verdict"] = "fail"
            unresolved = list(checker_payload.get("unresolved_blockers", []))
            unresolved.extend(
                f"business_context:{blocker}"
                for blocker in business_attestation["blockers"]
            )
            checker_payload["unresolved_blockers"] = sorted(set(unresolved))
    if step_id == WRITER_POLICY_STEP:
        writer_validation = validate_writer_policy_bundle(
            read_data(immutable_candidate)
        )
        writer_attestation = {
            "schema_version": 1,
            "artifact_type": "writer_policy_runtime_attestation",
            "generated_by": "super_uk_content.run_pack.record_step_attempt",
            "candidate_sha256": candidate_hash,
            "bundle_sha256": writer_validation.get("bundle_sha256"),
            "status": writer_validation.get("status"),
            "blockers": writer_validation.get("blockers", []),
        }
        writer_attestation["attestation_sha256"] = stable_hash(
            writer_attestation
        )
        checker_payload["writer_policy_runtime_attestation"] = (
            writer_attestation
        )
        if writer_validation.get("status") != "pass":
            checker_payload["deterministic_verdict"] = "fail"
            unresolved = list(checker_payload.get("unresolved_blockers", []))
            unresolved.extend(
                f"writer_policy:{blocker}"
                for blocker in writer_validation.get("blockers", [])
            )
            checker_payload["unresolved_blockers"] = sorted(set(unresolved))
    if step_id == SERIES_PLAN_STEP:
        checker_payload.pop("series_plan_runtime_attestation", None)
        series_plan_attestation = _series_plan_runtime_attestation(
            root,
            immutable_candidate,
        )
        checker_payload["series_plan_runtime_attestation"] = (
            series_plan_attestation
        )
        if series_plan_attestation.get("blockers"):
            checker_payload["deterministic_verdict"] = "fail"
            unresolved = list(checker_payload.get("unresolved_blockers", []))
            unresolved.extend(
                f"series_plan:{blocker}"
                for blocker in series_plan_attestation["blockers"]
            )
            checker_payload["unresolved_blockers"] = sorted(set(unresolved))
    checker_payload.pop("semantic_fitness_runtime_attestation", None)
    if step_id == SEMANTIC_FITNESS_STEP:
        checker_payload["semantic_fitness_runtime_attestation"] = (
            _semantic_fitness_runtime_attestation(
                root,
                active_steps,
                str(producer_run_id).strip(),
                immutable_candidate,
                checker_payload.get("checker_run_id"),
                checker_payload.get("semantic_fitness_review"),
            )
        )
    if step_id == SEMANTIC_ARCHITECTURE_STEP:
        checker_payload.pop("semantic_design_runtime_attestation", None)
        checker_payload.pop(
            "writer_ready_semantic_pack_runtime_attestation",
            None,
        )
        design_attestation = _semantic_design_runtime_attestation(
            root,
            active_steps,
            immutable_candidate,
        )
        checker_payload["semantic_design_runtime_attestation"] = (
            design_attestation
        )
        if design_attestation.get("blockers"):
            checker_payload["deterministic_verdict"] = "fail"
            unresolved = list(checker_payload.get("unresolved_blockers", []))
            unresolved.extend(
                f"semantic_design:{blocker}"
                for blocker in design_attestation["blockers"]
            )
            checker_payload["unresolved_blockers"] = sorted(set(unresolved))
    if step_id == SEMANTIC_STRATEGY_STEP:
        checker_payload.pop("semantic_design_runtime_attestation", None)
        checker_payload.pop(
            "writer_ready_semantic_pack_runtime_attestation",
            None,
        )
        checker_payload.pop(
            "writer_strategy_review_runtime_attestation",
            None,
        )
        architecture_info = _latest_passed_candidate_info(
            root,
            (SEMANTIC_ARCHITECTURE_STEP,),
        )
        if architecture_info is None:
            # Compatibility for legacy isolated runs where this step still
            # owns the full Semantic Design rather than its writer handoff.
            strategy_attestation = _semantic_design_runtime_attestation(
                root,
                active_steps,
                immutable_candidate,
            )
            checker_payload["semantic_design_runtime_attestation"] = (
                strategy_attestation
            )
            blocker_prefix = "semantic_design"
        else:
            strategy_attestation = (
                _writer_ready_semantic_pack_runtime_attestation(
                    root,
                    active_steps,
                    immutable_candidate,
                )
            )
            checker_payload[
                "writer_ready_semantic_pack_runtime_attestation"
            ] = strategy_attestation
            blocker_prefix = "writer_ready_semantic_pack"
        if strategy_attestation.get("blockers"):
            checker_payload["deterministic_verdict"] = "fail"
            unresolved = list(checker_payload.get("unresolved_blockers", []))
            unresolved.extend(
                f"{blocker_prefix}:{blocker}"
                for blocker in strategy_attestation["blockers"]
            )
            checker_payload["unresolved_blockers"] = sorted(set(unresolved))
        if architecture_info is not None:
            normalized_strategy_review = normalize_writer_strategy_review_draft(
                read_data(immutable_candidate),
                checker_payload.get("writer_strategy_review"),
                checker_run_id=str(
                    checker_payload.get("checker_run_id", "")
                ).strip(),
            )
            checker_payload["writer_strategy_review"] = (
                normalized_strategy_review
            )
            strategy_review_attestation = validate_writer_strategy_review(
                read_data(immutable_candidate),
                normalized_strategy_review,
                checker_run_id=str(
                    checker_payload.get("checker_run_id", "")
                ).strip()
                or None,
            )
            checker_payload[
                "writer_strategy_review_runtime_attestation"
            ] = strategy_review_attestation
            if strategy_review_attestation.get("blockers"):
                checker_payload["deterministic_verdict"] = "fail"
                unresolved = list(
                    checker_payload.get("unresolved_blockers", [])
                )
                unresolved.extend(
                    f"writer_strategy_review:{blocker}"
                    for blocker in strategy_review_attestation["blockers"]
                )
                checker_payload["unresolved_blockers"] = sorted(
                    set(unresolved)
                )
    if step_id == RATING_STEP:
        checker_payload.pop("rating_objective_runtime_attestation", None)
        rating_attestation = _rating_objective_runtime_attestation(
            root,
            immutable_candidate,
        )
        checker_payload["rating_objective_runtime_attestation"] = (
            rating_attestation
        )
        if rating_attestation.get("blockers"):
            checker_payload["deterministic_verdict"] = "fail"
            unresolved = list(checker_payload.get("unresolved_blockers", []))
            unresolved.extend(
                f"rating_objective:{blocker}"
                for blocker in rating_attestation["blockers"]
            )
            checker_payload["unresolved_blockers"] = sorted(set(unresolved))
    if step_id in CONTENT_POLICY_STEPS:
        checker_payload.pop("runtime_content_policy_attestation", None)
        content_policy_attestation = _runtime_content_policy_attestation(
            root,
            step_id,
            immutable_candidate,
            checker_payload,
        )
        checker_payload["runtime_content_policy_attestation"] = (
            content_policy_attestation
        )
        if content_policy_attestation.get("blockers"):
            checker_payload["deterministic_verdict"] = "fail"
            unresolved = list(checker_payload.get("unresolved_blockers", []))
            unresolved.extend(
                f"runtime_content_policy:{blocker}"
                for blocker in content_policy_attestation["blockers"]
            )
            checker_payload["unresolved_blockers"] = sorted(set(unresolved))
    evidence_snapshot = snapshot_and_validate_step_evidence(
        root,
        step_id,
        execution_number,
        checker_payload.get("evidence_manifest"),
        candidate_sha256=candidate_hash,
        active_steps=active_steps,
        candidate_path=immutable_candidate,
        current_producer_run_id=str(producer_run_id).strip(),
        final_checker_run_id=(
            str(checker_payload.get("checker_run_id", "")).strip()
            if step_id == "final-quality-check"
            else None
        ),
    )
    checker_payload.pop("evidence_manifest", None)
    reported_candidate_hash = checker_payload.get("candidate_sha256")
    checker_payload["reported_candidate_sha256"] = reported_candidate_hash
    checker_payload["candidate_sha256"] = candidate_hash
    checker_payload["candidate_hash_attested"] = reported_candidate_hash == candidate_hash
    if step_id == "final-quality-check":
        producer_lineage = {
            str(upstream_attempt.get("producer_run_id"))
            for upstream_step in active_steps[: active_steps.index(step_id)]
            for upstream_attempt in load_attempts(root, upstream_step)
            if str(upstream_attempt.get("producer_run_id", "")).strip()
        }
        producer_lineage.update(
            str(previous_attempt.get("producer_run_id"))
            for previous_attempt in attempts
            if str(previous_attempt.get("producer_run_id", "")).strip()
        )
        checker_payload["producer_lineage_run_ids"] = sorted(producer_lineage)
        checker_payload["lineage_independence_attested"] = (
            str(checker_payload.get("checker_run_id", "")).strip()
            not in producer_lineage
        )
    if reported_candidate_hash != candidate_hash:
        unresolved = list(checker_payload.get("unresolved_blockers", []))
        unresolved.append(
            "checker_candidate_hash_missing"
            if reported_candidate_hash is None
            else "checker_candidate_hash_mismatch"
        )
        checker_payload["unresolved_blockers"] = sorted(set(unresolved))
    if evidence_snapshot["blockers"]:
        unresolved = list(checker_payload.get("unresolved_blockers", []))
        unresolved.extend(
            f"evidence:{blocker}" for blocker in evidence_snapshot["blockers"]
        )
        checker_payload["unresolved_blockers"] = sorted(set(unresolved))
    semantic_fitness_attestation = checker_payload.get(
        "semantic_fitness_runtime_attestation"
    )
    if (
        step_id == SEMANTIC_FITNESS_STEP
        and isinstance(semantic_fitness_attestation, dict)
        and semantic_fitness_attestation.get("blockers")
    ):
        unresolved = list(checker_payload.get("unresolved_blockers", []))
        unresolved.extend(
            f"semantic_fitness:{blocker}"
            for blocker in semantic_fitness_attestation["blockers"]
        )
        checker_payload["unresolved_blockers"] = sorted(set(unresolved))
    attempt = {
        "schema_version": 1,
        "step_id": step_id,
        "execution_number": execution_number,
        "recorded_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "producer_run_id": producer_run_id,
        "candidate_ref": immutable_candidate.relative_to(root).as_posix(),
        "candidate_sha256": candidate_hash,
        "upstream_candidate_sha256": evidence_snapshot[
            "upstream_candidate_sha256"
        ],
        "evidence_manifest_ref": evidence_snapshot["evidence_manifest_ref"],
        "evidence_manifest_sha256": evidence_snapshot[
            "evidence_manifest_sha256"
        ],
        "evidence_manifest_content_sha256": evidence_snapshot[
            "evidence_manifest_content_sha256"
        ],
        "checker": checker_payload,
    }
    if series_evidence_recovery is not None:
        receipt_path = _series_final_quality_evidence_recovery_path(root)
        attempt["runtime_evidence_recovery"] = {
            "receipt_ref": receipt_path.relative_to(root).as_posix(),
            "receipt_sha256": series_evidence_recovery["recovery_sha256"],
            "trigger_attempt_sha256": series_evidence_recovery[
                "trigger_attempt_sha256"
            ],
            "superseded_attempt_sha256s": list(
                series_evidence_recovery["superseded_attempt_sha256s"]
            ),
        }
    if identity_attestations is not None:
        attempt["execution_identity_attestations"] = identity_attestations
    if candidate_bundle_artifacts:
        attempt["candidate_bundle_artifacts"] = candidate_bundle_artifacts
        attempt["candidate_bundle_sha256"] = stable_hash(
            candidate_bundle_artifacts
        )
    attempts.append(attempt)
    decision_attempts = [*decision_prior_attempts, attempt]
    decision = decide_step(
        contracts[step_id],
        decision_attempts,
        runtime_context_verified=(step_id == SEMANTIC_FITNESS_STEP),
    )
    decision_payload = {
        "status": decision.status,
        "execution_count": decision.execution_count,
        "may_retry": decision.may_retry,
        "blocker_codes": list(decision.blocker_codes),
    }
    if (
        series_evidence_recovery is not None
        and decision_payload["status"] != "passed"
    ):
        decision_payload = {
            "status": "blocked",
            "execution_count": decision.execution_count,
            "may_retry": False,
            "blocker_codes": sorted(set(
                list(decision.blocker_codes)
                + ["series_final_quality_evidence_recovery_failed"]
            )),
        }
    if (
        step_id == SEMANTIC_OUTPUT_STEP
        and decision.status == "repair_required"
        and _semantic_repair_budget_blocks_new_cycle(root)
    ):
        decision_payload = {
            "status": "blocked",
            "execution_count": decision.execution_count,
            "may_retry": False,
            "blocker_codes": sorted(set(
                list(decision.blocker_codes)
                + ["semantic_repair_budget_exhausted"]
            )),
        }
    attempt["decision"] = decision_payload
    if decision_payload["status"] == "passed":
        term_lock_promotion = _promote_accepted_content_term_lock(
            root,
            step_id,
            immutable_candidate,
            validated_transition=term_lock_runtime_attestation,
        )
        if term_lock_promotion is not None:
            attempt["semantic_term_lock_promotion"] = term_lock_promotion
    terminal_reason: str | None = None
    if (
        step_id == "final-quality-check"
        and decision_payload["status"] == "passed"
    ):
        terminal_reason = "final_quality_passed"
    elif decision_payload["status"] == "blocked":
        terminal_reason = f"step_blocked:{step_id}"
    if terminal_reason:
        attempt["automatic_followups"] = ["build-material-report", "reflect-on-run"]
        attempt["terminal_reason"] = terminal_reason
    attempt["attempt_sha256"] = stable_hash(attempt)
    write_yaml(target_dir / f"attempt-{len(attempts)}.yaml", attempt)
    if step_id == SEMANTIC_OUTPUT_STEP:
        _write_semantic_repair_budget(root)
    write_yaml(target_dir / "status.yaml", attempt["decision"])
    _refresh_run_status(root)
    if terminal_reason:
        _rebuild_automatic_terminal_followups(root, attempt)
    return attempt


def _checker_submission_protocol_blockers(
    contract: dict[str, Any],
    producer_run_id: str,
    checker: Any,
    candidate_sha256: str,
) -> list[str]:
    """Reject incomplete checker envelopes without spending an execution."""

    if contract.get("id") == SEMANTIC_FITNESS_STEP:
        return []
    if not isinstance(checker, dict):
        return ["checker_envelope_object_required"]

    blockers: list[str] = []
    checker_run_id = str(checker.get("checker_run_id", "")).strip()
    if not checker_run_id:
        blockers.append("checker_run_id_missing")
    if not producer_run_id:
        blockers.append("producer_run_id_missing")
    reported_candidate_sha256 = checker.get("candidate_sha256")
    if reported_candidate_sha256 is None:
        blockers.append("candidate_hash_missing")
    elif reported_candidate_sha256 != candidate_sha256:
        blockers.append("checker_candidate_hash_mismatch")

    verifier = contract.get("verifier", {})
    verifier_type = verifier.get("type")
    agent_verdict = checker.get("agent_verdict")
    deterministic_verdict = checker.get("deterministic_verdict")
    if verifier_type in {"agent", "hybrid"}:
        if agent_verdict is None or agent_verdict == "":
            blockers.append("agent_verdict_missing")
        elif agent_verdict not in VERDICTS:
            blockers.append("agent_verdict_invalid")
        if checker_run_id and checker_run_id == producer_run_id:
            blockers.append("checker_not_independent")
        if checker.get("independent") is not True:
            blockers.append("checker_independence_unproven")
    elif agent_verdict is not None and agent_verdict not in VERDICTS:
        blockers.append("agent_verdict_invalid")
    if verifier_type in {"deterministic", "hybrid"}:
        if deterministic_verdict is None or deterministic_verdict == "":
            blockers.append("deterministic_verdict_missing")
        elif deterministic_verdict not in VERDICTS:
            blockers.append("deterministic_verdict_invalid")
    elif (
        deterministic_verdict is not None
        and deterministic_verdict not in VERDICTS
    ):
        blockers.append("deterministic_verdict_invalid")
    if verifier.get("blind_first") is True and checker.get("blind_first") is not True:
        blockers.append("blind_first_review_missing")
    unresolved = checker.get("unresolved_blockers")
    if (
        not isinstance(unresolved, list)
        or any(not isinstance(value, str) for value in unresolved)
    ):
        blockers.append("unresolved_checker_blockers_invalid")
    return sorted(set(blockers))


def bootstrap_standalone_run(run_root: str | Path) -> dict[str, Any]:
    """Close runtime-generated context and routing steps without model work."""

    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    scope = status.get("resolved_context_scope")
    if scope not in {"standalone", "project"}:
        return {
            "status": "not_applicable",
            "completed_steps": [],
            "next_action": next_action(root),
        }

    if scope == "project":
        return {
            "status": "not_applicable",
            "completed_steps": [],
            "reason": "project_business_context_is_model_owned",
            "next_action": next_action(root),
        }

    business_candidate = root / "inputs" / "standalone-context.yaml"

    generated_candidates = (
        (
            "apply-standalone-context",
            business_candidate,
        ),
        ("classify-and-route", root / "route-card.yaml"),
    )
    completed: list[dict[str, Any]] = []
    contracts = load_skill_contracts()
    for step_id, candidate in generated_candidates:
        current_status = read_data(root / "status.yaml")
        if current_status.get("current_step") != step_id:
            raise RuntimeError(
                f"context bootstrap expected {step_id}, got "
                f"{current_status.get('current_step')}"
            )
        contract = contracts.get(step_id, {})
        if contract.get("verifier", {}).get("type") != "deterministic":
            raise RuntimeError(f"context bootstrap contract is not deterministic: {step_id}")
        if not candidate.is_file():
            raise FileNotFoundError(candidate)

        ledger_path = root / "inputs" / "execution-identities.json"
        ledger = read_data(ledger_path)
        ledger, producer = issue_execution_identity(
            ledger,
            "producer",
            label=f"runtime-bootstrap:{step_id}",
        )
        write_json(ledger_path, ledger)
        ledger, checker = issue_execution_identity(
            ledger,
            "checker",
            label=f"runtime-bootstrap:{step_id}",
        )
        write_json(ledger_path, ledger)

        candidate_sha256 = sha256_file(candidate)
        attempt = record_step_attempt(
            root,
            step_id,
            producer["execution_id"],
            candidate,
            {
                "checker_run_id": checker["execution_id"],
                "candidate_sha256": candidate_sha256,
                "deterministic_verdict": "pass",
                "unresolved_blockers": [],
                "runtime_generated": True,
            },
            producer_identity_token=producer["token"],
            checker_identity_token=checker["token"],
        )
        if attempt.get("decision", {}).get("status") != "passed":
            raise RuntimeError(
                f"context bootstrap failed: {step_id}:"
                + ",".join(attempt.get("decision", {}).get("blocker_codes", []))
            )
        completed.append({
            "step_id": step_id,
            "candidate_sha256": candidate_sha256,
            "attempt_sha256": attempt["attempt_sha256"],
        })

    return {
        "status": "pass",
        "completed_steps": completed,
        "next_action": next_action(root),
    }


def _canonical_route_for_existing_run(
    request: dict[str, Any],
    resolution: dict[str, Any],
    context_resolution: dict[str, Any],
    current_route: dict[str, Any],
) -> dict[str, Any]:
    resolved_request = dict(request)
    parser_steps = resolution.get("resolved_tz_parser_steps", [])
    if parser_steps:
        format_by_step = {
            "parse-seomeat-task-report": "task_report_extended",
            "parse-seomeat-general-report": "general_report_compact",
        }
        resolved_request["tz_format"] = [
            format_by_step[step]
            for step in parser_steps
            if step in format_by_step
        ]
    visual_formats = resolution.get("resolved_visual_formats", [])
    if visual_formats and not isinstance(
        current_route.get("visual_branch_decision"), dict
    ):
        resolved_request["visual_formats"] = visual_formats
    canonical_route = build_route_plan(
        resolved_request,
        context_resolution=context_resolution,
    )
    visual_decision = current_route.get("visual_branch_decision")
    if isinstance(visual_decision, dict):
        canonical_route = resolve_deferred_visual_branch(
            canonical_route,
            blueprint_sha256=str(visual_decision.get("blueprint_sha256", "")),
            decision=str(visual_decision.get("decision", "")),
            visual_formats=visual_decision.get("resolved_visual_formats"),
            decision_reason=str(visual_decision.get("decision_reason", "")),
        )
    return canonical_route


def restore_canonical_run_route(run_root: str | Path) -> dict[str, Any]:
    """Restore only a damaged route card whose canonical hash is still trusted."""

    root = Path(run_root).resolve()
    request = read_data(root / "request.yaml")
    resolution = read_data(root / "inputs" / "route-resolution.json")
    context_resolution = read_data(root / "inputs" / "context-resolution.json")
    route_path = root / "route-card.yaml"
    current_route = read_data(route_path)
    status = read_data(root / "status.yaml")
    canonical_route = _canonical_route_for_existing_run(
        request,
        resolution,
        context_resolution,
        current_route,
    )
    canonical_hash = str(canonical_route.get("plan_sha256") or "")
    trusted_hash = str(status.get("route_plan_sha256") or "")
    if not SHA256_RE.fullmatch(canonical_hash) or canonical_hash != trusted_hash:
        raise ValueError(
            "run_route_recovery_trusted_hash_mismatch:"
            f"canonical={canonical_hash};status={trusted_hash}"
        )
    before_sha256 = sha256_file(route_path)
    write_yaml(route_path, canonical_route)
    integrity = verify_run_integrity(root)
    if integrity.get("status") != "pass":
        raise RuntimeError(
            "run_route_recovery_integrity_failed:"
            + ",".join(integrity.get("blockers", []))
        )
    receipt = {
        "schema_version": 1,
        "artifact_type": "run_route_recovery_receipt",
        "status": "pass",
        "route_ref": "route-card.yaml",
        "route_sha256_before": before_sha256,
        "route_sha256_after": sha256_file(route_path),
        "route_plan_sha256": canonical_hash,
        "trusted_status_hash_matched": True,
    }
    receipt["receipt_sha256"] = stable_hash(receipt)
    write_json(root / "inputs" / "run-route-recovery-receipt.json", receipt)
    return receipt


def verify_run_integrity(run_root: str | Path) -> dict[str, Any]:
    root = Path(run_root).resolve()
    contracts = load_skill_contracts()
    blockers: list[str] = []
    checked_attempts = 0
    status_path = root / "status.yaml"
    request_path = root / "request.yaml"
    route_path = root / "route-card.yaml"
    resolution_path = root / "inputs" / "route-resolution.json"
    context_resolution_path = root / "inputs" / "context-resolution.json"
    content_revision_state_path = (
        root / "inputs" / "content-revision-state.json"
    )
    if content_revision_state_path.is_file():
        try:
            content_revision_state = read_data(content_revision_state_path)
        except Exception as exc:
            blockers.append(
                f"content_revision_state_unreadable:{type(exc).__name__}"
            )
        else:
            blockers.extend(
                _validate_content_revision_state(root, content_revision_state)
            )
    semantic_budget_path = root / SEMANTIC_REPAIR_BUDGET_REF
    if semantic_budget_path.is_file():
        try:
            semantic_budget = read_data(semantic_budget_path)
        except Exception as exc:
            blockers.append(
                f"semantic_repair_budget_unreadable:{type(exc).__name__}"
            )
        else:
            expected_semantic_budget = _semantic_repair_budget_projection(root)
            if semantic_budget != expected_semantic_budget:
                blockers.append("semantic_repair_budget_projection_mismatch")
    identity_ledger_path = root / "inputs" / "execution-identities.json"
    identity_ledger: dict[str, Any] | None = None
    if identity_ledger_path.is_file():
        try:
            loaded_identity_ledger = read_data(identity_ledger_path)
        except Exception as exc:
            blockers.append(
                f"execution_identity_ledger_unreadable:{type(exc).__name__}"
            )
        else:
            identity_blockers = validate_execution_identity_ledger(
                loaded_identity_ledger
            )
            blockers.extend(identity_blockers)
            if not identity_blockers:
                identity_ledger = loaded_identity_ledger
                if identity_ledger.get("material_id") != root.name:
                    blockers.append("execution_identity_material_id_mismatch")
    if not status_path.is_file():
        blockers.append("run_status_missing")
        status: dict[str, Any] = {}
    else:
        status = read_data(status_path)
    resolution: dict[str, Any] = {}
    if not resolution_path.is_file():
        blockers.append("run_route_resolution_missing")
    else:
        resolution = read_data(resolution_path)
        claimed_resolution_hash = resolution.get("resolution_sha256")
        unhashed_resolution = dict(resolution)
        unhashed_resolution.pop("resolution_sha256", None)
        if claimed_resolution_hash != stable_hash(unhashed_resolution):
            blockers.append("run_route_resolution_hash_mismatch")
        if status.get("route_resolution_sha256") != claimed_resolution_hash:
            blockers.append("run_status_route_resolution_hash_mismatch")
    context_resolution: dict[str, Any] = {}
    if not context_resolution_path.is_file():
        blockers.append("run_context_resolution_missing")
    else:
        context_resolution = read_data(context_resolution_path)
        if not isinstance(context_resolution, dict):
            blockers.append("run_context_resolution_object_required")
            context_resolution = {}
        claimed_context_resolution_hash = context_resolution.get(
            "resolution_sha256"
        )
        unhashed_context_resolution = dict(context_resolution)
        unhashed_context_resolution.pop("resolution_sha256", None)
        if claimed_context_resolution_hash != stable_hash(
            unhashed_context_resolution
        ):
            blockers.append("run_context_resolution_hash_mismatch")
        if context_resolution.get("artifact_type") != "context_resolution":
            blockers.append("run_context_resolution_artifact_type_invalid")
        if (
            resolution.get("context_resolution_sha256")
            != claimed_context_resolution_hash
        ):
            blockers.append("run_route_context_resolution_hash_mismatch")
        if (
            status.get("context_resolution_sha256")
            != claimed_context_resolution_hash
        ):
            blockers.append("run_status_context_resolution_hash_mismatch")
    if not request_path.is_file():
        blockers.append("run_request_missing")
        request: dict[str, Any] = {}
    else:
        request = read_data(request_path)
        if status.get("request_sha256") != stable_hash(request):
            blockers.append("run_request_hash_mismatch")
    if not route_path.is_file():
        blockers.append("run_route_missing")
        route: dict[str, Any] = {}
    else:
        route = read_data(route_path)
        claimed_plan_hash = route.get("plan_sha256")
        unhashed_route = dict(route)
        unhashed_route.pop("plan_sha256", None)
        if claimed_plan_hash != stable_hash(unhashed_route):
            blockers.append("run_route_plan_hash_mismatch")
        if status.get("route_plan_sha256") != claimed_plan_hash:
            blockers.append("run_status_route_hash_mismatch")
        if status.get("family") != route.get("family"):
            blockers.append("run_status_family_mismatch")
        if status.get("mode") != route.get("mode"):
            blockers.append("run_status_mode_mismatch")
        if request:
            try:
                canonical_route = _canonical_route_for_existing_run(
                    request,
                    resolution,
                    context_resolution,
                    route,
                )
                if (
                    route.get("route_planner_version") is not None
                    and route != canonical_route
                ):
                    blockers.append("run_route_not_canonical_for_request")
            except Exception as exc:
                blockers.append(
                    f"run_route_canonical_rebuild_failed:{type(exc).__name__}:{exc}"
                )
    active_steps = [
        step.get("id")
        for step in route.get("steps", [])
        if step.get("status") not in {"not_applicable", "deferred"}
    ]
    if any(not step for step in active_steps) or len(active_steps) != len(set(active_steps)):
        blockers.append("run_route_active_steps_invalid")
    current_step = status.get("current_step")
    if current_step is not None and current_step not in active_steps:
        blockers.append("run_status_current_step_invalid")
    if status.get("material_id") != root.name:
        blockers.append("run_status_material_id_mismatch")
    if request and route:
        expected_mode = request.get("mode") or "standard"
        if request.get("family") != route.get("family"):
            blockers.append("run_request_route_family_mismatch")
        expected_operation, _ = _resolved_operation(request)
        if expected_operation != route.get("operation"):
            blockers.append("run_request_route_operation_mismatch")
        if expected_mode != route.get("mode"):
            blockers.append("run_request_route_mode_mismatch")
        series_meta = route.get("series_redundancy")
        series_scoped = request.get("series_member") is True or request.get("operation") == "series"
        if series_scoped:
            if not isinstance(series_meta, dict):
                blockers.append("run_series_redundancy_metadata_missing")
            else:
                if resolution.get("series_redundancy") != series_meta:
                    blockers.append("run_route_resolution_series_metadata_mismatch")
                if status.get("series_redundancy") != series_meta:
                    blockers.append("run_status_series_metadata_mismatch")
                if series_meta.get("role") == "member":
                    if series_meta.get("local_report_count") != 0:
                        blockers.append("run_series_member_local_report_count_not_zero")
                    if series_meta.get("shared_report_count") != 2:
                        blockers.append("run_series_member_shared_report_count_not_two")
                elif series_meta.get("role") == "coordinator":
                    if series_meta.get("actual_report_count") != 2:
                        blockers.append("run_series_coordinator_report_count_not_two")
                else:
                    blockers.append("run_series_redundancy_role_invalid")
                gate_steps = {
                    step.get("id"): step
                    for step in route.get("steps", [])
                    if step.get("id") in {"build-content-blueprint", "final-quality-check"}
                }
                if set(gate_steps) != {"build-content-blueprint", "final-quality-check"}:
                    blockers.append("run_series_gate_step_inventory_incomplete")
                elif any(
                    step.get("local_redundancy_gate_suppressed") is not True
                    or step.get("dedicated_subagent_required") is not False
                    for step in gate_steps.values()
                ):
                    blockers.append("run_series_local_redundancy_gate_not_suppressed")
        elif series_meta is not None:
            blockers.append("run_non_series_has_series_redundancy_metadata")
        if route.get("context_resolution") != context_resolution:
            blockers.append("run_route_context_resolution_mismatch")
        if (
            route.get("requested_context_scope")
            != context_resolution.get("requested_scope")
        ):
            blockers.append("run_route_requested_context_scope_mismatch")
        if (
            route.get("resolved_context_scope")
            != context_resolution.get("resolved_scope")
        ):
            blockers.append("run_route_resolved_context_scope_mismatch")
        if context_resolution.get("route_status") != "ready":
            blockers.append("run_bound_to_non_ready_context")
    source_manifest_path = root / "inputs" / "source-input-manifest.json"
    source_manifest: dict[str, Any] = {}
    if not source_manifest_path.is_file():
        blockers.append("source_input_manifest_missing")
    else:
        source_manifest = read_data(source_manifest_path)
        if not isinstance(source_manifest, dict):
            blockers.append("source_input_manifest_object_required")
            source_manifest = {}
        claimed_source_hash = source_manifest.get("manifest_sha256")
        unhashed_source_manifest = dict(source_manifest)
        unhashed_source_manifest.pop("manifest_sha256", None)
        if claimed_source_hash != stable_hash(unhashed_source_manifest):
            blockers.append("source_input_manifest_hash_mismatch")
        if status.get("source_input_manifest_sha256") != claimed_source_hash:
            blockers.append("run_status_source_input_manifest_hash_mismatch")
        if source_manifest.get("artifact_type") != "source_input_manifest":
            blockers.append("source_input_manifest_artifact_type_invalid")
        entries = source_manifest.get("entries")
        if not isinstance(entries, list):
            blockers.append("source_input_manifest_entries_invalid")
            entries = []
        unresolved_entries = 0
        for index, entry in enumerate(entries, start=1):
            if not isinstance(entry, dict):
                blockers.append(f"source_input_manifest_entry_invalid:{index}")
                unresolved_entries += 1
                continue
            if entry.get("snapshot_status") != "snapshotted":
                blockers.append(f"source_input_snapshot_unresolved:{index}")
                unresolved_entries += 1
                continue
            snapshot_ref = str(entry.get("snapshot_ref", ""))
            snapshot_path = (root / snapshot_ref).resolve()
            if root not in snapshot_path.parents or not snapshot_path.is_file():
                blockers.append(f"source_input_snapshot_missing:{index}")
                continue
            if snapshot_path.stat().st_size != entry.get("byte_size"):
                blockers.append(f"source_input_snapshot_size_mismatch:{index}")
            if sha256_file(snapshot_path) != entry.get("sha256"):
                blockers.append(f"source_input_snapshot_hash_mismatch:{index}")
        if source_manifest.get("unresolved_count") != unresolved_entries:
            blockers.append("source_input_manifest_unresolved_count_mismatch")
    context_binding_path = root / "inputs" / "context-binding.json"
    context_binding: dict[str, Any] = {}
    if not context_binding_path.is_file():
        blockers.append("context_binding_missing")
    else:
        context_binding = read_data(context_binding_path)
        if not isinstance(context_binding, dict):
            blockers.append("context_binding_object_required")
            context_binding = {}
        claimed_context_binding_hash = context_binding.get("binding_sha256")
        unhashed_context_binding = dict(context_binding)
        unhashed_context_binding.pop("binding_sha256", None)
        if claimed_context_binding_hash != stable_hash(unhashed_context_binding):
            blockers.append("context_binding_hash_mismatch")
        if context_binding.get("artifact_type") != "run_context_binding":
            blockers.append("context_binding_artifact_type_invalid")
        if status.get("context_binding_sha256") != claimed_context_binding_hash:
            blockers.append("run_status_context_binding_hash_mismatch")
        if (
            context_binding.get("context_resolution_sha256")
            != context_resolution.get("resolution_sha256")
        ):
            blockers.append("context_binding_resolution_hash_mismatch")
        if (
            context_binding.get("source_input_manifest_sha256")
            != source_manifest.get("manifest_sha256")
        ):
            blockers.append("context_binding_source_manifest_hash_mismatch")
        if (
            context_binding.get("requested_scope")
            != context_resolution.get("requested_scope")
        ):
            blockers.append("context_binding_requested_scope_mismatch")
        if (
            context_binding.get("resolved_scope")
            != context_resolution.get("resolved_scope")
        ):
            blockers.append("context_binding_resolved_scope_mismatch")
        if (
            status.get("requested_context_scope")
            != context_binding.get("requested_scope")
        ):
            blockers.append("run_status_requested_context_scope_mismatch")
        if (
            status.get("resolved_context_scope")
            != context_binding.get("resolved_scope")
        ):
            blockers.append("run_status_resolved_context_scope_mismatch")
        snapshot_ref = str(context_binding.get("context_snapshot_ref", ""))
        context_snapshot_path = (root / snapshot_ref).resolve()
        if (
            root not in context_snapshot_path.parents
            or not context_snapshot_path.is_file()
        ):
            blockers.append("context_snapshot_missing")
        elif (
            sha256_file(context_snapshot_path)
            != context_binding.get("context_snapshot_sha256")
        ):
            blockers.append("context_snapshot_hash_mismatch")

    resolved_scope = context_resolution.get("resolved_scope")
    project_binding_path = root / "inputs" / "project-pack-binding.json"
    if resolved_scope == "project":
        if not project_binding_path.is_file():
            blockers.append("project_pack_binding_missing")
        else:
            binding = read_data(project_binding_path)
            claimed_binding_hash = binding.get("binding_sha256")
            unhashed_binding = dict(binding)
            unhashed_binding.pop("binding_sha256", None)
            if claimed_binding_hash != stable_hash(unhashed_binding):
                blockers.append("project_pack_binding_hash_mismatch")
            if (
                context_binding.get("project_pack_binding_sha256")
                != claimed_binding_hash
            ):
                blockers.append("context_binding_project_binding_hash_mismatch")
            if (
                status.get("project_pack_sha256")
                != binding.get("project_pack_sha256")
            ):
                blockers.append("run_status_project_pack_binding_mismatch")
            snapshot_ref = str(binding.get("manifest_snapshot_ref", ""))
            snapshot_path = (root / snapshot_ref).resolve()
            if root not in snapshot_path.parents or not snapshot_path.is_file():
                blockers.append("project_pack_manifest_snapshot_missing")
            else:
                if (
                    sha256_file(snapshot_path)
                    != binding.get("manifest_snapshot_sha256")
                ):
                    blockers.append("project_pack_manifest_snapshot_hash_mismatch")
                snapshot = read_data(snapshot_path)
                if snapshot.get("pack_sha256") != binding.get(
                    "project_pack_sha256"
                ):
                    blockers.append("project_pack_binding_pack_hash_mismatch")
                if context_binding.get("context_snapshot_ref") != snapshot_ref:
                    blockers.append("context_binding_project_snapshot_ref_mismatch")
                if (
                    context_binding.get("context_snapshot_sha256")
                    != binding.get("manifest_snapshot_sha256")
                ):
                    blockers.append("context_binding_project_snapshot_hash_mismatch")
                style_fields = (
                    "style_policy_snapshot_ref",
                    "style_policy_snapshot_sha256",
                    "style_instruction_pack_ref",
                    "style_instruction_pack_sha256",
                    "compiled_style_sha256",
                )
                for field in style_fields:
                    if context_binding.get(field) != binding.get(field):
                        blockers.append(f"context_binding_{field}_mismatch")
                business_fields = (
                    "business_generation_context_ref",
                    "business_generation_context_sha256",
                    "business_generation_content_sha256",
                )
                for field in business_fields:
                    if context_binding.get(field) != binding.get(field):
                        blockers.append(f"context_binding_{field}_mismatch")
                business_ref = str(
                    binding.get("business_generation_context_ref", "")
                )
                business_path = (root / business_ref).resolve()
                if root not in business_path.parents or not business_path.is_file():
                    blockers.append("business_generation_context_missing")
                else:
                    if sha256_file(business_path) != binding.get(
                        "business_generation_context_sha256"
                    ):
                        blockers.append("business_generation_context_file_hash_mismatch")
                    try:
                        business_context = read_data(business_path)
                    except Exception as exc:
                        blockers.append(
                            "business_generation_context_unreadable:"
                            + type(exc).__name__
                        )
                    else:
                        claimed_business_hash = business_context.get("context_sha256")
                        unhashed_business = dict(business_context)
                        unhashed_business.pop("context_sha256", None)
                        if claimed_business_hash != stable_hash(unhashed_business):
                            blockers.append("business_generation_context_hash_mismatch")
                        if claimed_business_hash != binding.get(
                            "business_generation_content_sha256"
                        ):
                            blockers.append("business_generation_context_binding_mismatch")
                        values = business_context.get("values")
                        included = business_context.get("included_fields")
                        statuses = business_context.get("field_statuses")
                        if not isinstance(values, dict) or not isinstance(
                            included, list
                        ) or set(values) != set(included):
                            blockers.append("business_generation_context_projection_invalid")
                        elif not isinstance(statuses, dict) or any(
                            statuses.get(field) != "filled" for field in values
                        ):
                            blockers.append("business_generation_context_status_invalid")
                knowledge_fields = (
                    "knowledge_retrieval_context_ref",
                    "knowledge_retrieval_context_sha256",
                    "knowledge_index_sha256",
                    "knowledge_context_sha256",
                )
                for field in knowledge_fields:
                    if context_binding.get(field) != binding.get(field):
                        blockers.append(f"context_binding_{field}_mismatch")
                knowledge_ref = str(
                    binding.get("knowledge_retrieval_context_ref", "")
                )
                knowledge_path = (root / knowledge_ref).resolve()
                if root not in knowledge_path.parents or not knowledge_path.is_file():
                    blockers.append("knowledge_retrieval_context_missing")
                else:
                    actual_knowledge_sha = sha256_file(knowledge_path)
                    if actual_knowledge_sha != binding.get(
                        "knowledge_retrieval_context_sha256"
                    ):
                        blockers.append(
                            "knowledge_retrieval_context_file_hash_mismatch"
                        )
                    try:
                        knowledge_context = read_data(knowledge_path)
                    except Exception as exc:
                        blockers.append(
                            "knowledge_retrieval_context_unreadable:"
                            + type(exc).__name__
                        )
                    else:
                        knowledge_blockers = validate_knowledge_retrieval_context(
                            knowledge_context
                        )
                        blockers.extend(
                            f"knowledge_context:{item}"
                            for item in knowledge_blockers
                        )
                        if knowledge_context.get("index_sha256") != binding.get(
                            "knowledge_index_sha256"
                        ):
                            blockers.append("knowledge_index_binding_mismatch")
                        if knowledge_context.get("context_sha256") != binding.get(
                            "knowledge_context_sha256"
                        ):
                            blockers.append("knowledge_context_hash_binding_mismatch")
                        if knowledge_context.get(
                            "project_pack_sha256"
                        ) != binding.get("project_pack_sha256"):
                            blockers.append("knowledge_project_pack_binding_mismatch")
                        knowledge_index_file_hash = next(
                            (
                                item.get("sha256")
                                for item in snapshot.get("files", [])
                                if isinstance(item, dict)
                                and item.get("path") == "knowledge/index.json"
                            ),
                            None,
                        )
                        if knowledge_index_file_hash is None:
                            blockers.append("knowledge_index_manifest_entry_missing")
                        knowledge_index_ref = str(
                            binding.get("knowledge_index_snapshot_ref", "")
                        )
                        knowledge_index_path = (root / knowledge_index_ref).resolve()
                        if (
                            root not in knowledge_index_path.parents
                            or not knowledge_index_path.is_file()
                        ):
                            blockers.append("knowledge_index_snapshot_missing")
                        else:
                            actual_index_file_sha = sha256_file(
                                knowledge_index_path
                            )
                            if actual_index_file_sha != binding.get(
                                "knowledge_index_snapshot_sha256"
                            ):
                                blockers.append(
                                    "knowledge_index_snapshot_hash_mismatch"
                                )
                            if actual_index_file_sha != knowledge_index_file_hash:
                                blockers.append(
                                    "knowledge_index_manifest_hash_mismatch"
                                )
                            try:
                                knowledge_index = read_data(knowledge_index_path)
                            except Exception as exc:
                                blockers.append(
                                    "knowledge_index_snapshot_unreadable:"
                                    + type(exc).__name__
                                )
                            else:
                                blockers.extend(
                                    f"knowledge_index:{item}"
                                    for item in validate_knowledge_index(
                                        knowledge_index
                                    )
                                )
                                if knowledge_index.get(
                                    "index_sha256"
                                ) != binding.get("knowledge_index_sha256"):
                                    blockers.append(
                                        "knowledge_index_internal_hash_mismatch"
                                    )
                if (
                    status.get("style_policy_snapshot_sha256")
                    != binding.get("style_policy_snapshot_sha256")
                ):
                    blockers.append("run_status_style_policy_hash_mismatch")
                if (
                    status.get("style_instruction_pack_sha256")
                    != binding.get("style_instruction_pack_sha256")
                ):
                    blockers.append("run_status_style_instruction_pack_hash_mismatch")
                if (
                    status.get("compiled_style_sha256")
                    != binding.get("compiled_style_sha256")
                ):
                    blockers.append("run_status_compiled_style_hash_mismatch")
                if (
                    status.get("editorial_intents_snapshot_sha256")
                    != binding.get("editorial_intents_snapshot_sha256")
                ):
                    blockers.append("run_status_editorial_intents_snapshot_hash_mismatch")

                editorial_ref = str(binding.get("editorial_intents_snapshot_ref", ""))
                editorial_path = (root / editorial_ref).resolve()
                if root not in editorial_path.parents or not editorial_path.is_file():
                    blockers.append("editorial_intents_snapshot_missing")
                elif sha256_file(editorial_path) != binding.get("editorial_intents_snapshot_sha256"):
                    blockers.append("editorial_intents_snapshot_hash_mismatch")
                else:
                    try:
                        editorial_snapshot = read_data(editorial_path)
                    except Exception as exc:
                        blockers.append("editorial_intents_snapshot_unreadable:" + type(exc).__name__)
                    else:
                        if not isinstance(editorial_snapshot, dict):
                            blockers.append("editorial_intents_snapshot_object_required")
                        elif editorial_snapshot.get("blocking_policy") != "facts_safety_or_impossibility_only":
                            blockers.append("editorial_intents_snapshot_blocking_policy_invalid")

                style_ref = str(binding.get("style_policy_snapshot_ref", ""))
                style_path = (root / style_ref).resolve()
                style_profile: dict[str, Any] = {}
                if root not in style_path.parents or not style_path.is_file():
                    blockers.append("style_policy_snapshot_missing")
                else:
                    actual_style_sha256 = sha256_file(style_path)
                    if actual_style_sha256 != binding.get(
                        "style_policy_snapshot_sha256"
                    ):
                        blockers.append("style_policy_snapshot_hash_mismatch")
                    style_inventory_hash = next(
                        (
                            item.get("sha256")
                            for item in snapshot.get("files", [])
                            if isinstance(item, dict)
                            and item.get("path") == "profiles/style/default.yaml"
                        ),
                        None,
                    )
                    if style_inventory_hash != actual_style_sha256:
                        blockers.append("style_policy_project_manifest_hash_mismatch")
                    try:
                        loaded_style = read_data(style_path)
                    except Exception as exc:
                        blockers.append(
                            f"style_policy_snapshot_unreadable:{type(exc).__name__}"
                        )
                    else:
                        if not isinstance(loaded_style, dict):
                            blockers.append("style_policy_snapshot_object_required")
                        else:
                            style_profile = loaded_style
                            blockers.extend(
                                f"style_policy:{value}"
                                for value in validate_style_policy(style_profile)
                            )

                instructions_ref = str(
                    binding.get("style_instruction_pack_ref", "")
                )
                instructions_path = (root / instructions_ref).resolve()
                if (
                    root not in instructions_path.parents
                    or not instructions_path.is_file()
                ):
                    blockers.append("style_instruction_pack_missing")
                else:
                    actual_instruction_sha256 = sha256_file(instructions_path)
                    if actual_instruction_sha256 != binding.get(
                        "style_instruction_pack_sha256"
                    ):
                        blockers.append("style_instruction_pack_file_hash_mismatch")
                    try:
                        instruction_pack = read_data(instructions_path)
                    except Exception as exc:
                        instruction_pack = {}
                        blockers.append(
                            f"style_instruction_pack_unreadable:{type(exc).__name__}"
                        )
                    if isinstance(instruction_pack, dict):
                        if instruction_pack.get("compiled_sha256") != binding.get(
                            "compiled_style_sha256"
                        ):
                            blockers.append("style_instruction_pack_compiled_hash_mismatch")
                        manifest_inventory = {
                            str(item.get("path")): str(item.get("sha256"))
                            for item in snapshot.get("files", [])
                            if isinstance(item, dict)
                        }
                        for source in instruction_pack.get(
                            "source_bindings", []
                        ):
                            if not isinstance(source, dict):
                                blockers.append(
                                    "style_instruction_source_binding_invalid"
                                )
                                continue
                            if manifest_inventory.get(
                                str(source.get("source_ref"))
                            ) != source.get("content_sha256"):
                                blockers.append(
                                    "style_instruction_source_manifest_mismatch:"
                                    + str(source.get("source_id", "unknown"))
                                )
                        if style_profile:
                            blockers.extend(
                                validate_compiled_style_instruction_pack(
                                    instruction_pack,
                                    style_profile,
                                    request,
                                )
                            )
                    else:
                        blockers.append("style_instruction_pack_object_required")
        if status.get("project_pack_sha256") != context_resolution.get(
            "project_pack_sha256"
        ):
            blockers.append("run_status_context_project_pack_hash_mismatch")
    elif resolved_scope == "standalone":
        if project_binding_path.exists():
            blockers.append("standalone_run_contains_project_pack_binding")
        if status.get("project_pack_sha256") is not None:
            blockers.append("standalone_run_claims_project_pack")
        if context_binding.get("project_pack_binding_sha256") is not None:
            blockers.append("standalone_context_claims_project_binding")
        for field in (
            "style_policy_snapshot_ref",
            "style_policy_snapshot_sha256",
            "style_instruction_pack_ref",
            "style_instruction_pack_sha256",
            "compiled_style_sha256",
            "business_generation_context_ref",
            "business_generation_context_sha256",
            "business_generation_content_sha256",
            "knowledge_retrieval_context_ref",
            "knowledge_retrieval_context_sha256",
            "knowledge_index_sha256",
            "knowledge_context_sha256",
        ):
            if context_binding.get(field) is not None:
                blockers.append(f"standalone_context_claims_{field}")
        standalone_ref = "inputs/standalone-context.yaml"
        if context_binding.get("context_snapshot_ref") != standalone_ref:
            blockers.append("standalone_context_snapshot_ref_invalid")
        standalone_path = root / standalone_ref
        if not standalone_path.is_file():
            blockers.append("standalone_context_missing")
        else:
            capsule = read_data(standalone_path)
            claimed_capsule_hash = capsule.get("capsule_sha256")
            unhashed_capsule = dict(capsule)
            unhashed_capsule.pop("capsule_sha256", None)
            if claimed_capsule_hash != stable_hash(unhashed_capsule):
                blockers.append("standalone_context_capsule_hash_mismatch")
            if capsule.get("resolved_scope") != "standalone":
                blockers.append("standalone_context_scope_invalid")
            if (
                capsule.get("source_input_manifest_sha256")
                != source_manifest.get("manifest_sha256")
            ):
                blockers.append("standalone_context_source_manifest_hash_mismatch")
    else:
        blockers.append("run_context_scope_unresolved")
    attempt_paths = sorted((root / "steps").glob("*/attempt-*.yaml"))
    attempt_paths_by_step: dict[str, list[Path]] = {}
    attempts_by_path: dict[Path, dict[str, Any]] = {}
    for attempt_path in attempt_paths:
        directory_step = attempt_path.parent.name
        attempt_paths_by_step.setdefault(directory_step, []).append(attempt_path)
        attempts_by_path[attempt_path] = read_data(attempt_path)

    upstream_bindings_by_step: dict[str, dict[str, str]] = {}
    latest_candidate_by_step: dict[str, str] = {}
    for active_step in active_steps:
        upstream_bindings_by_step[active_step] = dict(latest_candidate_by_step)
        paths = attempt_paths_by_step.get(active_step, [])
        if not paths:
            continue
        candidate_hash = attempts_by_path[paths[-1]].get("candidate_sha256")
        if isinstance(candidate_hash, str) and SHA256_RE.fullmatch(candidate_hash):
            latest_candidate_by_step[active_step] = candidate_hash

    for attempt_path in attempt_paths:
        checked_attempts += 1
        directory_step = attempt_path.parent.name
        attempt = attempts_by_path[attempt_path]
        if attempt.get("step_id") != directory_step:
            blockers.append(f"attempt_step_binding_mismatch:{attempt_path.relative_to(root).as_posix()}")
        claimed_attempt_hash = attempt.get("attempt_sha256")
        unhashed = dict(attempt)
        unhashed.pop("attempt_sha256", None)
        if claimed_attempt_hash != stable_hash(unhashed):
            blockers.append(f"attempt_hash_mismatch:{attempt_path.relative_to(root).as_posix()}")
        candidate_ref = str(attempt.get("candidate_ref", ""))
        try:
            candidate_path = _safe_relative_file(
                root,
                candidate_ref,
                role="candidate_snapshot",
            )
        except ValueError as exc:
            blockers.append(f"candidate_snapshot_missing:{candidate_ref}")
            blockers.append(str(exc))
            continue
        actual_hash = sha256_file(candidate_path)
        expected_hash = attempt.get("candidate_sha256")
        if actual_hash != expected_hash:
            blockers.append(f"candidate_snapshot_hash_mismatch:{candidate_ref}")
        try:
            candidate_payload = read_artifact(candidate_path)
        except Exception as exc:
            candidate_payload = None
            blockers.append(
                f"candidate_snapshot_unreadable:{candidate_ref}:{type(exc).__name__}"
            )
        if directory_step == "normalize-seo-tz-contract" and not (
            isinstance(candidate_payload, dict)
            and candidate_payload.get("artifact_type") == NORMALIZED_INTAKE
            and candidate_payload.get("schema_version") == 2
        ):
            blockers.append(
                f"normalize_candidate_contract_v2_required:{candidate_ref}"
            )
        if directory_step == "create-svg-or-chart":
            if candidate_path.suffix.casefold() == ".svg":
                blockers.extend(
                    "create_svg_candidate_invalid:"
                    f"{blocker}:{candidate_ref}"
                    for blocker in validate_svg(candidate_path)
                )
            else:
                blockers.extend(
                    "create_svg_candidate_manifest_invalid:"
                    f"{blocker}:{candidate_ref}"
                    for blocker in _visual_asset_manifest_blockers(
                        candidate_path,
                        verify_asset_files=False,
                    )
                )
        blockers.extend(
            _bundle_integrity_blockers(
                root,
                attempt,
                candidate_path,
                candidate_payload,
            )
        )
        checker = attempt.get("checker", {})
        identity_attestations = attempt.get("execution_identity_attestations")
        if directory_step == SEMANTIC_FITNESS_STEP and identity_ledger is None:
            blockers.append(
                f"semantic_fitness_execution_identity_ledger_missing:{candidate_ref}"
            )
        if identity_ledger is not None:
            if not isinstance(identity_attestations, dict):
                blockers.append(
                    f"execution_identity_attestations_missing:{candidate_ref}"
                )
            else:
                attested_ledger_sha256 = identity_attestations.get(
                    "ledger_sha256"
                )
                identity_ledger_snapshot = execution_identity_ledger_snapshot(
                    identity_ledger,
                    attested_ledger_sha256,
                )
                if identity_ledger_snapshot is None:
                    blockers.append(
                        "execution_identity_ledger_binding_mismatch:"
                        f"{candidate_ref}"
                    )
                by_id = {
                    item.get("execution_id"): item
                    for item in (
                        identity_ledger_snapshot.get("identities", [])
                        if isinstance(identity_ledger_snapshot, dict)
                        else []
                    )
                    if isinstance(item, dict)
                }
                identity_roles = [
                    ("producer", str(attempt.get("producer_run_id", "")))
                ]
                semantic_gate_required = (
                    directory_step == SEMANTIC_FITNESS_STEP
                    and isinstance(checker, dict)
                    and checker.get("semantic_fitness_review", {})
                    .get("independent_review_gate", {})
                    .get("independent_review_required")
                    is True
                )
                if directory_step != SEMANTIC_FITNESS_STEP or semantic_gate_required:
                    identity_roles.append(
                        ("checker", str(checker.get("checker_run_id", "")))
                    )
                expected_identity_keys = {
                    "ledger_sha256",
                    *(role for role, _ in identity_roles),
                }
                if set(identity_attestations) != expected_identity_keys:
                    blockers.append(
                        "execution_identity_attestation_roles_mismatch:"
                        f"{candidate_ref}"
                    )
                for role, expected_id in identity_roles:
                    attestation = identity_attestations.get(role)
                    identity = by_id.get(expected_id)
                    if not isinstance(attestation, dict):
                        blockers.append(
                            f"execution_identity_{role}_attestation_missing:{candidate_ref}"
                        )
                        continue
                    claimed_hash = attestation.get("attestation_sha256")
                    unhashed_attestation = dict(attestation)
                    unhashed_attestation.pop("attestation_sha256", None)
                    if claimed_hash != stable_hash(unhashed_attestation):
                        blockers.append(
                            f"execution_identity_{role}_attestation_hash_mismatch:{candidate_ref}"
                        )
                    if (
                        attestation.get("status") != "pass"
                        or attestation.get("blockers") != []
                        or attestation.get("execution_id") != expected_id
                        or attestation.get("role") != role
                        or attestation.get("ledger_sha256")
                        != attested_ledger_sha256
                    ):
                        blockers.append(
                            f"execution_identity_{role}_attestation_invalid:{candidate_ref}"
                        )
                    if (
                        not isinstance(identity, dict)
                        or identity.get("role") != role
                        or identity.get("revoked") is True
                    ):
                        blockers.append(
                            f"execution_identity_{role}_not_current:{candidate_ref}"
                        )
                    elif attestation.get("identity_record_sha256") != stable_hash(
                        identity
                    ):
                        blockers.append(
                            f"execution_identity_{role}_record_mismatch:{candidate_ref}"
                        )
                if (
                    any(role == "checker" for role, _ in identity_roles)
                    and str(attempt.get("producer_run_id", ""))
                    == str(checker.get("checker_run_id", ""))
                ):
                    blockers.append(
                        f"execution_identity_not_independent:{candidate_ref}"
                    )
        elif identity_attestations is not None:
            blockers.append(
                f"execution_identity_attestation_without_ledger:{candidate_ref}"
            )
        if checker.get("candidate_sha256") != expected_hash:
            blockers.append(f"checker_candidate_binding_mismatch:{candidate_ref}")
        if directory_step == SEMANTIC_FITNESS_STEP:
            expected_attestation = _semantic_fitness_runtime_attestation(
                root,
                active_steps,
                str(attempt.get("producer_run_id", "")),
                candidate_path,
                checker.get("checker_run_id"),
                checker.get("semantic_fitness_review"),
            )
            if (
                checker.get("semantic_fitness_runtime_attestation")
                != expected_attestation
            ):
                blockers.append(
                    "semantic_fitness_runtime_attestation_recalculation_mismatch"
                )
        if directory_step == SEMANTIC_ARCHITECTURE_STEP:
            expected_design_attestation = _semantic_design_runtime_attestation(
                root,
                active_steps,
                candidate_path,
                verify_recorded_fitness=False,
            )
            if (
                checker.get("semantic_design_runtime_attestation")
                != expected_design_attestation
            ):
                blockers.append(
                    "semantic_design_runtime_attestation_recalculation_mismatch"
                )
            if checker.get(
                "writer_ready_semantic_pack_runtime_attestation"
            ) is not None:
                blockers.append(
                    "semantic_architecture_writer_ready_attestation_unexpected"
                )
        if directory_step == SEMANTIC_STRATEGY_STEP:
            try:
                architecture_info = _latest_passed_candidate_info(
                    root,
                    (SEMANTIC_ARCHITECTURE_STEP,),
                )
            except (OSError, ValueError) as exc:
                architecture_info = None
                blockers.append(
                    "semantic_strategy_architecture_binding_unreadable:"
                    f"{type(exc).__name__}"
                )
            if architecture_info is None:
                expected_strategy_attestation = (
                    _semantic_design_runtime_attestation(
                        root,
                        active_steps,
                        candidate_path,
                        verify_recorded_fitness=False,
                    )
                )
                if (
                    checker.get("semantic_design_runtime_attestation")
                    != expected_strategy_attestation
                ):
                    blockers.append(
                        "semantic_strategy_legacy_attestation_"
                        "recalculation_mismatch"
                    )
                if checker.get(
                    "writer_ready_semantic_pack_runtime_attestation"
                ) is not None:
                    blockers.append(
                        "semantic_strategy_writer_ready_attestation_unexpected"
                    )
            else:
                expected_strategy_attestation = (
                    _writer_ready_semantic_pack_runtime_attestation(
                        root,
                        active_steps,
                        candidate_path,
                    )
                )
                recorded_strategy_attestation = checker.get(
                    "writer_ready_semantic_pack_runtime_attestation"
                )
                legacy_strategy_attestation_valid = bool(
                    route.get("route_planner_version") is None
                    and isinstance(recorded_strategy_attestation, dict)
                    and recorded_strategy_attestation.get("status") == "pass"
                    and recorded_strategy_attestation.get("candidate_sha256")
                    == expected_hash
                    and recorded_strategy_attestation.get("attestation_sha256")
                    == stable_hash({
                        key: value
                        for key, value in recorded_strategy_attestation.items()
                        if key != "attestation_sha256"
                    })
                )
                if (
                    recorded_strategy_attestation != expected_strategy_attestation
                    and not legacy_strategy_attestation_valid
                ):
                    blockers.append(
                        "writer_ready_semantic_pack_runtime_attestation_"
                        "recalculation_mismatch"
                    )
                if checker.get("semantic_design_runtime_attestation") is not None:
                    blockers.append(
                        "semantic_strategy_design_attestation_unexpected"
                    )
        if directory_step == WRITER_POLICY_STEP:
            validation = validate_writer_policy_bundle(read_data(candidate_path))
            expected_writer_attestation = {
                "schema_version": 1,
                "artifact_type": "writer_policy_runtime_attestation",
                "generated_by": "super_uk_content.run_pack.record_step_attempt",
                "candidate_sha256": sha256_file(candidate_path),
                "bundle_sha256": validation.get("bundle_sha256"),
                "status": validation.get("status"),
                "blockers": validation.get("blockers", []),
            }
            expected_writer_attestation["attestation_sha256"] = stable_hash(
                expected_writer_attestation
            )
            if (
                checker.get("writer_policy_runtime_attestation")
                != expected_writer_attestation
            ):
                blockers.append("writer_policy_runtime_attestation_mismatch")
        if directory_step == RESEARCH_EVIDENCE_STEP:
            expected_research_attestation = _research_evidence_runtime_attestation(
                root, candidate_path
            )
            if checker.get(
                "research_evidence_runtime_attestation"
            ) != expected_research_attestation:
                blockers.append("research_evidence_runtime_attestation_mismatch")
        if directory_step == APPLY_BUSINESS_CONTEXT_STEP:
            expected_business_attestation = _business_context_runtime_attestation(
                root, candidate_path
            )
            if checker.get(
                "business_context_runtime_attestation"
            ) != expected_business_attestation:
                blockers.append("business_context_runtime_attestation_mismatch")
        if (
            directory_step == RATING_STEP
            and "rating_objective_runtime_attestation" in checker
        ):
            expected_rating_attestation = _rating_objective_runtime_attestation(
                root,
                candidate_path,
            )
            if checker.get(
                "rating_objective_runtime_attestation"
            ) != expected_rating_attestation:
                blockers.append("rating_objective_runtime_attestation_mismatch")
        if directory_step == WRITE_CONTENT_STEP:
            expected_consumption = _writer_policy_consumption_attestation(
                root,
                producer_run_id=str(attempt.get("producer_run_id", "")),
                candidate_path=candidate_path,
                receipt=checker.get("writer_policy_consumption_receipt"),
            )
            if checker.get(
                "writer_policy_consumption_attestation"
            ) != expected_consumption:
                blockers.append("writer_policy_consumption_attestation_mismatch")
        if directory_step in CONTENT_POLICY_STEPS:
            expected_content_attestation = _runtime_content_policy_attestation(
                root,
                directory_step,
                candidate_path,
                checker,
            )
            if (
                checker.get("runtime_content_policy_attestation")
                != expected_content_attestation
            ):
                blockers.append(
                    f"runtime_content_policy_attestation_mismatch:{directory_step}"
                )
        blockers.extend(
            validate_persisted_step_evidence(
                root,
                directory_step,
                attempt,
                active_steps=active_steps,
                expected_upstream_bindings=upstream_bindings_by_step.get(
                    directory_step
                ),
            )
        )
    for step_id, paths in attempt_paths_by_step.items():
        if step_id not in active_steps:
            blockers.append(f"attempt_for_inactive_step:{step_id}")
        attempts = [attempts_by_path[path] for path in paths]
        execution_numbers = [attempt.get("execution_number") for attempt in attempts]
        if execution_numbers != list(range(1, len(attempts) + 1)):
            blockers.append(f"attempt_execution_sequence_invalid:{step_id}")
        recovery_decision_attempts = (
            _series_final_quality_recovery_decision_attempts(root, attempts)
            if step_id == FINAL_QUALITY_STEP
            else None
        )
        if len(attempts) > 3 and recovery_decision_attempts is None:
            blockers.append(f"attempt_execution_limit_exceeded:{step_id}")
        if step_id in contracts:
            for index, attempt in enumerate(attempts, start=1):
                if step_id == "final-quality-check":
                    upstream_steps = active_steps[: active_steps.index(step_id)]
                    expected_lineage = {
                        str(upstream_attempt.get("producer_run_id"))
                        for upstream_step in upstream_steps
                        for upstream_attempt in [
                            attempts_by_path[path]
                            for path in attempt_paths_by_step.get(upstream_step, [])
                        ]
                        if str(upstream_attempt.get("producer_run_id", "")).strip()
                    }
                    expected_lineage.update(
                        str(previous.get("producer_run_id"))
                        for previous in attempts[: index - 1]
                        if str(previous.get("producer_run_id", "")).strip()
                    )
                    checker = attempt.get("checker", {})
                    if checker.get("producer_lineage_run_ids") != sorted(expected_lineage):
                        blockers.append(
                            f"final_checker_producer_lineage_mismatch:{index}"
                        )
                    checker_id = str(checker.get("checker_run_id", "")).strip()
                    if checker_id in expected_lineage:
                        blockers.append(
                            f"final_checker_is_upstream_producer:{index}"
                        )
                decision_attempts = attempts[:index]
                if index == 4 and recovery_decision_attempts is not None:
                    decision_attempts = recovery_decision_attempts
                recomputed = decide_step(
                    contracts[step_id],
                    decision_attempts,
                    runtime_context_verified=(step_id == SEMANTIC_FITNESS_STEP),
                )
                expected_decision = {
                    "status": recomputed.status,
                    "execution_count": recomputed.execution_count,
                    "may_retry": recomputed.may_retry,
                    "blocker_codes": list(recomputed.blocker_codes),
                }
                if (
                    index == 4
                    and recovery_decision_attempts is not None
                    and recomputed.status != "passed"
                ):
                    expected_decision = {
                        "status": "blocked",
                        "execution_count": recomputed.execution_count,
                        "may_retry": False,
                        "blocker_codes": sorted(set(
                            list(recomputed.blocker_codes)
                            + [
                                "series_final_quality_evidence_recovery_failed"
                            ]
                        )),
                    }
                actual_decision = attempt.get("decision", {})
                if (
                    step_id == SEMANTIC_OUTPUT_STEP
                    and recomputed.status == "repair_required"
                    and actual_decision.get("status") == "blocked"
                    and "semantic_repair_budget_exhausted"
                    in actual_decision.get("blocker_codes", [])
                    and len([
                        candidate
                        for candidate in _current_semantic_repair_lineage(
                            _persisted_semantic_output_attempts(root)
                        )[0]
                        if candidate.get("decision", {}).get("status")
                        == "repair_required"
                    ])
                    >= SEMANTIC_REPAIR_MAX_CYCLES
                ):
                    expected_decision = {
                        "status": "blocked",
                        "execution_count": recomputed.execution_count,
                        "may_retry": False,
                        "blocker_codes": sorted(set(
                            list(recomputed.blocker_codes)
                            + ["semantic_repair_budget_exhausted"]
                        )),
                    }
                if attempt.get("decision") != expected_decision:
                    blockers.append(f"attempt_decision_recalculation_mismatch:{step_id}:{index}")
    step_states: dict[str, str] = {}
    allowed_automatic_steps = {
        "build-material-report": ("reports/material-report.json", "report_sha256"),
        "reflect-on-run": ("reports/reflection.yaml", "reflection_sha256"),
    }
    valid_automatic_steps: set[str] = set()
    for step_id in active_steps:
        step_status_path = _attempt_dir(root, step_id) / "status.yaml"
        if not step_status_path.is_file():
            step_states[step_id] = "pending"
            continue
        step_status = read_data(step_status_path)
        step_state = str(step_status.get("status", ""))
        step_states[step_id] = step_state
        if step_state not in {"passed", "repair_required", "blocked", "invalidated"}:
            blockers.append(f"step_status_invalid:{step_id}:{step_state}")
            continue
        attempts = [read_data(path) for path in attempt_paths_by_step.get(step_id, [])]
        automatic = step_status.get("automatic_terminal_followup") is True
        if step_id in allowed_automatic_steps and attempts:
            blockers.append(f"terminal_step_has_manual_attempt:{step_id}")
        if (
            step_id in allowed_automatic_steps
            and step_state == "passed"
            and not automatic
        ):
            blockers.append(f"terminal_step_not_automatic:{step_id}")
        if automatic and step_id not in allowed_automatic_steps:
            blockers.append(f"automatic_terminal_followup_not_allowed:{step_id}")
        if automatic and attempts:
            blockers.append(f"automatic_terminal_followup_has_attempt:{step_id}")
        if automatic and step_id in allowed_automatic_steps:
            source_step = str(step_status.get("terminal_source_step", ""))
            source_attempt_sha = step_status.get("terminal_source_attempt_sha256")
            source_attempts = [
                read_data(path)
                for path in attempt_paths_by_step.get(source_step, [])
            ]
            source_attempt = next(
                (
                    candidate
                    for candidate in source_attempts
                    if candidate.get("attempt_sha256") == source_attempt_sha
                ),
                {},
            )
            terminal_reason = step_status.get("terminal_reason")
            source_decision = source_attempt.get("decision", {}).get("status")
            valid_terminal_reason = (
                terminal_reason == "final_quality_passed"
                and source_step == "final-quality-check"
                and source_decision == "passed"
            ) or (
                terminal_reason == f"step_blocked:{source_step}"
                and source_step in active_steps
                and source_decision == "blocked"
            )
            if (
                not source_attempt
                or not valid_terminal_reason
                or source_attempt.get("terminal_reason") != terminal_reason
                or set(source_attempt.get("automatic_followups", []))
                != set(allowed_automatic_steps)
            ):
                blockers.append(f"automatic_terminal_prerequisite_invalid:{step_id}")
            else:
                valid_automatic_steps.add(step_id)
            artifact_ref, hash_field = allowed_automatic_steps[step_id]
            artifact_path = root / artifact_ref
            if not artifact_path.is_file():
                blockers.append(f"automatic_terminal_artifact_missing:{step_id}")
            else:
                artifact = read_data(artifact_path)
                claimed_artifact_hash = artifact.get(hash_field)
                unhashed_artifact = dict(artifact)
                unhashed_artifact.pop(hash_field, None)
                if claimed_artifact_hash != stable_hash(unhashed_artifact):
                    blockers.append(f"automatic_terminal_artifact_hash_mismatch:{step_id}")
                from .report_contract import (
                    material_report_projection,
                    reflection_projection,
                )
                from .reports import render_material_report_markdown

                if step_id == "build-material-report":
                    expected_projection = material_report_projection(root)
                    if any(
                        artifact.get(field) != expected
                        for field, expected in expected_projection.items()
                        if field != "stage_telemetry"
                    ):
                        blockers.append("automatic_terminal_report_content_mismatch")
                    embedded_integrity = artifact.get("run_integrity", {})
                    if (
                        not isinstance(embedded_integrity, dict)
                        or embedded_integrity.get("status") != "pass"
                        or embedded_integrity.get("blockers") != []
                    ):
                        blockers.append("automatic_terminal_report_integrity_invalid")
                    human_ref = artifact.get("human_report_ref")
                    human_path = (
                        (root / human_ref).resolve()
                        if isinstance(human_ref, str) and human_ref
                        else None
                    )
                    if (
                        human_path is None
                        or root not in human_path.parents
                        or not human_path.is_file()
                    ):
                        blockers.append("automatic_terminal_human_report_missing")
                    else:
                        if sha256_file(human_path) != artifact.get(
                            "human_report_sha256"
                        ):
                            blockers.append(
                                "automatic_terminal_human_report_hash_mismatch"
                            )
                        if human_path.stat().st_size != artifact.get(
                            "human_report_byte_size"
                        ):
                            blockers.append(
                                "automatic_terminal_human_report_size_mismatch"
                            )
                        try:
                            expected_markdown = render_material_report_markdown(
                                artifact
                            )
                            actual_markdown = human_path.read_text(
                                encoding="utf-8"
                            )
                        except (OSError, UnicodeDecodeError, ValueError) as exc:
                            blockers.append(
                                "automatic_terminal_human_report_unreadable:"
                                + type(exc).__name__
                            )
                        else:
                            if actual_markdown != expected_markdown:
                                blockers.append(
                                    "automatic_terminal_human_report_content_mismatch"
                                )
                else:
                    interventions = artifact.get("user_interventions", [])
                    if not isinstance(interventions, list) or any(
                        not isinstance(value, dict) for value in interventions
                    ):
                        blockers.append("automatic_terminal_reflection_interventions_invalid")
                    else:
                        expected_projection = reflection_projection(root, interventions)
                        volatile_observation_types = {
                            "host_model_retries",
                            "performance_budget_exceeded",
                        }
                        expected_projection = {
                            key: value
                            for key, value in expected_projection.items()
                            if key != "host_telemetry"
                        }
                        expected_projection["observations"] = [
                            row
                            for row in expected_projection.get("observations", [])
                            if row.get("type") not in volatile_observation_types
                        ]
                        stable_artifact = {
                            key: value
                            for key, value in artifact.items()
                            if key not in {"host_telemetry", "reflection_sha256"}
                        }
                        stable_artifact["observations"] = [
                            row
                            for row in stable_artifact.get("observations", [])
                            if row.get("type") not in volatile_observation_types
                        ]
                        if (
                            stable_artifact.get(
                                "agent_self_reflection_response_target"
                            )
                            == "conversation_only"
                            and set(stable_artifact) != set(expected_projection)
                        ):
                            blockers.append(
                                "automatic_terminal_reflection_fields_mismatch"
                            )
                        if any(
                            stable_artifact.get(field) != expected
                            for field, expected in expected_projection.items()
                        ):
                            blockers.append(
                                "automatic_terminal_reflection_content_mismatch"
                            )
        if step_state in {"passed", "repair_required", "blocked"} and not attempts and not automatic:
            blockers.append(f"step_status_without_attempt:{step_id}")
        if attempts:
            latest_decision = attempts[-1].get("decision", {})
            for field in ("status", "execution_count", "may_retry", "blocker_codes"):
                if step_status.get(field) != latest_decision.get(field):
                    blockers.append(f"step_status_attempt_mismatch:{step_id}:{field}")
        if step_state == "invalidated" and not step_status.get("proposal_id"):
            blockers.append(f"invalidated_step_proposal_missing:{step_id}")
    computed_blocked = sorted(
        step_id for step_id, step_state in step_states.items() if step_state == "blocked"
    )
    if sorted(status.get("blocked_steps", [])) != computed_blocked:
        blockers.append("run_status_blocked_steps_mismatch")
    for index, step_id in enumerate(active_steps):
        if step_states.get(step_id) != "passed":
            continue
        if step_id in valid_automatic_steps:
            continue
        unpassed_dependencies = [
            dependency
            for dependency in active_steps[:index]
            if step_states.get(dependency) != "passed"
        ]
        if unpassed_dependencies:
            blockers.append(
                f"step_passed_with_unpassed_dependency:{step_id}:"
                + ",".join(unpassed_dependencies)
            )
    if status.get("status") == "passed" and any(
        step_states.get(step_id) != "passed" for step_id in active_steps
    ):
        blockers.append("run_status_false_pass")
    if active_steps and all(step_states.get(step_id) == "passed" for step_id in active_steps):
        if status.get("status") != "passed":
            blockers.append("run_status_completion_mismatch")
    elif computed_blocked:
        if status.get("status") != "blocked":
            blockers.append("run_status_blocked_state_mismatch")
    elif status.get("status") not in {"planned", "in_progress"}:
        blockers.append("run_status_progress_state_mismatch")
    return {
        "status": "pass" if not blockers else "fail",
        "checked_attempts": checked_attempts,
        "blockers": sorted(set(blockers)),
    }


def _refresh_run_status(run_root: Path) -> None:
    status_path = run_root / "status.yaml"
    status = read_data(status_path)
    route = read_data(run_root / "route-card.yaml")
    blocked: list[str] = []
    current: str | None = None
    all_passed = True
    for step in route.get("steps", []):
        if step.get("status") in {"not_applicable", "deferred"}:
            continue
        step_status_path = _attempt_dir(run_root, step["id"]) / "status.yaml"
        if not step_status_path.exists():
            all_passed = False
            current = current or step["id"]
            continue
        step_status = read_data(step_status_path)
        if step_status.get("status") == "blocked":
            blocked.append(step["id"])
            all_passed = False
            current = current or step["id"]
        elif step_status.get("status") != "passed":
            all_passed = False
            current = current or step["id"]
    status["blocked_steps"] = blocked
    status["current_step"] = current
    status["status"] = "blocked" if blocked else "passed" if all_passed else "in_progress"
    write_yaml(status_path, status)


def _rebuild_automatic_terminal_followups(
    root: Path,
    source_attempt: dict[str, Any],
) -> dict[str, Any]:
    terminal_reason = source_attempt.get("terminal_reason")
    source_step = source_attempt.get("step_id")
    source_attempt_sha256 = source_attempt.get("attempt_sha256")
    if (
        not isinstance(terminal_reason, str)
        or not isinstance(source_step, str)
        or not isinstance(source_attempt_sha256, str)
        or source_attempt.get("automatic_followups")
        != ["build-material-report", "reflect-on-run"]
    ):
        raise ValueError("automatic_terminal_rebuild_source_invalid")
    recovery_root = (
        root
        / "repairs"
        / "automatic-terminal-followups"
        / source_attempt_sha256
    )
    archived: list[dict[str, Any]] = []
    for automatic_step in ("build-material-report", "reflect-on-run"):
        status_path = _attempt_dir(root, automatic_step) / "status.yaml"
        if not status_path.is_file():
            continue
        status_payload = read_data(status_path)
        if status_payload.get("automatic_terminal_followup") is not True:
            raise ValueError(
                f"automatic_terminal_rebuild_status_not_owned:{automatic_step}"
            )
        archive_path = recovery_root / f"{automatic_step}-status.yaml"
        if archive_path.is_file():
            if read_data(archive_path) != status_payload:
                raise ValueError(
                    f"automatic_terminal_rebuild_archive_changed:{automatic_step}"
                )
        else:
            write_yaml(archive_path, status_payload)
        archived.append({
            "step_id": automatic_step,
            "source_attempt_sha256": status_payload.get(
                "terminal_source_attempt_sha256"
            ),
            "archive_ref": archive_path.relative_to(root).as_posix(),
            "archive_file_sha256": sha256_file(archive_path),
        })
        status_path.unlink()

    _refresh_run_status(root)
    from .reports import build_material_report, reflect_on_run

    for artifact_path in (
        root / "reports" / "material-report.json",
        root / "reports" / "material-report.md",
        root / "reports" / "reflection.yaml",
        root / "reports" / "run-pack-finalize-receipt.json",
    ):
        if artifact_path.is_file():
            artifact_path.unlink()
    build_material_report(root)
    reflect_on_run(root)
    for automatic_step in ("build-material-report", "reflect-on-run"):
        automatic_dir = _attempt_dir(root, automatic_step)
        automatic_dir.mkdir(parents=True, exist_ok=True)
        write_yaml(automatic_dir / "status.yaml", {
            "status": "passed",
            "execution_count": 1,
            "may_retry": False,
            "blocker_codes": [],
            "automatic_terminal_followup": True,
            "terminal_reason": terminal_reason,
            "terminal_source_step": source_step,
            "terminal_source_attempt_sha256": source_attempt_sha256,
        })
    _refresh_run_status(root)

    material_report_path = root / "reports" / "material-report.json"
    reflection_path = root / "reports" / "reflection.yaml"
    receipt: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "automatic_terminal_followup_rebuild",
        "source_step": source_step,
        "source_attempt_sha256": source_attempt_sha256,
        "terminal_reason": terminal_reason,
        "archived_statuses": archived,
        "material_report_ref": "reports/material-report.json",
        "material_report_file_sha256": (
            sha256_file(material_report_path)
            if material_report_path.is_file()
            else None
        ),
        "reflection_ref": "reports/reflection.yaml",
        "reflection_file_sha256": (
            sha256_file(reflection_path)
            if reflection_path.is_file()
            else None
        ),
        "rebuilt_at": datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat(),
    }
    receipt["receipt_sha256"] = stable_hash(receipt)
    write_json(recovery_root / "rebuild-receipt.json", receipt)
    return receipt


def _repair_stale_automatic_terminal_report(
    root: Path,
    integrity: dict[str, Any],
) -> dict[str, Any] | None:
    if set(integrity.get("blockers", [])) != {
        "automatic_terminal_report_content_mismatch",
        "automatic_terminal_report_integrity_invalid",
    }:
        return None
    bindings: list[tuple[str, str, str]] = []
    for automatic_step in ("build-material-report", "reflect-on-run"):
        status_path = _attempt_dir(root, automatic_step) / "status.yaml"
        if not status_path.is_file():
            return None
        status = read_data(status_path)
        if status.get("automatic_terminal_followup") is not True:
            return None
        source_step = status.get("terminal_source_step")
        source_hash = status.get("terminal_source_attempt_sha256")
        terminal_reason = status.get("terminal_reason")
        if not all(
            isinstance(value, str) and value
            for value in (source_step, source_hash, terminal_reason)
        ):
            return None
        bindings.append((source_step, source_hash, terminal_reason))
    if len(set(bindings)) != 1:
        return None
    source_step, source_hash, terminal_reason = bindings[0]
    route = read_data(root / "route-card.yaml")
    active_steps = {
        str(row.get("id"))
        for row in route.get("steps", [])
        if isinstance(row, dict)
        and row.get("status") not in {"not_applicable", "deferred"}
    }
    if source_step not in active_steps:
        return None
    source_attempt = next(
        (
            attempt
            for attempt in load_attempts(root, source_step)
            if attempt.get("attempt_sha256") == source_hash
        ),
        None,
    )
    if source_attempt is None:
        return None
    unhashed_attempt = dict(source_attempt)
    claimed_attempt_hash = unhashed_attempt.pop("attempt_sha256", None)
    if claimed_attempt_hash != stable_hash(unhashed_attempt):
        return None
    decision_status = source_attempt.get("decision", {}).get("status")
    valid_terminal = (
        source_step == FINAL_QUALITY_STEP
        and decision_status == "passed"
        and terminal_reason == "final_quality_passed"
    ) or (
        decision_status == "blocked"
        and terminal_reason == f"step_blocked:{source_step}"
    )
    if (
        not valid_terminal
        or source_attempt.get("terminal_reason") != terminal_reason
        or source_attempt.get("automatic_followups")
        != ["build-material-report", "reflect-on-run"]
    ):
        return None
    if (
        source_step == FINAL_QUALITY_STEP
        and not isinstance(source_attempt.get("runtime_evidence_recovery"), dict)
    ):
        return None
    return _rebuild_automatic_terminal_followups(root, source_attempt)


def resume_point(run_root: str | Path) -> dict[str, Any]:
    """Compatibility projection for hosts that only understand ``resume``."""

    navigation = next_action(run_root)
    if navigation["action"] in {"repair_integrity", "blocked"}:
        return {
            "status": "blocked",
            "steps": navigation["blocked_steps"],
            "integrity": navigation.get("integrity"),
            "next_action": navigation,
        }
    return {
        "status": navigation["run_status"],
        "next_step": navigation.get("next_step"),
        "next_action": navigation,
    }


def _agent_step_guide(
    contract: dict[str, Any],
    route_step: dict[str, Any],
    *,
    seo_tz_active: bool = False,
    semantic_query_bootstrap: bool = False,
) -> dict[str, Any]:
    """Project only the current contract into a compact agent-facing guide."""

    contract_id = str(contract.get("id") or "")
    owner_skill = contract.get("owner_skill")
    verifier = contract.get("verifier", {})
    verifier_type = verifier.get("type")
    checker_template: dict[str, Any] = {
        "checker_run_id": "<issued checker execution_id>",
        "candidate_sha256": "<sha256 of the exact candidate file>",
        "unresolved_blockers": [],
    }
    if verifier_type in {"agent", "hybrid"}:
        checker_template.update({
            "agent_verdict": "pass|fail|blocked",
            "independent": True,
        })
    if verifier_type in {"deterministic", "hybrid"}:
        checker_template["deterministic_verdict"] = "pass|fail|blocked"
    visual_verify_step = contract_id == "verify-content-visuals"
    html_render_step = contract_id == "render-delivery-html"
    if visual_verify_step:
        checker_template.update({
            "visual_manifest_ref": "<Run Pack-relative visual manifest path>",
            "visual_qa_report_ref": "<Run Pack-relative visual QA report path>",
            "visual_base_dir_ref": "<Run Pack-relative visual asset base directory>",
        })
    if html_render_step:
        checker_template.update({
            "delivery_html_ref": "<Run Pack-relative delivery HTML path>",
            "delivery_html_manifest_ref": (
                "<Run Pack-relative delivery HTML manifest path>"
            ),
        })
    outputs = list(contract.get("outputs", []))
    semantic_query_finalize = contract.get("id") == SEMANTIC_QUERY_STEP
    semantic_architecture_finalize = contract.get("id") == SEMANTIC_ARCHITECTURE_STEP
    generated_tz_step = contract.get("id") == "generate-seo-task"
    business_context_finalize = contract.get("id") == APPLY_BUSINESS_CONTEXT_STEP
    semantic_fitness_finalize = contract.get("id") == SEMANTIC_FITNESS_STEP
    normalize_tz_step = contract.get("id") == "normalize-seo-tz-contract"
    research_finalize = contract.get("id") == RESEARCH_EVIDENCE_STEP
    strategy_finalize = contract.get("id") == SEMANTIC_STRATEGY_STEP
    blueprint_finalize = contract.get("id") == BLUEPRINT_STEP
    writer_finalize = contract.get("id") == WRITE_CONTENT_STEP
    semantic_finalize = contract.get("id") == SEMANTIC_OUTPUT_STEP
    final_finalize = contract.get("id") == FINAL_QUALITY_STEP
    visual_plan_finalize = contract.get("id") == "plan-content-visuals"
    runtime_managed_finalize = any((
        semantic_query_finalize,
        semantic_architecture_finalize,
        semantic_fitness_finalize,
        research_finalize,
        strategy_finalize,
        blueprint_finalize,
        writer_finalize,
        semantic_finalize,
        visual_plan_finalize,
        final_finalize,
    ))
    specialized_finalize = runtime_managed_finalize or any((
        visual_verify_step,
        html_render_step,
        normalize_tz_step,
    ))
    generic_finalize = (
        not specialized_finalize
        and verifier_type in {"agent", "deterministic", "hybrid"}
        and verifier.get("dedicated_subagent") is not True
        and contract_id not in {"build-material-report", "reflect-on-run"}
    )
    from .paths import system_root

    resources = system_root()
    schema_root = resources / "schemas"
    owner_instruction_path = (
        resources
        / "skills"
        / str(owner_skill)
        / "instructions.md"
        if owner_skill and owner_skill != "content-system-router"
        else None
    )
    schema_paths = {
        output: str(schema_root / OUTPUT_SCHEMA_FILES[output])
        for output in outputs
        if output in OUTPUT_SCHEMA_FILES
    }
    unregistered_outputs = [
        output for output in outputs if output not in OUTPUT_SCHEMA_FILES
    ]
    guide = {
        "title": contract.get("title"),
        "execution_policy": route_step.get("execution_policy"),
        "owner_skill": owner_skill,
        "owner_instruction_ref": (
            f"references/system/skills/{owner_skill}/instructions.md"
            if owner_skill and owner_skill != "content-system-router"
            else None
        ),
        "owner_instruction_path": (
            str(owner_instruction_path) if owner_instruction_path else None
        ),
        "schema_root": str(schema_root),
        "schema_paths": schema_paths,
        "unregistered_outputs": unregistered_outputs,
        "schema_policy": {
            "do_not_search_for_unregistered_schemas": True,
            "instruction": (
                "Use only schema_paths listed here. For unregistered_outputs, "
                "follow the embedded acceptance contract and owner instruction; "
                "do not guess a filename or search the schema tree."
            ),
        },
        "inputs": list(contract.get("inputs", [])),
        "outputs": outputs,
        "acceptance": list(contract.get("acceptance", [])),
        "verifier": {
            "type": verifier_type,
            "dedicated_subagent": verifier.get("dedicated_subagent") is True,
            "reviewer_skill": verifier.get("reviewer_skill"),
            "checks": list(verifier.get("checks", [])),
        },
        "reference_policy": {
            "current_contract_is_embedded": True,
            "read_whole_registry_files": False,
            "owner_skill_already_loaded": owner_skill == "content-system-router",
            "read_current_owner_instruction_only": (
                owner_skill not in {None, "content-system-router"}
            ),
            "use_command_help_for_exact_cli_surface": True,
        },
        "source_safety": {
            "forbidden_model_reads": [
                "*.rows.jsonl",
                "*.items.jsonl",
                "hydrated compatibility views",
                "raw workbook payloads after normalization",
            ],
            "seo_tz_model_inputs": [
                "tz-topic-bootstrap",
                "semantic-query-project",
                "semantic-fitness-primary-project",
                "semantic-architecture-project",
                "semantic-writer-ready",
            ],
        },
        "scope_guard": {
            "execute_only_current_step": True,
            "allowed_candidate_outputs": outputs,
            "downstream_outputs_forbidden_until_passed": True,
            "instruction": (
                "Do not create a draft, report, visual or any artifact owned "
                "by a later step. Record and pass this step first."
            ),
        },
        "recording_rule": (
            "No SEO-TZ exists yet. Run semantic-query-prepare once; runtime writes "
            "the request-bound projection with an empty semantic inventory and "
            "does not require the future semantic_fitness_source. Write only a "
            "compact query draft with intent_groups or one queries array. Do not "
            "invent source items. Run semantic-query-finalize once; runtime binds "
            "the query seed to the immutable request and context before the later "
            "generated SEO task. Do not call record-step manually."
            if semantic_query_finalize and semantic_query_bootstrap
            else "Run semantic-query-prepare once, then write only a compact query "
            "draft with intent_groups (each group "
            "has intent and non-empty queries) or one queries array. Source "
            "item IDs are optional. Run semantic-query-finalize once; runtime "
            "binds every projected item exactly once, validates coverage, "
            "records the attempt and returns next_action. Do not call "
            "record-step manually."
            if semantic_query_finalize
            else "Run semantic-architecture-run-prepare once. Read only its "
            "projection and write the compact draft to the returned draft path. "
            "Then run semantic-architecture-run-finalize with that draft. Runtime "
            "owns accepted intake, fitness review, query-set paths, Semantic "
            "Design assembly, validation, identities, hashes and recording."
            if semantic_architecture_finalize
            else "Write generated_seo_task version 1 with a non-empty requirements "
            "array. Every requirement needs a unique id, topic, intent, optional "
            "non-empty constraints and optional volume_guidance; blockers must be "
            "empty before pass. Runtime deterministically projects the sealed "
            "candidate into normalized semantic intake for the next step."
            if generated_tz_step
            else "Write only source_fields and facts selected from the supplied "
            "business_generation_context, together with schema_version=1 and "
            "artifact_type=task_business_contract. Omit both hash fields: runtime "
            "binds business_generation_context_sha256 and computes contract_sha256 "
            "before validation and recording. Then run step-finalize once."
            if business_context_finalize
            else "Run semantic-fitness-run-prepare once and read only its exact "
            "primary_projection. Write one item-specific verdict for every "
            "projected item to primary_draft_output, then run semantic-fitness-"
            "finalize. Runtime owns candidate, hashes, identities, gate and "
            "recording. If it returns independent_review_required, perform its "
            "exact direct spawn_agent call, then repeat finalize with the completed "
            "--independent-review. Do not call record-step manually."
            if semantic_fitness_finalize
            else "Record the exact normalized Contract v2 manifest as the "
            "candidate, with its hash-, size- and count-bound rows/items "
            "sidecars still beside it. A validation receipt or summary JSON "
            "is diagnostic only and will be rejected as an incomplete bundle."
            if normalize_tz_step
            else "Use research-finalize once; on Codex its hook captures completed "
            "hosted WebSearch events and runtime requires every declared lane "
            "query and selected source URL to appear in that telemetry. It seals "
            "trusted bindings, records the attempt and returns next_action. Do "
            "not call record-step manually for this research step."
            if research_finalize
            else "Run semantic-strategy-review-prepare once for the exact "
            "writer-ready candidate. Runtime deterministically validates the "
            "complete distribution without reopening Semantic Fitness and "
            "writes its own submission receipt. Then run semantic-strategy-"
            "finalize once. Do not spawn a reviewer, issue identities or call "
            "record-step manually for this strategy step."
            if strategy_finalize
            else "Run blueprint-review-prepare once and follow only its exact direct "
            "spawn_agent contract. After that reviewer submits the receipt, run "
            "blueprint-finalize once. The main agent must not author or repair the "
            "independent review, or call record-step manually for this blueprint step."
            if blueprint_finalize
            else "Run writer-prepare before creating or changing the candidate, "
            "read only its exact input_paths, write the candidate, then run "
            "writer-finalize once. Do not issue identities, construct a "
            "consumption receipt, or call record-step manually."
            if writer_finalize
            else "Run semantic-finalize once with the exact passed writer "
            "candidate. Runtime deterministically builds, validates and records "
            "the canonical no-TZ completion report. Do not construct a "
            "semantic-output artifact or call record-step manually."
            if semantic_finalize
            else "Run visual-check against the exact accepted content and save "
            "its report inside the Run Pack. Record that report as this step's "
            "candidate. The checker JSON must include visual_manifest_ref, "
            "visual_qa_report_ref and visual_base_dir_ref as exact Run Pack-"
            "relative paths so final review can revalidate every working asset."
            if visual_verify_step
            else "Run html-render for the exact accepted Markdown and route page "
            "function. Record the self-hashed delivery HTML manifest as this "
            "step's candidate. The checker JSON must include delivery_html_ref "
            "and delivery_html_manifest_ref as exact Run Pack-relative paths so "
            "final review can reconstruct and revalidate the delivery pair."
            if html_render_step
            else "For a justified no-visual decision, run visual-plan-finalize "
            "once with a concrete reader-utility reason. Runtime resolves the "
            "deferred branch, records the no-op plan and returns next_action. "
            "For required or useful visuals, resolve and execute the active "
            "visual route instead. Do not issue identities for a no-op plan."
            if visual_plan_finalize
            else "Run final-review-prepare once and follow only its exact direct "
            "spawn_agent contract. After that checker submits one coordinated "
            "repetition and full-"
            "material verdict, then run final-finalize once. The main agent must "
            "not author or repair the independent review, construct evidence, "
            "or call record-step manually."
            if final_finalize
            else "Run step-finalize once with the complete candidate. Runtime "
            "owns identities, SHA-256, checker envelope and record-step; its "
            "compact result contains the authoritative next_action."
            if generic_finalize
            else "Persist exactly one attempt with record-step. Its compact result "
            "already contains the authoritative next_action; execute that action "
            "immediately and do not draft from the passed attempt alone."
        ),
        "recording": {
            "recommended_command": (
                "semantic-query-finalize --run-root RUN_ROOT "
                "--projection SEMANTIC_QUERY_PROJECTION_JSON "
                "--draft QUERY_DRAFT_JSON --agent-verdict pass"
                if semantic_query_finalize
                else "semantic-architecture-run-prepare --run-root RUN_ROOT"
                if semantic_architecture_finalize
                else "semantic-fitness-run-prepare --run-root RUN_ROOT"
                if semantic_fitness_finalize
                else "research-finalize --run-root RUN_ROOT --draft DRAFT_JSON "
                "--output RUN_ROOT/artifacts/research-evidence.sealed.json "
                "--agent-verdict pass"
                if research_finalize
                else "semantic-strategy-review-prepare --run-root RUN_ROOT "
                "--candidate WRITER_READY_SEMANTIC_PACK_JSON"
                if strategy_finalize
                else "blueprint-review-prepare --run-root RUN_ROOT "
                "--candidate CONTENT_BLUEPRINT_JSON"
                if blueprint_finalize
                else "writer-prepare --run-root RUN_ROOT --candidate OUTPUT_PATH"
                if writer_finalize
                else "semantic-finalize --run-root RUN_ROOT --candidate OUTPUT_PATH"
                if semantic_finalize
                else "visual-plan-finalize --run-root RUN_ROOT --reason REASON"
                if visual_plan_finalize
                else "final-review-prepare --run-root RUN_ROOT --candidate OUTPUT_PATH"
                if final_finalize
                else "step-finalize --run-root RUN_ROOT --candidate OUTPUT_PATH "
                "--agent-verdict pass"
                if generic_finalize
                else None
            ),
            "issue_producer_identity": (
                None
                if runtime_managed_finalize or generic_finalize
                else "execution-identity-issue --role producer --run-root RUN_ROOT"
            ),
            "issue_checker_identity": (
                None
                if runtime_managed_finalize or generic_finalize
                else "execution-identity-issue --role checker --run-root RUN_ROOT"
            ),
            "checker_template": (
                None
                if runtime_managed_finalize or generic_finalize
                else checker_template
            ),
            "managed_by_runtime": (
                runtime_managed_finalize or generic_finalize
            ),
            "fresh_subagent_required": (
                blueprint_finalize or final_finalize
            ),
            "required_host_recipient": (
                "functions.collaboration.spawn_agent"
                if blueprint_finalize or final_finalize
                else None
            ),
            "spawn_agent_call_from_prepare": (
                {
                    "fork_turns": "none",
                    "message": "<exact subagent_prompt returned by prepare>",
                    "task_name": (
                        "blueprint_review"
                        if blueprint_finalize
                        else "final_review"
                    ),
                }
                if blueprint_finalize or final_finalize
                else None
            ),
            "spawn_receipt_required": (
                blueprint_finalize or final_finalize
            ),
            "spawn_unavailable_blocker": (
                "independent_reviewer_spawn_unavailable"
                if blueprint_finalize or final_finalize
                else None
            ),
            "orchestration_instruction": (
                "After prepare, make exactly one direct tool call to recipient "
                "functions.collaboration.spawn_agent with the returned "
                "spawn_agent_call arguments; do not route it through functions.exec. "
                "Preparation alone does not create a reviewer. Do not call "
                "functions.collaboration.wait or claim that the reviewer is active "
                "until spawn returns a non-empty reviewer handle in task_name, "
                "agent_path, agent_thread_id or thread_id. Preserve and use that "
                "exact handle for wait or resume. Keep the parent turn open and "
                "repeat long waits after timeouts until the reviewer is terminal "
                "or needs attention; never finish a progress-only turn while it "
                "is still running. If the preserved handle is terminal or aborted "
                "without a submission, call functions.collaboration.followup_task "
                "once on that exact handle with the original subagent prompt, then "
                "wait again; do not misreport this as spawn unavailable."
                if blueprint_finalize or final_finalize
                else None
            ),
            "identity_response_fields": (
                None
                if semantic_query_finalize or semantic_architecture_finalize or semantic_fitness_finalize or research_finalize or strategy_finalize or blueprint_finalize or writer_finalize or semantic_finalize or visual_plan_finalize or final_finalize
                else {
                    "execution_id": "execution_id",
                    "identity_token": "token",
                    "instruction": (
                        "Read the token field from execution-identity-issue. "
                        "Pass it to --producer-identity-token or "
                        "--checker-identity-token; there is no identity_token "
                        "field in the command response."
                    ),
                }
            ),
            "candidate_hash_rule": (
                None
                if semantic_query_finalize or semantic_architecture_finalize or semantic_fitness_finalize or strategy_finalize or generic_finalize
                else "Compute SHA-256 after the candidate is final; copy it exactly "
                "into checker_template.candidate_sha256."
            ),
        },
    }
    if contract_id == "capture-current-content":
        guide["capture_contract"] = {
            "external_json_required_fields": [
                "artifact_type",
                "source_url",
                "capture_complete",
                "content_text|current_content_text|content_html",
                "source_content_bytes",
                "source_content_sha256",
            ],
            "capture_complete_must_equal": True,
            "minimum_visible_characters": 1000,
            "partial_summary_or_timeout_forbidden": True,
            "raw_full_text_or_html_allowed": True,
        }
        guide["recording_rule"] = (
            "Capture the full authored page text or full usable HTML, not a title, "
            "outline, excerpt or factual summary. For a JSON capture with an "
            "external URL, set capture_complete: true only after the full content "
            "was retrieved. Record the UTF-8 byte count and SHA-256 of that exact "
            "selected content field as source_content_bytes and "
            "source_content_sha256. External captures shorter than 1000 visible "
            "characters are not a usable page baseline. Any timeout, access "
            "limitation, partial capture or prose summary is a blocker and must "
            "not be finalized as current content. "
            + str(guide.get("recording_rule", ""))
        )
    if business_context_finalize:
        guide["runtime_owned_fields"] = [
            "business_generation_context_sha256",
            "contract_sha256",
        ]
        guide["agent_owned_fields"] = ["source_fields", "facts"]
    if semantic_finalize and seo_tz_active:
        guide["semantic_output_mode"] = "seo_tz_bound"
        guide["recording_rule"] = (
            "SEO-TZ semantic completion is runtime-managed. Run "
            "semantic-output-run-prepare once for the exact passed writer "
            "candidate. Follow its review_orchestration literally: every "
            "unresolved KEEP concept is reviewed by a fresh closed child chunk, "
            "while bounded lexical or morphology hits are runtime-closed, and the parent "
            "must not author or repair child decisions. After all review files "
            "exist, run semantic-output-chunks-merge and semantic-finalize. "
            "The finalizer rebuilds deterministic evidence from the exact text, "
            "binds intake, design, writer pack, coverage and reconciliation, and "
            "records exactly one pass or fail attempt. Do not call record-step "
            "manually and do not edit content inside this step."
        )
        guide["recording"] = {
            "recommended_command": (
                "semantic-output-run-prepare --run-root RUN_ROOT "
                "--candidate FINAL_CONTENT"
            ),
            "command_sequence": [
                "semantic-output-run-prepare --run-root RUN_ROOT --candidate FINAL_CONTENT",
                "SPAWN_AND_WAIT_FOR_EVERY_RETURNED_REVIEW_CHUNK",
                "semantic-output-chunks-merge --run-root RUN_ROOT",
                "semantic-finalize --run-root RUN_ROOT --candidate FINAL_CONTENT",
            ],
            "issue_producer_identity": None,
            "issue_checker_identity": None,
            "checker_template": None,
            "managed_by_runtime": True,
            "fresh_subagent_required": True,
            "required_host_recipient": "functions.collaboration.spawn_agent",
        }
    if contract.get("id") == SERIES_VERIFY_STEP:
        guide["recording_rule"] = (
            "Run series-review-prepare once for the exact passed writer portfolio. "
            "Runtime binds every planned H1 member, enforces objective constraints "
            "per member, builds the complete within-page and cross-page matrix and "
            "returns one direct fresh-reviewer contract. After the reviewer submits "
            "its receipt, run series-finalize. If deterministic blockers exist, "
            "series-review-prepare explicitly skips the reviewer and series-finalize "
            "records one repair-required attempt. Do not split files, issue "
            "identities, construct checker envelopes or call record-step manually."
        )
        guide["recording"] = {
            "recommended_command": (
                "series-review-prepare --run-root RUN_ROOT "
                "--candidate FINAL_CONTENT"
            ),
            "command_sequence": [
                "series-review-prepare --run-root RUN_ROOT --candidate FINAL_CONTENT",
                "SPAWN_AND_WAIT_FOR_RETURNED_PORTFOLIO_REVIEWER_WHEN_REQUIRED",
                "series-finalize --run-root RUN_ROOT --candidate FINAL_CONTENT",
            ],
            "issue_producer_identity": None,
            "issue_checker_identity": None,
            "checker_template": None,
            "managed_by_runtime": True,
            "fresh_subagent_required": True,
            "required_host_recipient": "functions.collaboration.spawn_agent",
        }
    if semantic_query_finalize and semantic_query_bootstrap:
        guide["semantic_query_mode"] = SEMANTIC_QUERY_BOOTSTRAP_SOURCE_MODE
    if semantic_query_finalize:
        guide["recording"]["recommended_command"] = (
            "semantic-query-prepare --run-root RUN_ROOT "
            "--output SEMANTIC_QUERY_PROJECTION_JSON"
        )
        guide["recording"]["command_sequence"] = [
            "semantic-query-prepare --run-root RUN_ROOT --output SEMANTIC_QUERY_PROJECTION_JSON",
            "WRITE_COMPACT_QUERY_DRAFT_JSON",
            "semantic-query-finalize --run-root RUN_ROOT --projection SEMANTIC_QUERY_PROJECTION_JSON --draft QUERY_DRAFT_JSON --agent-verdict pass",
        ]
    return guide


def _persist_agent_step_guide(
    root: Path,
    step_id: str,
    execution_number: int,
    guide: dict[str, Any],
) -> dict[str, Any]:
    """Persist the complete guide once and return a compact immutable reference."""

    payload = {
        "schema_version": 1,
        "artifact_type": "agent_step_contract",
        "step_id": step_id,
        "execution_number": execution_number,
        "step_guide": guide,
    }
    payload["contract_sha256"] = stable_hash(payload)
    target = (
        root
        / "work"
        / "navigation-contracts"
        / (
            f"{step_id}-{execution_number:03d}-"
            f"{payload['contract_sha256'][:12]}.json"
        )
    )
    if target.is_file():
        existing = read_data(target)
        if existing != payload:
            raise ValueError("agent_step_contract_hash_collision")
    else:
        write_json(target, payload)
    return {
        "contract_ref": target.relative_to(root).as_posix(),
        "contract_path": str(target.resolve()),
        "contract_sha256": payload["contract_sha256"],
        "instruction": (
            "Read this exact contract only when the compact command and refs "
            "are insufficient for the current model-owned step."
        ),
    }


def _apply_managed_review_resume(
    root: Path,
    step_id: str,
    execution_number: int,
    step_guide: dict[str, Any],
) -> None:
    if step_id == SEMANTIC_STRATEGY_STEP:
        paths = _strategy_review_working_paths(root, execution_number)
        validator = _validate_strategy_review_state
        role = "semantic_strategy_review"
    elif step_id == BLUEPRINT_STEP:
        paths = _blueprint_review_working_paths(root, execution_number)
        validator = _validate_blueprint_review_state
        role = "blueprint_review"
    elif step_id == SERIES_VERIFY_STEP:
        paths = _series_review_working_paths(root, execution_number)
        validator = _validate_series_review_state
        role = "series_review"
    elif step_id == FINAL_QUALITY_STEP:
        paths = _final_review_working_paths(root, execution_number)
        validator = _validate_final_review_state
        role = "final_review"
    else:
        return
    if not paths["state"].is_file():
        return

    try:
        state = validator(read_data(paths["state"]))
        if step_id == SEMANTIC_STRATEGY_STEP:
            candidate = _managed_preparation_candidate(root, state, role=role)
            candidate_snapshot = None
        else:
            candidate = _managed_preparation_source_candidate(
                root,
                state,
                role=role,
            )
            candidate_snapshot = _managed_review_candidate_snapshot(
                root,
                state,
                paths,
                role=role,
            )
    except (OSError, TypeError, ValueError) as exc:
        step_guide["runtime_managed_resume"] = {
            "status": "blocked",
            "preparation_state": str(paths["state"]),
            "blockers": [str(exc)],
        }
        return

    submission = (root / state["submission_ref"]).resolve()
    candidate_arg = shlex.quote(str(candidate))
    run_root_arg = shlex.quote(str(root))
    recording = dict(step_guide.get("recording", {}))
    if step_id == SERIES_VERIFY_STEP and state.get("deterministic_status") == "fail":
        command = (
            f"series-finalize --run-root {run_root_arg} "
            f"--candidate {candidate_arg}"
        )
        phase = "deterministic_failure_ready_to_finalize"
        recording.update({
            "recommended_command": command,
            "fresh_subagent_required": False,
            "required_host_recipient": None,
            "spawn_agent_call_from_prepare": None,
            "spawn_receipt_required": False,
            "spawn_unavailable_blocker": None,
            "orchestration_instruction": None,
        })
        step_guide["recording_rule"] = (
            "The immutable portfolio matrix has deterministic blockers. Run "
            "recording.recommended_command exactly once to record the failed "
            "attempt and open the writer repair handoff. Do not spawn a reviewer."
        )
    elif submission.is_file():
        if step_id == SEMANTIC_STRATEGY_STEP:
            command = (
                f"semantic-strategy-finalize --run-root {run_root_arg} "
                f"--candidate {candidate_arg}"
            )
        elif step_id == BLUEPRINT_STEP:
            command = (
                f"blueprint-finalize --run-root {run_root_arg} "
                f"--candidate {candidate_arg} --agent-verdict pass"
            )
        elif step_id == SERIES_VERIFY_STEP:
            command = (
                f"series-finalize --run-root {run_root_arg} "
                f"--candidate {candidate_arg}"
            )
        else:
            command = (
                f"final-finalize --run-root {run_root_arg} "
                f"--candidate {candidate_arg}"
            )
        phase = "submitted_review_ready_to_finalize"
        recording.update({
            "recommended_command": command,
            "fresh_subagent_required": False,
            "required_host_recipient": None,
            "spawn_agent_call_from_prepare": None,
            "spawn_receipt_required": False,
            "spawn_unavailable_blocker": None,
            "orchestration_instruction": None,
        })
        step_guide["recording_rule"] = (
            "A hash-bound independent review submission already exists. Run "
            "recording.recommended_command exactly once; do not prepare or spawn "
            "another reviewer."
        )
    else:
        prepare_command = (
            "semantic-strategy-review-prepare"
            if step_id == SEMANTIC_STRATEGY_STEP
            else "blueprint-review-prepare"
            if step_id == BLUEPRINT_STEP
            else "series-review-prepare"
            if step_id == SERIES_VERIFY_STEP
            else "final-review-prepare"
        )
        command = (
            f"{prepare_command} --run-root {run_root_arg} "
            f"--candidate {candidate_arg}"
        )
        phase = "prepared_review_requires_spawn_or_known_handle"
        recording["recommended_command"] = command
        step_guide["recording_rule"] = (
            "A hash-bound managed review preparation exists, but no submission "
            "receipt exists. Runtime cannot inspect host-only reviewer handles. If "
            "this host session already has the non-empty handle returned by an "
            "earlier spawn for this exact preparation, wait or resume only that "
            "handle and do not spawn a duplicate. Otherwise run "
            "recording.recommended_command exactly once with its locked candidate, "
            "then execute only the returned direct spawn_agent contract and preserve "
            "its non-empty task_name, agent_path, agent_thread_id or thread_id. Do "
            "not wait without such a previously returned handle. Once waiting, "
            "keep this parent turn open and repeat long waits after timeouts until "
            "the reviewer is terminal or needs attention. If a known handle is "
            "terminal or aborted without a submission, call "
            "functions.collaboration.followup_task once on that exact handle with "
            "the original subagent prompt and wait again."
        )
    step_guide["recording"] = recording
    step_guide["runtime_managed_resume"] = {
        "status": "ready",
        "phase": phase,
        "preparation_state": str(paths["state"]),
        "preparation_sha256": state.get("preparation_sha256"),
        "locked_candidate": str(candidate),
        "locked_candidate_sha256": state.get("candidate_sha256"),
        "reviewed_candidate_snapshot": (
            str(candidate_snapshot) if candidate_snapshot is not None else None
        ),
        "review_submission": str(submission),
        "durable_review_submission_present": submission.is_file(),
        "reviewer_spawn_evidence_present": submission.is_file(),
        "host_reviewer_handle_visible_to_runtime": False,
        "wait_allowed": submission.is_file(),
        "wait_allowed_with_known_host_handle": not submission.is_file(),
        "required_nonempty_reviewer_handle_before_wait": not submission.is_file(),
        "accepted_spawn_receipt_fields": [
            "task_name",
            "agent_path",
            "agent_thread_id",
            "thread_id",
        ],
        "empty_exported_receiver_ids_are_conclusive": False,
        "recommended_wait_timeout_ms": 120000,
        "repeat_wait_after_timeout_while_running": True,
        "parent_turn_must_remain_open_until_reviewer_terminal": True,
        "terminal_known_handle_recovery": (
            "functions.collaboration.followup_task"
        ),
        "max_followup_attempts_per_terminal_event": 1,
        "missing_submission_blocker": "independent_reviewer_submission_missing",
        "recommended_command": command,
        "blockers": [],
    }


def _apply_semantic_output_repair_handoff(
    root: Path,
    latest_status: str | None,
    step_guide: dict[str, Any],
) -> None:
    """Return failed semantic coverage to the writer without burning retries."""

    if latest_status != "repair_required":
        return
    root = root.resolve()
    repair_budget = _semantic_repair_budget_projection(root)
    step_guide["semantic_repair_budget"] = repair_budget
    if repair_budget.get("status") == "exhausted":
        step_guide["runtime_repair_handoff"] = {
            "status": "blocked",
            "blockers": ["semantic_repair_budget_exhausted"],
            "repair_budget": repair_budget,
        }
        return
    writer_attempts = [
        attempt
        for attempt in load_attempts(root, WRITE_CONTENT_STEP)
        if attempt.get("decision", {}).get("status") == "passed"
    ]
    if not writer_attempts:
        step_guide["runtime_repair_handoff"] = {
            "status": "blocked",
            "blockers": ["passed_writer_candidate_missing"],
        }
        return
    writer_attempt = writer_attempts[-1]
    try:
        candidate, immutable = _prepared_writer_repair_candidate(
            root,
            writer_attempt,
        )
    except (OSError, TypeError, ValueError) as exc:
        step_guide["runtime_repair_handoff"] = {
            "status": "blocked",
            "blockers": ["passed_writer_repair_candidate_invalid:" + str(exc)],
        }
        return

    accepted_sha256 = str(writer_attempt.get("candidate_sha256") or "")
    current_sha256 = sha256_file(candidate) if candidate.is_file() else None
    candidate_state = (
        "accepted_baseline"
        if current_sha256 == accepted_sha256
        else "missing"
        if current_sha256 is None
        else "unregistered_change"
    )
    candidate_arg = shlex.quote(str(candidate))
    run_root_arg = shlex.quote(str(root))
    register_command = (
        f"content-register --run-root {run_root_arg} --content {candidate_arg}"
    )
    step_guide["recording_rule"] = (
        "The semantic checker rejected the exact writer candidate. Do not "
        "resubmit the unchanged completion report and do not consume another "
        "semantic attempt. Preserve a newer mutable edit when candidate_state "
        "is unregistered_change; never overwrite it from the immutable writer "
        "snapshot. Run the baseline command only for accepted_baseline. If the "
        "mutable candidate is missing, recreate it from accepted_immutable_candidate "
        "in one complete file operation. Hand that exact mutable candidate to "
        "content-writing for a prose repair that resolves the reported semantic "
        "blockers. Then run content-register; runtime invalidates write-content "
        "and affected QA steps. Call next-action and resume from write-content."
    )
    step_guide["scope_guard"] = {
        "execute_only_current_step": False,
        "repair_handoff_only": True,
        "allowed_candidate_outputs": [str(candidate)],
        "downstream_outputs_forbidden_until_passed": True,
        "instruction": (
            "Only repair the exact passed writer candidate, register the "
            "revision, and return to runtime navigation."
        ),
    }
    step_guide["recording"] = {
        "recommended_command": (
            register_command
            if candidate_state == "accepted_baseline"
            else f"EDIT_EXACT_WRITER_CANDIDATE {candidate_arg}"
        ),
        "command_sequence": (
            [register_command]
            if candidate_state == "accepted_baseline"
            else []
        ) + [
            f"EDIT_EXACT_WRITER_CANDIDATE {candidate_arg}",
            register_command,
            f"next-action --run-root {run_root_arg}",
        ],
        "issue_producer_identity": None,
        "issue_checker_identity": None,
        "checker_template": None,
        "managed_by_runtime": True,
        "fresh_subagent_required": False,
        "required_host_recipient": None,
    }
    step_guide["runtime_repair_handoff"] = {
        "status": "ready",
        "next_required_action": "baseline_then_repair_writer_candidate",
        "repair_owner_skill": "content-writing",
        "repair_cycle_number": repair_budget.get("used_repair_cycles"),
        "remaining_repair_cycles": repair_budget.get(
            "remaining_repair_cycles"
        ),
        "next_failed_evaluation_will_block": repair_budget.get(
            "next_failed_evaluation_will_block"
        ),
        "candidate_state": candidate_state,
        "locked_candidate": str(candidate),
        "locked_candidate_sha256": accepted_sha256,
        "current_candidate_sha256": current_sha256,
        "accepted_immutable_candidate": str(immutable),
        "baseline_command": (
            register_command if candidate_state == "accepted_baseline" else None
        ),
        "post_edit_registration_command": register_command,
        "candidate_write_contract": (
            "one_complete_file_operation_without_prior_delete_or_truncate"
        ),
        "forbidden_action": "record unchanged semantic candidate again",
        "blockers": [],
    }


def _apply_series_repair_handoff(
    root: Path,
    latest_status: str | None,
    step_guide: dict[str, Any],
) -> None:
    """Return a failed portfolio gate to the exact writer candidate."""

    if latest_status != "repair_required":
        return
    try:
        writer_info = _latest_passed_candidate_info(root, (WRITE_CONTENT_STEP,))
        if writer_info is None:
            raise ValueError("series_writer_candidate_missing")
        writer_attempt, _ = writer_info
        candidate, immutable = _prepared_writer_repair_candidate(
            root,
            writer_attempt,
        )
    except (OSError, TypeError, ValueError) as exc:
        step_guide["runtime_repair_handoff"] = {
            "status": "blocked",
            "blockers": [str(exc)],
        }
        return

    accepted_sha256 = str(writer_attempt.get("candidate_sha256") or "")
    current_sha256 = sha256_file(candidate) if candidate.is_file() else None
    candidate_state = (
        "accepted_baseline"
        if current_sha256 == accepted_sha256
        else "missing"
        if current_sha256 is None
        else "unregistered_change"
    )
    diagnostic_candidate = candidate if candidate.is_file() else immutable

    objective_report = _candidate_objective_report(root, diagnostic_candidate)
    series_blockers: list[str] = []
    try:
        series_pack, _, _, _ = _series_pack_for_run(root)
        sections, section_blockers = _series_portfolio_sections(
            root,
            diagnostic_candidate.read_text(encoding="utf-8"),
        )
        series_blockers.extend(section_blockers)
        if not section_blockers:
            current_report = verify_content_series(series_pack, sections)
            series_blockers.extend(current_report.get("blockers", []))
    except (OSError, TypeError, ValueError) as exc:
        series_blockers.append(
            "series_current_diagnostics_unavailable:" + str(exc)
        )
    candidate_arg = shlex.quote(str(candidate))
    run_root_arg = shlex.quote(str(root))
    register_command = (
        f"content-register --run-root {run_root_arg} --content {candidate_arg}"
    )
    step_guide["recording_rule"] = (
        "The whole-series gate rejected the exact accepted writer portfolio. "
        "Do not rewrite the report or resubmit the unchanged portfolio. Run the "
        "baseline command when present, then repair only the exact mutable writer "
        "candidate so every listed "
        "current series blocker and every per-member objective blocker is resolved, "
        "then run the content-register command. Create or replace the candidate in "
        "one complete file operation; never delete or truncate it first, never edit "
        "the immutable steps/write-content/artifacts snapshot, and never use "
        "content-register --output as a content restore command. Runtime invalidates "
        "write-content and all affected QA steps. Call next-action and resume from "
        "write-content."
    )
    step_guide["scope_guard"] = {
        "execute_only_current_step": False,
        "repair_handoff_only": True,
        "allowed_candidate_outputs": [str(candidate)],
        "downstream_outputs_forbidden_until_passed": True,
        "instruction": (
            "Only repair the exact passed writer portfolio, register the revision, "
            "and return to runtime navigation."
        ),
    }
    step_guide["recording"] = {
        "recommended_command": (
            register_command
            if candidate_state == "accepted_baseline"
            else f"EDIT_EXACT_WRITER_CANDIDATE {candidate_arg}"
        ),
        "command_sequence": (
            [register_command]
            if candidate_state == "accepted_baseline"
            else []
        ) + [
            f"EDIT_EXACT_WRITER_CANDIDATE {candidate_arg}",
            register_command,
            f"next-action --run-root {run_root_arg}",
        ],
        "issue_producer_identity": None,
        "issue_checker_identity": None,
        "checker_template": None,
        "managed_by_runtime": True,
        "fresh_subagent_required": False,
        "required_host_recipient": None,
    }
    step_guide["runtime_repair_handoff"] = {
        "status": "ready",
        "next_required_action": "baseline_then_repair_writer_portfolio",
        "repair_owner_skill": "content-writing",
        "candidate_state": candidate_state,
        "locked_candidate": str(candidate),
        "locked_candidate_sha256": accepted_sha256,
        "current_candidate_sha256": current_sha256,
        "accepted_immutable_candidate": str(immutable),
        "baseline_command": (
            register_command if candidate_state == "accepted_baseline" else None
        ),
        "post_edit_registration_command": register_command,
        "candidate_write_contract": (
            "one_complete_file_operation_without_prior_delete_or_truncate"
        ),
        "series_blockers": series_blockers,
        "objective_report": objective_report,
        "forbidden_action": "record unchanged series report again",
        "blockers": [],
    }


def _series_final_quality_evidence_retry_required(
    attempt: dict[str, Any] | None,
) -> bool:
    if not isinstance(attempt, dict):
        return False
    checker = attempt.get("checker")
    decision = attempt.get("decision")
    if not isinstance(checker, dict) or not isinstance(decision, dict):
        return False
    blockers = checker.get("unresolved_blockers")
    rebuild_prefix = (
        "evidence:semantic_completion:"
        "tz_completion_report_rebuild_failed:"
    )
    allowed_exact = {
        "evidence:semantic_completion_contract_v2_bundle_invalid:"
        "semantic_completion.intake_ref:FileNotFoundError",
        "evidence:semantic_completion_dependency_missing:intake_ref",
    }
    return bool(
        decision.get("status") == "repair_required"
        or decision.get("status") == "blocked"
    ) and bool(
        checker.get("series_portfolio_reuse_attested") is True
        and checker.get("agent_verdict") == "pass"
        and checker.get("deterministic_verdict") == "pass"
        and checker.get("full_material_verdict") == "pass"
        and checker.get("full_material_blockers") == []
        and isinstance(blockers, list)
        and blockers
        and any(
            isinstance(value, str) and value.startswith(rebuild_prefix)
            for value in blockers
        )
        and all(
            isinstance(value, str)
            and (value.startswith(rebuild_prefix) or value in allowed_exact)
            for value in blockers
        )
    )


def _series_final_quality_evidence_recovery_path(root: Path) -> Path:
    return (
        root
        / "repairs"
        / FINAL_QUALITY_STEP
        / "series-semantic-evidence-recovery.json"
    )


def _validate_series_final_quality_evidence_recovery(
    root: Path,
    value: Any,
    *,
    trigger_attempt: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("series_final_quality_evidence_recovery_object_required")
    if (
        value.get("schema_version") != 1
        or value.get("artifact_type")
        != "series_final_quality_semantic_evidence_recovery"
    ):
        raise ValueError("series_final_quality_evidence_recovery_type_invalid")
    claimed = value.get("recovery_sha256")
    unhashed = dict(value)
    unhashed.pop("recovery_sha256", None)
    if claimed != stable_hash(unhashed):
        raise ValueError("series_final_quality_evidence_recovery_hash_mismatch")
    if value.get("trigger_attempt_sha256") != trigger_attempt.get(
        "attempt_sha256"
    ):
        raise ValueError("series_final_quality_evidence_recovery_trigger_mismatch")
    if value.get("candidate_sha256") != trigger_attempt.get("candidate_sha256"):
        raise ValueError("series_final_quality_evidence_recovery_candidate_mismatch")
    bindings = value.get("semantic_bindings")
    if not isinstance(bindings, dict) or "semantic_intake" not in bindings:
        raise ValueError("series_final_quality_evidence_recovery_bindings_missing")
    for key, row in bindings.items():
        if not isinstance(row, dict):
            raise ValueError(
                f"series_final_quality_evidence_recovery_binding_invalid:{key}"
            )
        path = (root / str(row.get("ref") or "")).resolve()
        if (
            root not in path.parents
            or not path.is_file()
            or _path_contains_symlink(path, root)
            or sha256_file(path) != row.get("file_sha256")
            or path.stat().st_size != row.get("byte_size")
        ):
            raise ValueError(
                f"series_final_quality_evidence_recovery_binding_changed:{key}"
            )
    intake_path = (
        root / str(bindings["semantic_intake"].get("ref") or "")
    ).resolve()
    try:
        load_seomeat_tz_bundle(intake_path, hydrate=True)
    except (ValueError, FileNotFoundError, OSError) as exc:
        raise ValueError(
            "series_final_quality_evidence_recovery_intake_invalid:"
            + type(exc).__name__
        ) from exc
    return value


def _series_final_quality_evidence_recovery(
    root: Path,
    trigger_attempt: dict[str, Any],
) -> dict[str, Any] | None:
    path = _series_final_quality_evidence_recovery_path(root)
    if not path.is_file():
        return None
    try:
        return _validate_series_final_quality_evidence_recovery(
            root,
            read_data(path),
            trigger_attempt=trigger_attempt,
        )
    except (ValueError, FileNotFoundError, OSError):
        return None


def _prepare_series_final_quality_evidence_recovery(
    root: Path,
    trigger_attempt: dict[str, Any],
) -> dict[str, Any] | None:
    if not _series_final_quality_evidence_retry_required(trigger_attempt):
        return None
    path = _series_final_quality_evidence_recovery_path(root)
    if path.is_file():
        return _series_final_quality_evidence_recovery(root, trigger_attempt)
    attempts = load_attempts(root, FINAL_QUALITY_STEP)
    if (
        not attempts
        or attempts[-1].get("attempt_sha256")
        != trigger_attempt.get("attempt_sha256")
        or len(attempts) != 3
    ):
        return None
    _, candidate = _latest_writer_source_candidate(root)
    if sha256_file(candidate) != trigger_attempt.get("candidate_sha256"):
        return None
    evidence_inputs = _final_review_evidence_inputs(root, candidate)
    semantic_keys = (
        "semantic_completion_report",
        "semantic_writer_pack",
        "semantic_reconciliation",
        "semantic_intake",
        "semantic_design",
        "semantic_coverage_report",
    )
    if any(key not in evidence_inputs for key in semantic_keys):
        return None
    bindings: dict[str, dict[str, Any]] = {}
    for key in semantic_keys:
        evidence_path = Path(evidence_inputs[key]).resolve()
        if (
            root not in evidence_path.parents
            or not evidence_path.is_file()
            or _path_contains_symlink(evidence_path, root)
        ):
            return None
        bindings[key] = {
            "ref": evidence_path.relative_to(root).as_posix(),
            "file_sha256": sha256_file(evidence_path),
            "byte_size": evidence_path.stat().st_size,
        }
    state: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "series_final_quality_semantic_evidence_recovery",
        "trigger_attempt_sha256": trigger_attempt["attempt_sha256"],
        "candidate_sha256": trigger_attempt["candidate_sha256"],
        "superseded_attempt_sha256s": [
            attempt["attempt_sha256"]
            for attempt in attempts
            if _series_final_quality_evidence_retry_required(attempt)
        ],
        "attempt_count_before_recovery": len(attempts),
        "one_additional_protocol_attempt_allowed": True,
        "candidate_change_required": False,
        "portfolio_reviewer_relaunch_required": False,
        "semantic_bindings": bindings,
        "recovered_at": datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat(),
    }
    state["recovery_sha256"] = stable_hash(state)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, state)
    return _validate_series_final_quality_evidence_recovery(
        root,
        state,
        trigger_attempt=trigger_attempt,
    )


def _series_final_quality_recovery_decision_attempts(
    root: Path,
    attempts: list[dict[str, Any]],
) -> list[dict[str, Any]] | None:
    if len(attempts) != 4:
        return None
    current = attempts[-1]
    linkage = current.get("runtime_evidence_recovery")
    if not isinstance(linkage, dict):
        return None
    trigger = attempts[-2]
    recovery = _series_final_quality_evidence_recovery(root, trigger)
    if recovery is None:
        return None
    receipt_path = _series_final_quality_evidence_recovery_path(root)
    expected_linkage = {
        "receipt_ref": receipt_path.relative_to(root).as_posix(),
        "receipt_sha256": recovery["recovery_sha256"],
        "trigger_attempt_sha256": recovery["trigger_attempt_sha256"],
        "superseded_attempt_sha256s": list(
            recovery["superseded_attempt_sha256s"]
        ),
    }
    if linkage != expected_linkage:
        return None
    if (
        recovery.get("attempt_count_before_recovery") != 3
        or recovery.get("one_additional_protocol_attempt_allowed") is not True
    ):
        return None
    superseded = set(recovery["superseded_attempt_sha256s"])
    if not superseded:
        return None
    prior_by_sha = {
        attempt.get("attempt_sha256"): attempt for attempt in attempts[:-1]
    }
    if not superseded.issubset(prior_by_sha):
        return None
    if any(
        not _series_final_quality_evidence_retry_required(prior_by_sha[value])
        for value in superseded
    ):
        return None
    return [
        attempt
        for attempt in attempts[:-1]
        if attempt.get("attempt_sha256") not in superseded
    ] + [current]


def _complete_current_runtime_owned_step(
    root: Path,
    step_id: str,
    route: dict[str, Any],
) -> dict[str, Any] | None:
    parser_steps = {
        str(value)
        for value in route.get("resolved_tz_parser_steps", [])
        if isinstance(value, str) and value
    }
    if step_id == "apply-standalone-context":
        return _complete_automatic_file_step(
            root,
            step_id,
            root / "inputs" / "standalone-context.yaml",
        )
    if step_id in {"classify-and-route", "detect-seo-tz-format"}:
        return _complete_automatic_file_step(
            root,
            step_id,
            root / "route-card.yaml",
        )
    if step_id in parser_steps:
        return _complete_automatic_tz_parser_step(root, step_id)
    if step_id == "normalize-seo-tz-contract":
        return _complete_automatic_tz_normalization_step(root)
    if step_id == "change-impact-analysis":
        return _complete_automatic_change_impact_step(root)
    if step_id == WRITER_POLICY_STEP:
        return _complete_automatic_writer_policy_step(root)
    if step_id == SEMANTIC_QUERY_STEP and _supplied_tz_fast_route_active(root):
        return _complete_automatic_supplied_tz_query_step(root)["attempt"]
    if step_id == SEMANTIC_STRATEGY_STEP and _supplied_tz_fast_route_active(root):
        return _complete_automatic_semantic_strategy_step(root)["attempt"]
    return None


def _runtime_auto_failure_navigation(
    root: Path,
    step_id: str,
    error: Exception,
) -> dict[str, Any]:
    contract = load_skill_contracts().get(step_id, {})
    code = (
        f"runtime_auto_step_failed:{step_id}:"
        f"{type(error).__name__}:{str(error)[:320]}"
    )
    return {
        "schema_version": 1,
        "action": "blocked",
        "run_status": "blocked",
        "terminal": True,
        "next_step": step_id,
        "owner_skill": contract.get("owner_skill"),
        "blocking_now": [code],
        "blocked_steps": [step_id],
        "can_continue_steps": [],
        "runtime_error": {
            "step_id": step_id,
            "error_type": type(error).__name__,
            "error_message": str(error)[:1000],
            "run_state_preserved": True,
            "installed_plugin_mutation_forbidden": True,
        },
        "instruction": (
            "Stop this content run without editing the installed plugin or "
            "submitting another step artifact. Report the runtime defect. "
            "After a fixed plugin is installed, resume this same Run Pack with "
            "advance-until-model."
        ),
    }


def next_action(run_root: str | Path) -> dict[str, Any]:
    """Return one short, deterministic host action for an existing Run Pack.

    The host must execute only this action and call the navigator again.  This
    prevents manual reconstruction of the whole route and gives terminal runs
    an explicit stop signal.
    """

    root = Path(run_root).resolve()
    if not root.is_dir():
        raise ValueError(f"run_root_missing:{root}")
    content_revision_repair = _repair_legacy_content_revision_invalidation(root)
    semantic_budget_repair = _repair_legacy_semantic_repair_budget(root)
    integrity = verify_run_integrity(root)
    terminal_report_repair: dict[str, Any] | None = None
    if integrity["blockers"]:
        try:
            terminal_report_repair = _repair_stale_automatic_terminal_report(
                root,
                integrity,
            )
        except (ValueError, FileNotFoundError, RuntimeError, OSError):
            terminal_report_repair = None
        if terminal_report_repair is not None:
            integrity = verify_run_integrity(root)
    if integrity["blockers"]:
        result = {
            "schema_version": 1,
            "action": "repair_integrity",
            "run_status": "blocked",
            "terminal": False,
            "next_step": None,
            "owner_skill": "content-system-router",
            "blocking_now": list(integrity["blockers"]),
            "blocked_steps": [],
            "can_continue_steps": [],
            "integrity": integrity,
            "instruction": "Repair only the listed integrity blockers, then call next-action again.",
        }
        auto_repairs = [
            repair
            for repair in (
                content_revision_repair,
                semantic_budget_repair,
                terminal_report_repair,
            )
            if repair is not None
        ]
        if auto_repairs:
            result["runtime_auto_repaired"] = auto_repairs
        return result
    status = read_data(root / "status.yaml")
    route = read_data(root / "route-card.yaml")
    active_steps = [
        str(step.get("id"))
        for step in route.get("steps", [])
        if step.get("status") not in {"not_applicable", "deferred"}
    ]
    route_by_id = {
        str(step.get("id")): step
        for step in route.get("steps", [])
        if isinstance(step, dict) and step.get("id")
    }
    contracts = load_skill_contracts()
    blocked_steps = [
        step_id
        for step_id in active_steps
        if step_id in set(status.get("blocked_steps", []))
    ]
    blocked_series_evidence_recovery: dict[str, Any] | None = None
    if (
        blocked_steps == [FINAL_QUALITY_STEP]
        and SERIES_VERIFY_STEP in active_steps
    ):
        blocked_final_attempts = load_attempts(root, FINAL_QUALITY_STEP)
        if blocked_final_attempts:
            try:
                blocked_series_evidence_recovery = (
                    _prepare_series_final_quality_evidence_recovery(
                        root,
                        blocked_final_attempts[-1],
                    )
                )
            except (ValueError, FileNotFoundError, RuntimeError, OSError):
                blocked_series_evidence_recovery = None
    semantic_repair_budget: dict[str, Any] | None = None
    if SEMANTIC_OUTPUT_STEP in active_steps:
        semantic_attempts = _persisted_semantic_output_attempts(root)
        if semantic_attempts:
            semantic_budget_path = root / SEMANTIC_REPAIR_BUDGET_REF
            semantic_repair_budget = (
                read_data(semantic_budget_path)
                if semantic_budget_path.is_file()
                else _write_semantic_repair_budget(root)
            )
    if (
        semantic_repair_budget is not None
        and semantic_repair_budget.get("status") == "exhausted"
        and SEMANTIC_OUTPUT_STEP not in blocked_steps
    ):
        return {
            "schema_version": 1,
            "action": "blocked",
            "run_status": "blocked",
            "terminal": True,
            "next_step": SEMANTIC_OUTPUT_STEP,
            "owner_skill": contracts.get(SEMANTIC_OUTPUT_STEP, {}).get(
                "owner_skill"
            ),
            "blocking_now": ["semantic_repair_budget_exhausted"],
            "blocked_steps": [SEMANTIC_OUTPUT_STEP],
            "can_continue_steps": [],
            "execution_count": len(semantic_attempts),
            "max_repair_cycles": SEMANTIC_REPAIR_MAX_CYCLES,
            "semantic_repair_budget": semantic_repair_budget,
            "text_delivery": {
                "full_latest_candidate_required_when_available": True,
                "file_link_alone_forbidden": True,
                "runtime_status_label_required": True,
                "handoff_command": (
                    "text-handoff --run-root " + shlex.quote(str(root))
                ),
            },
            "instruction": (
                "Stop the automatic semantic repair loop and preserve the "
                "current candidate plus its diagnostics. Ask the user to "
                "increase the content budget, relax semantic density, change "
                "the semantic strategy, or start an explicitly revised run."
            ),
        }

    if status.get("status") == "passed" and not blocked_steps:
        material_report = root / "reports" / "material-report.md"
        if not material_report.is_file():
            return {
                "schema_version": 1,
                "action": "repair_integrity",
                "run_status": "blocked",
                "terminal": False,
                "next_step": "build-material-report",
                "owner_skill": "content-reporting-learning",
                "blocking_now": ["material_report_markdown_missing"],
                "blocked_steps": [],
                "can_continue_steps": ["build-material-report"],
                "instruction": (
                    "Build and validate the runtime material report, then call "
                    "next-action again."
                ),
            }
        return {
            "schema_version": 1,
            "action": "done",
            "run_status": "passed",
            "terminal": True,
            "next_step": None,
            "owner_skill": None,
            "blocking_now": [],
            "blocked_steps": [],
            "can_continue_steps": [],
            "completion_guard": {
                "may_claim_ready": True,
                "required_final_report": "reports/material-report.md",
                "full_accepted_text_required_inline": True,
                "file_link_alone_forbidden": True,
                "text_handoff_receipt_required": True,
                "required_command": (
                    "text-handoff --run-root " + shlex.quote(str(root))
                ),
            },
            "instruction": (
                "Run completion_guard.required_command once, then include its "
                "complete content field inline in the user response together "
                "with the short runtime status. A file link or material report "
                "without the text is not a delivery."
            ),
        }

    if blocked_steps and blocked_series_evidence_recovery is None:
        blocked_step = blocked_steps[0]
        attempts = load_attempts(root, blocked_step)
        latest = attempts[-1] if attempts else {}
        blockers = latest.get("decision", {}).get("blocker_codes", [])
        result = {
            "schema_version": 1,
            "action": "blocked",
            "run_status": "blocked",
            "terminal": True,
            "next_step": blocked_step,
            "owner_skill": contracts.get(blocked_step, {}).get("owner_skill"),
            "blocking_now": list(blockers),
            "blocked_steps": blocked_steps,
            "can_continue_steps": [],
            "execution_count": len(attempts),
            "max_executions": contracts.get(blocked_step, {}).get("max_executions"),
            "text_delivery": {
                "full_latest_candidate_required_when_available": True,
                "file_link_alone_forbidden": True,
                "runtime_status_label_required": True,
                "handoff_command": (
                    "text-handoff --run-root " + shlex.quote(str(root))
                ),
            },
            "instruction": "Stop the automatic loop and hand off the listed blocker; do not replay passed steps.",
        }
        if (
            blocked_step == SEMANTIC_OUTPUT_STEP
            and "semantic_repair_budget_exhausted" in blockers
        ):
            result["semantic_repair_budget"] = (
                semantic_repair_budget
                or _semantic_repair_budget_projection(root)
            )
            result["max_repair_cycles"] = SEMANTIC_REPAIR_MAX_CYCLES
            result["instruction"] = (
                "Stop the automatic semantic repair loop and preserve the "
                "current candidate plus its diagnostics. Ask the user to "
                "increase the content budget, relax semantic density, change "
                "the semantic strategy, or start an explicitly revised run."
            )
        return result

    current = (
        FINAL_QUALITY_STEP
        if blocked_series_evidence_recovery is not None
        else status.get("current_step")
    )
    if current not in active_steps:
        return {
            "schema_version": 1,
            "action": "repair_status",
            "run_status": str(status.get("status", "in_progress")),
            "terminal": False,
            "next_step": None,
            "owner_skill": "content-system-router",
            "blocking_now": ["current_step_missing_or_invalid"],
            "blocked_steps": [],
            "can_continue_steps": [],
            "instruction": "Refresh the Run Pack status, then call next-action again.",
        }

    if not load_attempts(root, str(current)):
        try:
            automatic_attempt = _complete_current_runtime_owned_step(
                root,
                str(current),
                route,
            )
        except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
            return _runtime_auto_failure_navigation(root, str(current), exc)
        if automatic_attempt is not None:
            following = next_action(root)
            completed = list(following.get("runtime_auto_completed", []))
            completed.insert(0, {
                "step_id": str(current),
                "attempt_sha256": automatic_attempt.get("attempt_sha256"),
                "decision": automatic_attempt.get("decision", {}).get("status"),
            })
            following["runtime_auto_completed"] = completed
            return following

    attempts = load_attempts(root, str(current))
    latest_status = (
        attempts[-1].get("decision", {}).get("status") if attempts else None
    )
    action = "repair_step" if latest_status == "repair_required" else "execute_step"
    series_final_quality_evidence_retry = bool(
        current == FINAL_QUALITY_STEP
        and SERIES_VERIFY_STEP in active_steps
        and _series_final_quality_evidence_retry_required(
            attempts[-1] if attempts else None
        )
    )
    if series_final_quality_evidence_retry:
        action = "execute_step"
    series_atomic_state_retry = (
        _series_atomic_state_review_retry(
            root,
            attempts[-1] if attempts else None,
        )
        if current == SERIES_VERIFY_STEP
        else None
    )
    if series_atomic_state_retry is not None:
        action = "execute_step"
    route_step = route_by_id.get(str(current), {})
    contract = contracts.get(str(current), {})
    seo_tz_active = bool(
        set(active_steps)
        & {
            "generate-seo-task",
            "parse-seomeat-general-report",
            "parse-seomeat-competitor-tz",
            "parse-seomeat-recommended-phrases",
            "parse-seomeat-recommended-phrases-report",
            "parse-seomeat-zone-semantic-report",
            "normalize-seo-tz-contract",
        }
    )
    semantic_query_bootstrap = (
        "generate-seo-task" in active_steps
        and "normalize-seo-tz-contract" not in active_steps
    )
    step_guide = _agent_step_guide(
        contract,
        route_step,
        seo_tz_active=seo_tz_active,
        semantic_query_bootstrap=semantic_query_bootstrap,
    )
    incremental_recheck = _latest_incremental_recheck(root)
    if incremental_recheck is not None:
        step_guide["incremental_recheck"] = incremental_recheck
        if incremental_recheck.get("model_review_scope") == "changed_blocks_only":
            step_guide["recording_rule"] = (
                "This is a local prose revision. Reuse hash-bound reviews for "
                "preserved blocks and inspect only incremental_recheck.semantic_"
                "review_block_ids plus incremental_recheck.redundancy_pairs. "
                "Runtime separately performs a full deterministic semantic scan, "
                "so do not relaunch a whole-document model review. "
                + str(step_guide.get("recording_rule", ""))
            )
        elif incremental_recheck.get("model_review_scope") == "none":
            step_guide["recording_rule"] = (
                "This revision has no model-review scope. Reuse preserved prose, "
                "fact and semantic evidence; do not relaunch their reviewers. "
                + str(step_guide.get("recording_rule", ""))
            )
    supplied_tz_policy = route.get("supplied_seo_tz_policy")
    if isinstance(supplied_tz_policy, dict) and supplied_tz_policy.get("active"):
        step_guide["supplied_seo_tz_policy"] = supplied_tz_policy
        if current in {
            "build-semantic-query-set",
            "select-semantic-competitors",
            "research-semantic-competitors",
            RESEARCH_EVIDENCE_STEP,
        }:
            step_guide["recording_rule"] = (
                "The supplied SEOMEAT TZ is the authoritative closed SEO "
                "inventory. Do not add keywords, demand targets, competitor "
                "phrases or new SEO requirements. Competitor work may improve "
                "content context, structure and factual research only. Missing "
                "TZ fields are intentional and must stay not_applicable. "
                + str(step_guide.get("recording_rule", ""))
            )
    if current == "capture-current-content":
        step_guide["page_acquisition_policy"] = {
            "direct_fetch_max_attempts": 1,
            "fallback_order": [
                "hosted_browser_or_search",
                "user_supplied_export",
            ],
            "repeat_same_network_failure_forbidden": True,
            "full_source_attestation_required": True,
            "challenge_or_partial_capture_is_terminal_blocker": True,
        }
        step_guide["recording_rule"] = (
            "Attempt one direct page fetch only. On DNS, timeout, access or "
            "challenge failure, switch immediately to the hosted browser/search "
            "capability; if that cannot return the full page, request a user "
            "export. Never repeat the same curl or DNS attempt. A summary is not "
            "a source snapshot. "
            + str(step_guide.get("recording_rule", ""))
        )
    if current == BLUEPRINT_STEP:
        semantic_info = _latest_passed_candidate_info(
            root,
            (SEMANTIC_STRATEGY_STEP,),
        )
        semantic_hash, _, semantic_blockers = _semantic_strategy_runtime_binding(root)
        if semantic_info is not None and semantic_hash and not semantic_blockers:
            _, semantic_path = semantic_info
            projection_path, projection_sha256 = (
                _materialize_writer_semantic_projection(
                    root,
                    semantic_path,
                    semantic_hash,
                )
            )
            step_guide["runtime_required_inputs"] = {
                "semantic_projection_path": str(projection_path),
                "semantic_projection_sha256": projection_sha256,
                "source_writer_ready_semantic_pack_sha256": semantic_hash,
            }
            step_guide["recording_rule"] = (
                "Read the runtime semantic_projection_path for blueprint work. "
                "It contains every active writing obligation and is hash-bound "
                "to the full writer-ready sidecar. Do not load the full semantic "
                "pack, source XLSX, ledgers or excluded inventory into model "
                "context. Runtime retains those bytes for deterministic checks. "
                + str(step_guide.get("recording_rule", ""))
            )
    _apply_managed_review_resume(
        root,
        str(current),
        len(attempts) + 1,
        step_guide,
    )
    if current == SEMANTIC_OUTPUT_STEP:
        _apply_semantic_output_repair_handoff(
            root,
            latest_status,
            step_guide,
        )
    if current == SERIES_VERIFY_STEP and series_atomic_state_retry is None:
        _apply_series_repair_handoff(
            root,
            latest_status,
            step_guide,
        )
    if current == SEMANTIC_STRATEGY_STEP:
        architecture_info = _latest_passed_candidate_info(
            root,
            (SEMANTIC_ARCHITECTURE_STEP,),
        )
        intake, source_binding, source_blockers = _latest_semantic_fitness_source(
            root,
            _active_run_steps(root),
        )
        del intake
        architecture_attempt: dict[str, Any] = {}
        architecture_path: Path | None = None
        architecture_design_sha256: str | None = None
        if architecture_info is not None:
            architecture_attempt, architecture_path = architecture_info
            try:
                architecture_payload = read_data(architecture_path)
            except Exception:
                architecture_payload = {}
            if isinstance(architecture_payload, dict):
                value = architecture_payload.get("design_sha256")
                if isinstance(value, str) and value:
                    architecture_design_sha256 = value
        source_ref = source_binding.get("source_candidate_ref")
        source_path = root / str(source_ref) if source_ref else None
        latest_checker_blockers = (
            list(attempts[-1].get("checker", {}).get("unresolved_blockers", []))
            if attempts
            and isinstance(attempts[-1].get("checker"), dict)
            and isinstance(
                attempts[-1].get("checker", {}).get("unresolved_blockers"),
                list,
            )
            else []
        )
        step_guide["runtime_required_inputs"] = {
            "required_candidate_artifact_type": "writer_ready_semantic_pack",
            "semantic_design_path": (
                str(architecture_path) if architecture_path is not None else None
            ),
            "semantic_design_candidate_sha256": architecture_attempt.get(
                "candidate_sha256"
            ),
            "semantic_design_sha256": architecture_design_sha256,
            "normalized_semantic_intake_path": (
                str(source_path) if source_path is not None else None
            ),
            "latest_checker_blockers": latest_checker_blockers,
            "input_resolution_blockers": sorted(set(source_blockers)),
        }
        step_guide["strategy_review_contract"] = {
            "candidate_field": "strategy_review_projection",
            "fresh_checker_required": False,
            "full_candidate_forbidden": True,
            "instruction": (
                "Runtime validates complete item distribution and the existing "
                "exclusion inventory. Semantic Fitness relevance is final and is "
                "never reopened here. No reviewer or model repair is required."
            ),
        }
        writer_ready_path = root / "work" / "writer-ready-semantic-pack.json"
        writer_ready_command = (
            "semantic-writer-ready --intake "
            f"{shlex.quote(str(source_path))} --design "
            f"{shlex.quote(str(architecture_path))} --run-root "
            f"{shlex.quote(str(root))} --output "
            f"{shlex.quote(str(writer_ready_path))}"
        )
        prepare_command = (
            "semantic-strategy-review-prepare --run-root "
            f"{shlex.quote(str(root))} --candidate "
            f"{shlex.quote(str(writer_ready_path))}"
        )
        finalize_command = (
            "semantic-strategy-finalize --run-root "
            f"{shlex.quote(str(root))} --candidate "
            f"{shlex.quote(str(writer_ready_path))}"
        )
        step_guide["recording"] = {
            "recommended_command": writer_ready_command,
            "command_sequence": [
                writer_ready_command,
                prepare_command,
                finalize_command,
            ],
            "managed_by_runtime": True,
            "fresh_subagent_required": False,
            "required_host_recipient": None,
            "spawn_receipt_required": False,
        }
        step_guide["recording_rule"] = (
            "Run the exact three-command sequence. It builds the writer-ready "
            "pack, validates complete distribution deterministically and records "
            "the step. Do not call --help, spawn a reviewer, reopen relevance, "
            "issue identities or call record-step manually."
        )
    if current == RESEARCH_EVIDENCE_STEP:
        semantic_sha, required_unit_ids, semantic_blockers = (
            _semantic_strategy_runtime_binding(root)
        )
        step_guide["runtime_required_inputs"] = {
            "semantic_strategy_sha256": semantic_sha,
            "required_research_unit_ids": sorted(required_unit_ids or set()),
            "required_research_unit_count": len(required_unit_ids or set()),
            "input_resolution_blockers": sorted(set(semantic_blockers)),
        }
        step_guide["recording_rule"] = (
            "The research plan and writer handoff must each cover exactly every "
            "required_research_unit_id listed in runtime_required_inputs. Use "
            "those IDs verbatim; aspect IDs are not substitutes. Execute every "
            "lane query through the host WebSearch tool before finalizing. "
            "When using apply_patch to create or repair the research JSON, "
            "write that path as one complete file operation in the call; never "
            "target the same file with multiple Add File or Update File "
            "operations. If "
            "only host telemetry is missing, execute the exact blocker queries "
            "and rerun the unchanged candidate; do not fake a JSON edit. "
            + str(step_guide.get("recording_rule", ""))
        )
    if current == RATING_STEP:
        requested_count = _requested_rating_candidate_count(
            read_data(root / "request.yaml")
        )
        step_guide["runtime_required_inputs"] = {
            "required_candidate_artifact_type": "rating_calculation",
            "requested_candidate_count": (
                requested_count.get("count")
                if requested_count is not None
                else None
            ),
            "requested_candidate_count_evidence": requested_count,
        }
        step_guide["recording_rule"] = (
            "Submit the self-hashed schema-v2 rating_calculation produced from "
            "the complete frozen candidate universe. When "
            "runtime_required_inputs.requested_candidate_count is set, the "
            "candidate_universe_count must equal it exactly; omitted candidates "
            "cannot be repaired by prose later. "
            + str(step_guide.get("recording_rule", ""))
        )
    if (
        current == FINAL_QUALITY_STEP
        and SERIES_VERIFY_STEP in active_steps
        and action == "execute_step"
    ):
        _, series_candidate = _latest_writer_source_candidate(root)
        run_root_arg = shlex.quote(str(root))
        candidate_arg = shlex.quote(str(series_candidate))
        step_guide["recording_rule"] = (
            "The passed verify-content-series attempt already contains the one "
            "independent portfolio checker result for both final repetition and "
            "full-series acceptance. Run recording.recommended_command for the "
            "current final-quality attempt. Runtime revalidates and binds that same "
            "report with semantic completion; do not run final-review-prepare and do "
            "not launch a second independent content reviewer."
        )
        step_guide["recording"] = {
            "recommended_command": (
                f"series-final-quality-finalize --run-root {run_root_arg} "
                f"--candidate {candidate_arg}"
            ),
            "issue_producer_identity": None,
            "issue_checker_identity": None,
            "checker_template": None,
            "managed_by_runtime": True,
            "fresh_subagent_required": False,
            "required_host_recipient": None,
            "reuses_series_portfolio_checker": True,
            "second_independent_content_reviewer_forbidden": True,
        }
    repair_context: dict[str, Any] | None = None
    if current == FINAL_QUALITY_STEP and action == "repair_step":
        report_path = _latest_final_redundancy_report_path(root)
        report = read_data(report_path) if report_path is not None else {}
        repair_context = {
            "candidate_sha256": attempts[-1].get("candidate_sha256"),
            "final_report": str(report_path) if report_path is not None else None,
            "full_material_verdict": report.get("full_material_verdict"),
            "full_material_rationale": report.get("full_material_rationale"),
            "full_material_blockers": report.get("full_material_blockers", []),
        }
        step_guide["recording_rule"] = (
            "Run final-repair-prepare before changing the candidate, read its exact "
            "final report and writer input paths, repair only the listed blockers, "
            "then run final-repair-register. Follow the returned next_action through "
            "the invalidated checks. Do not rerun final-review-prepare on the "
            "unchanged failed candidate."
        )
        step_guide["recording"] = {
            "recommended_command": (
                "final-repair-prepare --run-root RUN_ROOT --candidate OUTPUT_PATH"
            ),
            "issue_producer_identity": None,
            "issue_checker_identity": None,
            "checker_template": None,
            "managed_by_runtime": True,
            "fresh_subagent_required": False,
            "candidate_hash_rule": (
                "The repair registration must bind a candidate hash different "
                "from the failed final candidate."
            ),
        }
    result = {
        "schema_version": 1,
        "action": action,
        "run_status": (
            "in_progress"
            if blocked_series_evidence_recovery is not None
            else str(status.get("status", "in_progress"))
        ),
        "terminal": False,
        "next_step": current,
        "owner_skill": contract.get("owner_skill"),
        "verifier_type": route_step.get("verifier_type"),
        "dedicated_subagent_required": (
            route_step.get("dedicated_subagent_required") is True
        ),
        "blocking_now": (
            list(attempts[-1].get("decision", {}).get("blocker_codes", []))
            if attempts
            else []
        ),
        "blocked_steps": [],
        "can_continue_steps": [current],
        "execution_count": len(attempts),
        "max_executions": contract.get("max_executions"),
        "step_guide": step_guide,
        "completion_guard": {
            "may_claim_ready": False,
            "required_terminal_action": "done",
            "required_final_report": "reports/material-report.md",
            "full_latest_candidate_required_when_responding": True,
            "file_link_alone_forbidden": True,
            "runtime_status_label_required": True,
            "instruction": (
                "Do not claim completion from a draft or diagnostic report. "
                "Continue the runtime loop until next-action returns done."
            ),
        },
        "instruction": (
            "Prepare and register the content repair, then follow the returned "
            "next_action through every invalidated check."
            if repair_context is not None
            else "Repair only this step and run its finalizer. Execute the "
            "authoritative next_action returned by that command; do not call "
            "next-action again unless resuming after an interruption."
            if action == "repair_step"
            else "Execute only this step and run its finalizer. Execute the "
            "authoritative next_action returned by that command; do not call "
            "next-action again unless resuming after an interruption."
        ),
    }
    result["step_contract"] = _persist_agent_step_guide(
        root,
        str(current),
        len(attempts) + 1,
        step_guide,
    )
    if repair_context is not None:
        result["repair_context"] = repair_context
    if series_final_quality_evidence_retry:
        result["runtime_evidence_retry"] = {
            "status": "ready",
            "reason": "series_final_quality_semantic_evidence_rebuild_failed",
            "candidate_change_required": False,
            "portfolio_reviewer_relaunch_required": False,
        }
        if blocked_series_evidence_recovery is not None:
            result["runtime_evidence_retry"].update({
                "protocol_recovery": True,
                "one_additional_protocol_attempt_allowed": True,
                "receipt": str(
                    _series_final_quality_evidence_recovery_path(root)
                ),
                "receipt_sha256": blocked_series_evidence_recovery[
                    "recovery_sha256"
                ],
                "superseded_attempt_sha256s": list(
                    blocked_series_evidence_recovery[
                        "superseded_attempt_sha256s"
                    ]
                ),
            })
    if series_atomic_state_retry is not None:
        result["runtime_series_plan_retry"] = series_atomic_state_retry
    auto_repairs = [
        repair
        for repair in (content_revision_repair, terminal_report_repair)
        if repair is not None
    ]
    if auto_repairs:
        result["runtime_auto_repaired"] = auto_repairs
    return result

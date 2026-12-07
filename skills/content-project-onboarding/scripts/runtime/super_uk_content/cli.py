from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from typing import Any

try:  # pragma: no cover - exercised on POSIX CI and Windows hosts separately.
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

try:  # pragma: no cover - unavailable on POSIX.
    import msvcrt
except ImportError:  # pragma: no cover
    msvcrt = None  # type: ignore[assignment]

from .batch import build_batch_dashboard, init_batch_run_packs, plan_batch, validate_batch_plan
from .author_layer import verify_author_layer
from .completion_report import (
    build_tz_completion_report,
    render_tz_completion_report_markdown,
    validate_tz_completion_report,
)
from .context import resolve_context_scope
from .evidence import verify_evidence_pack
from .execution_identity import (
    empty_execution_identity_ledger,
    issue_execution_identity,
)
from .knowledge import (
    ALLOWED_SCOPES,
    index_knowledge_sources,
    knowledge_query_from_request,
    knowledge_scopes_from_request,
    retrieve_knowledge_context,
)
from .learning import (
    apply_project_correction,
    attest_ab_environment,
    import_training_reference,
    prepare_blind_ab,
    prepare_project_learning_intake,
    prepare_training_review_receipt,
    preview_project_correction,
    record_ab_verdict,
    rollback_project_correction,
    submit_project_learning_review,
    verify_training_review_hashes,
)
from .language import deterministic_language_check
from .html_delivery import build_html_delivery
from .morphology import check_semantic_coverage
from .objective import objective_text_check
from .project_pack import (
    STORAGE_SCOPES,
    checkpoint_project_onboarding,
    create_run_pack,
    diagnose_project_pack,
    init_project,
    load_project_pack,
    migrate_project_pack,
    project_onboarding_status,
    repair_project_pack,
    save_project_brief,
    validate_project_root,
)
from .reports import build_material_report, build_text_handoff, reflect_on_run
from .research import (
    validate_public_citation_projection,
    validate_research_query_plan,
)
from .ratings import calculate_rating
from .routing import build_route_plan, validate_material_request_fields
from .run_pack import (
    _normalized_generated_seo_task_intake,
    advance_until_model,
    bootstrap_standalone_run,
    finalize_blueprint_step,
    finalize_current_step,
    finalize_final_review,
    finalize_research_step,
    finalize_semantic_architecture_step,
    finalize_semantic_fitness_step,
    finalize_semantic_query_step,
    finalize_semantic_output_step,
    finalize_semantic_strategy_step,
    finalize_series_final_quality,
    finalize_series_review,
    finalize_writer_step,
    finalize_noop_visual_plan,
    next_action,
    merge_semantic_output_review_chunks,
    merge_semantic_fitness_review_chunks,
    prepare_blueprint_review,
    prepare_final_repair,
    prepare_final_review,
    prepare_semantic_fitness_step,
    prepare_semantic_architecture_step,
    prepare_semantic_query_step,
    prepare_semantic_output_step,
    prepare_semantic_strategy_review,
    prepare_series_review,
    prepare_writer_step,
    repair_semantic_strategy_candidate,
    record_step_attempt,
    register_final_repair,
    register_content_revision,
    direct_step_action,
    resolve_run_visual_branch,
    restore_canonical_run_route,
    resume_point,
    semantic_fitness_task_context_from_run,
    submit_blueprint_review,
    submit_final_review,
    submit_semantic_strategy_review,
    submit_series_review,
)
from .run_evidence import build_recovery_package, restore_recovery_package
from .semantic_design import (
    NORMALIZED_INTAKE,
    SEMANTIC_DESIGN,
    build_final_semantic_reconciliation,
    build_resolved_semantic_fitness_review,
    build_semantic_architecture_projection,
    build_semantic_design_from_draft,
    build_semantic_fitness_candidate,
    build_semantic_fitness_review_gate,
    build_semantic_query_projection,
    build_writer_ready_semantic_export,
    rebuild_final_coverage_from_text,
    semantic_fitness_independent_review_projection,
    semantic_fitness_model_projection,
    validate_normalized_intake,
    validate_final_semantic_reconciliation,
    validate_semantic_design,
    validate_semantic_fitness_review,
    validate_writer_ready_semantic_pack,
    writer_pack_coverage_requirements,
)
from .semantic_redundancy import prepare_redundancy_task, verify_redundancy_review
from .seo_tz import (
    detect_seomeat_format,
    load_seomeat_tz_bundle,
    verify_tz_contract,
    write_seomeat_tz_bundle,
)
from .tz_projection import (
    build_competitor_url_projection,
    build_tz_topic_bootstrap,
)
from .series import (
    build_series_report_binding,
    diff_series_structure,
    normalize_series_item_request,
    persist_series_state_atomic,
    verify_content_series,
    verify_series_structure,
)
from .utils import read_data, sha256_file, stable_hash, write_json
from .paths import system_root as default_system_root
from .release_validation import validate_installation
from .validation import validate_system
from .visuals import build_svg, select_visual_format, validate_visual_manifest
from .writer_policy import build_writer_policy_bundle
from .workflow_runtime import (
    build_content_block_manifest,
    build_incremental_recheck_plan,
    build_term_lock_manifest,
    host_telemetry_report,
    record_host_telemetry,
    validate_term_lock_transition,
)


# Backward-compatible private aliases used by older runtime integrations.
_writer_pack_coverage_requirements = writer_pack_coverage_requirements
_rebuild_final_coverage_from_text = rebuild_final_coverage_from_text


def _coverage_requirements(value: Any) -> list[dict[str, Any]]:
    requirements = value
    if isinstance(requirements, dict):
        if requirements.get("artifact_type") == NORMALIZED_INTAKE:
            raise ValueError("semantic_design_required_before_coverage")
        if requirements.get("artifact_type") == SEMANTIC_DESIGN:
            requirements = requirements.get("coverage_contract", [])
        elif requirements.get("artifact_type") == "writer_ready_semantic_pack":
            validation = validate_writer_ready_semantic_pack(requirements)
            if validation.get("status") != "pass":
                raise ValueError(
                    "writer_ready_semantic_pack_invalid:"
                    + ",".join(validation.get("blockers", []))
                )
            requirements = writer_pack_coverage_requirements(requirements)
        else:
            requirements = requirements.get("requirements", [])
    if not isinstance(requirements, list) or any(
        not isinstance(row, dict) for row in requirements
    ):
        raise ValueError("coverage_requirements_array_required")
    return requirements


def _argv_run_root(argv: list[str]) -> Path | None:
    for index, token in enumerate(argv):
        if token == "--run-root" and index + 1 < len(argv):
            return Path(argv[index + 1]).resolve()
        if token.startswith("--run-root="):
            return Path(token.split("=", 1)[1]).resolve()
    return None


def _runtime_command_checkpoint(
    run_root: Path,
    argv: list[str],
    *,
    phase: str,
    started_at: str,
    call_id: str,
    error_type: str | None = None,
) -> None:
    """Persist a recoverable command boundary without claiming model usage."""

    if not (run_root / "status.yaml").is_file():
        return
    path = run_root / "inputs" / "runtime-command-checkpoint.json"
    previous = read_data(path) if path.is_file() else {}
    history = (
        list(previous.get("history", []))
        if isinstance(previous, dict) and isinstance(previous.get("history"), list)
        else []
    )
    current = previous.get("current") if isinstance(previous, dict) else None
    now = datetime.now(timezone.utc).isoformat()
    if phase == "started":
        if isinstance(current, dict) and current.get("status") == "running":
            history.append({
                **current,
                "status": "interrupted_before_next_command",
                "recovered_at": now,
            })
        status = read_data(run_root / "status.yaml")
        current = {
            "call_id": call_id,
            "command": argv[0] if argv else "unknown",
            "argv_sha256": stable_hash(argv),
            "step_id": status.get("current_step") or (
                argv[0] if argv else "unknown"
            ),
            "pid": os.getpid(),
            "started_at": started_at,
            "status": "running",
        }
    else:
        if not isinstance(current, dict) or current.get("call_id") != call_id:
            current = {
                "call_id": call_id,
                "command": argv[0] if argv else "unknown",
                "argv_sha256": stable_hash(argv),
                "started_at": started_at,
            }
        current = {
            **current,
            "finished_at": now,
            "status": "completed" if error_type is None else "failed",
            "error_type": error_type,
        }
        history.append(current)
        current = None
    payload = {
        "schema_version": 1,
        "artifact_type": "runtime_command_checkpoint",
        "current": current,
        "history": history[-100:],
    }
    payload["checkpoint_sha256"] = stable_hash(payload)
    write_json(path, payload)


@contextmanager
def _observe_runtime_command(run_root: Path, argv: list[str]):
    started = datetime.now(timezone.utc)
    started_at = started.isoformat()
    call_id = "runtime-command-" + hashlib.sha256(
        f"{os.getpid()}:{time.time_ns()}:{argv}".encode("utf-8")
    ).hexdigest()[:24]
    status_path = run_root / "status.yaml"
    observed_at_entry = status_path.is_file()
    status = read_data(status_path) if observed_at_entry else {}
    step_id = str(status.get("current_step") or (argv[0] if argv else "unknown"))
    if observed_at_entry:
        _runtime_command_checkpoint(
            run_root,
            argv,
            phase="started",
            started_at=started_at,
            call_id=call_id,
        )
    error_type: str | None = None
    try:
        yield
    except BaseException as exc:
        error_type = type(exc).__name__
        raise
    finally:
        finished_at = datetime.now(timezone.utc).isoformat()
        try:
            if not observed_at_entry and status_path.is_file():
                _runtime_command_checkpoint(
                    run_root,
                    argv,
                    phase="started",
                    started_at=started_at,
                    call_id=call_id,
                )
            _runtime_command_checkpoint(
                run_root,
                argv,
                phase="finished",
                started_at=started_at,
                call_id=call_id,
                error_type=error_type,
            )
            record_host_telemetry(run_root, {
                "event_type": "deterministic_step",
                "step_id": step_id,
                "call_id": call_id,
                "model": "runtime",
                "reasoning_effort": "not_applicable",
                "started_at": started_at,
                "finished_at": finished_at,
                "context_bytes": sum(len(value.encode("utf-8")) for value in argv),
                "retry_number": 1 if error_type is not None else 0,
                "retry_reason": error_type,
            })
        except (OSError, RuntimeError, TypeError, ValueError):
            pass


@contextmanager
def _run_root_command_lock(argv: list[str]):
    """Serialize CLI commands that read or mutate the same Run Pack."""

    run_root = _argv_run_root(argv)
    if run_root is None:
        yield
        return
    user_key = str(os.getuid()) if hasattr(os, "getuid") else os.environ.get(
        "USERNAME", "user"
    )
    digest = hashlib.sha256(
        f"{user_key}:{run_root}".encode("utf-8")
    ).hexdigest()
    lock_path = Path(tempfile.gettempdir()) / f"seomeat-run-{digest}.lock"
    with lock_path.open("a+b") as handle:
        if fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                with _observe_runtime_command(run_root, argv):
                    yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            return
        if msvcrt is None:  # pragma: no cover
            raise RuntimeError("runtime_run_lock_platform_unsupported")
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        while True:  # pragma: no cover - Windows-only branch.
            try:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError as exc:
                if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                    raise
                time.sleep(0.05)
        try:  # pragma: no cover - Windows-only branch.
            with _observe_runtime_command(run_root, argv):
                yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def _configure_utf8_stdio() -> None:
    """Keep Unicode CLI output independent from the Windows console code page."""

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, OSError, ValueError):
            # Redirected/frozen streams may expose ``reconfigure`` but reject
            # changes.  Let their host own the encoding in that case.
            continue


class CliOperationalError(Exception):
    """An expected CLI boundary failure that is safe to expose as JSON."""

    def __init__(
        self,
        message: str,
        *,
        original_error_type: str,
        blocker_codes: list[str],
        repair_scope: str,
        next_action: str = (
            "Repair the reported input or runtime state, then retry the same command."
        ),
    ) -> None:
        super().__init__(message)
        self.original_error_type = original_error_type
        self.blocker_codes = blocker_codes
        self.repair_scope = repair_scope
        self.next_action = next_action


_CLI_EXPECTED_VALUE_PREFIXES = {
    "brief-save": (
        "onboarding_",
        "unknown onboarding",
        "unknown brief update fields:",
        "brief update schema_version must be 1",
        "source_ref is required for every brief checkpoint",
        "unknown business brief fields:",
        "unknown author brief fields:",
        "brief update has no substantive fields",
        "invalid editorial intents:",
    ),
    "onboarding-checkpoint": (
        "onboarding_",
        "unknown onboarding",
    ),
    "plan": (
        "Project Pack manifest mismatch:",
        "context route is not ready:",
        "context route did not resolve",
        "project-pack/manifest.json must contain an object",
        "route plan does not match",
        "series_id is required",
        "series_id must be a portable identifier",
        "unsupported page_function:",
        "unsupported delivery_shape:",
        "route output overlay",
    ),
    "project-status": (
        "Project Pack manifest mismatch:",
        "project-pack/manifest.json must contain an object",
    ),
    "project-repair": (
        "project pack manifest CAS conflict",
        "Project Pack manifest cannot be repaired safely",
        "Project Pack has non-resealable manifest blockers:",
        "Project Pack deep validation failed:",
        "inventory bytes differ;",
        "expected_manifest_sha256",
    ),
    "tz-url-project": (
        "seo_tz_projection_input_invalid:",
        "seo_tz_bundle_invalid:",
    ),
    "tz-topic-bootstrap": (
        "seo_tz_projection_input_invalid:",
        "seo_tz_bundle_invalid:",
        "limit must be an integer",
    ),
    "html-render": (
        "html delivery input and output paths must be distinct",
        "final_markdown_required",
        "language_invalid",
        "title_required",
        "page_function_invalid",
        "html_delivery_validation_failed:",
        "markdown_table_shape_invalid",
        "image_",
        "link_reference_",
        "visual_",
        "duplicate_visual_asset_path:",
    ),
    "training-reference-import": (
        "training_scope",
        "expected_manifest_sha256",
        "training reference",
        "content-addressed training reference collision",
        "Project Pack manifest mismatch:",
        "project pack manifest CAS conflict",
    ),
    "project-learning-prepare": (
        "project_learning_",
        "feedback_kind",
        "feedback_text",
        "producer_id",
        "behavior_preview",
        "training_references",
        "project learning intake",
        "managed training reference",
        "training reference",
        "Project Pack manifest mismatch:",
        "project pack manifest CAS conflict",
    ),
    "change-preview": (
        "change_preview_",
    ),
    "training-review-record": (
        "training_review_",
        "training review",
        "training reviewer",
        "at least one training source hash",
    ),
    "change-apply": (
        "training review gate failed:",
        "learning_intake_ref",
        "project learning intake",
        "bound project learning intake",
        "profile changed after preview",
        "profile value changed after preview",
        "profile version changed after preview",
        "actual profile deep diff",
        "project corrections may change only",
        "unsupported rerun scope:",
        "Project Pack manifest mismatch:",
    ),
    "record-step": (
        "bundle_",
        "candidate_",
        "create_svg_candidate_",
        "normalize_seo_tz_contract_",
        "seo_tz_",
        "semantic_fitness_",
    ),
    "resume": (
        "run_root_missing:",
    ),
    "next-action": (
        "run_root_missing:",
    ),
    "semantic-architecture-project": (
        "semantic_architecture_projection_",
        "semantic_query_collection_",
    ),
    "semantic-architecture-run-prepare": (
        "semantic_architecture_",
    ),
    "semantic-architecture-run-finalize": (
        "semantic_architecture_",
        "semantic_design_",
    ),
    "semantic-architecture-finalize": (
        "semantic_architecture_",
        "semantic_design_",
    ),
    "semantic-fitness-complete": (
        "semantic_fitness_",
    ),
    "semantic-query-finalize": (
        "semantic_query_",
    ),
    "semantic-query-prepare": (
        "semantic_query_",
    ),
    "semantic-fitness-run-prepare": (
        "semantic_fitness_",
    ),
    "semantic-fitness-chunks-merge": (
        "semantic_fitness_",
    ),
    "semantic-fitness-finalize": (
        "semantic_fitness_",
    ),
    "semantic-output-run-prepare": (
        "semantic_output_",
    ),
    "semantic-output-chunks-merge": (
        "semantic_output_",
    ),
    "semantic-finalize": (
        "semantic_finalize_",
        "semantic_output_",
    ),
    "writer-prepare": (
        "writer_",
    ),
    "writer-finalize": (
        "writer_",
    ),
    "series-review-prepare": (
        "series_review_",
        "series_objective_",
    ),
    "series-review-submit": (
        "series_review_",
        "independent_review_",
    ),
    "series-finalize": (
        "series_",
    ),
    "series-final-quality-finalize": (
        "series_final_quality_",
        "series_portfolio_",
    ),
    "final-review-prepare": (
        "final_review_",
    ),
    "final-repair-prepare": (
        "final_repair_",
        "writer_",
        "request_word_count_",
    ),
    "final-repair-register": (
        "final_repair_",
    ),
    "final-review-submit": (
        "final_review_",
        "final_material_",
    ),
    "final-finalize": (
        "final_",
    ),
    "visual-plan-finalize": (
        "visual_plan_finalize_",
        "visual branch",
        "explicit_visual_request_cannot_be_deactivated",
    ),
}
_CLI_EXPECTED_RUNTIME_PREFIXES = {
    "plan": (
        "Project Pack manifest mismatch:",
        "context route is not ready:",
    ),
    "project-status": (
        "Project Pack manifest mismatch:",
        "Project Pack is incomplete:",
    ),
    "project-repair": (
        "repaired Project Pack did not reach canonical state",
    ),
    "record-step": (
        "Run Pack integrity failed:",
        "step is not eligible;",
    ),
    "writer-prepare": (
        "write-content is blocked after three executions",
    ),
    "series-review-prepare": (
        "step is blocked after three executions",
    ),
    "final-review-prepare": (
        "step is blocked after three executions",
    ),
    "final-repair-prepare": (
        "final repair is blocked after three registered cycles",
    ),
}


def _bounded_cli_message(exc: Exception, limit: int = 768) -> str:
    message = " ".join((str(exc).strip() or type(exc).__name__).split())
    if len(message) <= limit:
        return message
    return message[: limit - 1] + "…"


def _message_blocker_codes(message: str, fallback: str) -> list[str]:
    suffixes: list[str] = []
    for marker in (
        "Run Pack integrity failed:",
        "Project Pack manifest mismatch:",
        "context route is not ready:",
    ):
        if message.startswith(marker):
            suffixes = [part.strip() for part in message[len(marker):].split(",")]
            break
    codes = [
        part.split(":", 1)[0]
        for part in suffixes
        if re.fullmatch(r"[a-z][a-z0-9_]{2,127}(?::.*)?", part)
    ]
    if not codes:
        prefix = message.split(":", 1)[0]
        if re.fullmatch(r"[a-z][a-z0-9_]{2,127}", prefix):
            codes = [prefix]
    return list(dict.fromkeys(codes or [fallback]))


def _translate_cli_operational_error(
    command: str | None,
    exc: Exception,
) -> CliOperationalError | None:
    """Translate only declared boundary failures; unknown defects propagate."""

    message = _bounded_cli_message(exc)
    error_type = type(exc).__name__
    if command == "brief-save" and isinstance(exc, TypeError) and (
        message in {
            "brief update must be an object", "business and authors updates must be objects",
            "onboarding update must be an object", "authors.allowed_authors must be an array",
            "every allowed author must be a non-empty string",
        } or re.fullmatch(r"business\.[a-z_]+ must be an (?:object|array)", message)
    ):
        return CliOperationalError(
            message, original_error_type=error_type,
            blocker_codes=["invalid_brief_input_shape"], repair_scope="command_input_or_contract",
            next_action="Read brief-save --help and the Project Pack input contract; repair the same update file, then retry the current revision.",
        )
    if isinstance(exc, FileNotFoundError):
        return CliOperationalError(
            message,
            original_error_type=error_type,
            blocker_codes=["required_file_missing"],
            repair_scope="missing_input_or_runtime_artifact",
        )
    if isinstance(exc, FileExistsError):
        return CliOperationalError(
            message,
            original_error_type=error_type,
            blocker_codes=["immutable_output_conflict"],
            repair_scope="immutable_output_conflict",
        )
    if isinstance(exc, PermissionError):
        return CliOperationalError(
            message,
            original_error_type=error_type,
            blocker_codes=_message_blocker_codes(
                message,
                "permission_or_identity_denied",
            ),
            repair_scope="authorization_or_execution_identity",
        )
    if isinstance(exc, OSError):
        return CliOperationalError(
            message,
            original_error_type=error_type,
            blocker_codes=["filesystem_operation_failed"],
            repair_scope="filesystem_operation",
        )
    if isinstance(exc, json.JSONDecodeError) or message.startswith(
        ("file is not valid UTF-8:", "file is not valid YAML:")
    ):
        return CliOperationalError(
            message,
            original_error_type=error_type,
            blocker_codes=["invalid_serialized_input"],
            repair_scope="command_input_or_contract",
        )
    prefix_map = (
        _CLI_EXPECTED_RUNTIME_PREFIXES
        if isinstance(exc, RuntimeError)
        else _CLI_EXPECTED_VALUE_PREFIXES
    )
    if not isinstance(exc, (RuntimeError, ValueError)) or not command:
        return None
    if not message.startswith(prefix_map.get(command, ())):
        return None
    fallback = (
        "runtime_precondition_failed"
        if isinstance(exc, RuntimeError)
        else "invalid_input_or_contract"
    )
    return CliOperationalError(
        message,
        original_error_type=error_type,
        blocker_codes=_message_blocker_codes(message, fallback),
        repair_scope=(
            "runtime_state_or_precondition"
            if isinstance(exc, RuntimeError)
            else "command_input_or_contract"
        ),
    )


def _operational_error_envelope(
    exc: CliOperationalError,
    command: str | None,
) -> dict[str, Any]:
    """Return a bounded machine-readable failure without a Python traceback."""

    return {
        "schema_version": 1,
        "artifact_type": "runtime_error",
        "status": "blocked",
        "command": command,
        "error_type": exc.original_error_type,
        "blocker_codes": exc.blocker_codes,
        "repair_scope": exc.repair_scope,
        "next_action": exc.next_action,
        "message": str(exc),
    }


def _emit(value: Any, output: str | None = None) -> None:
    if output:
        write_json(output, value)
    else:
        print(json.dumps(value, ensure_ascii=False, indent=2))


def _compact_navigation(navigation: dict[str, Any]) -> dict[str, Any]:
    """Keep stdout actionable while the complete step contract stays on disk."""

    result = dict(navigation)
    repair_budget = navigation.get("semantic_repair_budget")
    if isinstance(repair_budget, dict):
        result["semantic_repair_budget"] = {
            field: repair_budget.get(field)
            for field in (
                "status",
                "used_repair_cycles",
                "remaining_repair_cycles",
                "max_repair_cycles",
                "automatic_retry_allowed",
                "next_failed_evaluation_number",
            )
            if field in repair_budget
        }
    if not isinstance(navigation.get("step_guide"), dict):
        return result
    result.pop("step_contract", None)
    guide = navigation["step_guide"]
    recording = guide.get("recording")
    compact_recording: dict[str, Any] = {}
    if isinstance(recording, dict):
        for field in ("recommended_command", "command_sequence", "managed_by_runtime"):
            if recording.get(field) is not None:
                compact_recording[field] = recording[field]
    required_inputs = guide.get("runtime_required_inputs")
    compact_refs: dict[str, Any] = {}
    if isinstance(required_inputs, dict):
        for key, value in required_inputs.items():
            if (
                key.endswith(("_ref", "_path", "_sha256", "_count", "_status"))
                or key in {"input_resolution_blockers"}
            ):
                compact_refs[key] = value
    full_contract_read_required = not bool(
        compact_recording.get("managed_by_runtime")
        and compact_refs
        and (
            compact_recording.get("recommended_command")
            or compact_recording.get("command_sequence")
        )
    )
    result["step_guide"] = {
        "title": guide.get("title"),
        "owner_instruction_ref": (
            guide.get("owner_instruction_ref")
            if full_contract_read_required
            else None
        ),
        "owner_instruction_read_required": full_contract_read_required,
        "recording": compact_recording,
        "runtime_refs": compact_refs,
        "full_contract": navigation.get("step_contract"),
        "full_contract_read_required": full_contract_read_required,
    }
    return result


def _compact_recorded_step_result(
    attempt: dict[str, Any],
    navigation: dict[str, Any],
    *,
    artifact_type: str = "record_step_result",
) -> dict[str, Any]:
    """Keep model stdout small; complete evidence remains in the Run Pack."""

    navigation = _compact_navigation(navigation)

    if attempt.get("status") == "recheck_only":
        step_id = attempt.get("step_id")
        blockers = sorted({
            str(value)
            for value in attempt.get("blocker_codes", [])
            if str(value).strip()
        })
        recheck_navigation = dict(navigation)
        step_guide = (
            dict(recheck_navigation.get("step_guide", {}))
            if isinstance(recheck_navigation.get("step_guide"), dict)
            else {}
        )
        if step_id == "design-semantic-strategy":
            step_guide.pop("strategy_repair_command", None)
            step_guide.pop("strategy_exclusion_contract", None)
            step_guide["strategy_review_recheck_required"] = True
            step_guide["strategy_review_recheck_blockers"] = blockers
        else:
            step_guide["unchanged_candidate_recheck_required"] = True
            step_guide["unchanged_candidate_blockers"] = blockers
        step_guide["recording_rule"] = attempt.get("note")
        recheck_navigation["step_guide"] = step_guide
        recheck_navigation["blocking_now"] = blockers
        recheck_navigation["execution_count"] = attempt.get("execution_count", 0)
        recheck_navigation["instruction"] = attempt.get("note")
        return {
            "schema_version": 1,
            "artifact_type": artifact_type,
            "step_id": step_id,
            "execution_number": None,
            "execution_count": attempt.get("execution_count", 0),
            "candidate_sha256": attempt.get("candidate_sha256"),
            "decision": "recheck_only",
            "candidate_attempt_recorded": False,
            "may_retry": True,
            "blocker_codes": blockers,
            "unresolved_blockers": blockers,
            "required_action": attempt.get(
                "required_action",
                "rerun_or_repair_checker_for_same_candidate",
            ),
            "note": attempt.get("note"),
            "next_action": recheck_navigation,
        }

    decision = attempt.get("decision", {})
    checker = attempt.get("checker", {})
    return {
        "schema_version": 1,
        "artifact_type": artifact_type,
        "step_id": attempt.get("step_id"),
        "execution_number": attempt.get("execution_number"),
        "candidate_sha256": attempt.get("candidate_sha256"),
        "decision": decision.get("status", attempt.get("status")),
        "may_retry": decision.get("may_retry"),
        "blocker_codes": decision.get("blocker_codes", []),
        "unresolved_blockers": (
            checker.get("unresolved_blockers", [])
            if isinstance(checker, dict)
            else []
        ),
        "next_action": navigation,
    }


def _compact_finalize_result(
    result: dict[str, Any],
    *,
    artifact_type: str,
) -> dict[str, Any]:
    compact = _compact_recorded_step_result(
        result.get("attempt", {}),
        result.get("next_action", {}),
        artifact_type=artifact_type,
    )
    for field in (
        "candidate",
        "sealed_candidate",
        "sealed_candidate_sha256",
        "consumption_receipt",
        "completion_report",
        "completion_report_sha256",
        "full_material_verdict",
        "report",
        "report_sha256",
        "report_status",
        "resolved_review",
        "review_sha256",
    ):
        if field in result:
            compact[field] = result[field]
    if artifact_type == "semantic_finalize_result":
        report_ref = result.get("completion_report")
        if isinstance(report_ref, str):
            try:
                report = read_data(report_ref)
            except (OSError, TypeError, ValueError):
                report = None
            if isinstance(report, dict):
                unresolved = [
                    {
                        "item_id": row.get("item_id"),
                        "text": str(row.get("text") or "")[:160],
                        "item_type": row.get("item_type"),
                        "final_status": row.get("final_status"),
                    }
                    for row in report.get("items", [])
                    if isinstance(row, dict)
                    and row.get("closure_proven") is not True
                ]
                optimization = report.get("optimization_summary")
                compact["repair_summary"] = {
                    "status": report.get("status"),
                    "actual_volume": report.get("actual_volume"),
                    "blockers": list(report.get("blockers", []))[:20],
                    "coverage_groups": (
                        optimization.get("coverage_groups", [])
                        if isinstance(optimization, dict)
                        else []
                    ),
                    "density_groups": (
                        optimization.get("density_groups", [])
                        if isinstance(optimization, dict)
                        else []
                    ),
                    "unresolved_item_count": len(unresolved),
                    "unresolved_items": unresolved[:12],
                    "unresolved_items_truncated": len(unresolved) > 12,
                }
    return compact


def _run_marker_payload(
    workspace_root: Path,
    run_root: Path,
    material_id: str,
    navigation: dict[str, Any],
) -> dict[str, Any]:
    terminal = navigation.get("terminal") is True
    action = str(navigation.get("action") or "")
    state = (
        "complete"
        if terminal and action == "done"
        else "blocked"
        if terminal
        else "active"
    )
    return {
        "schema_version": 1,
        "artifact_type": "seomeat_active_run",
        "material_id": material_id,
        "run_root": run_root.relative_to(workspace_root).as_posix(),
        "session_id": (
            os.environ.get("CODEX_THREAD_ID")
            or os.environ.get("CODEX_SESSION_ID")
        ),
        "state": state,
        "current_action": action,
        "current_step": navigation.get("next_step"),
        "updated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }


def _activate_run_marker(
    workspace_root: str | Path,
    run_root: str | Path,
    material_id: str,
    navigation: dict[str, Any],
) -> None:
    workspace = Path(workspace_root).resolve()
    run = Path(run_root).resolve()
    if workspace not in run.parents:
        raise ValueError("active_run_marker_run_outside_workspace")
    write_json(
        workspace / ".seomeat-active-run.json",
        _run_marker_payload(workspace, run, material_id, navigation),
    )


def _update_run_marker(
    run_root: str | Path,
    navigation: dict[str, Any],
) -> None:
    run = Path(run_root).resolve()
    workspace = run.parent.parent
    marker_path = workspace / ".seomeat-active-run.json"
    if not marker_path.is_file() or marker_path.is_symlink():
        return
    marker = read_data(marker_path)
    if not isinstance(marker, dict):
        return
    expected_ref = run.relative_to(workspace).as_posix()
    if marker.get("run_root") != expected_ref:
        return
    updated = _run_marker_payload(
        workspace,
        run,
        str(marker.get("material_id") or run.name),
        navigation,
    )
    if marker.get("session_id") and not updated.get("session_id"):
        updated["session_id"] = marker["session_id"]
    write_json(marker_path, updated)


def _json_or_yaml(path: str) -> Any:
    return read_data(path)


def _json_or_yaml_or_inline(value: str, *, label: str) -> Any:
    """Read a structured file or an explicit inline JSON object/array."""

    stripped = value.strip()
    if stripped.startswith(("{", "[")):
        try:
            return json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"change_preview_{label}_inline_json_invalid"
            ) from exc
    try:
        return read_data(value)
    except OSError as exc:
        if exc.errno == errno.ENAMETOOLONG:
            raise ValueError(
                f"change_preview_{label}_file_or_inline_json_required"
            ) from exc
        raise


def _compact_project_status(pack: dict[str, Any]) -> dict[str, Any]:
    """Project health without embedding profiles, training text or inventories."""

    project = pack.get("project", {}) if isinstance(pack.get("project"), dict) else {}
    business = pack.get("business", {}) if isinstance(pack.get("business"), dict) else {}
    onboarding = (
        pack.get("onboarding", {})
        if isinstance(pack.get("onboarding"), dict)
        else {}
    )
    storage = pack.get("storage", {}) if isinstance(pack.get("storage"), dict) else {}
    manifest = pack.get("manifest", {}) if isinstance(pack.get("manifest"), dict) else {}
    verification = (
        pack.get("manifest_verification", {})
        if isinstance(pack.get("manifest_verification"), dict)
        else {}
    )
    blocking_unknown_ids = [
        str(value)
        for value in onboarding.get("blocking_unknown_ids", [])
        if str(value).strip()
    ]
    manifest_blockers = [
        str(value)
        for value in verification.get("blockers", [])
        if str(value).strip()
    ]
    blockers = [
        *manifest_blockers,
        *(f"blocking_unknown:{value}" for value in blocking_unknown_ids),
    ]
    pending_group_ids = [
        str(row.get("id"))
        for row in onboarding.get("pending_question_groups", [])
        if isinstance(row, dict) and str(row.get("id", "")).strip()
    ]
    return {
        "schema_version": 1,
        "artifact_type": "project_status",
        "status": "ok" if not blockers else "needs_context",
        "project_id": project.get("project_id"),
        "project_name": project.get("name"),
        "project_status": project.get("status"),
        "brief_status": business.get("status"),
        "brief_revision": project.get("brief_revision"),
        "primary_language": project.get("primary_language"),
        "onboarding_status": onboarding.get("status"),
        "production_readiness": onboarding.get("production_readiness"),
        "blocking_unknown_ids": blocking_unknown_ids,
        "pending_question_group_ids": pending_group_ids,
        "cross_chat_ready": storage.get("cross_chat_ready"),
        "project_pack_sha256": manifest.get("pack_sha256"),
        "manifest_status": verification.get("status"),
        "manifest_sha256": verification.get("manifest_sha256"),
        "manifest_file_count": len(manifest.get("files", []))
        if isinstance(manifest.get("files"), list)
        else None,
        "blockers": blockers,
    }


def _normalized_intake(path: str) -> Any:
    """Load v2 by manifest path so relative ledger references stay bound."""
    payload = _json_or_yaml(path)
    if (
        isinstance(payload, dict)
        and payload.get("artifact_type") == "generated_seo_task"
    ):
        return _normalized_generated_seo_task_intake(
            payload,
            source_candidate_sha256=sha256_file(Path(path).resolve()),
        )
    if (
        isinstance(payload, dict)
        and payload.get("artifact_type") == NORMALIZED_INTAKE
        and payload.get("schema_version") == 2
    ):
        return load_seomeat_tz_bundle(path, hydrate=True)
    return payload


def _persist_artifact(value: Any, output: str) -> None:
    """Persist an O(N) artifact and keep stdout bounded to a receipt."""
    destination = Path(output).resolve()
    write_json(destination, value)
    receipt: dict[str, Any] = {
        "status": "written",
        "path": str(destination),
        "sha256": sha256_file(destination),
        "size": destination.stat().st_size,
    }
    if isinstance(value, dict):
        if value.get("artifact_type"):
            receipt["artifact_type"] = value["artifact_type"]
        counts = {
            key: count
            for key, count in value.items()
            if key.endswith("_count") and isinstance(count, int)
        }
        if counts:
            receipt["counts"] = counts
        if value.get("artifact_type") == "semantic_fitness_independent_review_gate":
            receipt["independent_review_required"] = value.get(
                "independent_review_required"
            )
            receipt["candidate_sha256"] = value.get("candidate_sha256")
            receipt["primary_review_sha256"] = value.get(
                "primary_review_sha256"
            )
            receipt["independent_review_projection_sha256"] = value.get(
                "independent_review_projection_sha256"
            )
            receipt["non_keep_ratio"] = value.get("non_keep_ratio")
            receipt["threshold"] = value.get("threshold")
            receipt["comparison"] = value.get("comparison")
            receipt["integer_rule"] = value.get("integer_rule")
            receipt["next_command"] = value.get("next_command")
    print(json.dumps(receipt, ensure_ascii=False, separators=(",", ":")))


def _persist_tz_completion_artifacts(
    report: dict[str, Any],
    output: str,
    markdown_output: str | None,
) -> None:
    """Persist the machine proof and its compact human-readable companion."""

    json_path = Path(output).resolve()
    markdown_path = (
        Path(markdown_output).resolve()
        if markdown_output
        else json_path.with_suffix(".md")
    )
    if json_path == markdown_path:
        raise ValueError("tz_completion_json_and_markdown_outputs_must_differ")
    write_json(json_path, report)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    with markdown_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(render_tz_completion_report_markdown(report))
    print(json.dumps({
        "status": "written",
        "artifact_type": report.get("artifact_type"),
        "report_status": report.get("status"),
        "json_path": str(json_path),
        "json_sha256": sha256_file(json_path),
        "markdown_path": str(markdown_path),
        "markdown_sha256": sha256_file(markdown_path),
        "selected_item_count": report.get("summary", {}).get(
            "selected_item_count"
        ),
    }, ensure_ascii=False, separators=(",", ":")))


def _bound_semantic_fitness_context(
    task_context_path: str,
    run_root: str,
) -> dict[str, Any]:
    provided = _json_or_yaml(task_context_path)
    if not isinstance(provided, dict):
        raise ValueError("semantic_fitness_task_context_object_required")
    run_context, metadata, blockers = semantic_fitness_task_context_from_run(
        run_root
    )
    if blockers:
        message = "semantic_fitness_run_context_blocked:" + ",".join(blockers)
        if "semantic_fitness_material_context_attempt_missing" in blockers:
            expected_step = metadata.get("material_context_step_id") or "material_context"
            resolved_run_root = Path(run_root).resolve()
            next_command = (
                "python -m super_uk_content resume --run-root "
                f'"{resolved_run_root}"'
            )
            message += (
                f";expected_step={expected_step}"
                + ";required_action=record_a_passed_attempt_for_expected_step"
                + f";next_command={next_command}"
            )
        raise ValueError(message)
    return {**provided, **run_context}


def _issue_run_execution_identity(
    run_root: str,
    *,
    role: str,
    label: str,
) -> dict[str, Any]:
    root = Path(run_root).resolve()
    if not (root / "request.yaml").is_file():
        raise FileNotFoundError("Run Pack request.yaml is missing")
    ledger_path = root / "inputs" / "execution-identities.json"
    ledger = (
        read_data(ledger_path)
        if ledger_path.is_file()
        else empty_execution_identity_ledger(root.name)
    )
    if ledger.get("material_id") != root.name:
        raise ValueError("execution identity ledger targets another Run Pack")
    updated, receipt = issue_execution_identity(
        ledger,
        role,
        label=label,
    )
    write_json(ledger_path, updated)
    return receipt


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="super-uk-content")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init-project")
    init.add_argument("--root", required=True)
    init.add_argument("--name", required=True)
    init.add_argument("--language", default="ru")
    init.add_argument("--project-id")
    init.add_argument(
        "--storage-scope",
        choices=sorted(STORAGE_SCOPES),
        default="unverified_workspace",
    )

    project = sub.add_parser("project-status")
    project.add_argument("--root", required=True)
    project.add_argument(
        "--verbose",
        action="store_true",
        help="Return the complete Project Pack instead of the compact health summary.",
    )
    project.add_argument("--output")

    project_diagnose = sub.add_parser("project-diagnose")
    project_diagnose.add_argument("--root", required=True)
    project_diagnose.add_argument("--output")

    project_repair = sub.add_parser("project-repair")
    project_repair.add_argument("--root", required=True)
    project_repair.add_argument("--expected-manifest-sha256", required=True)
    project_repair.add_argument(
        "--apply",
        action="store_true",
        help="Apply the reviewed repair. Without this flag the command is read-only.",
    )
    project_repair.add_argument(
        "--allow-inventory-changes",
        action="store_true",
        help="Allow resealing changed file bytes after reviewing the diagnosis.",
    )
    project_repair.add_argument("--output")

    onboarding_status = sub.add_parser("onboarding-status")
    onboarding_status.add_argument("--root", required=True)
    onboarding_status.add_argument("--output")

    onboarding_checkpoint = sub.add_parser("onboarding-checkpoint")
    onboarding_checkpoint.add_argument("--root", required=True)
    onboarding_checkpoint.add_argument("--update", required=True)
    onboarding_checkpoint.add_argument("--expected-revision", type=int, required=True)
    onboarding_checkpoint.add_argument("--source-ref", required=True)
    onboarding_checkpoint.add_argument("--output")

    migrate = sub.add_parser("migrate-project")
    migrate.add_argument("--root", required=True)
    migrate.add_argument(
        "--storage-scope",
        choices=sorted(STORAGE_SCOPES),
        default="unverified_workspace",
    )
    migrate.add_argument("--output")

    brief_save = sub.add_parser(
        "brief-save",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=(
            "Save a Project Pack checkpoint from a JSON/YAML UPDATE file, not a full persisted profile. "
            "Allowed top-level keys: schema_version (1), business (object), authors (object), "
            "onboarding (object), brief_status (draft|ready|approved). "
            "business.company is an object; products_and_services, audiences, offers, proof, "
            "restrictions, competitors, conversion_actions, source_map, inferences, "
            "unresolved_questions and editorial_intents are arrays. "
            "authors.allowed_authors is an array of names. Onboarding readiness is derived; "
            "do not submit production_readiness as a patch. Read the onboarding checkpoint "
            "contract in system/references/project-pack.md before using onboarding fields."
        ),
        epilog='Minimal update example: {"schema_version":1,"business":{"company":{"name":"Workshop"},"conversion_actions":["Send a photo"]}}',
    )
    brief_save.add_argument("--root", required=True)
    brief_save.add_argument("--brief", required=True, help="Path to the checkpoint update JSON/YAML file")
    brief_save.add_argument("--expected-revision", type=int, required=True)
    brief_save.add_argument("--source-ref", required=True)
    brief_save.add_argument("--output")

    knowledge_index = sub.add_parser("knowledge-index")
    knowledge_index.add_argument("--root", required=True)
    knowledge_index.add_argument("--sources", required=True)
    knowledge_index.add_argument("--indexed-at")
    knowledge_index.add_argument("--output")

    knowledge_retrieve = sub.add_parser("knowledge-retrieve")
    knowledge_retrieve.add_argument("--root", required=True)
    knowledge_input = knowledge_retrieve.add_mutually_exclusive_group(required=True)
    knowledge_input.add_argument("--query")
    knowledge_input.add_argument("--request")
    knowledge_retrieve.add_argument("--max-chunks", type=int, default=6)
    knowledge_retrieve.add_argument(
        "--scope",
        action="append",
        choices=sorted(ALLOWED_SCOPES),
    )
    knowledge_retrieve.add_argument("--output")

    plan = sub.add_parser("plan")
    plan.add_argument("--root")
    plan.add_argument("--request", required=True)
    plan.add_argument("--material-id")
    plan.add_argument("--output")

    context_resolve = sub.add_parser("context-resolve")
    context_resolve.add_argument("--root")
    context_resolve.add_argument("--request", required=True)
    context_resolve.add_argument("--output")

    batch = sub.add_parser("batch-plan")
    batch.add_argument("--root")
    batch.add_argument("--tasks", required=True)
    batch.add_argument("--platform-capacity", type=int, required=True)
    batch.add_argument("--user-max-workers", type=int)
    batch.add_argument("--budget-max-workers", type=int)
    batch.add_argument("--budget", help="JSON/YAML budget policy; may also be embedded beside tasks")
    batch.add_argument("--output")

    batch_init = sub.add_parser("batch-init")
    batch_init.add_argument("--root", required=True)
    batch_init.add_argument("--plan", required=True)
    batch_init.add_argument("--output")

    batch_status = sub.add_parser("batch-status")
    batch_status.add_argument("--root", required=True)
    batch_status.add_argument("--plan", required=True)
    batch_status.add_argument("--output")

    detect = sub.add_parser("detect-tz")
    detect.add_argument("--xlsx", required=True)
    detect.add_argument("--output")

    tz = sub.add_parser("import-tz")
    tz.add_argument("--xlsx", action="append", required=True)
    tz.add_argument("--output", required=True)

    tz_verify = sub.add_parser("verify-tz")
    tz_verify.add_argument("--contract", required=True)
    tz_verify.add_argument(
        "--xlsx",
        action="append",
        required=True,
        help="Repeat for the primary and every declared supplemental workbook.",
    )

    intake_validate = sub.add_parser("validate-normalized-intake")
    intake_validate.add_argument("--contract", required=True)
    intake_validate.add_argument("--output")

    tz_urls = sub.add_parser("tz-url-project")
    tz_urls.add_argument("--intake", required=True)
    tz_urls.add_argument("--output", required=True)

    tz_topic = sub.add_parser("tz-topic-bootstrap")
    tz_topic.add_argument("--intake", required=True)
    tz_topic.add_argument("--limit", type=int, default=12)
    tz_topic.add_argument("--output", required=True)

    query_project = sub.add_parser("semantic-query-project")
    query_project.add_argument("--intake", required=True)
    query_project.add_argument("--task-context", required=True)
    query_project.add_argument("--output", required=True)

    query_prepare = sub.add_parser("semantic-query-prepare")
    query_prepare.add_argument("--run-root", required=True)
    query_prepare.add_argument("--output", required=True)

    query_finalize = sub.add_parser("semantic-query-finalize")
    query_finalize.add_argument("--run-root", required=True)
    query_finalize.add_argument("--projection", required=True)
    query_finalize.add_argument("--draft", required=True)
    query_finalize.add_argument(
        "--agent-verdict",
        choices=("pass", "fail", "blocked"),
        default="pass",
    )

    fitness_prepare = sub.add_parser("semantic-fitness-prepare")
    fitness_prepare.add_argument("--intake", required=True)
    fitness_prepare.add_argument("--producer-run-id", required=True)
    fitness_prepare.add_argument(
        "--task-context",
        required=True,
        help="Material request or task-context JSON/YAML used to interpret raw phrases.",
    )
    fitness_prepare.add_argument(
        "--run-root",
        required=True,
        help="Run Pack that binds project or standalone context to this review.",
    )
    fitness_prepare.add_argument("--output", required=True)

    fitness_primary_project = sub.add_parser("semantic-fitness-primary-project")
    fitness_primary_project.add_argument("--candidate", required=True)
    fitness_primary_project.add_argument("--output", required=True)

    fitness_gate = sub.add_parser("semantic-fitness-review-gate")
    fitness_gate.add_argument("--candidate", required=True)
    fitness_gate.add_argument("--primary-selection", required=True)
    fitness_gate.add_argument("--output", required=True)

    fitness_independent_project = sub.add_parser(
        "semantic-fitness-independent-project"
    )
    fitness_independent_project.add_argument("--candidate", required=True)
    fitness_independent_project.add_argument(
        "--primary-selection",
        required=True,
    )
    fitness_independent_project.add_argument("--output", required=True)

    fitness_resolve = sub.add_parser("semantic-fitness-resolve")
    fitness_resolve.add_argument("--candidate", required=True)
    fitness_resolve.add_argument("--primary-selection", required=True)
    fitness_resolve.add_argument("--independent-review")
    fitness_resolve.add_argument("--output", required=True)

    fitness_validate = sub.add_parser("semantic-fitness-validate")
    fitness_validate.add_argument("--intake", required=True)
    fitness_validate.add_argument("--producer-run-id", required=True)
    fitness_validate.add_argument("--review", required=True)
    fitness_validate.add_argument(
        "--task-context",
        required=True,
        help="The same material request or task context used to build the candidate.",
    )
    fitness_validate.add_argument(
        "--run-root",
        required=True,
        help="The same context-bound Run Pack used to prepare the candidate.",
    )
    fitness_validate.add_argument("--output", required=True)

    fitness_complete = sub.add_parser("semantic-fitness-complete")
    fitness_complete.add_argument("--intake", required=True)
    fitness_complete.add_argument("--producer-run-id", required=True)
    fitness_complete.add_argument("--task-context", required=True)
    fitness_complete.add_argument("--run-root", required=True)
    fitness_complete.add_argument("--primary-selection", required=True)
    fitness_complete.add_argument("--independent-review")
    fitness_complete.add_argument(
        "--independent-projection-output",
        help="Required only when the strict greater-than-30-percent gate opens.",
    )
    fitness_complete.add_argument("--output", required=True)

    fitness_run_prepare = sub.add_parser("semantic-fitness-run-prepare")
    fitness_run_prepare.add_argument("--run-root", required=True)

    fitness_chunks_merge = sub.add_parser("semantic-fitness-chunks-merge")
    fitness_chunks_merge.add_argument("--run-root", required=True)
    fitness_chunks_merge.add_argument(
        "--review-kind",
        choices=["primary", "independent"],
        required=True,
    )

    fitness_finalize = sub.add_parser("semantic-fitness-finalize")
    fitness_finalize.add_argument("--run-root", required=True)
    fitness_finalize.add_argument("--primary-selection", required=True)
    fitness_finalize.add_argument("--independent-review")

    architecture_run_prepare = sub.add_parser(
        "semantic-architecture-run-prepare"
    )
    architecture_run_prepare.add_argument("--run-root", required=True)

    architecture_run_finalize = sub.add_parser(
        "semantic-architecture-run-finalize"
    )
    architecture_run_finalize.add_argument("--run-root", required=True)
    architecture_run_finalize.add_argument("--draft", required=True)

    architecture_project = sub.add_parser("semantic-architecture-project")
    architecture_project.add_argument("--intake", required=True)
    architecture_project.add_argument("--review", required=True)
    architecture_project.add_argument("--query-set", required=True)
    architecture_project.add_argument("--competitor-pack")
    architecture_project.add_argument("--output", required=True)

    architecture_finalize = sub.add_parser("semantic-architecture-finalize")
    architecture_finalize.add_argument("--run-root", required=True)
    architecture_finalize.add_argument("--intake", required=True)
    architecture_finalize.add_argument("--review", required=True)
    architecture_finalize.add_argument("--projection", required=True)
    architecture_finalize.add_argument("--draft", required=True)
    architecture_finalize.add_argument("--output", required=True)

    design_validate = sub.add_parser("validate-semantic-design")
    design_validate.add_argument("--intake", required=True)
    design_validate.add_argument("--design", required=True)
    design_validate.add_argument(
        "--run-root",
        required=True,
        help="Run Pack containing the PASSED review-semantic-fitness attempt.",
    )
    design_validate.add_argument("--output")

    writer_ready = sub.add_parser("semantic-writer-ready")
    writer_ready.add_argument("--intake", required=True)
    writer_ready.add_argument("--design", required=True)
    writer_ready.add_argument(
        "--run-root",
        required=True,
        help="Integrity-checked Run Pack that recorded semantic-fitness acceptance.",
    )
    writer_ready.add_argument(
        "--strategy-exclusions",
        help=(
            "Optional checker-repair JSON/YAML containing explicit KEEP item IDs "
            "that must remain planning provenance rather than writer obligations."
        ),
    )
    writer_ready.add_argument("--output", required=True)

    strategy_repair = sub.add_parser("semantic-strategy-repair")
    strategy_repair.add_argument("--run-root", required=True)
    strategy_repair.add_argument("--output", required=True)

    writer_policy = sub.add_parser("writer-policy-compile")
    writer_policy.add_argument("--style", required=True)
    writer_policy.add_argument("--language", required=True)
    writer_policy.add_argument("--humanization", required=True)
    writer_policy.add_argument("--author", required=True)
    writer_policy.add_argument("--instructions", required=True)
    writer_policy.add_argument("--output", required=True)

    redundancy_prepare = sub.add_parser("semantic-redundancy-prepare")
    redundancy_prepare.add_argument(
        "--phase",
        choices=["blueprint", "final"],
        required=True,
    )
    redundancy_prepare.add_argument("--producer-run-id", required=True)
    redundancy_source = redundancy_prepare.add_mutually_exclusive_group(required=True)
    redundancy_source.add_argument("--text")
    redundancy_source.add_argument("--units")
    redundancy_prepare.add_argument("--embedding-evidence")
    redundancy_prepare.add_argument("--recap-policy")
    redundancy_prepare.add_argument("--top-k", type=int, default=3)
    redundancy_prepare.add_argument("--output", required=True)

    redundancy_verify = sub.add_parser("semantic-redundancy-verify")
    redundancy_verify.add_argument("--task", required=True)
    redundancy_verify.add_argument("--review", required=True)
    redundancy_verify.add_argument("--previous-report")
    redundancy_verify.add_argument("--output", required=True)

    coverage = sub.add_parser("check-coverage")
    coverage.add_argument("--text", required=True)
    coverage.add_argument("--requirements", required=True)
    coverage.add_argument("--language", default="ru")
    coverage.add_argument("--output", required=True)

    reconcile = sub.add_parser("semantic-reconcile")
    reconcile.add_argument("--intake", required=True)
    reconcile.add_argument("--design", required=True)
    reconcile.add_argument("--writer-pack", required=True)
    reconcile.add_argument("--coverage-report", required=True)
    reconcile.add_argument("--rebuilt-coverage-output", required=True)
    reconcile.add_argument("--text", required=True)
    reconcile.add_argument("--output", required=True)

    completion = sub.add_parser("tz-completion-report")
    completion.add_argument("--text", required=True)
    completion.add_argument("--writer-pack")
    completion.add_argument("--reconciliation")
    completion.add_argument("--intake")
    completion.add_argument("--design")
    completion.add_argument("--coverage-report")
    completion.add_argument("--volume-requirements")
    completion.add_argument("--language", default="ru")
    completion.add_argument("--output", required=True)
    completion.add_argument("--markdown-output")

    objective = sub.add_parser("objective-check")
    objective.add_argument("--text", required=True)
    objective.add_argument("--constraints", required=True)
    objective.add_argument("--output")

    research_plan = sub.add_parser("research-plan-check")
    research_plan.add_argument("--plan", required=True)
    research_plan.add_argument("--profile", required=True)
    research_plan.add_argument("--output")

    citation = sub.add_parser("citation-check")
    citation.add_argument("--text", required=True)
    citation.add_argument("--profile", required=True)
    citation.add_argument("--output")

    language = sub.add_parser("language-check")
    language.add_argument("--text", required=True)
    language.add_argument("--profile", required=True)
    language.add_argument("--exception-review")
    language.add_argument("--output")

    evidence = sub.add_parser("evidence-check")
    evidence.add_argument("--pack", required=True)
    evidence.add_argument("--max-age-days", type=int)
    evidence.add_argument("--output")

    rating = sub.add_parser("rating-calculate")
    rating.add_argument("--input", required=True)
    rating.add_argument("--output")

    author = sub.add_parser("author-layer-check")
    author.add_argument("--pack", required=True)
    author.add_argument("--allowed-authors", required=True)
    author.add_argument("--output")

    series = sub.add_parser("series-check")
    series.add_argument("--series-pack", required=True)
    series.add_argument("--contents", required=True, help="JSON/YAML map of item id to text file")
    series.add_argument("--language", default="ru")
    series.add_argument("--independent-review", help="JSON/YAML checker result bound to final_portfolio_candidate_sha256")
    series.add_argument("--output")

    series_structure = sub.add_parser("series-structure-check")
    series_structure.add_argument("--series-pack", required=True)
    series_structure.add_argument("--output")

    series_requests = sub.add_parser("series-resolve-requests")
    series_requests.add_argument("--series-pack", required=True)
    series_requests.add_argument("--output")

    series_binding = sub.add_parser("series-bind-reports")
    series_binding.add_argument("--series-pack", required=True)
    series_binding.add_argument("--structure-report", required=True)
    series_binding.add_argument("--final-report", required=True)
    series_binding.add_argument("--output")

    series_diff = sub.add_parser("series-structure-diff")
    series_diff.add_argument("--previous", required=True)
    series_diff.add_argument("--current", required=True)
    series_diff.add_argument("--output")

    series_commit = sub.add_parser("series-state-commit")
    series_commit.add_argument("--series-root", required=True)
    series_commit.add_argument("--series-pack", required=True)
    series_commit.add_argument("--output")

    visual_select = sub.add_parser("visual-select")
    visual_select.add_argument("--request", required=True)
    visual_select.add_argument("--capabilities", required=True)

    visual_branch = sub.add_parser("visual-branch-resolve")
    visual_branch.add_argument("--run-root", required=True)
    visual_branch.add_argument(
        "--decision",
        choices=["required", "useful", "not_applicable"],
        required=True,
    )
    visual_branch.add_argument("--decision-reason", required=True)
    visual_branch.add_argument("--visual-format", action="append")
    visual_branch.add_argument("--output")

    svg = sub.add_parser("svg-build")
    svg.add_argument("--spec", required=True)
    svg.add_argument("--output", required=True)

    visual_check = sub.add_parser("visual-check")
    visual_check.add_argument("--manifest", required=True)
    visual_check.add_argument("--base-dir", required=True)
    visual_check.add_argument("--content")
    visual_check.add_argument("--output")

    html_render = sub.add_parser("html-render")
    html_render.add_argument("--content", required=True)
    html_render.add_argument("--visual-manifest")
    html_render.add_argument("--language", default="ru")
    html_render.add_argument("--title")
    html_render.add_argument(
        "--page-function",
        required=True,
        choices=[
            "informational_article",
            "commercial_landing",
            "comparison_rating",
        ],
    )
    html_render.add_argument("--html-output", required=True)
    html_render.add_argument("--manifest-output", required=True)

    training_reference = sub.add_parser("training-reference-import")
    training_reference.add_argument("--root", required=True)
    training_reference.add_argument(
        "--scope",
        choices=["style", "humanization", "research_citations", "visuals"],
        required=True,
    )
    training_reference.add_argument("--source", required=True)
    training_reference.add_argument("--expected-manifest-sha256", required=True)
    training_reference.add_argument("--output")

    learning_prepare = sub.add_parser("project-learning-prepare")
    learning_prepare.add_argument("--root", required=True)
    learning_prepare.add_argument("--target-file", required=True)
    learning_prepare.add_argument("--field", required=True)
    learning_prepare.add_argument("--new-value", required=True)
    learning_prepare.add_argument("--behavior-preview", required=True)
    learning_prepare.add_argument(
        "--feedback-kind",
        choices=["user_correction", "user_feedback"],
        required=True,
    )
    feedback_source = learning_prepare.add_mutually_exclusive_group(required=True)
    feedback_source.add_argument("--feedback-text")
    feedback_source.add_argument("--feedback-file")
    learning_prepare.add_argument("--producer-id", required=True)
    learning_prepare.add_argument("--expected-manifest-sha256", required=True)
    learning_prepare.add_argument(
        "--training-reference",
        action="append",
        help="JSON/YAML receipt emitted by training-reference-import; repeatable.",
    )
    learning_prepare.add_argument("--output")

    training_hash_check = sub.add_parser("training-review-hash-check")
    training_hash_check.add_argument("--root", required=True)
    training_hash_check.add_argument("--intake-ref", required=True)
    training_hash_check.add_argument("--expected-intake-sha256", required=True)

    training_review = sub.add_parser("training-review-record")
    training_review.add_argument(
        "--bindings",
        required=True,
        help="The review_bindings object emitted by project-learning-prepare.",
    )
    training_review.add_argument("--reviewer-id", required=True)
    training_review.add_argument("--reviewed-at", required=True)
    training_review.add_argument("--verdict", choices=["pass", "fail"], required=True)
    training_review.add_argument("--blocker", action="append")
    training_review.add_argument("--finding", action="append")
    training_review.add_argument("--output")

    review_submit = sub.add_parser("project-learning-review-submit")
    review_submit.add_argument("--root", required=True)
    review_submit.add_argument("--intake-ref", required=True)
    review_submit.add_argument("--review", required=True)
    review_submit.add_argument("--expected-manifest-sha256", required=True)
    review_submit.add_argument("--output")

    evidence_extract = sub.add_parser("style-evidence-extract")
    evidence_extract.add_argument("--source", required=True)
    evidence_extract.add_argument("--excerpt-file", required=True)
    evidence_extract.add_argument("--output")

    ab_environment = sub.add_parser("ab-environment")
    ab_environment.add_argument("--environment", required=True)
    ab_environment.add_argument("--task", required=True)
    ab_environment.add_argument("--project-root", required=True)
    ab_environment.add_argument("--output")

    ab_prepare = sub.add_parser("ab-prepare")
    ab_prepare.add_argument("--baseline", required=True)
    ab_prepare.add_argument("--candidate", required=True)
    ab_prepare.add_argument("--environment", required=True)
    ab_prepare.add_argument("--changed-component", required=True)
    ab_prepare.add_argument("--task", required=True)
    ab_prepare.add_argument("--project-root", required=True)
    ab_prepare.add_argument("--public-output", required=True)
    ab_prepare.add_argument("--key-output", required=True)

    ab_record = sub.add_parser("ab-record")
    ab_record.add_argument("--public", required=True)
    ab_record.add_argument("--key", required=True)
    ab_record.add_argument("--verdict", required=True)
    ab_record.add_argument("--actor", required=True)
    ab_record.add_argument("--decided-at", required=True)
    ab_record.add_argument("--decision-receipt", required=True)
    ab_record.add_argument("--rationale", required=True)
    ab_record.add_argument("--liked")
    ab_record.add_argument("--disliked")
    ab_record.add_argument(
        "--profile-action",
        choices=["undecided", "activate_selected", "keep_current", "rollback"],
        default="undecided",
    )
    ab_record.add_argument("--output", required=True)

    change_preview = sub.add_parser("change-preview")
    change_preview.add_argument(
        "--profile",
        required=True,
        help=(
            "path to the current Project Pack profile JSON/YAML, for example "
            "project-pack/profiles/research/default.yaml"
        ),
    )
    change_preview.add_argument(
        "--target-file",
        required=True,
        help=(
            "Project Pack-relative profile path, for example "
            "profiles/research/default.yaml"
        ),
    )
    change_preview.add_argument("--field", required=True)
    change_preview.add_argument(
        "--new-value",
        required=True,
        help="JSON/YAML file path or inline JSON value",
    )
    change_preview.add_argument(
        "--behavior-preview",
        required=True,
        help="JSON/YAML object file path or inline JSON object",
    )
    change_preview.add_argument("--output", required=True)

    change_apply = sub.add_parser("change-apply")
    change_apply.add_argument("--root", required=True)
    change_apply.add_argument("--proposal", required=True)
    change_apply.add_argument("--consent", choices=["yes", "no"], required=True)
    change_apply.add_argument("--rerun", choices=["none", "step", "downstream", "full"], required=True)
    change_apply.add_argument("--actor", required=True)
    change_apply.add_argument("--consent-at", required=True)
    change_apply.add_argument("--consent-receipt", required=True)
    change_apply.add_argument("--run-root", action="append")
    change_apply.add_argument("--rerun-step")
    change_apply.add_argument(
        "--learning-intake-ref",
        help="Project Pack-relative intake ref required for project-trainable fields.",
    )
    change_apply.add_argument(
        "--training-review",
        help="Independent pass receipt required for project-trainable fields.",
    )
    change_apply.add_argument("--output")

    change_rollback = sub.add_parser("change-rollback")
    change_rollback.add_argument("--root", required=True)
    change_rollback.add_argument("--proposal-id", required=True)
    change_rollback.add_argument("--actor", required=True)
    change_rollback.add_argument("--consent-at", required=True)
    change_rollback.add_argument("--consent-receipt", required=True)
    change_rollback.add_argument(
        "--rerun", choices=["none", "step", "downstream", "full"], default="downstream"
    )
    change_rollback.add_argument("--run-root", action="append")
    change_rollback.add_argument("--rerun-step")
    change_rollback.add_argument("--output")

    execution_identity = sub.add_parser("execution-identity-issue")
    execution_identity.add_argument("--run-root", required=True)
    execution_identity.add_argument(
        "--role",
        choices=["producer", "checker"],
        required=True,
    )
    execution_identity.add_argument("--label", default="")
    execution_identity.add_argument("--output")

    content_register = sub.add_parser("content-register")
    content_register.add_argument("--run-root", required=True)
    content_register.add_argument("--content", required=True)
    content_register.add_argument("--output")

    research_finalize = sub.add_parser("research-finalize")
    research_finalize.add_argument("--run-root", required=True)
    research_finalize.add_argument("--draft", required=True)
    research_finalize.add_argument("--output", required=True)
    research_finalize.add_argument(
        "--agent-verdict",
        choices=["pass", "fail", "blocked"],
        required=True,
    )

    blueprint_prepare = sub.add_parser("blueprint-review-prepare")
    blueprint_prepare.add_argument("--run-root", required=True)
    blueprint_prepare.add_argument("--candidate", required=True)

    blueprint_finalize = sub.add_parser("blueprint-finalize")
    blueprint_finalize.add_argument("--run-root", required=True)
    blueprint_finalize.add_argument("--candidate", required=True)
    blueprint_finalize.add_argument(
        "--agent-verdict",
        choices=["pass", "fail", "blocked"],
        required=True,
    )

    blueprint_submit = sub.add_parser("blueprint-review-submit")
    blueprint_submit.add_argument("--run-root", required=True)
    blueprint_submit.add_argument("--review", required=True)

    strategy_prepare = sub.add_parser("semantic-strategy-review-prepare")
    strategy_prepare.add_argument("--run-root", required=True)
    strategy_prepare.add_argument("--candidate", required=True)

    strategy_submit = sub.add_parser("semantic-strategy-review-submit")
    strategy_submit.add_argument("--run-root", required=True)
    strategy_submit.add_argument("--review", required=True)

    strategy_finalize = sub.add_parser("semantic-strategy-finalize")
    strategy_finalize.add_argument("--run-root", required=True)
    strategy_finalize.add_argument("--candidate", required=True)

    writer_prepare = sub.add_parser("writer-prepare")
    writer_prepare.add_argument("--run-root", required=True)
    writer_prepare.add_argument("--candidate", required=True)

    writer_finalize = sub.add_parser("writer-finalize")
    writer_finalize.add_argument("--run-root", required=True)
    writer_finalize.add_argument("--candidate", required=True)

    series_review_prepare = sub.add_parser("series-review-prepare")
    series_review_prepare.add_argument("--run-root", required=True)
    series_review_prepare.add_argument("--candidate", required=True)

    series_review_submit = sub.add_parser("series-review-submit")
    series_review_submit.add_argument("--run-root", required=True)
    series_review_submit.add_argument("--review", required=True)

    series_finalize = sub.add_parser("series-finalize")
    series_finalize.add_argument("--run-root", required=True)
    series_finalize.add_argument("--candidate", required=True)

    series_final_quality = sub.add_parser("series-final-quality-finalize")
    series_final_quality.add_argument("--run-root", required=True)
    series_final_quality.add_argument("--candidate", required=True)

    semantic_output_prepare = sub.add_parser("semantic-output-run-prepare")
    semantic_output_prepare.add_argument("--run-root", required=True)
    semantic_output_prepare.add_argument("--candidate", required=True)

    semantic_output_merge = sub.add_parser("semantic-output-chunks-merge")
    semantic_output_merge.add_argument("--run-root", required=True)

    semantic_finalize = sub.add_parser("semantic-finalize")
    semantic_finalize.add_argument("--run-root", required=True)
    semantic_finalize.add_argument("--candidate", required=True)

    visual_plan_finalize = sub.add_parser("visual-plan-finalize")
    visual_plan_finalize.add_argument("--run-root", required=True)
    visual_plan_finalize.add_argument("--reason", required=True)

    final_prepare = sub.add_parser("final-review-prepare")
    final_prepare.add_argument("--run-root", required=True)
    final_prepare.add_argument("--candidate", required=True)

    final_submit = sub.add_parser("final-review-submit")
    final_submit.add_argument("--run-root", required=True)
    final_submit.add_argument("--review", required=True)

    final_finalize = sub.add_parser("final-finalize")
    final_finalize.add_argument("--run-root", required=True)
    final_finalize.add_argument("--candidate", required=True)

    final_repair_prepare = sub.add_parser("final-repair-prepare")
    final_repair_prepare.add_argument("--run-root", required=True)
    final_repair_prepare.add_argument("--candidate", required=True)

    final_repair_register = sub.add_parser("final-repair-register")
    final_repair_register.add_argument("--run-root", required=True)
    final_repair_register.add_argument("--candidate", required=True)

    record = sub.add_parser("record-step")
    record.add_argument("--run-root", required=True)
    record.add_argument("--step", required=True)
    record.add_argument(
        "--producer-run-id",
        "--producer-execution-id",
        dest="producer_run_id",
        required=True,
    )
    record.add_argument("--producer-identity-token")
    record.add_argument("--checker-execution-id")
    record.add_argument("--checker-identity-token")
    record.add_argument("--candidate", required=True)
    record.add_argument("--checker", required=True)
    record.add_argument(
        "--evidence-manifest",
        help="JSON/YAML step evidence manifest; required by protected semantic and final gates",
    )

    resume = sub.add_parser("resume")
    resume.add_argument("--run-root", required=True)

    navigate = sub.add_parser("next-action")
    navigate.add_argument("--run-root", required=True)

    advance = sub.add_parser("advance-until-model")
    advance.add_argument("--run-root", required=True)
    advance.add_argument("--max-transitions", type=int, default=32)

    route_recover = sub.add_parser("run-route-recover")
    route_recover.add_argument("--run-root", required=True)

    step_finalize = sub.add_parser("step-finalize")
    step_finalize.add_argument("--run-root", required=True)
    step_finalize.add_argument("--candidate", required=True)
    step_finalize.add_argument(
        "--agent-verdict",
        choices=["pass", "fail", "blocked"],
        default="pass",
    )

    direct_step = sub.add_parser("run-step")
    direct_step.add_argument("--run-root", required=True)
    direct_step.add_argument("--step", required=True)

    telemetry_record = sub.add_parser("telemetry-record")
    telemetry_record.add_argument("--run-root", required=True)
    telemetry_record.add_argument("--event", required=True)

    telemetry_report = sub.add_parser("telemetry-report")
    telemetry_report.add_argument("--run-root", required=True)

    block_manifest = sub.add_parser("content-block-manifest")
    block_manifest.add_argument("--content", required=True)
    block_manifest.add_argument("--output")

    term_lock_build = sub.add_parser("term-lock-build")
    term_lock_build.add_argument("--content", required=True)
    term_lock_build.add_argument("--requirements", required=True)
    term_lock_build.add_argument("--language", default="ru")
    term_lock_build.add_argument("--output")

    term_lock_check = sub.add_parser("term-lock-check")
    term_lock_check.add_argument("--manifest", required=True)
    term_lock_check.add_argument("--content", required=True)
    term_lock_check.add_argument("--output")

    incremental = sub.add_parser("incremental-recheck")
    incremental.add_argument("--before", required=True)
    incremental.add_argument("--after", required=True)
    incremental.add_argument("--output")

    report = sub.add_parser("report")
    report.add_argument("--run-root", required=True)

    text_handoff = sub.add_parser("text-handoff")
    text_handoff.add_argument("--run-root", required=True)

    reflect = sub.add_parser("reflect")
    reflect.add_argument("--run-root", required=True)
    reflect.add_argument("--user-interventions")

    recovery_build = sub.add_parser("recovery-build")
    recovery_build.add_argument("--package", required=True)
    recovery_build.add_argument("--material-id", required=True)
    recovery_build.add_argument(
        "--entries",
        required=True,
        help="JSON/YAML array of role/source_ref rows to include",
    )

    recovery_restore = sub.add_parser("recovery-restore")
    recovery_restore.add_argument("--package", required=True)
    recovery_restore.add_argument("--destination", required=True)

    validate = sub.add_parser("validate-system")
    validate.add_argument("--root")

    validate_install = sub.add_parser("validate-installation")
    validate_install.add_argument("--skills-root", required=True)
    validate_install.add_argument("--system-root")
    return parser


def _run_command(argv: list[str] | None = None) -> None:
    _configure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    # Every ``--root`` command except system validation uses the Project Pack
    # convention.  Reject the reserved child directory before a command can
    # parse inputs, acquire a lock or create output below the wrong location.
    if args.command != "validate-system" and getattr(args, "root", None):
        args.root = str(validate_project_root(args.root))
    if getattr(args, "project_root", None):
        args.project_root = str(validate_project_root(args.project_root))
    if args.command == "init-project":
        _emit(init_project(
            args.root,
            args.name,
            args.language,
            project_id=args.project_id,
            storage_scope=args.storage_scope,
        ))
    elif args.command == "project-status":
        project_pack = load_project_pack(args.root, read_only=True)
        _emit(
            project_pack if args.verbose else _compact_project_status(project_pack),
            args.output,
        )
    elif args.command == "project-diagnose":
        _emit(diagnose_project_pack(args.root), args.output)
    elif args.command == "project-repair":
        _emit(
            repair_project_pack(
                args.root,
                expected_manifest_sha256=args.expected_manifest_sha256,
                dry_run=not args.apply,
                allow_inventory_changes=args.allow_inventory_changes,
            ),
            args.output,
        )
    elif args.command == "onboarding-status":
        _emit(project_onboarding_status(args.root), args.output)
    elif args.command == "onboarding-checkpoint":
        _emit(checkpoint_project_onboarding(
            args.root,
            _json_or_yaml(args.update),
            expected_revision=args.expected_revision,
            source_ref=args.source_ref,
        ), args.output)
    elif args.command == "migrate-project":
        _emit(migrate_project_pack(
            args.root,
            storage_scope=args.storage_scope,
        ), args.output)
    elif args.command == "brief-save":
        _emit(save_project_brief(
            args.root,
            _json_or_yaml(args.brief),
            expected_revision=args.expected_revision,
            source_ref=args.source_ref,
        ), args.output)
    elif args.command == "knowledge-index":
        sources_payload = _json_or_yaml(args.sources)
        sources = (
            sources_payload.get("sources")
            if isinstance(sources_payload, dict)
            else sources_payload
        )
        if not isinstance(sources, list):
            raise ValueError("knowledge sources must be a JSON/YAML array")
        _emit(index_knowledge_sources(
            args.root,
            sources,
            indexed_at=args.indexed_at,
        ), args.output)
    elif args.command == "knowledge-retrieve":
        if args.request:
            knowledge_request = _json_or_yaml(args.request)
            query = knowledge_query_from_request(knowledge_request)
            scopes = (
                args.scope
                if args.scope is not None
                else knowledge_scopes_from_request(knowledge_request)
            )
        else:
            query = args.query
            scopes = args.scope
        _emit(retrieve_knowledge_context(
            args.root,
            query,
            max_chunks=args.max_chunks,
            allowed_scopes=scopes,
        ), args.output)
    elif args.command == "plan":
        if bool(args.root) != bool(args.material_id):
            parser.error("plan requires --root and --material-id together")
        request = _json_or_yaml(args.request)
        plan = build_route_plan(request, project_root=args.root)
        if args.root and args.material_id:
            plan["run_pack"] = create_run_pack(args.root, args.material_id, request, plan)
            plan["runtime_bootstrap"] = bootstrap_standalone_run(
                plan["run_pack"]["run_root"]
            )
            _activate_run_marker(
                args.root,
                plan["run_pack"]["run_root"],
                args.material_id,
                plan["runtime_bootstrap"]["next_action"],
            )
            plan["runtime_bootstrap"]["next_action"] = _compact_navigation(
                plan["runtime_bootstrap"]["next_action"]
            )
        _emit(plan, args.output)
    elif args.command == "context-resolve":
        request = _json_or_yaml(args.request)
        validate_material_request_fields(request)
        _emit(
            resolve_context_scope(request, project_root=args.root),
            args.output,
        )
    elif args.command == "batch-plan":
        tasks_path = Path(args.tasks).resolve()
        payload = _json_or_yaml(args.tasks)
        embedded_budget = payload.get("budget") if isinstance(payload, dict) else None
        tasks = payload.get("tasks", []) if isinstance(payload, dict) else payload
        budget = _json_or_yaml(args.budget) if args.budget else embedded_budget
        source_ref = f"{tasks_path}#/tasks" if isinstance(payload, dict) else f"{tasks_path}#"
        result = plan_batch(
            tasks,
            args.platform_capacity,
            args.user_max_workers,
            args.budget_max_workers,
            budget=budget,
            source_ref=source_ref,
            source_sha256=sha256_file(tasks_path),
            project_root=args.root,
        )
        result["validation_blockers"] = validate_batch_plan(result)
        _emit(result, args.output)
    elif args.command == "batch-init":
        _emit(init_batch_run_packs(_json_or_yaml(args.plan), args.root), args.output)
    elif args.command == "batch-status":
        _emit(build_batch_dashboard(_json_or_yaml(args.plan), args.root), args.output)
    elif args.command == "detect-tz":
        _emit(detect_seomeat_format(args.xlsx), args.output)
    elif args.command == "import-tz":
        manifest = write_seomeat_tz_bundle(args.xlsx, args.output)
        destination = Path(args.output).resolve()
        if destination.is_dir():
            destination = destination / "seo-tz-contract.json"
        print(json.dumps({
            "status": "written",
            "artifact_type": manifest.get("artifact_type"),
            "schema_version": manifest.get("schema_version"),
            "manifest_path": str(destination),
            "manifest_sha256": sha256_file(destination),
            "manifest_size": destination.stat().st_size,
            "contract_sha256": manifest.get("contract_sha256"),
            "ledgers": manifest.get("ledgers", {}),
            "post_write_verification": "pass",
            "source_snapshot_reused": True,
        }, ensure_ascii=False, separators=(",", ":")))
    elif args.command == "verify-tz":
        _emit({"blockers": verify_tz_contract(args.contract, args.xlsx)})
    elif args.command == "validate-normalized-intake":
        _emit(validate_normalized_intake(_normalized_intake(args.contract)), args.output)
    elif args.command == "tz-url-project":
        _persist_artifact(build_competitor_url_projection(args.intake), args.output)
    elif args.command == "tz-topic-bootstrap":
        _persist_artifact(
            build_tz_topic_bootstrap(args.intake, limit=args.limit),
            args.output,
        )
    elif args.command == "semantic-query-project":
        _persist_artifact(
            build_semantic_query_projection(
                _normalized_intake(args.intake),
                _json_or_yaml(args.task_context),
            ),
            args.output,
        )
    elif args.command == "semantic-query-prepare":
        _persist_artifact(
            prepare_semantic_query_step(args.run_root),
            args.output,
        )
    elif args.command == "semantic-query-finalize":
        result = finalize_semantic_query_step(
            args.run_root,
            args.projection,
            args.draft,
            agent_verdict=args.agent_verdict,
        )
        _update_run_marker(args.run_root, result["next_action"])
        _emit(_compact_finalize_result(
            result,
            artifact_type="semantic_query_finalize_result",
        ))
    elif args.command == "semantic-fitness-prepare":
        _persist_artifact(
            build_semantic_fitness_candidate(
                _normalized_intake(args.intake),
                args.producer_run_id,
                _bound_semantic_fitness_context(
                    args.task_context,
                    args.run_root,
                ),
            ),
            args.output,
        )
    elif args.command == "semantic-fitness-primary-project":
        _persist_artifact(
            semantic_fitness_model_projection(
                _json_or_yaml(args.candidate),
            ),
            args.output,
        )
    elif args.command == "semantic-fitness-review-gate":
        _persist_artifact(
            build_semantic_fitness_review_gate(
                _json_or_yaml(args.candidate),
                _json_or_yaml(args.primary_selection),
            ),
            args.output,
        )
    elif args.command == "semantic-fitness-independent-project":
        _persist_artifact(
            semantic_fitness_independent_review_projection(
                _json_or_yaml(args.candidate),
                _json_or_yaml(args.primary_selection),
            ),
            args.output,
        )
    elif args.command == "semantic-fitness-resolve":
        _persist_artifact(
            build_resolved_semantic_fitness_review(
                _json_or_yaml(args.candidate),
                _json_or_yaml(args.primary_selection),
                (
                    _json_or_yaml(args.independent_review)
                    if args.independent_review
                    else None
                ),
            ),
            args.output,
        )
    elif args.command == "semantic-fitness-validate":
        _persist_artifact(
            validate_semantic_fitness_review(
                _normalized_intake(args.intake),
                args.producer_run_id,
                _json_or_yaml(args.review),
                _bound_semantic_fitness_context(
                    args.task_context,
                    args.run_root,
                ),
            ),
            args.output,
        )
    elif args.command == "semantic-fitness-complete":
        intake = _normalized_intake(args.intake)
        task_context = _bound_semantic_fitness_context(
            args.task_context,
            args.run_root,
        )
        candidate = build_semantic_fitness_candidate(
            intake,
            args.producer_run_id,
            task_context,
        )
        primary_selection = _json_or_yaml(args.primary_selection)
        gate = build_semantic_fitness_review_gate(candidate, primary_selection)
        if gate["independent_review_required"] and not args.independent_review:
            if not args.independent_projection_output:
                raise ValueError(
                    "semantic_fitness_independent_review_required:"
                    "provide --independent-projection-output"
                )
            projection = semantic_fitness_independent_review_projection(
                candidate,
                primary_selection,
            )
            _persist_artifact(projection, args.independent_projection_output)
            return
        review = build_resolved_semantic_fitness_review(
            candidate,
            primary_selection,
            (
                _json_or_yaml(args.independent_review)
                if args.independent_review
                else None
            ),
        )
        validation = validate_semantic_fitness_review(
            intake,
            args.producer_run_id,
            review,
            task_context,
        )
        if validation.get("status") != "pass":
            raise ValueError(
                "semantic_fitness_completion_invalid:"
                + ",".join(validation.get("blockers", []))
            )
        _persist_artifact(review, args.output)
    elif args.command == "semantic-fitness-run-prepare":
        _emit(prepare_semantic_fitness_step(args.run_root))
    elif args.command == "semantic-fitness-chunks-merge":
        _emit(
            merge_semantic_fitness_review_chunks(
                args.run_root,
                args.review_kind,
            )
        )
    elif args.command == "semantic-fitness-finalize":
        result = finalize_semantic_fitness_step(
            args.run_root,
            args.primary_selection,
            independent_review_path=args.independent_review,
        )
        if "next_action" in result:
            _update_run_marker(args.run_root, result["next_action"])
            _emit(_compact_finalize_result(
                result,
                artifact_type="semantic_fitness_finalize_result",
            ))
        else:
            _emit(result)
    elif args.command == "semantic-architecture-run-prepare":
        _emit(prepare_semantic_architecture_step(args.run_root))
    elif args.command == "semantic-architecture-run-finalize":
        result = finalize_semantic_architecture_step(
            args.run_root,
            args.draft,
        )
        _update_run_marker(args.run_root, result["next_action"])
        _emit(_compact_finalize_result(
            result,
            artifact_type="semantic_architecture_finalize_result",
        ))
    elif args.command == "semantic-architecture-project":
        _persist_artifact(
            build_semantic_architecture_projection(
                _normalized_intake(args.intake),
                _json_or_yaml(args.review),
                _json_or_yaml(args.query_set),
                (
                    _json_or_yaml(args.competitor_pack)
                    if args.competitor_pack
                    else None
                ),
            ),
            args.output,
        )
    elif args.command == "semantic-architecture-finalize":
        task_context, _, context_blockers = semantic_fitness_task_context_from_run(
            args.run_root
        )
        if context_blockers:
            raise ValueError(
                "semantic_architecture_finalize_context_invalid:"
                + ",".join(context_blockers)
            )
        intake = _normalized_intake(args.intake)
        design = build_semantic_design_from_draft(
            intake,
            _json_or_yaml(args.review),
            _json_or_yaml(args.projection),
            task_context,
            _json_or_yaml(args.draft),
        )
        validation = validate_semantic_design(
            intake,
            design,
            run_root=args.run_root,
        )
        if validation.get("status") != "pass":
            raise ValueError(
                "semantic_architecture_finalize_run_validation_failed:"
                + ",".join(validation.get("blockers", []))
            )
        _persist_artifact(design, args.output)
    elif args.command == "validate-semantic-design":
        _emit(
            validate_semantic_design(
                _normalized_intake(args.intake),
                _json_or_yaml(args.design),
                run_root=args.run_root,
            ),
            args.output,
        )
    elif args.command == "semantic-writer-ready":
        _persist_artifact(
            build_writer_ready_semantic_export(
                _normalized_intake(args.intake),
                _json_or_yaml(args.design),
                run_root=args.run_root,
                strategy_exclusions=(
                    _json_or_yaml(args.strategy_exclusions)
                    if args.strategy_exclusions
                    else None
                ),
            ),
            args.output,
        )
    elif args.command == "semantic-strategy-repair":
        _persist_artifact(
            repair_semantic_strategy_candidate(args.run_root),
            args.output,
        )
    elif args.command == "writer-policy-compile":
        _persist_artifact(
            build_writer_policy_bundle(
                _json_or_yaml(args.style),
                _json_or_yaml(args.language),
                _json_or_yaml(args.humanization),
                _json_or_yaml(args.author),
                _json_or_yaml(args.instructions),
                source_refs={
                    "style": str(Path(args.style).resolve()),
                    "language": str(Path(args.language).resolve()),
                    "humanization": str(Path(args.humanization).resolve()),
                    "author": str(Path(args.author).resolve()),
                    "direct_user_and_project_instructions": str(
                        Path(args.instructions).resolve()
                    ),
                },
            ),
            args.output,
        )
    elif args.command == "semantic-redundancy-prepare":
        _persist_artifact(
            prepare_redundancy_task(
                phase=args.phase,
                producer_run_id=args.producer_run_id,
                text_path=args.text,
                raw_units=_json_or_yaml(args.units) if args.units else None,
                embedding_evidence=(
                    _json_or_yaml(args.embedding_evidence)
                    if args.embedding_evidence else None
                ),
                recap_policy=_json_or_yaml(args.recap_policy) if args.recap_policy else None,
                top_k=args.top_k,
            ),
            args.output,
        )
    elif args.command == "semantic-redundancy-verify":
        _persist_artifact(
            verify_redundancy_review(
                _json_or_yaml(args.task),
                _json_or_yaml(args.review),
                previous_report=(
                    _json_or_yaml(args.previous_report)
                    if args.previous_report else None
                ),
            ),
            args.output,
        )
    elif args.command == "check-coverage":
        requirements = _json_or_yaml(args.requirements)
        if isinstance(requirements, dict):
            if requirements.get("artifact_type") == NORMALIZED_INTAKE:
                _persist_artifact({
                    "artifact_type": "semantic_coverage_report",
                    "status": "blocked",
                    "blockers": ["semantic_design_required_before_coverage"],
                }, args.output)
                return
            if requirements.get("artifact_type") == SEMANTIC_DESIGN:
                requirements = requirements.get("coverage_contract", [])
            elif requirements.get("artifact_type") == "writer_ready_semantic_pack":
                validation = validate_writer_ready_semantic_pack(requirements)
                if validation.get("status") != "pass":
                    _persist_artifact({
                        "artifact_type": "semantic_coverage_report",
                        "status": "blocked",
                        "blockers": [
                            "writer_ready_semantic_pack_invalid:" + blocker
                            for blocker in validation.get("blockers", [])
                        ],
                    }, args.output)
                    return
                requirements = writer_pack_coverage_requirements(requirements)
            else:
                requirements = requirements.get("requirements", [])
        text = Path(args.text).read_text(encoding="utf-8")
        _persist_artifact(
            check_semantic_coverage(text, requirements, args.language),
            args.output,
        )
    elif args.command == "semantic-reconcile":
        intake = _normalized_intake(args.intake)
        design = _json_or_yaml(args.design)
        writer_pack = _json_or_yaml(args.writer_pack)
        submitted_coverage_report = _json_or_yaml(args.coverage_report)
        final_content_sha256 = sha256_file(args.text)
        text = Path(args.text).read_bytes().decode("utf-8")
        coverage_report = rebuild_final_coverage_from_text(
            text,
            writer_pack,
            submitted_coverage_report,
            final_content_sha256,
        )
        write_json(args.rebuilt_coverage_output, coverage_report)
        report = build_final_semantic_reconciliation(
            intake,
            design,
            writer_pack,
            coverage_report,
            final_content_sha256,
        )
        validation = validate_final_semantic_reconciliation(
            report,
            intake=intake,
            design=design,
            writer_pack=writer_pack,
            coverage_report=coverage_report,
            final_content_sha256=final_content_sha256,
        )
        if validation.get("status") != "pass":
            raise ValueError(
                "final_semantic_reconciliation_invalid:"
                + ",".join(validation.get("blockers", []))
            )
        _persist_artifact(report, args.output)
    elif args.command == "tz-completion-report":
        text = Path(args.text).read_bytes().decode("utf-8")
        writer_pack = (
            _json_or_yaml(args.writer_pack) if args.writer_pack else None
        )
        reconciliation = (
            _json_or_yaml(args.reconciliation)
            if args.reconciliation
            else None
        )
        normalized_intake = (
            _normalized_intake(args.intake) if args.intake else None
        )
        semantic_design = (
            _json_or_yaml(args.design) if args.design else None
        )
        semantic_coverage_report = (
            _json_or_yaml(args.coverage_report)
            if args.coverage_report
            else None
        )
        volume_requirements = (
            _json_or_yaml(args.volume_requirements)
            if args.volume_requirements
            else None
        )
        report = build_tz_completion_report(
            text,
            writer_ready_semantic_pack=writer_pack,
            final_semantic_reconciliation=reconciliation,
            normalized_intake=normalized_intake,
            semantic_design=semantic_design,
            semantic_coverage_report=semantic_coverage_report,
            explicit_volume_requirements=volume_requirements,
            language=args.language,
        )
        validation = validate_tz_completion_report(
            report,
            text,
            writer_ready_semantic_pack=writer_pack,
            final_semantic_reconciliation=reconciliation,
            normalized_intake=normalized_intake,
            semantic_design=semantic_design,
            semantic_coverage_report=semantic_coverage_report,
            explicit_volume_requirements=volume_requirements,
            language=args.language,
        )
        if validation.get("status") != "pass":
            raise ValueError(
                "tz_completion_report_invalid:"
                + ",".join(validation.get("blockers", []))
            )
        _persist_tz_completion_artifacts(
            report,
            args.output,
            args.markdown_output,
        )
    elif args.command == "objective-check":
        text = Path(args.text).read_text(encoding="utf-8")
        _emit(objective_text_check(text, _json_or_yaml(args.constraints)), args.output)
    elif args.command == "research-plan-check":
        _emit(validate_research_query_plan(
            _json_or_yaml(args.plan),
            _json_or_yaml(args.profile),
        ), args.output)
    elif args.command == "citation-check":
        text = Path(args.text).read_text(encoding="utf-8")
        _emit(validate_public_citation_projection(
            text,
            _json_or_yaml(args.profile),
        ), args.output)
    elif args.command == "language-check":
        text = Path(args.text).read_text(encoding="utf-8")
        review = (
            _json_or_yaml(args.exception_review)
            if args.exception_review
            else None
        )
        _emit(deterministic_language_check(
            text,
            _json_or_yaml(args.profile),
            exception_review=review,
        ), args.output)
    elif args.command == "evidence-check":
        _emit(verify_evidence_pack(_json_or_yaml(args.pack), args.max_age_days), args.output)
    elif args.command == "rating-calculate":
        _emit(calculate_rating(_json_or_yaml(args.input)), args.output)
    elif args.command == "author-layer-check":
        _emit(verify_author_layer(_json_or_yaml(args.pack), _json_or_yaml(args.allowed_authors)), args.output)
    elif args.command == "series-check":
        pack = _json_or_yaml(args.series_pack)
        mapping = _json_or_yaml(args.contents)
        contents = {item_id: Path(path).read_text(encoding="utf-8") for item_id, path in mapping.items()}
        review = _json_or_yaml(args.independent_review) if args.independent_review else None
        _emit(verify_content_series(pack, contents, args.language, independent_review=review), args.output)
    elif args.command == "series-structure-check":
        _emit(verify_series_structure(_json_or_yaml(args.series_pack)), args.output)
    elif args.command == "series-resolve-requests":
        pack = _json_or_yaml(args.series_pack)
        requests = {
            str(item.get("id")): normalize_series_item_request(pack, item)
            for item in pack.get("items", [])
            if isinstance(item, dict) and item.get("id")
        }
        _emit({
            "schema_version": 1,
            "artifact_type": "series_material_request_set",
            "series_id": pack.get("series_id"),
            "requests": requests,
        }, args.output)
    elif args.command == "series-bind-reports":
        _emit(build_series_report_binding(
            _json_or_yaml(args.series_pack),
            _json_or_yaml(args.structure_report),
            _json_or_yaml(args.final_report),
        ), args.output)
    elif args.command == "series-structure-diff":
        _emit(diff_series_structure(
            _json_or_yaml(args.previous),
            _json_or_yaml(args.current),
        ), args.output)
    elif args.command == "series-state-commit":
        _emit(persist_series_state_atomic(
            args.series_root,
            _json_or_yaml(args.series_pack),
        ), args.output)
    elif args.command == "visual-select":
        _emit(select_visual_format(_json_or_yaml(args.request), _json_or_yaml(args.capabilities)))
    elif args.command == "visual-branch-resolve":
        _emit(resolve_run_visual_branch(
            args.run_root,
            decision=args.decision,
            decision_reason=args.decision_reason,
            visual_formats=args.visual_format,
        ), args.output)
    elif args.command == "svg-build":
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(build_svg(_json_or_yaml(args.spec)), encoding="utf-8")
        _emit({"status": "created", "path": str(output.resolve())})
    elif args.command == "visual-check":
        content = Path(args.content).read_text(encoding="utf-8") if args.content else ""
        _emit(validate_visual_manifest(_json_or_yaml(args.manifest), args.base_dir, content), args.output)
    elif args.command == "html-render":
        content_path = Path(args.content).resolve()
        html_path = Path(args.html_output).resolve()
        manifest_path = Path(args.manifest_output).resolve()
        if len({content_path, html_path, manifest_path}) != 3:
            raise ValueError("html delivery input and output paths must be distinct")
        visual_manifest = (
            _json_or_yaml(args.visual_manifest) if args.visual_manifest else None
        )
        built = build_html_delivery(
            content_path.read_text(encoding="utf-8"),
            visual_manifest,
            language=args.language,
            title=args.title,
            page_function=args.page_function,
            html_output=html_path,
            manifest_output=manifest_path,
        )
        _emit({
            "schema_version": 1,
            "artifact_type": "delivery_html_receipt",
            "status": "written",
            "html_path": str(html_path),
            "html_sha256": built["manifest"]["html_sha256"],
            "manifest_path": str(manifest_path),
            "manifest_sha256": built["manifest"]["manifest_sha256"],
            "content_sha256": built["manifest"]["content_sha256"],
            "validation_status": built["validation"]["status"],
        })
    elif args.command == "training-reference-import":
        _emit(import_training_reference(
            args.root,
            args.scope,
            args.source,
            expected_manifest_sha256=args.expected_manifest_sha256,
        ), args.output)
    elif args.command == "project-learning-prepare":
        behavior_preview = _json_or_yaml(args.behavior_preview)
        if not isinstance(behavior_preview, dict):
            raise ValueError("behavior_preview must be a JSON/YAML object")
        training_references: list[dict[str, Any]] = []
        for receipt_path in args.training_reference or []:
            receipt = _json_or_yaml(receipt_path)
            if not isinstance(receipt, dict):
                raise ValueError(
                    "training_references must contain JSON/YAML objects"
                )
            training_references.append(receipt)
        feedback_text = (
            Path(args.feedback_file).read_text(encoding="utf-8")
            if args.feedback_file
            else args.feedback_text
        )
        _emit(prepare_project_learning_intake(
            args.root,
            target_file=args.target_file,
            field=args.field,
            new_value=_json_or_yaml(args.new_value),
            behavior_preview=behavior_preview,
            feedback_kind=args.feedback_kind,
            feedback_text=feedback_text,
            producer_id=args.producer_id,
            expected_manifest_sha256=args.expected_manifest_sha256,
            training_references=training_references,
        ), args.output)
    elif args.command == "style-evidence-extract":
        from .style import extract_style_evidence
        _emit(extract_style_evidence(Path(args.source).read_text(encoding="utf-8"),
                                    Path(args.excerpt_file).read_text(encoding="utf-8")), args.output)
    elif args.command == "project-learning-review-submit":
        _emit(submit_project_learning_review(args.root, intake_ref=args.intake_ref,
              receipt=_json_or_yaml(args.review), expected_manifest_sha256=args.expected_manifest_sha256), args.output)
    elif args.command == "training-review-hash-check":
        result = verify_training_review_hashes(args.root, args.intake_ref,
                                              args.expected_intake_sha256)
        _emit(result, None)
        if result["status"] != "pass":
            raise SystemExit(1)
    elif args.command == "training-review-record":
        bindings_payload = _json_or_yaml(args.bindings)
        if not isinstance(bindings_payload, dict):
            raise ValueError("training_review_bindings_object_required")
        bindings = bindings_payload.get("review_bindings", bindings_payload)
        required_binding_fields = {
            "training_scope",
            "producer_id",
            "candidate_sha256",
            "source_sha256s",
            "profile_sha256",
            "proposal_sha256",
        }
        if not isinstance(bindings, dict) or not required_binding_fields.issubset(
            bindings
        ):
            raise ValueError("training_review_bindings_fields_invalid")
        _emit(prepare_training_review_receipt(
            training_scope=bindings["training_scope"],
            producer_id=bindings["producer_id"],
            reviewer_id=args.reviewer_id,
            reviewed_at=args.reviewed_at,
            verdict=args.verdict,
            candidate_sha256=bindings["candidate_sha256"],
            source_sha256s=bindings["source_sha256s"],
            profile_sha256=bindings["profile_sha256"],
            proposal_sha256=bindings["proposal_sha256"],
            blockers=args.blocker,
            findings=args.finding,
        ), args.output)
    elif args.command == "ab-environment":
        _emit(attest_ab_environment(
            _json_or_yaml(args.environment),
            task_path=args.task,
            project_root=args.project_root,
        ), args.output)
    elif args.command == "ab-prepare":
        public_path = Path(args.public_output).resolve()
        key_path = Path(args.key_output).resolve()
        if public_path.exists() or key_path.exists():
            raise FileExistsError("A/B public pack and sealed key must be new files")
        if key_path == public_path or public_path.parent in key_path.parents:
            raise ValueError("sealed A/B key must be outside the public pack directory")
        public, key = prepare_blind_ab(
            _json_or_yaml(args.baseline), _json_or_yaml(args.candidate),
            _json_or_yaml(args.environment), args.changed_component,
            task_path=args.task,
            project_root=args.project_root,
            variant_output_dir=public_path.parent,
        )
        write_json(public_path, public)
        public_path.chmod(0o444)
        write_json(key_path, key)
        key_path.chmod(0o600)
        _emit({
            "status": "prepared",
            "public_output": str(public_path),
            "answer_key_sealed": True,
        })
    elif args.command == "ab-record":
        liked = _json_or_yaml(args.liked) if args.liked else []
        disliked = _json_or_yaml(args.disliked) if args.disliked else []
        if not isinstance(liked, list) or not isinstance(disliked, list):
            raise ValueError("liked and disliked must be JSON/YAML arrays")
        _emit(record_ab_verdict(
            _json_or_yaml(args.public),
            _json_or_yaml(args.key),
            args.verdict,
            actor=args.actor,
            decided_at=args.decided_at,
            decision_receipt=args.decision_receipt,
            rationale=args.rationale,
            liked=liked,
            disliked=disliked,
            variant_base_dir=Path(args.public).resolve().parent,
            profile_action=args.profile_action,
        ), args.output)
    elif args.command == "change-preview":
        _emit(preview_project_correction(
            _json_or_yaml(args.profile), args.target_file, args.field,
            _json_or_yaml_or_inline(args.new_value, label="new_value"),
            _json_or_yaml_or_inline(
                args.behavior_preview,
                label="behavior_preview",
            ),
        ), args.output)
    elif args.command == "change-apply":
        _emit(apply_project_correction(
            args.root,
            _json_or_yaml(args.proposal),
            args.consent == "yes",
            args.rerun,
            consent_actor=args.actor,
            consent_at=args.consent_at,
            consent_receipt=args.consent_receipt,
            run_roots=args.run_root,
            rerun_step=args.rerun_step,
            learning_intake_ref=args.learning_intake_ref,
            training_review_receipt=(
                _json_or_yaml(args.training_review)
                if args.training_review
                else None
            ),
        ), args.output)
    elif args.command == "change-rollback":
        _emit(rollback_project_correction(
            args.root,
            args.proposal_id,
            consent_actor=args.actor,
            consent_at=args.consent_at,
            consent_receipt=args.consent_receipt,
            rerun_scope=args.rerun,
            run_roots=args.run_root,
            rerun_step=args.rerun_step,
        ), args.output)
    elif args.command == "execution-identity-issue":
        _emit(_issue_run_execution_identity(
            args.run_root,
            role=args.role,
            label=args.label,
        ), args.output)
    elif args.command == "content-register":
        if args.output:
            output_path = Path(args.output).expanduser().resolve(strict=False)
            content_path = Path(args.content).expanduser().resolve(strict=False)
            run_root_path = Path(args.run_root).expanduser().resolve(
                strict=False
            )
            if output_path.suffix.casefold() != ".json":
                raise ValueError("content_register_output_must_be_json")
            if output_path == content_path:
                raise ValueError("content_register_output_must_not_replace_content")
            if (
                output_path == run_root_path
                or run_root_path in output_path.parents
            ):
                raise ValueError(
                    "content_register_output_must_stay_outside_run_root"
                )
        _emit(register_content_revision(
            args.run_root,
            args.content,
        ), args.output)
    elif args.command == "research-finalize":
        result = finalize_research_step(
            args.run_root,
            args.draft,
            args.output,
            agent_verdict=args.agent_verdict,
        )
        _update_run_marker(args.run_root, result["next_action"])
        _emit(_compact_finalize_result(
            result,
            artifact_type="research_finalize_result",
        ))
    elif args.command == "blueprint-review-prepare":
        _emit(prepare_blueprint_review(
            args.run_root,
            args.candidate,
        ))
    elif args.command == "blueprint-review-submit":
        _emit(submit_blueprint_review(
            args.run_root,
            args.review,
        ))
    elif args.command == "blueprint-finalize":
        result = finalize_blueprint_step(
            args.run_root,
            args.candidate,
            agent_verdict=args.agent_verdict,
        )
        _update_run_marker(args.run_root, result["next_action"])
        _emit(_compact_finalize_result(
            result,
            artifact_type="blueprint_finalize_result",
        ))
    elif args.command == "semantic-strategy-review-prepare":
        _emit(prepare_semantic_strategy_review(
            args.run_root,
            args.candidate,
        ))
    elif args.command == "semantic-strategy-review-submit":
        _emit(submit_semantic_strategy_review(
            args.run_root,
            args.review,
        ))
    elif args.command == "semantic-strategy-finalize":
        result = finalize_semantic_strategy_step(
            args.run_root,
            args.candidate,
        )
        _update_run_marker(args.run_root, result["next_action"])
        _emit(_compact_finalize_result(
            result,
            artifact_type="semantic_strategy_finalize_result",
        ))
    elif args.command == "writer-prepare":
        _emit(prepare_writer_step(
            args.run_root,
            args.candidate,
        ))
    elif args.command == "writer-finalize":
        result = finalize_writer_step(
            args.run_root,
            args.candidate,
        )
        _update_run_marker(args.run_root, result["next_action"])
        _emit(_compact_finalize_result(
            result,
            artifact_type="writer_finalize_result",
        ))
    elif args.command == "series-review-prepare":
        _emit(prepare_series_review(
            args.run_root,
            args.candidate,
        ))
    elif args.command == "series-review-submit":
        _emit(submit_series_review(
            args.run_root,
            args.review,
        ))
    elif args.command == "series-finalize":
        result = finalize_series_review(
            args.run_root,
            args.candidate,
        )
        _update_run_marker(args.run_root, result["next_action"])
        _emit(_compact_finalize_result(
            result,
            artifact_type="series_finalize_result",
        ))
    elif args.command == "series-final-quality-finalize":
        result = finalize_series_final_quality(
            args.run_root,
            args.candidate,
        )
        _update_run_marker(args.run_root, result["next_action"])
        _emit(_compact_finalize_result(
            result,
            artifact_type="series_final_quality_finalize_result",
        ))
    elif args.command == "semantic-output-run-prepare":
        _emit(prepare_semantic_output_step(
            args.run_root,
            args.candidate,
        ))
    elif args.command == "semantic-output-chunks-merge":
        _emit(merge_semantic_output_review_chunks(args.run_root))
    elif args.command == "semantic-finalize":
        result = finalize_semantic_output_step(
            args.run_root,
            args.candidate,
        )
        _update_run_marker(args.run_root, result["next_action"])
        _emit(_compact_finalize_result(
            result,
            artifact_type="semantic_finalize_result",
        ))
    elif args.command == "visual-plan-finalize":
        result = finalize_noop_visual_plan(
            args.run_root,
            decision_reason=args.reason,
        )
        _update_run_marker(args.run_root, result["next_action"])
        _emit(_compact_finalize_result(
            result,
            artifact_type="visual_plan_finalize_result",
        ))
    elif args.command == "final-review-prepare":
        _emit(prepare_final_review(
            args.run_root,
            args.candidate,
        ))
    elif args.command == "final-review-submit":
        _emit(submit_final_review(
            args.run_root,
            args.review,
        ))
    elif args.command == "final-finalize":
        result = finalize_final_review(
            args.run_root,
            args.candidate,
        )
        _update_run_marker(args.run_root, result["next_action"])
        _emit(_compact_finalize_result(
            result,
            artifact_type="final_finalize_result",
        ))
    elif args.command == "final-repair-prepare":
        _emit(prepare_final_repair(
            args.run_root,
            args.candidate,
        ))
    elif args.command == "final-repair-register":
        result = register_final_repair(
            args.run_root,
            args.candidate,
        )
        _update_run_marker(args.run_root, result["next_action"])
        result["next_action"] = _compact_navigation(result["next_action"])
        _emit(result)
    elif args.command == "record-step":
        checker = _json_or_yaml(args.checker)
        if not isinstance(checker, dict):
            raise ValueError("checker must be a JSON/YAML object")
        if args.checker_execution_id:
            existing_checker_id = checker.get("checker_run_id")
            if existing_checker_id not in {None, args.checker_execution_id}:
                raise ValueError(
                    "checker execution ID conflicts with checker artifact"
                )
            checker = dict(checker)
            checker["checker_run_id"] = args.checker_execution_id
        if args.evidence_manifest:
            checker = dict(checker)
            checker["evidence_manifest"] = _json_or_yaml(args.evidence_manifest)
        attempt = record_step_attempt(
            args.run_root,
            args.step,
            args.producer_run_id,
            args.candidate,
            checker,
            producer_identity_token=args.producer_identity_token,
            checker_identity_token=args.checker_identity_token,
        )
        navigation = next_action(args.run_root)
        _update_run_marker(args.run_root, navigation)
        _emit(_compact_recorded_step_result(
            attempt,
            navigation,
        ))
    elif args.command == "resume":
        _emit(resume_point(args.run_root))
    elif args.command == "next-action":
        navigation = next_action(args.run_root)
        _update_run_marker(args.run_root, navigation)
        _emit(_compact_navigation(navigation))
    elif args.command == "advance-until-model":
        result = advance_until_model(
            args.run_root,
            max_transitions=args.max_transitions,
        )
        if isinstance(result.get("next_action"), dict):
            result["next_action"] = _compact_navigation(result["next_action"])
        _emit(result)
    elif args.command == "run-route-recover":
        _emit(restore_canonical_run_route(args.run_root))
    elif args.command == "step-finalize":
        result = finalize_current_step(
            args.run_root,
            args.candidate,
            agent_verdict=args.agent_verdict,
        )
        _update_run_marker(args.run_root, result["next_action"])
        _emit(_compact_finalize_result(
            result,
            artifact_type="step_finalize_result",
        ))
    elif args.command == "run-step":
        _emit(direct_step_action(args.run_root, args.step))
    elif args.command == "telemetry-record":
        _emit(record_host_telemetry(args.run_root, _json_or_yaml(args.event)))
    elif args.command == "telemetry-report":
        _emit(host_telemetry_report(args.run_root))
    elif args.command == "content-block-manifest":
        _persist_artifact(
            build_content_block_manifest(
                Path(args.content).read_text(encoding="utf-8")
            ),
            args.output,
        )
    elif args.command == "term-lock-build":
        _persist_artifact(
            build_term_lock_manifest(
                Path(args.content).read_text(encoding="utf-8"),
                _coverage_requirements(_json_or_yaml(args.requirements)),
                args.language,
            ),
            args.output,
        )
    elif args.command == "term-lock-check":
        _persist_artifact(
            validate_term_lock_transition(
                _json_or_yaml(args.manifest),
                Path(args.content).read_text(encoding="utf-8"),
            ),
            args.output,
        )
    elif args.command == "incremental-recheck":
        before_text = Path(args.before).read_text(encoding="utf-8")
        after_text = Path(args.after).read_text(encoding="utf-8")
        _persist_artifact(
            build_incremental_recheck_plan(
                build_content_block_manifest(before_text),
                build_content_block_manifest(after_text),
                before_text=before_text,
                after_text=after_text,
            ),
            args.output,
        )
    elif args.command == "report":
        _emit(build_material_report(args.run_root))
    elif args.command == "text-handoff":
        _emit(build_text_handoff(args.run_root))
    elif args.command == "reflect":
        interventions = _json_or_yaml(args.user_interventions) if args.user_interventions else []
        _emit(reflect_on_run(args.run_root, interventions))
    elif args.command == "recovery-build":
        entries = _json_or_yaml(args.entries)
        if not isinstance(entries, list):
            raise ValueError("recovery entries must be a JSON/YAML array")
        _emit(build_recovery_package(
            args.package,
            args.material_id,
            entries,
        ))
    elif args.command == "recovery-restore":
        _emit(restore_recovery_package(
            args.package,
            args.destination,
        ))
    elif args.command == "validate-system":
        _emit(validate_system(args.root))
    elif args.command == "validate-installation":
        _emit(validate_installation(
            args.skills_root,
            args.system_root or default_system_root(),
        ))


def _run_installed_command() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else None
    try:
        with _run_root_command_lock(sys.argv[1:]):
            _run_command()
    except (OSError, RuntimeError, ValueError, TypeError) as exc:
        operational = _translate_cli_operational_error(command, exc)
        if operational is None:
            raise
        raise operational from exc


def main(argv: list[str] | None = None) -> None:
    """Run the CLI, preserving direct-call exceptions for runtime API users.

    Installed launchers invoke ``main()`` without an argument and therefore
    receive the stable operational-error envelope.  Tests and Python callers
    that deliberately pass an argv list retain the historical exception API.
    Programming errors are never caught on either path.
    """

    if argv is not None:
        with _run_root_command_lock(argv):
            _run_command(argv)
        return
    command = sys.argv[1] if len(sys.argv) > 1 else None
    try:
        _run_installed_command()
    except CliOperationalError as exc:
        _emit(_operational_error_envelope(exc, command))
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()

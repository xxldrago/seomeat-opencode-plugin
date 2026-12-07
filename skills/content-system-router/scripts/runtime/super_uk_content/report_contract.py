from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from .run_evidence import (
    accepted_semantic_completion_projection,
    handoff_persistence_status,
)
from .utils import read_data, sha256_file


AUTOMATIC_TERMINAL_STEPS = {"build-material-report", "reflect-on-run"}


def _attempts(root: Path, step_id: str) -> list[dict[str, Any]]:
    step_root = root / "steps" / step_id
    if not step_root.is_dir():
        return []
    return [read_data(path) for path in sorted(step_root.glob("attempt-*.yaml"))]


def _safe_data(path: Path) -> Any:
    try:
        return read_data(path) if path.is_file() else None
    except Exception:
        return None


def _parse_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _runtime_timing(status: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Report observed runtime timestamps; never invent or estimate duration."""

    started_at = status.get("created_at")
    started = _parse_timestamp(started_at)
    recorded_values = [
        attempt.get("recorded_at")
        for row in rows
        for attempt in row.get("_attempts", [])
        if isinstance(attempt, dict)
    ]
    parsed = [
        (raw, timestamp)
        for raw in recorded_values
        if (timestamp := _parse_timestamp(raw)) is not None
    ]
    if started is None or not parsed:
        return {
            "source": "runtime_timestamps",
            "status": "unavailable",
            "started_at": started_at if started is not None else None,
            "last_recorded_at": None,
            "observed_elapsed_seconds": None,
            "estimate": None,
        }
    last_raw, last = max(parsed, key=lambda item: item[1])
    elapsed = max(0, int((last - started).total_seconds()))
    return {
        "source": "runtime_timestamps",
        "status": "observed",
        "started_at": started_at,
        "last_recorded_at": last_raw,
        "observed_elapsed_seconds": elapsed,
        "estimate": None,
    }


def _stage_telemetry(
    root: Path,
    status: dict[str, Any],
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Expose measured runtime boundaries and artifact sizes without estimates."""

    from .workflow_runtime import host_telemetry_report

    host_report = host_telemetry_report(root)
    host_steps = {
        str(row.get("step_id")): row
        for row in host_report.get("steps", [])
        if isinstance(row, dict) and row.get("step_id")
    }
    previous = _parse_timestamp(status.get("created_at"))
    stages: list[dict[str, Any]] = []
    for row in rows:
        attempts = [
            attempt
            for attempt in row.get("_attempts", [])
            if isinstance(attempt, dict)
        ]
        completed_values = [
            (attempt.get("recorded_at"), _parse_timestamp(attempt.get("recorded_at")))
            for attempt in attempts
        ]
        completed_values = [
            (raw, parsed) for raw, parsed in completed_values if parsed is not None
        ]
        completed_raw, completed = (
            max(completed_values, key=lambda value: value[1])
            if completed_values
            else (None, None)
        )
        candidate_bytes: int | None = None
        if attempts:
            candidate_ref = attempts[-1].get("candidate_ref")
            if isinstance(candidate_ref, str) and candidate_ref:
                candidate_path = (root / candidate_ref).resolve()
                if root in candidate_path.parents and candidate_path.is_file():
                    candidate_bytes = candidate_path.stat().st_size
        elapsed = (
            max(0, int((completed - previous).total_seconds()))
            if completed is not None and previous is not None
            else None
        )
        host_step = host_steps.get(str(row.get("step_id")), {})
        host_tokens = (
            host_step.get("tokens", {})
            if isinstance(host_step.get("tokens"), dict)
            else {}
        )
        stages.append({
            "step_id": row.get("step_id"),
            "status": row.get("status"),
            "attempt_count": len(attempts),
            "completed_at": completed_raw,
            "wall_clock_since_previous_step_seconds": elapsed,
            "candidate_bytes": candidate_bytes,
            "model_usage": {
                "status": "observed" if host_step else "unavailable",
                "event_count": host_step.get("event_count", 0),
                "model_call_count": host_step.get("model_call_count", 0),
                "subagent_event_count": host_step.get("subagent_event_count", 0),
                "retry_count": host_step.get("retry_count", 0),
                "duration_ms": host_step.get("duration_ms"),
                "input_tokens": host_tokens.get("input"),
                "cache_read_tokens": host_tokens.get("cache_read"),
                "output_tokens": host_tokens.get("output"),
                "reasoning_tokens": host_tokens.get("reasoning"),
            },
        })
        if completed is not None:
            previous = completed
    return {
        "schema_version": 1,
        "source": "runtime_attempt_timestamps_and_artifacts",
        "durations_are_estimates": False,
        "stages": stages,
        "performance_target": host_report.get("performance_target"),
        "performance_stages": host_report.get("stages", []),
    }


def _final_evidence_manifest(root: Path) -> dict[str, Any]:
    attempts = _attempts(root, "final-quality-check")
    if not attempts:
        return {}
    reference = attempts[-1].get("evidence_manifest_ref")
    if not isinstance(reference, str) or not reference:
        return {}
    path = (root / reference).resolve()
    if root not in path.parents:
        return {}
    value = _safe_data(path)
    return value if isinstance(value, dict) else {}


def _completion_projection(root: Path) -> dict[str, Any]:
    manifest = _final_evidence_manifest(root)
    completion = manifest.get("semantic_completion")
    if not isinstance(completion, dict):
        return {
            "mode": "not_run",
            "status": "not_run",
            "report_ref": None,
            "report_sha256": None,
            "actual_volume": None,
            "volume_guidance": [],
            "summary": {
                "selected_item_count": 0,
                "satisfied_item_count": 0,
                "unsatisfied_item_count": 0,
            },
            "items_inlined": False,
            "items_ref": None,
            "exceptions": [],
        }
    reference = completion.get("report_ref")
    path = (
        (root / reference).resolve()
        if isinstance(reference, str) and reference
        else None
    )
    report = (
        _safe_data(path)
        if path is not None and root in path.parents
        else None
    )
    if not isinstance(report, dict):
        return {
            "mode": completion.get("mode", "unknown"),
            "status": "invalid",
            "report_ref": reference,
            "report_sha256": completion.get("report_sha256"),
            "actual_volume": None,
            "volume_guidance": [],
            "summary": {
                "selected_item_count": 0,
                "satisfied_item_count": 0,
                "unsatisfied_item_count": 0,
            },
            "items_inlined": False,
            "items_ref": reference,
            "exceptions": [],
        }
    items = [row for row in report.get("items", []) if isinstance(row, dict)]
    exception_rows = [
        row
        for row in items
        if row.get("closure_proven") is not True
        or row.get("final_status") not in {"covered", "reduction_only"}
    ]
    exceptions = [
        {
            "item_id": row.get("item_id"),
            "item_type": row.get("item_type"),
            "text": row.get("text"),
            "final_status": row.get("final_status"),
            "closure_method": row.get("closure_method"),
            "closure_proven": row.get("closure_proven"),
            "lexical_evidence": {
                "covered": row.get("lexical_evidence", {}).get("covered"),
                "count": row.get("lexical_evidence", {}).get("count", 0),
            },
            "locations": list(row.get("locations", []))[:1],
        }
        for row in exception_rows
    ]
    source_status = report.get("status")
    unverified_volume_count = int(
        report.get("summary", {}).get("volume_unverified_count") or 0
    )
    outside_volume_count = int(
        report.get("summary", {}).get("volume_outside_guidance_count") or 0
    )
    declared_exception_kinds = sum((
        bool(exceptions),
        bool(unverified_volume_count),
        bool(outside_volume_count),
    ))
    if source_status == "pass" and declared_exception_kinds > 1:
        projected_status = "pass_with_exceptions"
    elif source_status == "pass" and exceptions:
        projected_status = "pass_with_optional_exceptions"
    elif source_status == "pass" and unverified_volume_count:
        projected_status = "pass_with_unverified_volume"
    elif source_status == "pass" and outside_volume_count:
        projected_status = "pass_with_volume_variance"
    else:
        projected_status = source_status
    return {
        "mode": report.get("mode"),
        "status": projected_status,
        "source_status": source_status,
        "report_ref": reference,
        "report_sha256": report.get("report_sha256"),
        "actual_volume": report.get("actual_volume"),
        "volume_guidance": report.get("volume_guidance", []),
        "summary": report.get("summary", {}),
        "items_inlined": False,
        "items_ref": reference,
        "item_count": len(items),
        "exceptions": exceptions,
        "exception_count": len(exceptions),
    }


def _context_confirmation(root: Path) -> dict[str, Any]:
    binding_path = root / "inputs" / "context-binding.json"
    binding = _safe_data(binding_path)
    result: dict[str, Any] = {
        "binding_status": "bound" if isinstance(binding, dict) else "missing",
        "resolved_scope": (
            binding.get("resolved_scope") if isinstance(binding, dict) else None
        ),
        "binding_sha256": (
            binding.get("binding_sha256") if isinstance(binding, dict) else None
        ),
        "binding_file_sha256": (
            sha256_file(binding_path) if binding_path.is_file() else None
        ),
        "context_snapshot_ref": (
            binding.get("context_snapshot_ref")
            if isinstance(binding, dict)
            else None
        ),
        "knowledge_context_ref": (
            binding.get("knowledge_retrieval_context_ref")
            if isinstance(binding, dict)
            else None
        ),
        "business_generation_context_ref": (
            binding.get("business_generation_context_ref")
            if isinstance(binding, dict)
            else None
        ),
        "writer_requirements_before_generation": "not_attested",
        "writer_policy_bundle_sha256": None,
        "task_business_contract_sha256": None,
        "semantic_strategy_sha256": None,
        "research_evidence_sha256": None,
    }
    write_attempts = _attempts(root, "write-content")
    if write_attempts:
        checker = write_attempts[-1].get("checker", {})
        attestation = (
            checker.get("writer_policy_consumption_attestation")
            if isinstance(checker, dict)
            else None
        )
        if isinstance(attestation, dict):
            result["writer_requirements_before_generation"] = (
                "attested"
                if attestation.get("status") == "pass"
                else "failed"
            )
            result["writer_policy_bundle_sha256"] = attestation.get(
                "writer_policy_bundle_sha256"
            )
            for field in (
                "task_business_contract_sha256",
                "semantic_strategy_sha256",
                "research_evidence_sha256",
            ):
                result[field] = attestation.get(field)
    return result


def terminal_binding(run_root: str | Path) -> dict[str, Any]:
    root = Path(run_root).resolve()
    route = read_data(root / "route-card.yaml")
    candidates: list[dict[str, Any]] = []
    for planned in route.get("steps", []):
        for attempt in _attempts(root, str(planned.get("id", ""))):
            if attempt.get("terminal_reason"):
                candidates.append(attempt)
    if not candidates:
        return {}
    terminal = candidates[-1]
    return {
        "terminal_reason": terminal.get("terminal_reason"),
        "terminal_source_step": terminal.get("step_id"),
        "terminal_source_attempt_sha256": terminal.get("attempt_sha256"),
        "terminal_source_decision": terminal.get("decision", {}).get("status"),
    }


def material_report_projection(run_root: str | Path) -> dict[str, Any]:
    root = Path(run_root).resolve()
    status = read_data(root / "status.yaml")
    route = read_data(root / "route-card.yaml")
    mode = route.get("mode", "standard")
    rows: list[dict[str, Any]] = []
    for planned in route.get("steps", []):
        step_id = planned["id"]
        attempts = _attempts(root, step_id)
        latest = attempts[-1] if attempts else None
        row = {
            "step_id": step_id,
            "critical": planned.get("critical"),
            "status": (
                planned.get("status")
                if latest is None
                else latest.get("decision", {}).get("status")
            ),
            "execution_count": len(attempts),
            "blockers": (
                [] if latest is None else latest.get("decision", {}).get("blocker_codes", [])
            ),
            "_attempts": attempts,
        }
        if step_id in AUTOMATIC_TERMINAL_STEPS:
            row["status"] = "passed"
            row["execution_count"] = max(1, row["execution_count"])
        if mode == "standard" and latest:
            row.update({
                "candidate_sha256": latest.get("candidate_sha256"),
                "checker_run_id": latest.get("checker", {}).get("checker_run_id"),
                "verifier_type": planned.get("verifier_type"),
            })
        rows.append(row)
    timing = _runtime_timing(status, rows)
    stage_telemetry = _stage_telemetry(root, status, rows)
    for row in rows:
        row.pop("_attempts", None)
    unresolved = [
        row
        for row in rows
        if row["step_id"] not in AUTOMATIC_TERMINAL_STEPS
        and row["status"] not in {"passed", "not_applicable", "deferred"}
    ]
    completion = _completion_projection(root)
    if completion.get("status") == "not_run":
        diagnostic_completion = accepted_semantic_completion_projection(root)
        if diagnostic_completion.get("status") != "not_run":
            completion = diagnostic_completion
    final_evidence = _final_evidence_manifest(root)
    check_rows = [
        row for row in rows if row["step_id"] not in AUTOMATIC_TERMINAL_STEPS
    ]
    critical_rows = [row for row in check_rows if row.get("critical") is True]
    check_summary = {
        "planned_count": len(check_rows),
        "passed_count": sum(row["status"] == "passed" for row in check_rows),
        "not_applicable_or_deferred_count": sum(
            row["status"] in {"not_applicable", "deferred"}
            for row in check_rows
        ),
        "unresolved_count": len(unresolved),
        "critical_count": len(critical_rows),
        "critical_passed_count": sum(
            row["status"] == "passed" for row in critical_rows
        ),
    }
    write_position = next(
        (
            index
            for index, row in enumerate(rows)
            if row["step_id"] == "write-content"
        ),
        None,
    )
    draft_ready = bool(
        write_position is not None
        and rows[write_position]["status"] == "passed"
        and all(
            row["status"] in {"passed", "not_applicable", "deferred"}
            for row in rows[: write_position + 1]
            if row.get("critical") is True
        )
    )
    binding = terminal_binding(root)
    delivery_target = route.get("delivery_target", "review_ready")
    review_ready = (
        not unresolved
        and binding.get("terminal_reason") == "final_quality_passed"
        and binding.get("terminal_source_step") == "final-quality-check"
        and binding.get("terminal_source_decision") == "passed"
        and completion.get("source_status", completion.get("status")) == "pass"
    )
    persistence = (
        handoff_persistence_status(root)
        if delivery_target == "release_ready"
        else {"status": "not_required", "blockers": []}
    )
    release_ready = review_ready and persistence.get("status") == "pass"
    handoff_ready = (
        release_ready if delivery_target == "release_ready" else review_ready
    )
    report_status = (
        "pass"
        if handoff_ready
        else "blocked"
        if status.get("status") == "blocked"
        else status.get("status", "in_progress")
    )
    return {
        "schema_version": 2,
        "material_id": status.get("material_id"),
        "family": route.get("family"),
        "mode": mode,
        "delivery_target": delivery_target,
        "requested_context_scope": route.get("requested_context_scope"),
        "resolved_context_scope": route.get("resolved_context_scope"),
        "detail": "working" if mode == "standard" else "concise",
        "timing": timing,
        "stage_telemetry": stage_telemetry,
        "status": report_status,
        "accepted_content_sha256": final_evidence.get(
            "accepted_content_sha256"
        ),
        "context_confirmation": _context_confirmation(root),
        "check_summary": check_summary,
        "tz_completion": completion,
        "step_verification": rows,
        "unresolved_steps": [row["step_id"] for row in unresolved],
        "terminal_binding": binding,
        "handoff_persistence": persistence,
        "draft_ready": draft_ready,
        "review_ready": review_ready,
        "release_ready": release_ready,
        "achieved_readiness": (
            "release_ready"
            if release_ready
            else "review_ready"
            if review_ready
            else "draft_ready"
            if draft_ready
            else "working"
        ),
        "handoff_ready": handoff_ready,
        "publication_performed": False,
    }


def reflection_projection(
    run_root: str | Path,
    user_interventions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    root = Path(run_root).resolve()
    route = read_data(root / "route-card.yaml")
    observations: list[dict[str, Any]] = []
    for planned in route.get("steps", []):
        attempts = _attempts(root, planned["id"])
        for attempt in attempts:
            decision = attempt.get("decision", {})
            if decision.get("status") != "passed":
                observations.append({
                    "type": "step_failure_or_repair",
                    "step_id": planned["id"],
                    "execution_number": attempt.get("execution_number"),
                    "blockers": decision.get("blocker_codes", []),
                    "attempt_sha256": attempt.get("attempt_sha256"),
                })
        if len(attempts) > 1:
            observations.append({
                "type": "repair_churn",
                "step_id": planned["id"],
                "execution_count": len(attempts),
            })
    for intervention in user_interventions or []:
        observations.append({"type": "user_intervention", **intervention})
    from .workflow_runtime import host_telemetry_report

    telemetry = host_telemetry_report(root)
    if telemetry.get("status") == "observed":
        summary = telemetry.get("summary", {})
        if int(summary.get("retry_count") or 0) > 0:
            observations.append({
                "type": "host_model_retries",
                "retry_count": int(summary.get("retry_count") or 0),
            })
        for stage in telemetry.get("stages", []):
            if isinstance(stage, dict) and stage.get("over_budget") is True:
                observations.append({
                    "type": "performance_budget_exceeded",
                    "stage_id": stage.get("stage_id"),
                    "duration_ms": stage.get("duration_ms"),
                    "budget_seconds": stage.get("budget_seconds"),
                    "model_call_count": stage.get("model_call_count"),
                })
    completion = _completion_projection(root)
    if str(completion.get("status", "")).startswith("pass_with_"):
        observations.append({
            "type": "accepted_with_declared_exceptions",
            "completion_status": completion.get("status"),
            "exception_count": completion.get("exception_count", 0),
            "volume_unverified_count": completion.get("summary", {}).get(
                "volume_unverified_count",
                0,
            ),
            "report_ref": completion.get("report_ref"),
        })
    return {
        "schema_version": 1,
        "material_id": read_data(root / "status.yaml").get("material_id"),
        "mode": route.get("mode"),
        "requested_context_scope": route.get("requested_context_scope"),
        "resolved_context_scope": route.get("resolved_context_scope"),
        "terminal_binding": terminal_binding(root),
        "user_interventions": list(user_interventions or []),
        "observations": observations,
        "automatic_changes_applied": False,
        "host_telemetry": telemetry,
        "agent_self_reflection_required": True,
        "agent_self_reflection_response_target": "conversation_only",
        "agent_self_reflection_questions": [
            "Which route step was harder than necessary and why?",
            "Which instruction, schema, or contract was ambiguous or contradictory?",
            "Which model calls, retries, reads, or reviews could have been avoided?",
            "Which result did a deterministic check accept or reject incorrectly?",
        ],
        "next_action": "group recurring observations and prepare a proposal only",
    }

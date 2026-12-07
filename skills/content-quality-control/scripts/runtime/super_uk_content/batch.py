from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

from .project_pack import RUNS_DIR, create_run_pack
from .reports import reflect_on_run
from .routing import build_route_plan
from .run_pack import resume_point, verify_run_integrity
from .utils import read_data, safe_identifier, stable_hash, write_json


SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
BUDGET_POLICIES = {"capacity_only", "advisory", "hard_limit"}


def _positive_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{field} must be a positive integer")
    return value


def _optional_positive_int(value: Any, field: str) -> int | None:
    if value is None:
        return None
    return _positive_int(value, field)


def _route_budget_estimate(route_plan: dict[str, Any]) -> dict[str, int]:
    active_steps = [
        step
        for step in route_plan.get("steps", [])
        if step.get("status") not in {"not_applicable", "deferred"}
    ]
    return {
        "estimated_initial_step_executions": len(active_steps),
        "estimated_maximum_step_executions": sum(
            int(step.get("max_executions", route_plan.get("max_step_executions", 3)))
            for step in active_steps
        ),
    }


def _normalize_budget(
    budget: dict[str, Any] | None,
    budget_max_workers: int | None,
) -> dict[str, Any]:
    config = dict(budget or {})
    unknown = sorted(
        set(config)
        - {
            "policy",
            "max_workers",
            "max_total_step_executions",
            "max_parallel_step_executions",
        }
    )
    if unknown:
        raise ValueError(f"unknown budget fields: {','.join(unknown)}")
    configured_limit = any(
        config.get(field) is not None
        for field in (
            "max_workers",
            "max_total_step_executions",
            "max_parallel_step_executions",
        )
    ) or budget_max_workers is not None
    policy = str(config.get("policy") or ("advisory" if configured_limit else "capacity_only"))
    if policy not in BUDGET_POLICIES:
        raise ValueError(f"unsupported budget policy: {policy}")
    config_workers = _optional_positive_int(config.get("max_workers"), "budget.max_workers")
    legacy_workers = _optional_positive_int(budget_max_workers, "budget_max_workers")
    worker_limits = [value for value in (config_workers, legacy_workers) if value is not None]
    max_workers = min(worker_limits) if worker_limits else None
    return {
        "policy": policy,
        "unit": "route_step_executions",
        "estimation_basis": "one initial execution and the configured maximum executions for every active route step",
        "max_workers": max_workers,
        "max_total_step_executions": _optional_positive_int(
            config.get("max_total_step_executions"),
            "budget.max_total_step_executions",
        ),
        "max_parallel_step_executions": _optional_positive_int(
            config.get("max_parallel_step_executions"),
            "budget.max_parallel_step_executions",
        ),
    }


def _source_provenance(
    task: dict[str, Any],
    task_id: str,
    position: int,
    batch_source_ref: str | None,
    batch_source_sha256: str | None,
    task_sha256: str,
) -> tuple[str, str]:
    task_source_ref = task.get("source_ref")
    task_source_sha256 = task.get("source_sha256")
    if task_source_ref is not None:
        if not isinstance(task_source_ref, str) or not task_source_ref.strip():
            raise ValueError(f"source_ref must be a non-empty string: {task_id}")
        if not isinstance(task_source_sha256, str) or not SHA256_RE.fullmatch(task_source_sha256):
            raise ValueError(f"source_sha256 is required for source_ref: {task_id}")
        return task_source_ref, task_source_sha256
    if batch_source_ref is not None:
        if not isinstance(batch_source_ref, str) or not batch_source_ref.strip():
            raise ValueError("source_ref must be a non-empty string")
        if not isinstance(batch_source_sha256, str) or not SHA256_RE.fullmatch(batch_source_sha256):
            raise ValueError("source_sha256 is required for source_ref")
        if "#" in batch_source_ref:
            return f"{batch_source_ref.rstrip('/')}/{position - 1}", batch_source_sha256
        return f"{batch_source_ref}#/tasks/{position - 1}", batch_source_sha256
    return f"inline:{task_id}", task_sha256


def plan_batch(
    tasks: list[dict[str, Any]],
    platform_capacity: int,
    user_max_workers: int | None = None,
    budget_max_workers: int | None = None,
    budget: dict[str, Any] | None = None,
    source_ref: str | None = None,
    source_sha256: str | None = None,
    project_root: str | Path | None = None,
) -> dict[str, Any]:
    if not tasks:
        raise ValueError("batch must contain at least one task")
    _positive_int(platform_capacity, "platform_capacity")
    user_workers = _optional_positive_int(user_max_workers, "user_max_workers")
    budget_policy = _normalize_budget(budget, budget_max_workers)
    worker_limits = [len(tasks), platform_capacity]
    if user_workers is not None:
        worker_limits.append(user_workers)
    if budget_policy["max_workers"] is not None:
        worker_limits.append(budget_policy["max_workers"])
    workers = min(worker_limits)

    planned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for position, raw_task in enumerate(tasks, start=1):
        if not isinstance(raw_task, dict):
            raise ValueError(f"task at position {position} must be an object")
        task = copy.deepcopy(raw_task)
        task_id = safe_identifier(str(task.get("id", f"task-{position:03d}")), "task id")
        if task_id in seen:
            raise ValueError(f"duplicate task id: {task_id}")
        seen.add(task_id)
        route_plan = build_route_plan(task, project_root=project_root)
        task_sha256 = stable_hash(task)
        item_source_ref, item_source_sha256 = _source_provenance(
            task,
            task_id,
            position,
            source_ref,
            source_sha256,
            task_sha256,
        )
        estimate = _route_budget_estimate(route_plan)
        context_id = f"ctx-{stable_hash({'task_id': task_id, 'task_sha256': task_sha256, 'source_sha256': item_source_sha256})[:16]}"
        planned.append({
            "task_id": task_id,
            "context_id": context_id,
            "task_body": task,
            "task_sha256": task_sha256,
            "source_ref": item_source_ref,
            "source_sha256": item_source_sha256,
            "route_plan": route_plan,
            "run_pack_ref": f"{RUNS_DIR}/{task_id}",
            "writer_role": f"writer:{task_id}",
            "checker_role": f"checker:{task_id}",
            "semantic_redundancy_checker_role": f"semantic-redundancy-checker:{task_id}",
            "resume_policy": "first_failed_or_incomplete_step",
            "budget_estimate": estimate,
        })

    estimated_initial = sum(
        task["budget_estimate"]["estimated_initial_step_executions"]
        for task in planned
    )
    estimated_maximum = sum(
        task["budget_estimate"]["estimated_maximum_step_executions"]
        for task in planned
    )
    max_total = budget_policy["max_total_step_executions"]
    within_total = None if max_total is None else estimated_maximum <= max_total
    if budget_policy["policy"] == "hard_limit" and within_total is False:
        raise ValueError(
            "batch maximum step-execution estimate exceeds the hard budget: "
            f"{estimated_maximum}>{max_total}"
        )

    waves: list[dict[str, Any]] = []
    max_parallel = budget_policy["max_parallel_step_executions"]
    offset = 0
    while offset < len(planned):
        members: list[dict[str, Any]] = []
        wave_maximum = 0
        while offset < len(planned) and len(members) < workers:
            candidate = planned[offset]
            candidate_maximum = candidate["budget_estimate"]["estimated_maximum_step_executions"]
            exceeds_parallel = max_parallel is not None and wave_maximum + candidate_maximum > max_parallel
            if exceeds_parallel and members and budget_policy["policy"] == "hard_limit":
                break
            if exceeds_parallel and not members and budget_policy["policy"] == "hard_limit":
                raise ValueError(
                    "a task maximum step-execution estimate exceeds the hard parallel budget: "
                    f"{candidate['task_id']}:{candidate_maximum}>{max_parallel}"
                )
            members.append(candidate)
            wave_maximum += candidate_maximum
            offset += 1
        wave_initial = sum(
            item["budget_estimate"]["estimated_initial_step_executions"]
            for item in members
        )
        wave_within_budget = None if max_parallel is None else wave_maximum <= max_parallel
        waves.append({
            "wave": len(waves) + 1,
            "task_ids": [item["task_id"] for item in members],
            "parallel_slots": len(members),
            "estimated_initial_step_executions": wave_initial,
            "estimated_maximum_step_executions": wave_maximum,
            "within_parallel_budget": wave_within_budget,
        })

    budget_decision = "not_configured"
    if max_total is not None or max_parallel is not None:
        budget_decision = "within_limit"
    if within_total is False or any(wave["within_parallel_budget"] is False for wave in waves):
        budget_decision = "exceeds_advisory_limit"
    budget_policy.update({
        "estimated_initial_step_executions": estimated_initial,
        "estimated_maximum_step_executions": estimated_maximum,
        "within_total_budget": within_total,
        "decision": budget_decision,
    })
    result = {
        "schema_version": 2,
        "task_count": len(planned),
        "platform_capacity": platform_capacity,
        "user_max_workers": user_workers,
        "budget_max_workers": budget_policy["max_workers"],
        "effective_workers": workers,
        "wave_count": len(waves),
        "waves": waves,
        "tasks": planned,
        "budget": budget_policy,
        "host_dispatch_required": True,
        "launches_workers_itself": False,
        "context_isolation": "one_run_pack_per_task",
        "writer_checker_separation": True,
        "dedicated_semantic_redundancy_subagents": True,
        "resume_failed_only": True,
    }
    result["batch_sha256"] = stable_hash(result)
    return result


def _expected_batch_hash(plan: dict[str, Any]) -> str:
    payload = {
        key: value
        for key, value in plan.items()
        if key not in {"batch_sha256", "validation_blockers"}
    }
    return stable_hash(payload)


def _batch_provenance(task: dict[str, Any], batch_sha256: str) -> dict[str, Any]:
    provenance = {
        "schema_version": 1,
        "task_id": task["task_id"],
        "task_sha256": task["task_sha256"],
        "source_ref": task["source_ref"],
        "source_sha256": task["source_sha256"],
        "batch_sha256": batch_sha256,
    }
    provenance["provenance_sha256"] = stable_hash(provenance)
    return provenance


def validate_batch_plan(plan: dict[str, Any]) -> list[str]:
    blockers: list[str] = []
    tasks = plan.get("tasks", [])
    waves = plan.get("waves", [])
    if not isinstance(tasks, list) or not tasks:
        return ["tasks_missing"]
    if not isinstance(waves, list) or not waves:
        blockers.append("waves_missing")
        waves = []
    task_ids = [task.get("task_id") for task in tasks]
    context_ids = [task.get("context_id") for task in tasks]
    run_pack_refs = [task.get("run_pack_ref") for task in tasks]
    writer_roles = [task.get("writer_role") for task in tasks]
    checker_roles = [task.get("checker_role") for task in tasks]
    semantic_checker_roles = [task.get("semantic_redundancy_checker_role") for task in tasks]
    if any(not value for value in task_ids):
        blockers.append("task_id_missing")
    for task_id in task_ids:
        try:
            safe_identifier(str(task_id), "task id")
        except ValueError:
            blockers.append(f"task_id_unsafe:{task_id}")
    if len(task_ids) != len(set(task_ids)):
        blockers.append("duplicate_task_ids")
    if any(not value for value in context_ids):
        blockers.append("context_id_missing")
    if len(context_ids) != len(set(context_ids)):
        blockers.append("shared_task_context")
    if any(not value for value in run_pack_refs):
        blockers.append("run_pack_ref_missing")
    if len(run_pack_refs) != len(set(run_pack_refs)):
        blockers.append("shared_run_pack_ref")
    if len(writer_roles) != len(set(writer_roles)):
        blockers.append("shared_writer_role")
    if len(checker_roles) != len(set(checker_roles)):
        blockers.append("shared_checker_role")
    if set(writer_roles) & set(checker_roles):
        blockers.append("writer_checker_role_collision")
    if any(not value for value in semantic_checker_roles):
        blockers.append("semantic_redundancy_checker_role_missing")
    if len(semantic_checker_roles) != len(set(semantic_checker_roles)):
        blockers.append("shared_semantic_redundancy_checker_role")
    if set(semantic_checker_roles) & (set(writer_roles) | set(checker_roles)):
        blockers.append("semantic_redundancy_checker_role_collision")
    if plan.get("dedicated_semantic_redundancy_subagents") is not True:
        blockers.append("dedicated_semantic_redundancy_subagents_not_attested")
    for task in tasks:
        task_id = task.get("task_id")
        if task.get("run_pack_ref") != f"{RUNS_DIR}/{task_id}":
            blockers.append(f"run_pack_ref_mismatch:{task_id}")
        body = task.get("task_body")
        task_sha256 = task.get("task_sha256")
        if not isinstance(body, dict):
            blockers.append(f"task_body_missing:{task_id}")
        elif task_sha256 != stable_hash(body):
            blockers.append(f"task_body_hash_mismatch:{task_id}")
        else:
            route_plan = task.get("route_plan")
            if not isinstance(route_plan, dict):
                blockers.append(f"task_route_missing:{task_id}")
                route_plan = {}
            try:
                frozen_context = route_plan.get("context_resolution")
                expected_route = build_route_plan(
                    body,
                    context_resolution=frozen_context,
                )
            except (TypeError, ValueError) as exc:
                blockers.append(f"task_route_invalid:{task_id}:{type(exc).__name__}")
            else:
                if stable_hash(task.get("route_plan")) != stable_hash(expected_route):
                    blockers.append(f"task_route_mismatch:{task_id}")
                expected_context = f"ctx-{stable_hash({'task_id': task_id, 'task_sha256': task_sha256, 'source_sha256': task.get('source_sha256')})[:16]}"
                if task.get("context_id") != expected_context:
                    blockers.append(f"context_id_mismatch:{task_id}")
        if not isinstance(task.get("source_ref"), str) or not task.get("source_ref"):
            blockers.append(f"source_ref_missing:{task_id}")
        if not isinstance(task.get("source_sha256"), str) or not SHA256_RE.fullmatch(task["source_sha256"]):
            blockers.append(f"source_sha256_invalid:{task_id}")
        estimate = task.get("budget_estimate", {})
        for field in (
            "estimated_initial_step_executions",
            "estimated_maximum_step_executions",
        ):
            if isinstance(estimate.get(field), bool) or not isinstance(estimate.get(field), int) or estimate[field] < 0:
                blockers.append(f"budget_estimate_invalid:{task_id}:{field}")
        if isinstance(task.get("route_plan"), dict) and estimate != _route_budget_estimate(task["route_plan"]):
            blockers.append(f"budget_estimate_mismatch:{task_id}")
        if task.get("writer_role") != f"writer:{task_id}":
            blockers.append(f"writer_role_mismatch:{task_id}")
        if task.get("checker_role") != f"checker:{task_id}":
            blockers.append(f"checker_role_mismatch:{task_id}")
        if task.get("writer_role") == task.get("checker_role"):
            blockers.append(f"writer_checker_role_collision:{task_id}")
    if plan.get("task_count") != len(tasks):
        blockers.append("task_count_mismatch")
    workers = plan.get("effective_workers", 0)
    if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
        blockers.append("invalid_worker_count")
        workers = 0
    platform_capacity = plan.get("platform_capacity")
    if not isinstance(platform_capacity, int) or isinstance(platform_capacity, bool) or platform_capacity < 1:
        blockers.append("platform_capacity_invalid")
    elif workers > platform_capacity:
        blockers.append("workers_exceed_platform_capacity")
    user_workers = plan.get("user_max_workers")
    if user_workers is not None and workers > user_workers:
        blockers.append("workers_exceed_user_limit")
    budget_workers = plan.get("budget_max_workers")
    if budget_workers is not None and workers > budget_workers:
        blockers.append("workers_exceed_budget_limit")
    if plan.get("wave_count") != len(waves):
        blockers.append("wave_count_mismatch")
    wave_task_ids: list[Any] = []
    task_by_id = {task.get("task_id"): task for task in tasks}
    for expected_wave, wave in enumerate(waves, start=1):
        if wave.get("wave") != expected_wave:
            blockers.append(f"wave_sequence_invalid:{wave.get('wave')}")
        members = wave.get("task_ids")
        if not isinstance(members, list) or not members:
            blockers.append(f"wave_tasks_missing:{wave.get('wave')}")
            continue
        wave_task_ids.extend(members)
        if wave.get("parallel_slots") != len(members):
            blockers.append(f"wave_parallel_slots_mismatch:{wave.get('wave')}")
        if len(members) > workers:
            blockers.append(f"wave_exceeds_workers:{wave.get('wave')}")
        if any(task_id not in task_by_id for task_id in members):
            blockers.append(f"wave_unknown_task:{wave.get('wave')}")
            continue
        expected_initial = sum(
            task_by_id[task_id]["budget_estimate"]["estimated_initial_step_executions"]
            for task_id in members
        )
        expected_maximum = sum(
            task_by_id[task_id]["budget_estimate"]["estimated_maximum_step_executions"]
            for task_id in members
        )
        if wave.get("estimated_initial_step_executions") != expected_initial:
            blockers.append(f"wave_initial_budget_mismatch:{wave.get('wave')}")
        if wave.get("estimated_maximum_step_executions") != expected_maximum:
            blockers.append(f"wave_maximum_budget_mismatch:{wave.get('wave')}")
        max_parallel = plan.get("budget", {}).get("max_parallel_step_executions")
        expected_within = None if max_parallel is None else expected_maximum <= max_parallel
        if wave.get("within_parallel_budget") is not expected_within:
            blockers.append(f"wave_budget_status_mismatch:{wave.get('wave')}")
    if len(wave_task_ids) != len(set(wave_task_ids)):
        blockers.append("task_scheduled_more_than_once")
    if set(wave_task_ids) != set(task_ids):
        blockers.append("wave_task_coverage_mismatch")
    budget = plan.get("budget", {})
    if budget.get("policy") not in BUDGET_POLICIES:
        blockers.append("budget_policy_invalid")
    expected_initial_total = sum(
        task.get("budget_estimate", {}).get("estimated_initial_step_executions", 0)
        for task in tasks
    )
    expected_maximum_total = sum(
        task.get("budget_estimate", {}).get("estimated_maximum_step_executions", 0)
        for task in tasks
    )
    if budget.get("estimated_initial_step_executions") != expected_initial_total:
        blockers.append("batch_initial_budget_mismatch")
    if budget.get("estimated_maximum_step_executions") != expected_maximum_total:
        blockers.append("batch_maximum_budget_mismatch")
    max_total = budget.get("max_total_step_executions")
    expected_within_total = None if max_total is None else expected_maximum_total <= max_total
    if budget.get("within_total_budget") is not expected_within_total:
        blockers.append("batch_budget_status_mismatch")
    if budget.get("policy") == "hard_limit" and expected_within_total is False:
        blockers.append("hard_budget_exceeded")
    max_parallel = budget.get("max_parallel_step_executions")
    any_parallel_excess = max_parallel is not None and any(
        wave.get("estimated_maximum_step_executions", 0) > max_parallel
        for wave in waves
    )
    if budget.get("policy") == "hard_limit" and any_parallel_excess:
        blockers.append("hard_parallel_budget_exceeded")
    expected_decision = "not_configured"
    if max_total is not None or max_parallel is not None:
        expected_decision = "within_limit"
    if expected_within_total is False or any_parallel_excess:
        expected_decision = "exceeds_advisory_limit"
    if budget.get("decision") != expected_decision:
        blockers.append("budget_decision_mismatch")
    batch_sha256 = plan.get("batch_sha256")
    if not isinstance(batch_sha256, str) or not SHA256_RE.fullmatch(batch_sha256):
        blockers.append("batch_sha256_invalid")
    elif batch_sha256 != _expected_batch_hash(plan):
        blockers.append("batch_sha256_mismatch")
    return sorted(set(blockers))


def init_batch_run_packs(
    plan: dict[str, Any],
    project_root: str | Path,
) -> dict[str, Any]:
    blockers = validate_batch_plan(plan)
    if blockers:
        raise ValueError(f"invalid batch plan: {','.join(blockers)}")
    root = Path(project_root).resolve()
    prepared: list[dict[str, Any]] = []
    for task in plan["tasks"]:
        task_id = task["task_id"]
        run_root = root / RUNS_DIR / task_id
        if run_root.exists():
            request_path = run_root / "request.yaml"
            route_path = run_root / "route-card.yaml"
            status_path = run_root / "status.yaml"
            if not request_path.is_file() or not route_path.is_file() or not status_path.is_file():
                raise FileExistsError(f"incomplete existing run pack: {task_id}")
            if stable_hash(read_data(request_path)) != task["task_sha256"]:
                raise ValueError(f"existing run request does not match batch plan: {task_id}")
            if stable_hash(read_data(route_path)) != stable_hash(task["route_plan"]):
                raise ValueError(f"existing route card does not match batch plan: {task_id}")
            binding_path = run_root / "inputs/context-binding.json"
            if not binding_path.is_file():
                raise FileNotFoundError(f"existing Run Pack binding is missing: {task_id}")
            if (
                read_data(binding_path).get("context_resolution_sha256")
                != task["route_plan"].get("context_resolution", {}).get(
                    "resolution_sha256"
                )
            ):
                raise ValueError(
                    f"existing Run Pack uses another context resolution: {task_id}"
                )
            integrity = verify_run_integrity(run_root)
            if integrity.get("status") != "pass":
                raise ValueError(
                    f"existing Run Pack failed integrity: {task_id}:"
                    + ",".join(integrity.get("blockers", []))
                )
            provenance_path = run_root / "inputs/batch-provenance.json"
            expected_provenance = _batch_provenance(task, plan["batch_sha256"])
            if provenance_path.is_file() and read_data(provenance_path) != expected_provenance:
                raise ValueError(f"existing batch provenance does not match plan: {task_id}")
            state = "reused"
        else:
            state = "create"
        prepared.append({"task": task, "run_root": run_root, "state": state})

    run_packs: list[dict[str, Any]] = []
    for item in prepared:
        task = item["task"]
        run_root = item["run_root"]
        state = item["state"]
        if state == "create":
            created = create_run_pack(root, task["task_id"], task["task_body"], task["route_plan"])
            run_root = Path(created["run_root"])
        provenance = _batch_provenance(task, plan["batch_sha256"])
        provenance_path = run_root / "inputs/batch-provenance.json"
        if provenance_path.is_file() and read_data(provenance_path) != provenance:
            raise ValueError(f"existing batch provenance does not match plan: {task['task_id']}")
        if not provenance_path.exists():
            write_json(provenance_path, provenance)
        run_packs.append({
            "task_id": task["task_id"],
            "run_root": str(run_root),
            "state": "created" if state == "create" else "reused",
            "provenance_ref": str(provenance_path),
            "task_sha256": task["task_sha256"],
        })
    created_count = sum(item["state"] == "created" for item in run_packs)
    return {
        "schema_version": 1,
        "status": "initialized" if created_count else "ready",
        "project_root": str(root),
        "batch_sha256": plan["batch_sha256"],
        "task_count": len(run_packs),
        "created_count": created_count,
        "reused_count": len(run_packs) - created_count,
        "run_packs": run_packs,
        "host_dispatch_required": True,
        "launches_workers_itself": False,
    }


def build_batch_dashboard(
    plan: dict[str, Any],
    project_root: str | Path,
) -> dict[str, Any]:
    plan_blockers = validate_batch_plan(plan)
    if plan_blockers:
        raise ValueError(f"invalid batch plan: {','.join(plan_blockers)}")
    root = Path(project_root).resolve()
    task_rows: list[dict[str, Any]] = []
    resume_refs: list[dict[str, Any]] = []
    completed_run_roots: list[Path] = []

    for task in plan["tasks"]:
        task_id = task["task_id"]
        run_root = root / RUNS_DIR / task_id
        row_blockers: list[str] = []
        next_step: str | None = None
        if not run_root.is_dir():
            state = "pending"
            row_blockers.append("run_pack_missing")
            resume_action = "batch_init"
            point = {"status": "not_initialized", "next_step": "batch-init"}
            next_step = "batch-init"
        else:
            request_path = run_root / "request.yaml"
            route_path = run_root / "route-card.yaml"
            provenance_path = run_root / "inputs/batch-provenance.json"
            status_path = run_root / "status.yaml"
            for field, path in (
                ("request", request_path),
                ("route", route_path),
                ("provenance", provenance_path),
                ("status", status_path),
            ):
                if not path.is_file():
                    row_blockers.append(f"run_pack_{field}_missing")
            if request_path.is_file() and stable_hash(read_data(request_path)) != task["task_sha256"]:
                row_blockers.append("run_pack_request_hash_mismatch")
            if route_path.is_file() and stable_hash(read_data(route_path)) != stable_hash(task["route_plan"]):
                row_blockers.append("run_pack_route_hash_mismatch")
            if provenance_path.is_file():
                provenance = read_data(provenance_path)
                if provenance != _batch_provenance(task, plan["batch_sha256"]):
                    row_blockers.append("run_pack_provenance_mismatch")
                if provenance.get("task_sha256") != task["task_sha256"]:
                    row_blockers.append("run_pack_provenance_task_hash_mismatch")
                if provenance.get("source_sha256") != task["source_sha256"]:
                    row_blockers.append("run_pack_provenance_source_hash_mismatch")
                if provenance.get("batch_sha256") != plan["batch_sha256"]:
                    row_blockers.append("run_pack_provenance_batch_hash_mismatch")
            integrity = verify_run_integrity(run_root)
            row_blockers.extend(integrity["blockers"])
            step_states: list[str] = []
            if route_path.is_file():
                route = read_data(route_path)
                for step in route.get("steps", []):
                    if step.get("status") in {"not_applicable", "deferred"}:
                        continue
                    step_status_path = run_root / "steps" / step["id"] / "status.yaml"
                    step_states.append(
                        str(read_data(step_status_path).get("status"))
                        if step_status_path.is_file()
                        else "pending"
                    )
            if row_blockers or "blocked" in step_states:
                state = "blocked"
            elif step_states and all(value == "passed" for value in step_states):
                state = "completed"
                completed_run_roots.append(run_root)
            elif any(value != "pending" for value in step_states):
                state = "in_progress"
            else:
                state = "pending"
            point = resume_point(run_root) if status_path.is_file() else {"status": "blocked"}
            next_step = point.get("next_step")
            resume_action = "repair" if state == "blocked" else "resume"
        row = {
            "task_id": task_id,
            "status": state,
            "run_root": str(run_root),
            "next_step": next_step,
            "blockers": sorted(set(row_blockers)),
        }
        task_rows.append(row)
        if state != "completed":
            resume_ref = {
                "task_id": task_id,
                "status": state,
                "action": resume_action,
                "run_root": str(run_root),
                "run_pack_ref": task["run_pack_ref"],
                "next_step": next_step,
                "resume_point": point,
            }
            resume_refs.append(resume_ref)

    counts = {
        state: sum(row["status"] == state for row in task_rows)
        for state in ("completed", "blocked", "in_progress", "pending")
    }
    complete = counts["completed"] == len(task_rows)
    if complete:
        raw_observations: list[dict[str, Any]] = []
        for run_root in completed_run_roots:
            run_reflection = reflect_on_run(run_root)
            for observation in run_reflection.get("observations", []):
                raw_observations.append({
                    "task_id": run_root.name,
                    **observation,
                })
        by_type: dict[str, int] = {}
        by_step: dict[str, int] = {}
        grouped: dict[tuple[str, str | None], dict[str, Any]] = {}
        for observation in raw_observations:
            observation_type = str(observation.get("type", "unknown"))
            by_type[observation_type] = by_type.get(observation_type, 0) + 1
            step_id = observation.get("step_id")
            if step_id:
                by_step[str(step_id)] = by_step.get(str(step_id), 0) + 1
            key = (observation_type, str(step_id) if step_id else None)
            summary = grouped.setdefault(key, {
                "type": observation_type,
                "step_id": str(step_id) if step_id else None,
                "count": 0,
                "task_ids": set(),
                "blockers": set(),
            })
            summary["count"] += 1
            summary["task_ids"].add(observation["task_id"])
            summary["blockers"].update(map(str, observation.get("blockers", [])))
        compact_observations = [
            {
                "type": summary["type"],
                "step_id": summary["step_id"],
                "count": summary["count"],
                "task_ids": sorted(summary["task_ids"]),
                "blockers": sorted(summary["blockers"]),
            }
            for _, summary in sorted(grouped.items(), key=lambda item: (item[0][0], item[0][1] or ""))
        ]
        reflection = {
            "status": "complete",
            "observation_count": len(raw_observations),
            "observation_type_counts": dict(sorted(by_type.items())),
            "recurring_steps": [
                {"step_id": step_id, "observation_count": count}
                for step_id, count in sorted(by_step.items())
                if count > 1
            ],
            "observations": compact_observations,
            "automatic_changes_applied": False,
            "next_action": "prepare a proposal only for recurring observations",
        }
        dashboard_status = "completed"
    else:
        reflection = {
            "status": "needs_completion",
            "observation_count": 0,
            "observations": [],
            "remaining_task_ids": [row["task_id"] for row in task_rows if row["status"] != "completed"],
            "next_action": "resume only failed or incomplete Run Packs",
        }
        dashboard_status = "needs_completion"
    result = {
        "schema_version": 1,
        "status": dashboard_status,
        "project_root": str(root),
        "batch_sha256": plan["batch_sha256"],
        "task_count": len(task_rows),
        "counts": counts,
        "tasks": task_rows,
        "failed_or_incomplete_resume_refs": resume_refs,
        "reflection": reflection,
        "host_dispatch_required": True,
        "launches_workers_itself": False,
    }
    result["dashboard_sha256"] = stable_hash(result)
    return result

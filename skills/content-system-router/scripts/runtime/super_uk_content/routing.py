from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import re
from typing import Any

from .context import resolve_context_scope
from .contracts import load_skill_contracts
from .modes import DEFAULT_MODE, default_registry_root, mode_policy
from .utils import read_data, stable_hash


FAMILIES = {"article", "commercial", "rating"}
OPERATIONS = {"create", "update", "series"}
DELIVERY_TARGETS = {"review_ready", "release_ready"}
ROUTE_PLANNER_VERSION = 3
PAGE_FUNCTIONS = {
    "informational_article",
    "commercial_landing",
    "comparison_rating",
}
PAGE_FUNCTION_ALIASES = {
    "article": "informational_article",
    "blog_post": "informational_article",
    "editorial_note": "informational_article",
    "guide": "informational_article",
    "informational": "informational_article",
    "landing": "commercial_landing",
    "landing_page": "commercial_landing",
    "commercial": "commercial_landing",
    "comparison": "comparison_rating",
    "ranking": "comparison_rating",
    "rating": "comparison_rating",
}
DELIVERY_SHAPES = {"markdown", "html", "html_and_markdown"}
DEFAULT_PAGE_FUNCTIONS = {
    "article": "informational_article",
    "commercial": "commercial_landing",
    "rating": "comparison_rating",
}
SOURCE_REF_FIELDS = (
    "source_tz",
    "source_files",
    "attachments",
    "context_files",
    "style_files",
    "current_content_snapshot_ref",
)
SHORT_CONTENT_SHAPES = {
    "short",
    "shortform",
    "short_description",
    "description",
    "glossary",
    "snippet",
}
SHORT_CONTENT_MARKERS = {
    "brief",
    "compact",
    "editorial_note",
    "quick",
    "short",
    "shortform",
    "snippet",
    "быстро",
    "заметка",
    "короткая",
    "короткий",
    "короткое",
}
VISUAL_BRANCH_STATES = {"deferred", "required", "useful", "not_applicable"}
ACTIVE_VISUAL_BRANCH_STATES = {"required", "useful"}
VISUAL_PRODUCTION_STAGES = {
    "select-visual-format",
    "generate-raster-visuals",
    "create-svg-or-chart",
    "verify-content-visuals",
}
SUPPORTED_VISUAL_FORMATS = {
    "raster_ai",
    "raster_prompt_only",
    "svg",
    "deterministic_chart",
}
SERIES_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
CUSTOM_ROUTE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
MATERIAL_REQUEST_FIELD_ALIASES = {
    "material_type": "family",
    "project_pack": "context_scope plus the approved project root",
    "tz_path": "source_tz",
}


def validate_material_request_fields(
    request: Any,
    registry_root: str | Path | None = None,
) -> None:
    """Reject silent request drift before route or context resolution."""

    if not isinstance(request, dict):
        raise TypeError("material_request_object_required")
    root = Path(registry_root) if registry_root else default_registry_root()
    schema = read_data(root.parent / "schemas" / "material-request.schema.json")
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        raise ValueError("material_request_schema_properties_missing")
    unknown = sorted(set(request) - set(properties))
    if not unknown:
        return
    rendered = []
    for field in unknown:
        replacement = MATERIAL_REQUEST_FIELD_ALIASES.get(field)
        rendered.append(
            f"{field}->use {replacement}" if replacement else field
        )
    raise ValueError("material_request_unknown_fields:" + ",".join(rendered))


def _resolved_operation(request: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Infer update only from the complete existing-content + TZ signal."""

    explicit = str(request.get("operation") or "").strip().lower()
    has_tz = bool(request.get("source_tz"))
    has_current_content = bool(
        request.get("current_content")
        or request.get("current_content_snapshot_ref")
    )
    has_page = bool(request.get("target_url") or request.get("page_url"))
    inferred_update = (
        has_tz
        and has_current_content
        and has_page
        and request.get("force_create") is not True
        and explicit in {"", "create"}
    )
    operation = "update" if inferred_update else (explicit or "create")
    return operation, {
        "schema_version": 1,
        "artifact_type": "operation_resolution",
        "operation": operation,
        "mode": "optimize_existing" if operation == "update" else operation,
        "signals": {
            "supplied_seo_tz": has_tz,
            "existing_content": has_current_content,
            "existing_page": has_page,
        },
        "inferred_from_complete_optimization_signal": inferred_update,
    }


def _supplied_tz_policy(request: dict[str, Any]) -> dict[str, Any]:
    supplied = bool(request.get("source_tz"))
    payload = {
        "schema_version": 1,
        "artifact_type": "supplied_seo_tz_policy",
        "active": supplied,
        "seo_scope": "authoritative_closed" if supplied else "runtime_generated",
        "seo_requirement_source": (
            "supplied_seomeat_tz_only" if supplied else "generated_seo_task"
        ),
        "missing_fields": (
            "intentional_not_applicable" if supplied else "may_be_generated"
        ),
        "semantic_expansion_allowed": not supplied,
        "keyword_demand_revalidation_allowed": not supplied,
        "competitor_research_purpose": (
            "content_context_structure_and_facts_only"
            if supplied
            else "semantic_and_content_discovery"
        ),
        "competitor_findings_may_change_seo_inventory": not supplied,
    }
    payload["policy_sha256"] = stable_hash(payload)
    return payload


def _seomeat_tz_fast_route(
    parser_stages: list[str],
    *,
    supplied: bool,
) -> dict[str, Any]:
    profiles = {
        "parse-seomeat-task-report": "task_report_authoritative",
        "parse-seomeat-general-report": "general_report_authoritative",
        "parse-seomeat-zone-semantic-report": "zone_semantic_authoritative",
        "parse-seomeat-recommended-phrases-report": (
            "recommended_phrases_authoritative"
        ),
    }
    selected = [profiles[step] for step in parser_stages if step in profiles]
    payload = {
        "schema_version": 1,
        "artifact_type": "seomeat_tz_fast_route",
        "active": supplied,
        "profiles": selected,
        "combined_contract_v2_allowed": True,
        "deterministic_query_binding": supplied,
        "semantic_fitness_model_boundary_count": 1 if supplied else None,
        "architecture_and_strategy_boundary": (
            "one_architecture_model_call_then_runtime_strategy_finalize"
            if supplied
            else None
        ),
        "runtime_auto_transitions": (
            [
                "parse_and_normalize",
                "bind_context_queries",
                "finalize_writer_ready_strategy_after_architecture",
            ]
            if supplied
            else []
        ),
        "skipped_work": (
            [
                "generated_seo_task",
                "keyword_demand_revalidation",
                "competitor_semantic_expansion",
            ]
            if supplied
            else []
        ),
        "retained_competitor_work": (
            ["page_context", "content_structure", "facts"] if supplied else []
        ),
    }
    payload["route_sha256"] = stable_hash(payload)
    return payload


def _custom_route_stages(
    request: dict[str, Any],
    *,
    project_root: str | Path | None,
    contracts: dict[str, Any],
) -> tuple[list[str] | None, dict[str, Any] | None]:
    raw = request.get("custom_route")
    source = "inline"
    source_ref: str | None = None
    if raw is None and request.get("custom_route_ref"):
        source_path = Path(str(request["custom_route_ref"])).expanduser()
        if not source_path.is_absolute() and project_root is not None:
            source_path = Path(project_root) / source_path
        source_path = source_path.resolve()
        if not source_path.is_file():
            raise ValueError(f"custom route file is missing: {source_path}")
        raw = read_data(source_path)
        source = "file"
        source_ref = str(source_path)
    if raw is None:
        return None, None
    if not isinstance(raw, dict):
        raise ValueError("custom_route must be an object or custom_route_ref")
    route_id = str(raw.get("route_id") or raw.get("id") or "").strip()
    if not CUSTOM_ROUTE_ID_RE.fullmatch(route_id):
        raise ValueError("custom_route.route_id must be a portable identifier")
    stages = raw.get("steps")
    if not isinstance(stages, list) or not stages:
        raise ValueError("custom_route.steps must be a non-empty list")
    normalized = [str(value).strip() for value in stages]
    if any(not value for value in normalized) or len(normalized) != len(set(normalized)):
        raise ValueError("custom_route.steps must contain unique non-empty step IDs")
    unknown = [value for value in normalized if value not in contracts]
    if unknown:
        raise ValueError("custom route references unknown steps: " + ",".join(unknown))
    required = {"final-quality-check", "build-material-report"}
    if request.get("source_tz"):
        required.update({"normalize-seo-tz-contract", "verify-semantic-output"})
    delivery = str(request.get("delivery_shape") or "markdown").lower()
    if delivery in {"html", "html_and_markdown"}:
        required.add("render-delivery-html")
    missing = sorted(required - set(normalized))
    if missing:
        raise ValueError("custom route omits required final gates: " + ",".join(missing))
    contract = {
        "schema_version": 1,
        "artifact_type": "custom_route_contract",
        "route_id": route_id,
        "source": source,
        "source_ref": source_ref,
        "steps": normalized,
        "required_final_gates": sorted(required),
        "optional_steps_may_be_omitted": True,
    }
    contract["route_sha256"] = stable_hash(contract)
    return normalized, contract


def _load_routes(registry_root: str | Path | None = None) -> dict[str, Any]:
    root = Path(registry_root) if registry_root else default_registry_root()
    return read_data(root / "routes.yaml")


def _validate_route_request(family: str, operation: str) -> None:
    if family not in FAMILIES:
        raise ValueError(
            f"unsupported family: {family}; expected one of: "
            + ", ".join(sorted(FAMILIES))
        )
    if operation not in OPERATIONS:
        raise ValueError(
            f"unsupported operation: {operation}; expected one of: "
            + ", ".join(sorted(OPERATIONS))
        )


def _resolve_route(family: str, operation: str, routes: dict[str, Any]) -> list[str]:
    graph = routes.get("family_graphs", {}).get(family)
    overlay = routes.get("operation_overlays", {}).get(operation)
    if not graph or overlay is None:
        raise ValueError(f"unknown family graph or operation overlay: {family}/{operation}")
    stages = list(graph.get("stages", []))
    additions = overlay.get("additions", [])
    for addition in additions:
        if addition not in stages:
            if addition == "capture-current-content":
                index = stages.index("classify-and-route") + 1
            elif addition == "change-impact-analysis":
                index = stages.index("capture-current-content") + 1
            elif addition == "plan-content-series":
                index = stages.index("classify-and-route") + 1
            elif addition == "manage-series-reuse":
                index = stages.index("plan-content-series") + 1
            elif addition == "verify-content-series":
                index = stages.index("final-quality-check")
            else:
                index = len(stages)
            stages.insert(index, addition)
    return stages


def _insert_overlay_stage(stages: list[str], stage_id: str) -> None:
    if stage_id in stages:
        return
    if stage_id == "verify-commercial-page":
        anchor = "verify-semantic-output"
    elif stage_id == "render-delivery-html":
        if "verify-content-visuals" in stages:
            stages.insert(stages.index("verify-content-visuals") + 1, stage_id)
            return
        anchor = "final-quality-check"
    else:
        anchor = "final-quality-check"
    index = stages.index(anchor) if anchor in stages else len(stages)
    stages.insert(index, stage_id)


def _resolve_output_axes(
    request: dict[str, Any],
    family: str,
) -> tuple[str, str]:
    page_function = str(
        request.get("page_function") or DEFAULT_PAGE_FUNCTIONS[family]
    ).strip().lower()
    page_function = PAGE_FUNCTION_ALIASES.get(page_function, page_function)
    delivery_shape = str(request.get("delivery_shape") or "markdown").strip().lower()
    if page_function not in PAGE_FUNCTIONS:
        allowed = ",".join(sorted(PAGE_FUNCTIONS))
        raise ValueError(
            f"unsupported page_function: {page_function}; "
            f"allowed={allowed}; omit page_function to infer it from family"
        )
    if delivery_shape not in DELIVERY_SHAPES:
        raise ValueError(f"unsupported delivery_shape: {delivery_shape}")
    return page_function, delivery_shape


def _apply_output_overlays(
    stages: list[str],
    routes: dict[str, Any],
    *,
    page_function: str,
    delivery_shape: str,
) -> list[str]:
    """Apply page purpose and delivery format without replacing family stages."""

    result = list(stages)
    overlays = (
        routes.get("page_function_overlays", {}).get(page_function, {}),
        routes.get("delivery_shape_overlays", {}).get(delivery_shape, {}),
    )
    for overlay in overlays:
        if not isinstance(overlay, dict):
            raise ValueError("route output overlay must be an object")
        additions = overlay.get("additions", [])
        if not isinstance(additions, list):
            raise ValueError("route output overlay additions must be a list")
        for stage_id in additions:
            _insert_overlay_stage(result, str(stage_id))
    return result


def _request_source_refs(request: dict[str, Any]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for field in SOURCE_REF_FIELDS:
        value = request.get(field)
        values = value if isinstance(value, list) else [value]
        for source_ref in values:
            if not isinstance(source_ref, (str, Path)):
                continue
            normalized = str(source_ref).strip()
            if not normalized:
                continue
            rows.append({
                "field": field,
                "source_ref": normalized,
                "origin": "current_request_or_explicit_host_designation",
            })
    unique: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        unique[(row["field"], row["source_ref"])] = row
    return list(unique.values())


def _standalone_source_access_policy(
    request: dict[str, Any],
    context_resolution: dict[str, Any],
) -> dict[str, Any] | None:
    if context_resolution.get("resolved_scope") != "standalone":
        return None
    allowlist = _request_source_refs(request)
    policy = {
        "schema_version": 1,
        "artifact_type": "standalone_source_access_policy",
        "enforcement": "deny_unlisted_workspace_reads",
        "allowed_request_refs": allowlist,
        "bundled_defaults_allowed": True,
        "project_pack_reads_allowed": False,
        "generic_inventory_reads_allowed": False,
        "recursive_or_heuristic_discovery_allowed": False,
        "unlisted_prior_run_reads_allowed": False,
    }
    policy["policy_sha256"] = stable_hash(policy)
    return policy


def _execution_state_machine(
    context_resolution: dict[str, Any],
    *,
    source_policy: dict[str, Any] | None,
) -> dict[str, Any]:
    route_status = str(context_resolution.get("route_status") or "blocked")
    state = {
        "ready": "context_resolved_ready",
        "onboarding_required": "context_onboarding_required",
        "blocked": "context_blocked",
    }.get(route_status, "context_blocked")
    payload = {
        "schema_version": 1,
        "artifact_type": "route_execution_state_machine",
        "current_state": state,
        "next_transition": (
            "execute_first_pending_contract_step"
            if route_status == "ready"
            else "repair_context_before_run_pack"
        ),
        "step_transition_rule": "only_persisted_passed_attempt_unlocks_downstream",
        "acceptance_transition_rule": (
            "only_passed_run_pack_finalize_receipt_grants_review_ready"
        ),
        "ad_hoc_report_acceptance_scope": "diagnostic_only",
        "source_access_policy_sha256": (
            source_policy.get("policy_sha256")
            if isinstance(source_policy, dict)
            else None
        ),
    }
    payload["state_machine_sha256"] = stable_hash(payload)
    return payload


def _compact_route_requested(request: dict[str, Any], mode: str) -> bool:
    if (
        mode == "simple"
        or request.get("short_format") is True
    ):
        return True
    shape = str(
        request.get("content_shape") or request.get("content_format") or ""
    ).strip().lower()
    if shape in SHORT_CONTENT_SHAPES:
        return True
    normalized = re.sub(r"[^a-z0-9а-яё]+", "_", shape).strip("_")
    if any(marker in normalized for marker in SHORT_CONTENT_MARKERS):
        return True
    range_match = re.search(
        r"\b\d{1,5}\s*(?:-|–|—|to|до)\s*(\d{1,5})\s*(?:words?|слов(?:а|о)?)\b",
        shape,
    )
    return bool(range_match and int(range_match.group(1)) <= 800)


def _compact_route_stages(
    stage_ids: list[str],
    routes: dict[str, Any],
) -> list[str]:
    policy = routes.get("compact_route_policy", {})
    allowed = policy.get("active_stages")
    if not isinstance(allowed, list) or not allowed:
        raise ValueError("compact_route_policy.active_stages must be a non-empty list")
    allowed_set = {str(value) for value in allowed}
    return [stage_id for stage_id in stage_ids if stage_id in allowed_set]


def _initial_visual_branch(request: dict[str, Any]) -> dict[str, Any]:
    """Resolve only facts known before blueprint; never guess usefulness."""

    required = request.get("requires_visuals") is True
    explicit_request = request.get("visuals_requested") is True
    format_request = bool(request.get("visual_formats"))
    structured_request = bool(request.get("visual_request")) or any(
        request.get(field) not in (None, "", False, [], {})
        for field in (
            "visual_type_hint",
            "numeric_data",
            "exact_labels",
        )
    )
    explicit_opt_out = (
        request.get("visuals_forbidden") is True
        or request.get("visuals_requested") is False
        or request.get("requires_visuals") is False
    )
    assessed_useful = request.get("visuals_useful")
    signals: list[str] = []
    if required:
        signals.append("required_by_request")
    if explicit_request:
        signals.append("explicit_user_request")
    if format_request:
        signals.append("explicit_format_request")
    if structured_request:
        signals.append("explicit_visual_brief")
    if required or explicit_request or format_request or structured_request:
        state = "required"
    elif explicit_opt_out or assessed_useful is False:
        state = "not_applicable"
        signals.append(
            "explicit_opt_out"
            if explicit_opt_out
            else "pre_assessed_not_useful"
        )
    elif assessed_useful is True:
        state = "useful"
        signals.append("pre_assessed_useful")
    else:
        state = "deferred"
        signals.append("awaiting_accepted_blueprint")
    payload = {
        "schema_version": 1,
        "artifact_type": "visual_branch_preflight",
        "state": state,
        "signals": signals,
        "explicit_activation": state == "required",
        "decision_stage": "plan-content-visuals",
        "deferred_until": "accepted_blueprint" if state == "deferred" else None,
    }
    payload["preflight_sha256"] = stable_hash(payload)
    return payload


def _condition_active(
    stage_id: str,
    request: dict[str, Any],
    mode: str,
    context_resolution: dict[str, Any],
    *,
    compact_route: bool = False,
    visual_branch_state: str = "not_applicable",
    page_function: str = "informational_article",
    delivery_shape: str = "markdown",
) -> bool:
    scope = context_resolution.get("resolved_scope")
    route_status = context_resolution.get("route_status")
    onboarding = route_status == "onboarding_required"
    if stage_id in {"collect-client-brief", "build-project-pack"}:
        return scope == "project" and onboarding
    if stage_id == "apply-business-context":
        return scope == "project" and route_status == "ready"
    if stage_id == "apply-standalone-context":
        return scope == "standalone" and route_status == "ready"
    if route_status != "ready":
        return False
    supplied_tz = bool(request.get("source_tz"))
    if stage_id in {"detect-seo-tz-format", "normalize-seo-tz-contract"}:
        return supplied_tz
    if stage_id == "generate-seo-task":
        return not supplied_tz
    if supplied_tz and stage_id == "validate-keyword-demand":
        return False
    if compact_route and stage_id in {
        "build-semantic-query-set",
        "review-semantic-fitness",
        "analyze-semantic-architecture",
        "design-semantic-strategy",
    }:
        return supplied_tz or bool(request.get("writer_ready_semantic_pack"))
    if stage_id == "research-semantic-competitors":
        return (
            not supplied_tz
            and not bool(request.get("semantic_evidence_current"))
        )
    if stage_id == "develop-author-layer":
        return bool(request.get("experience_required"))
    if stage_id == "verify-commercial-page":
        return (
            request.get("family") == "commercial"
            or page_function == "commercial_landing"
        )
    if stage_id == "render-delivery-html":
        return delivery_shape in {"html", "html_and_markdown"}
    if stage_id == "plan-content-visuals":
        return visual_branch_state != "not_applicable"
    if stage_id in {"select-visual-format", "verify-content-visuals"}:
        return visual_branch_state in ACTIVE_VISUAL_BRANCH_STATES
    if stage_id == "generate-raster-visuals":
        formats = set(request.get("visual_formats", []))
        return visual_branch_state in ACTIVE_VISUAL_BRANCH_STATES and bool(
            formats & {"raster_ai", "raster", "raster_prompt_only"}
        )
    if stage_id == "create-svg-or-chart":
        formats = set(request.get("visual_formats", []))
        return visual_branch_state in ACTIVE_VISUAL_BRANCH_STATES and bool(
            formats & {"svg", "chart", "deterministic_chart"}
        )
    if stage_id in {"plan-content-series", "verify-content-series"}:
        return request.get("operation", "create") == "series"
    return True


def _format_parser_stage(value: Any) -> str | None:
    normalized = str(value or "").lower()
    if "zone-semantic" in normalized or "zone_semantic" in normalized:
        return "parse-seomeat-zone-semantic-report"
    if "recommended-phrases" in normalized or "recommended_phrases" in normalized or "semantic_only" in normalized:
        return "parse-seomeat-recommended-phrases-report"
    if "task" in normalized:
        return "parse-seomeat-task-report"
    if "general" in normalized or "compact" in normalized:
        return "parse-seomeat-general-report"
    return None


def _parser_stages(request: dict[str, Any]) -> list[str]:
    if not request.get("source_tz"):
        return []
    raw_sources = request.get("source_tz")
    sources = raw_sources if isinstance(raw_sources, list) else [raw_sources]
    if not sources or any(not isinstance(value, (str, Path)) for value in sources):
        raise ValueError("source_tz must be a path or a list of paths")
    raw_formats = request.get("tz_format", [])
    formats = raw_formats if isinstance(raw_formats, list) else [raw_formats]
    declared = {
        stage for value in formats if (stage := _format_parser_stage(value))
    }
    json_sources = [
        Path(value) for value in sources if Path(value).suffix.casefold() == ".json"
    ]
    if json_sources:
        if len(sources) != 1 or len(json_sources) != 1:
            raise ValueError(
                "source_tz Contract v2 JSON must be the only source_tz path; "
                "do not mix a normalized manifest with XLSX workbooks"
            )
        source = json_sources[0]
        if not source.is_file():
            raise ValueError(f"source_tz Contract v2 JSON is missing: {source}")
        from .seo_tz import NORMALIZED_CONTRACT_V2, detect_seomeat_format

        detected_contract = detect_seomeat_format(source)
        if detected_contract.get("format") != NORMALIZED_CONTRACT_V2:
            raise ValueError(
                f"source_tz JSON is not a verified Contract v2 manifest: {source}"
            )
        contract_formats = {
            stage
            for value in detected_contract.get("source_formats", [])
            if (stage := _format_parser_stage(value))
        }
        declared_aliases = {
            str(value or "").strip().casefold() for value in formats if value
        }
        contract_aliases = {"normalized_contract_v2", "contract_v2", "contract-v2"}
        if declared_aliases and not declared and not declared_aliases <= contract_aliases:
            raise ValueError(
                "tz_format for Contract v2 must name a format stored in the "
                "manifest or be normalized_contract_v2"
            )
        if declared and not declared <= contract_formats:
            raise ValueError(
                "declared tz_format does not match the source formats bound "
                "inside Contract v2"
            )
        return []
    resolved = set(declared)
    detected_for_single: str | None = None
    for value in sources:
        source = Path(value)
        inferred = _format_parser_stage(source.name)
        if inferred:
            resolved.add(inferred)
        if source.is_file():
            if source.suffix.casefold() not in {".xlsx", ".xlsm"}:
                raise ValueError(
                    "source_tz must point to an XLSX workbook or a verified "
                    f"Contract v2 JSON manifest: {source}"
                )
            from .seo_tz import detect_seomeat_format

            detected = _format_parser_stage(detect_seomeat_format(source).get("format"))
            if detected is None:
                raise ValueError(f"unsupported SEOMeat workbook: {source}")
            resolved.add(detected)
            if len(sources) == 1:
                detected_for_single = detected
    if len(sources) == 1 and declared and detected_for_single and detected_for_single not in declared:
        raise ValueError("declared tz_format does not match the supplied workbook")
    if not resolved:
        raise ValueError(
            "tz_format is required when source_tz cannot be inspected or inferred"
        )
    return [
        stage
        for stage in (
            "parse-seomeat-task-report",
            "parse-seomeat-general-report",
            "parse-seomeat-zone-semantic-report",
            "parse-seomeat-recommended-phrases-report",
        )
        if stage in resolved
    ]


def _source_tz_input_kind(request: dict[str, Any]) -> str:
    raw_sources = request.get("source_tz")
    if not raw_sources:
        return "none"
    sources = raw_sources if isinstance(raw_sources, list) else [raw_sources]
    return (
        "normalized_contract_v2"
        if len(sources) == 1 and Path(sources[0]).suffix.casefold() == ".json"
        else "xlsx_workbooks"
    )


def _resolve_visual_formats(
    request: dict[str, Any],
    *,
    visual_branch_state: str,
) -> list[str]:
    if visual_branch_state not in ACTIVE_VISUAL_BRANCH_STATES:
        return []
    aliases = {
        "raster": "raster_ai",
        "chart": "deterministic_chart",
    }
    raw_formats = request.get("visual_formats")
    if raw_formats:
        if not isinstance(raw_formats, list):
            raise ValueError("visual_formats must be a list")
        normalized = [aliases.get(str(value).lower(), str(value).lower()) for value in raw_formats]
        unknown = sorted(set(normalized) - SUPPORTED_VISUAL_FORMATS)
        if unknown:
            raise ValueError("unsupported visual formats: " + ",".join(unknown))
        return list(dict.fromkeys(normalized))

    visual_request = request.get("visual_request", {})
    if not isinstance(visual_request, dict):
        raise ValueError("visual_request must be an object")
    hint = str(
        visual_request.get("type_hint", request.get("visual_type_hint", ""))
    ).lower()
    numeric = bool(visual_request.get("numeric_data", request.get("numeric_data")))
    exact_labels = bool(visual_request.get("exact_labels", request.get("exact_labels")))
    if numeric or hint in {"chart", "graph", "rating", "scale"}:
        return ["deterministic_chart"]
    if exact_labels or hint in {"process", "matrix", "comparison", "timeline", "infographic"}:
        return ["svg"]
    if hint in {"cover", "hero", "concept", "atmosphere", "illustration"}:
        capabilities = request.get("capabilities", {})
        image_generation = bool(
            request.get("image_generation_available")
            or (isinstance(capabilities, dict) and capabilities.get("image_generation"))
        )
        return ["raster_ai" if image_generation else "raster_prompt_only"]
    return ["svg"]


def _normalized_visual_formats(values: Any) -> list[str]:
    if not isinstance(values, list) or not values:
        raise ValueError("visual_formats must be a non-empty list for an active branch")
    aliases = {"raster": "raster_ai", "chart": "deterministic_chart"}
    normalized = [
        aliases.get(str(value).lower(), str(value).lower()) for value in values
    ]
    unknown = sorted(set(normalized) - SUPPORTED_VISUAL_FORMATS)
    if unknown:
        raise ValueError("unsupported visual formats: " + ",".join(unknown))
    return list(dict.fromkeys(normalized))


def _recount_route_steps(plan: dict[str, Any]) -> None:
    active_steps = [
        step for step in plan.get("steps", [])
        if isinstance(step, dict) and step.get("status") == "pending"
    ]
    plan["active_step_count"] = len(active_steps)
    plan["critical_step_count"] = sum(
        bool(step.get("critical")) for step in active_steps
    )
    plan["deferred_step_count"] = sum(
        1
        for step in plan.get("steps", [])
        if isinstance(step, dict) and step.get("status") == "deferred"
    )


def resolve_deferred_visual_branch(
    route_plan: dict[str, Any],
    *,
    blueprint_sha256: str,
    decision: str,
    visual_formats: list[str] | None = None,
    decision_reason: str,
) -> dict[str, Any]:
    """Purely resolve the post-blueprint visual branch and re-hash the plan."""

    if not isinstance(route_plan, dict):
        raise TypeError("route_plan must be an object")
    claimed_plan_hash = route_plan.get("plan_sha256")
    unhashed = dict(route_plan)
    unhashed.pop("plan_sha256", None)
    if not isinstance(claimed_plan_hash, str) or stable_hash(unhashed) != claimed_plan_hash:
        raise ValueError("route_plan_hash_mismatch")
    if route_plan.get("visual_branch_state") != "deferred":
        raise ValueError("visual_branch_is_not_deferred")
    if decision not in VISUAL_BRANCH_STATES - {"deferred"}:
        raise ValueError("visual decision must be required, useful, or not_applicable")
    if (
        not isinstance(blueprint_sha256, str)
        or len(blueprint_sha256) != 64
        or any(character not in "0123456789abcdef" for character in blueprint_sha256)
    ):
        raise ValueError("blueprint_sha256 is invalid")
    if not isinstance(decision_reason, str) or not decision_reason.strip():
        raise ValueError("decision_reason is required")
    preflight = route_plan.get("visual_branch_preflight", {})
    if isinstance(preflight, dict) and preflight.get("explicit_activation") is True:
        if decision not in ACTIVE_VISUAL_BRANCH_STATES:
            raise ValueError("explicit_visual_request_cannot_be_deactivated")

    updated = deepcopy(route_plan)
    updated.pop("plan_sha256", None)
    formats = (
        _normalized_visual_formats(visual_formats or ["svg"])
        if decision in ACTIVE_VISUAL_BRANCH_STATES
        else []
    )
    decision_artifact = {
        "schema_version": 1,
        "artifact_type": "visual_branch_decision",
        "previous_plan_sha256": claimed_plan_hash,
        "blueprint_sha256": blueprint_sha256,
        "decision": decision,
        "decision_reason": decision_reason.strip(),
        "resolved_visual_formats": formats,
    }
    decision_artifact["decision_sha256"] = stable_hash(decision_artifact)
    updated["visual_branch_state"] = decision
    updated["visual_branch_decision"] = decision_artifact
    updated["resolved_visual_formats"] = formats

    for step in updated.get("steps", []):
        if not isinstance(step, dict):
            continue
        step_id = step.get("id")
        if step_id == "plan-content-visuals":
            step["status"] = "pending"
            step["execution_policy"] = f"record_blueprint_visual_decision:{decision}"
            continue
        if step_id not in VISUAL_PRODUCTION_STAGES:
            continue
        if decision == "not_applicable":
            step["status"] = "not_applicable"
            step["execution_policy"] = "not_applicable_after_blueprint"
        elif step_id in {"select-visual-format", "verify-content-visuals"}:
            step["status"] = "pending"
            step["execution_policy"] = "run"
        elif step_id == "generate-raster-visuals":
            active = bool(set(formats) & {"raster_ai", "raster_prompt_only"})
            step["status"] = "pending" if active else "not_applicable"
            step["execution_policy"] = "run" if active else "format_not_selected"
        elif step_id == "create-svg-or-chart":
            active = bool(set(formats) & {"svg", "deterministic_chart"})
            step["status"] = "pending" if active else "not_applicable"
            step["execution_policy"] = "run" if active else "format_not_selected"
    _recount_route_steps(updated)
    updated["plan_sha256"] = stable_hash(updated)
    return updated


def _series_redundancy_resolution(request: dict[str, Any]) -> dict[str, Any] | None:
    """Resolve the two-report series topology without creating per-item gates."""

    operation = str(request.get("operation", "create"))
    if operation == "series":
        if request.get("series_member") is True:
            raise ValueError("series coordinator cannot also be a series member")
        series_id = request.get("series_id")
        if not isinstance(series_id, str) or not SERIES_ID_RE.fullmatch(series_id):
            raise ValueError("resolved series_id is invalid")
        return {
            "series_id": series_id,
            "scope": "shared_series",
            "role": "coordinator",
            "owner": "series_coordinator",
            "actual_report_count": 2,
            "local_member_report_count": 0,
            "report_artifacts": [
                "series_structure_report",
                "series_final_portfolio_report",
            ],
            "within_and_cross_page_checks_combined_in_final_report": True,
        }
    if request.get("series_member") is not True:
        return None
    raw = request.get("series_redundancy")
    if not isinstance(raw, dict):
        raise ValueError("series member requires series_redundancy metadata")
    required_values = {
        "scope": "shared_series",
        "owner": "series_coordinator",
        "local_report_count": 0,
        "shared_report_count": 2,
    }
    for field, expected in required_values.items():
        if raw.get(field) != expected:
            raise ValueError(f"series_redundancy.{field} must be {expected!r}")
    for field in ("structure_report_ref", "final_portfolio_report_ref"):
        if not isinstance(raw.get(field), str) or not raw.get(field, "").strip():
            raise ValueError(f"series_redundancy.{field} is required")
    structure_sha256 = raw.get("structure_sha256")
    if not isinstance(structure_sha256, str) or len(structure_sha256) != 64:
        raise ValueError("series_redundancy.structure_sha256 is invalid")
    return {
        **raw,
        "role": "member",
        "actual_report_count": 0,
        "local_member_report_count": 0,
        "reuse_shared_structure_report": True,
        "reuse_shared_final_portfolio_report": True,
    }


def build_route_plan(
    request: dict[str, Any],
    registry_root: str | Path | None = None,
    project_root: str | Path | None = None,
    context_resolution: dict[str, Any] | None = None,
) -> dict[str, Any]:
    validate_material_request_fields(request, registry_root)
    family = str(request.get("family", ""))
    operation, operation_resolution = _resolved_operation(request)
    mode = str(request.get("mode") or DEFAULT_MODE)
    delivery_target = str(request.get("delivery_target") or "review_ready")
    _validate_route_request(family, operation)
    if delivery_target not in DELIVERY_TARGETS:
        raise ValueError(f"unsupported delivery target: {delivery_target}")
    registry = _load_routes(registry_root)
    policy = mode_policy(mode, registry_root)
    contracts = load_skill_contracts(registry_root)
    custom_stage_ids, custom_route = _custom_route_stages(
        request,
        project_root=project_root,
        contracts=contracts,
    )
    stage_ids = (
        list(custom_stage_ids)
        if custom_stage_ids is not None
        else _resolve_route(family, operation, registry)
    )
    compact_route = (
        _compact_route_requested(request, mode)
        if custom_stage_ids is None
        else False
    )
    if compact_route:
        stage_ids = _compact_route_stages(stage_ids, registry)
    page_function, delivery_shape = _resolve_output_axes(request, family)
    stage_ids = _apply_output_overlays(
        stage_ids,
        registry,
        page_function=page_function,
        delivery_shape=delivery_shape,
    )

    if context_resolution is None:
        context_resolution = resolve_context_scope(
            request,
            project_root=project_root,
            registry_root=registry_root,
        )
    else:
        if not isinstance(context_resolution, dict):
            raise TypeError("context_resolution must be an object")
        claimed_hash = context_resolution.get("resolution_sha256")
        unhashed = dict(context_resolution)
        unhashed.pop("resolution_sha256", None)
        if claimed_hash != stable_hash(unhashed):
            raise ValueError("context resolution hash mismatch")

    resolved_request = dict(request)
    resolved_request["operation"] = operation
    series_id_origin: str | None = None
    if operation == "series":
        supplied_series_id = request.get("series_id") or request.get("id")
        if isinstance(supplied_series_id, str) and supplied_series_id.strip():
            normalized_series_id = supplied_series_id.strip()
            if not SERIES_ID_RE.fullmatch(normalized_series_id):
                raise ValueError("series_id must be a portable identifier")
            series_id_origin = (
                "explicit_series_id" if request.get("series_id") else "explicit_request_id"
            )
        else:
            identity_seed = {
                "family": family,
                "topic": " ".join(str(request.get("topic") or "").split()).casefold(),
                "language": str(request.get("language") or "").strip().casefold(),
                "page_function": page_function,
                "source_tz": sorted(
                    Path(str(value)).name.casefold()
                    for value in (
                        request.get("source_tz")
                        if isinstance(request.get("source_tz"), list)
                        else [request.get("source_tz")]
                    )
                    if isinstance(value, (str, Path)) and str(value).strip()
                ),
            }
            normalized_series_id = f"series-{stable_hash(identity_seed)[:16]}"
            series_id_origin = "deterministic_from_request"
        resolved_request["series_id"] = normalized_series_id
    series_redundancy = _series_redundancy_resolution(resolved_request)
    if series_redundancy is not None:
        series_policy = registry.get("series_redundancy_policy", {})
        if series_policy.get("physical_report_count") != 2 or series_policy.get("member_local_report_count") != 0:
            raise ValueError("canonical series redundancy policy must define exactly two shared reports and zero member reports")
        series_redundancy["policy_sha256"] = stable_hash(series_policy)
    visual_branch_preflight = _initial_visual_branch(resolved_request)
    visual_branch_state = visual_branch_preflight["state"]
    resolved_visual_formats = _resolve_visual_formats(
        resolved_request,
        visual_branch_state=visual_branch_state,
    )
    if resolved_visual_formats:
        resolved_request["visual_formats"] = resolved_visual_formats
    resolved_request["page_function"] = page_function
    resolved_request["delivery_shape"] = delivery_shape

    standalone_source_policy = _standalone_source_access_policy(
        resolved_request,
        context_resolution,
    )
    execution_state_machine = _execution_state_machine(
        context_resolution,
        source_policy=standalone_source_policy,
    )

    parser_stages = _parser_stages(resolved_request)
    tz_input_kind = _source_tz_input_kind(resolved_request)
    supplied_tz_policy = _supplied_tz_policy(resolved_request)
    seomeat_tz_fast_route = _seomeat_tz_fast_route(
        parser_stages,
        supplied=supplied_tz_policy["active"],
    )
    for parser in parser_stages:
        if parser in stage_ids:
            continue
        insert_at = stage_ids.index("normalize-seo-tz-contract")
        stage_ids.insert(insert_at, parser)

    steps: list[dict[str, Any]] = []
    for stage_id in stage_ids:
        if stage_id not in contracts:
            raise ValueError(f"route references unknown skill contract: {stage_id}")
        active = _condition_active(
            stage_id,
            resolved_request,
            mode,
            context_resolution,
            compact_route=compact_route,
            visual_branch_state=visual_branch_state,
            page_function=page_function,
            delivery_shape=delivery_shape,
        )
        deferred = (
            context_resolution.get("route_status") == "ready"
            and visual_branch_state == "deferred"
            and stage_id in VISUAL_PRODUCTION_STAGES
        )
        execution_policy = (
            "awaiting_blueprint_visual_decision"
            if deferred
            else "run" if active else "not_applicable"
        )
        simple_rule = registry.get("simple_policy", {}).get(stage_id)
        if mode == "simple" and active and simple_rule:
            execution_policy = simple_rule
        if active and tz_input_kind == "normalized_contract_v2":
            if stage_id == "detect-seo-tz-format":
                execution_policy = "verify_normalized_contract_v2"
            elif stage_id == "normalize-seo-tz-contract":
                execution_policy = "reuse_verified_contract_v2"
        if active and supplied_tz_policy["active"]:
            if stage_id == "build-semantic-query-set":
                execution_policy = (
                    "runtime_bound_tz_context_queries_no_semantic_expansion"
                )
            elif stage_id == "design-semantic-strategy":
                execution_policy = (
                    "runtime_finalize_from_accepted_architecture"
                )
            elif stage_id in {
                "select-semantic-competitors",
                "research-semantic-competitors",
            }:
                execution_policy = "content_context_structure_and_facts_only"
        contract = contracts[stage_id]
        step = {
            "id": stage_id,
            "status": "deferred" if deferred else "pending" if active else "not_applicable",
            "execution_policy": execution_policy,
            "critical": contract["critical"],
            "verifier_type": contract["verifier"]["type"],
            "max_executions": contract["max_executions"],
            "dedicated_subagent_required": contract.get("verifier", {}).get("dedicated_subagent") is True,
        }
        if series_redundancy and stage_id == "build-content-blueprint":
            step["dedicated_subagent_required"] = False
            step["local_redundancy_gate_suppressed"] = True
            step["series_redundancy_execution"] = (
                "owned_by_series_coordinator"
                if series_redundancy.get("role") == "coordinator"
                else "reuse_shared_series_report"
            )
            step["shared_report_artifact"] = "series_structure_report"
        elif series_redundancy and stage_id == "verify-content-series":
            step["dedicated_subagent_required"] = True
            step["series_redundancy_execution"] = "produce_shared_final_portfolio_and_acceptance"
            step["shared_report_artifact"] = "series_final_portfolio_report"
        elif series_redundancy and stage_id == "final-quality-check":
            step["dedicated_subagent_required"] = False
            step["local_redundancy_gate_suppressed"] = True
            step["series_redundancy_execution"] = "verify_shared_report_binding"
            step["required_shared_report_count"] = 2
            step["reuse_series_portfolio_acceptance"] = True
        steps.append(step)

    active_steps = [step for step in steps if step["status"] == "pending"]
    global_semantic_policy = {
        "semantic_fitness": registry.get("semantic_fitness_policy", {}),
        "phrase_realization": registry.get("phrase_realization_policy", {}),
        "semantic_redundancy": registry.get("semantic_redundancy_policy", {}),
    }
    if series_redundancy is not None:
        global_semantic_policy["series_redundancy"] = registry.get("series_redundancy_policy", {})
    plan = {
        "schema_version": 2,
        "route_planner_version": ROUTE_PLANNER_VERSION,
        "execution_state_machine": execution_state_machine,
        "standalone_source_access_policy": standalone_source_policy,
        "route": f"{family}:{operation}",
        "route_kind": "custom" if custom_route is not None else "canonical",
        "custom_route": custom_route,
        "family": family,
        "page_function": page_function,
        "delivery_shape": delivery_shape,
        "output_axes_are_orthogonal_to_family": True,
        "operation": operation,
        "operation_resolution": operation_resolution,
        "optimization_mode": operation_resolution["mode"],
        "mode": mode,
        "route_profile": "compact" if compact_route else "full",
        "delivery_target": delivery_target,
        "mode_label": policy["label"],
        "requested_context_scope": context_resolution["requested_scope"],
        "resolved_context_scope": context_resolution.get("resolved_scope"),
        "context_route_status": context_resolution["route_status"],
        "context_resolution": context_resolution,
        "steps": steps,
        "active_step_count": len(active_steps),
        "critical_step_count": sum(step["critical"] for step in active_steps),
        "max_step_executions": 3,
        "no_automatic_publication": True,
        "simple_mode_does_not_weaken_hard_gates": mode == "simple",
        "compact_route_has_exactly_two_repetition_gates": compact_route,
        "business_claims_required": context_resolution.get(
            "business_claim_policy", {}
        ).get("business_claims_required", False),
        "business_claim_signals": context_resolution.get(
            "business_claim_policy", {}
        ).get("signals", []),
        "semantic_redundancy_policy": registry.get("semantic_redundancy_policy", {}),
        "global_semantic_policy": global_semantic_policy,
        "global_semantic_policy_sha256": stable_hash(global_semantic_policy),
        "resolved_tz_parser_steps": parser_stages,
        "resolved_tz_input_kind": tz_input_kind,
        "supplied_seo_tz_policy": supplied_tz_policy,
        "seomeat_tz_fast_route": seomeat_tz_fast_route,
        "resolved_visual_formats": resolved_visual_formats,
        "visual_branch_state": visual_branch_state,
        "visual_branch_preflight": visual_branch_preflight,
        "mode_warnings": (
            ["raster_generator_unavailable_prompt_only"]
            if "raster_prompt_only" in resolved_visual_formats
            else []
        ),
        "minimal_context_gaps": context_resolution.get("minimal_context_gaps", []),
        "context_gap_scope": context_resolution.get("context_gap_scope", {}),
        "onboarding_required": context_resolution.get("onboarding_required", False),
        "routing_blockers": context_resolution.get("blockers", []),
    }
    if series_redundancy is not None:
        plan["series_redundancy"] = series_redundancy
        plan["series_id"] = resolved_request["series_id"]
        plan["series_id_origin"] = series_id_origin
    _recount_route_steps(plan)
    plan["plan_sha256"] = stable_hash(plan)
    return plan

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from .language import (
    DEFAULT_RU_POLICY_ID,
    default_punctuation_usage,
    resolve_typography_policy,
)
from .paths import system_root as default_system_root
from .research import resolve_material_research_profile, validate_research_profile
from .utils import read_data, stable_hash


CONTEXT_SCOPES = {"auto", "project", "standalone"}
INVENTORY_STATES = {"available", "unavailable"}
PROJECT_PACK_DIR = "project-pack"

BUSINESS_SIGNAL_FIELD_GROUPS = {
    "brand": {
        "brand",
        "brand_name",
        "company",
        "company_name",
        "organization",
    },
    "price": {
        "price",
        "prices",
        "pricing",
        "cost",
        "tariff",
        "tariffs",
        "budget",
    },
    "term": {
        "term",
        "terms",
        "deadline",
        "duration",
        "delivery_time",
    },
    "guarantee": {"guarantee", "guarantees", "warranty"},
    "result": {
        "result",
        "results",
        "outcome",
        "outcomes",
        "effect",
        "effects",
        "benefit",
        "benefits",
    },
    "cta": {
        "cta",
        "call_to_action",
        "conversion_action",
        "conversion_actions",
    },
    "offer": {
        "offer",
        "offers",
        "product",
        "products",
        "service",
        "services",
        "products_and_services",
    },
}
BUSINESS_SIGNAL_TEXT_PATTERNS = {
    "brand": re.compile(r"\b(?:бренд|компани[яиюе]|агентств[оа]|сервис[а-я]*)\b", re.I),
    "price": re.compile(
        r"(?:\b(?:цена|стоимость|тариф|бюджет)[а-я]*\b|\d[\d\s.,]*(?:₽|руб\.?|р\.|\$|€))",
        re.I,
    ),
    "term": re.compile(r"\b(?:срок|дедлайн|за\s+\d+\s+(?:дн|недел|месяц))[а-я]*\b", re.I),
    "guarantee": re.compile(r"\b(?:гаранти|гарантируем)[а-я]*\b", re.I),
    "result": re.compile(
        r"\b(?:результат|эффект|рост|увеличени|снижен|получите|добь[её]мся)[а-я]*\b",
        re.I,
    ),
    "cta": re.compile(
        r"\b(?:остав(?:ить|ьте)\s+заявк[уаи]?|заказать|купить|записаться|связаться|получить\s+(?:расч[её]т|консультаци[юи])|начать)\b",
        re.I,
    ),
}


def _request_text_and_keys(value: Any) -> tuple[list[str], set[str]]:
    """Collect request content without treating a caller's control flag as truth."""

    texts: list[str] = []
    keys: set[str] = set()

    def visit(current: Any) -> None:
        if isinstance(current, dict):
            for raw_key, nested in current.items():
                key = str(raw_key).strip().lower()
                keys.add(key)
                if key not in {
                    "business_claims_required",
                    "brand_specific",
                    "project_context_required",
                }:
                    visit(nested)
        elif isinstance(current, (list, tuple, set)):
            for nested in current:
                visit(nested)
        elif isinstance(current, str) and current.strip():
            texts.append(current.strip())

    visit(value)
    return texts, keys


def infer_business_claim_policy(request: dict[str, Any]) -> dict[str, Any]:
    """Derive commercial-claim applicability from content, never only a flag.

    ``business_claims_required: false`` is a caller hint, not permission to
    suppress evidence checks when the material itself contains an offer,
    price, term, guarantee, promised result, brand statement, or CTA.
    """

    if not isinstance(request, dict):
        raise TypeError("request must be an object")
    texts, keys = _request_text_and_keys(request)
    joined_text = "\n".join(texts)
    signals: set[str] = set()
    if str(request.get("family", "")).lower() == "commercial":
        signals.add("commercial_family")
    if request.get("brand_specific") is True:
        signals.add("brand")
    for signal, field_names in BUSINESS_SIGNAL_FIELD_GROUPS.items():
        if keys & field_names:
            signals.add(signal)
    for signal, pattern in BUSINESS_SIGNAL_TEXT_PATTERNS.items():
        if pattern.search(joined_text):
            signals.add(signal)
    explicitly_requested = request.get("business_claims_required") is True
    if explicitly_requested:
        signals.add("explicit_requirement")
    effective = bool(signals) or bool(request.get("project_context_required"))
    payload = {
        "schema_version": 1,
        "artifact_type": "business_claim_policy",
        "caller_value": request.get("business_claims_required"),
        "business_claims_required": effective,
        "signals": sorted(signals),
        "caller_false_can_disable": False,
    }
    payload["policy_sha256"] = stable_hash(payload)
    return payload


def _context_gaps(request: dict[str, Any], *, project_ready: bool) -> list[str]:
    """Return only facts that can materially block safe brand/commercial copy."""

    family = str(request.get("family", ""))
    business_claim_policy = infer_business_claim_policy(request)
    branded = bool(
        request.get("brand_specific")
        or request.get("project_context_required")
        or business_claim_policy["business_claims_required"]
    )
    if family != "commercial" and not branded:
        return []
    if project_ready:
        return []
    business = request.get("business_context", {})
    business = dict(business) if isinstance(business, dict) else {}
    for field in (
        "offer",
        "products_and_services",
        "proof",
        "conversion_action",
    ):
        if not business.get(field) and request.get(field) not in (None, "", [], {}):
            business[field] = request[field]
    gaps: list[str] = []
    if not business.get("offer") and not business.get("products_and_services"):
        gaps.append("offer_or_product_facts")
    if not business.get("proof"):
        gaps.append("proof_for_business_claims")
    if (
        family == "commercial" or "cta" in business_claim_policy["signals"]
    ) and not business.get("conversion_action"):
        gaps.append("conversion_action")
    return gaps


def _context_gap_scope(
    request: dict[str, Any], gaps: list[str]
) -> dict[str, Any]:
    """Scope missing business context without freezing unrelated production.

    A missing proof, SLA, case or CTA is a restriction on the affected claim,
    not permission for a host to stop semantics, research or drafting.  Only a
    commercial page with no offer/product facts is held at its commercial
    acceptance gate; the draft may still be produced without invention.
    """

    blocked_steps: list[dict[str, Any]] = []
    if (
        str(request.get("family", "")) == "commercial"
        and "offer_or_product_facts" in gaps
    ):
        blocked_steps = [
            {
                "step_id": "verify-commercial-page",
                "gap_ids": ["offer_or_product_facts"],
            },
            {
                "step_id": "final-quality-check",
                "gap_ids": ["offer_or_product_facts"],
            },
        ]
    restrictions: list[dict[str, str]] = []
    if "proof_for_business_claims" in gaps:
        restrictions.append({
            "gap_id": "proof_for_business_claims",
            "action": "omit_or_neutralize_unsupported_claims",
        })
    if "conversion_action" in gaps:
        restrictions.append({
            "gap_id": "conversion_action",
            "action": "omit_unconfirmed_cta_or_mark_as_placeholder",
        })
    if "offer_or_product_facts" in gaps:
        restrictions.append({
            "gap_id": "offer_or_product_facts",
            "action": "do_not_invent_offer_or_product_details",
        })
    return {
        "blocking_now": [],
        "blocked_steps": blocked_steps,
        "can_continue_steps": [
            "semantic_pipeline",
            "research",
            "build-content-blueprint",
            "write-content",
            "edit-content",
            "fact-check-claims",
        ],
        "claim_restrictions": restrictions,
        "policy": "continue_unaffected_work_and_stop_only_at_the_affected_gate",
    }


def _pack_state(
    project_root: str | Path | None,
    *,
    migrate_manifest_valid_legacy: bool,
) -> dict[str, Any]:
    if project_root is None:
        return {"status": "absent", "pack_sha256": None, "brief_status": None}
    root = Path(project_root).resolve()
    pack_root = root / PROJECT_PACK_DIR
    if not pack_root.exists():
        return {"status": "absent", "pack_sha256": None, "brief_status": None}
    if not pack_root.is_dir():
        return {
            "status": "corrupt",
            "pack_sha256": None,
            "brief_status": None,
            "blockers": ["project_pack_path_is_not_directory"],
        }
    try:
        from .project_pack import load_project_pack, verify_project_manifest

        initial_verification = verify_project_manifest(root)
        if initial_verification.get("status") != "pass":
            return {
                "status": "corrupt",
                "pack_sha256": initial_verification.get("pack_sha256"),
                "brief_status": None,
                "blockers": list(initial_verification.get("blockers", [])),
                "warnings": list(initial_verification.get("warnings", [])),
            }
        loaded = (
            load_project_pack(root)
            if migrate_manifest_valid_legacy
            else None
        )
        verification = (
            loaded.get("manifest_verification", {})
            if loaded is not None
            else initial_verification
        )
        if verification.get("status") != "pass":
            return {
                "status": "corrupt",
                "pack_sha256": verification.get("pack_sha256"),
                "brief_status": None,
                "blockers": list(verification.get("blockers", [])),
                "warnings": list(verification.get("warnings", [])),
            }
        project = (
            loaded.get("project", {})
            if loaded is not None
            else read_data(pack_root / "project.yaml")
        )
        business = (
            loaded.get("business", {})
            if loaded is not None
            else read_data(pack_root / "business-profile.yaml")
        )
        brief_status = str(business.get("status", "draft"))
        ready = (
            brief_status in {"ready", "approved"}
            and str(project.get("status", "")) == "ready"
        )
        return {
            "status": "ready" if ready else "partial",
            "pack_sha256": verification.get("pack_sha256"),
            "manifest_sha256": verification.get("manifest_sha256"),
            "brief_status": brief_status,
            "project_status": project.get("status"),
            "blockers": [],
            "warnings": list(verification.get("warnings", [])),
        }
    except Exception as exc:
        return {
            "status": "corrupt",
            "pack_sha256": None,
            "brief_status": None,
            "blockers": [f"project_pack_unreadable:{type(exc).__name__}"],
        }


def resolve_context_scope(
    request: dict[str, Any],
    project_root: str | Path | None = None,
    registry_root: str | Path | None = None,
) -> dict[str, Any]:
    """Resolve a request to one immutable project or standalone context branch.

    Only the canonical ``project-pack`` location and explicitly supplied context
    references are considered. The resolver never searches arbitrary workspace
    files. ``registry_root`` is accepted to keep the public routing API uniform.
    """

    del registry_root
    if not isinstance(request, dict):
        raise TypeError("request must be an object")
    requested = str(request.get("context_scope") or "auto").lower()
    if requested not in CONTEXT_SCOPES:
        raise ValueError(f"unsupported context_scope: {requested}")
    inventory = str(request.get("context_inventory_status") or "available").lower()
    if inventory not in INVENTORY_STATES:
        raise ValueError(f"unsupported context_inventory_status: {inventory}")

    pack = _pack_state(
        project_root,
        migrate_manifest_valid_legacy=requested != "standalone",
    )
    explicit_context_count = sum(
        len(value) if isinstance(value, list) else int(value is not None)
        for value in (request.get("context_files"), request.get("style_files"))
    )

    resolved: str | None
    route_status = "ready"
    reason: str
    onboarding_required = False
    blockers: list[str] = []

    if requested == "standalone":
        resolved = "standalone"
        reason = "explicit_standalone"
    elif inventory == "unavailable":
        resolved = "project" if requested == "project" else None
        route_status = "blocked"
        reason = "context_inventory_unavailable"
        blockers = ["context_inventory_unavailable"]
    elif requested == "project":
        resolved = "project"
        if pack["status"] == "absent":
            route_status = "onboarding_required"
            reason = "explicit_project_requires_project_pack"
            onboarding_required = True
        elif pack["status"] == "corrupt":
            route_status = "blocked"
            reason = "project_pack_corrupt"
            blockers = list(pack.get("blockers", [])) or ["project_pack_corrupt"]
        else:
            reason = "explicit_project_pack"
    elif pack["status"] == "absent":
        resolved = "standalone"
        reason = (
            "no_project_pack_with_explicit_run_context"
            if explicit_context_count
            else "no_project_pack_use_bundled_defaults"
        )
    elif pack["status"] == "corrupt":
        resolved = None
        route_status = "blocked"
        reason = "project_pack_corrupt_no_silent_fallback"
        blockers = list(pack.get("blockers", [])) or ["project_pack_corrupt"]
    else:
        resolved = "project"
        reason = "valid_project_pack_detected"

    project_ready = pack["status"] == "ready"
    business_claim_policy = infer_business_claim_policy(request)
    context_gaps = _context_gaps(request, project_ready=project_ready)
    context_gap_scope = _context_gap_scope(request, context_gaps)
    if route_status == "blocked":
        context_gap_scope = {
            "blocking_now": list(blockers),
            "blocked_steps": ["route-planning", "run-pack-initialization"],
            "can_continue_steps": [],
            "claim_restrictions": context_gap_scope.get(
                "claim_restrictions", []
            ),
        }
    resolution = {
        "schema_version": 1,
        "artifact_type": "context_resolution",
        "requested_scope": requested,
        "resolved_scope": resolved,
        "route_status": route_status,
        "resolution_reason": reason,
        "context_inventory_status": inventory,
        "project_pack_status": pack["status"],
        "project_pack_sha256": pack.get("pack_sha256"),
        "project_pack_warnings": list(pack.get("warnings", [])),
        "project_brief_status": pack.get("brief_status"),
        "explicit_context_source_count": explicit_context_count,
        "onboarding_required": onboarding_required,
        "minimal_context_gaps": context_gaps,
        "context_gap_scope": context_gap_scope,
        "business_claim_policy": business_claim_policy,
        "blockers": blockers,
        "uses_bundled_defaults": resolved == "standalone",
        "quality_pipeline_unchanged": True,
    }
    resolution["resolution_sha256"] = stable_hash(resolution)
    return resolution


def load_standalone_defaults(
    registry_root: str | Path | None = None,
) -> dict[str, Any]:
    root = (
        Path(registry_root)
        if registry_root is not None
        else default_system_root() / "registry"
    )
    return read_data(root / "standalone-defaults.yaml")


def build_standalone_context_capsule(
    request: dict[str, Any],
    context_resolution: dict[str, Any],
    source_manifest: dict[str, Any],
    registry_root: str | Path | None = None,
) -> dict[str, Any]:
    if context_resolution.get("resolved_scope") != "standalone":
        raise ValueError("standalone context requires a standalone resolution")
    if context_resolution.get("route_status") != "ready":
        raise ValueError("blocked context resolution cannot create a context capsule")
    defaults = load_standalone_defaults(registry_root)
    family = str(request.get("family", ""))
    default_intent = defaults.get("intent_by_family", {}).get(family, "informational")
    override_fields = {
        "language": request.get("language"),
        "audience": request.get("audience"),
        "intent": request.get("intent"),
        "register": request.get("register") or request.get("tone"),
        "business_context": request.get("business_context"),
        "author_context": request.get("author_context"),
        "public_projection": request.get("public_projection"),
    }
    request_overrides = {
        key: value for key, value in override_fields.items() if value not in (None, "", {}, [])
    }
    context_sources = [
        {
            "field": entry["field"],
            "source_ref": entry["source_ref"],
            "snapshot_ref": entry["snapshot_ref"],
            "sha256": entry["sha256"],
        }
        for entry in source_manifest.get("entries", [])
        if entry.get("field") in {"context_files", "style_files"}
        and entry.get("snapshot_status") == "snapshotted"
    ]
    resolved_language = str(
        request_overrides.get("language", defaults.get("default_language", "ru"))
    )
    language_profile = {
        "schema_version": 1,
        "profile_version": 1,
        "language": resolved_language,
        "approved_foreign_terms": [],
        "approved_brands": [],
        "unwanted_anglicisms": [],
        "calque_watchlist": [],
        "agent_native_review_required": True,
    }
    if resolved_language.lower().split("-")[0] == "ru":
        language_profile["typography_policy_id"] = DEFAULT_RU_POLICY_ID
        language_profile["punctuation_usage"] = default_punctuation_usage(
            resolved_language
        )
    typography_policy = resolve_typography_policy(
        language_profile,
        Path(registry_root) if registry_root is not None else None,
    )
    research_profile = resolve_material_research_profile(
        defaults.get("research", {}),
        request,
    )
    research_blockers = validate_research_profile(research_profile)
    if research_blockers:
        raise ValueError(
            "bundled standalone research defaults are invalid: "
            + ",".join(research_blockers)
        )
    applied_defaults = {
        "profile_version": defaults.get("profile_version"),
        "profile_sha256": stable_hash(defaults),
        "language": defaults.get("default_language", "ru"),
        "audience": defaults.get("default_audience", "general_informed_reader"),
        "intent": default_intent,
        "register": defaults.get("default_register", "natural_professional"),
        "style": defaults.get("style", {}),
        "humanization": defaults.get("humanization", {}),
        "language_profile": language_profile,
        "typography_policy": typography_policy,
        "research_profile": research_profile,
        "public_projection": research_profile.get("public_projection", {}),
        "business_safety": defaults.get("business_safety", {}),
        "context_precedence": defaults.get("context_precedence", []),
    }
    assumptions = []
    for field in ("language", "audience", "intent", "register"):
        if field not in request_overrides:
            assumptions.append(f"{field}_from_bundled_defaults")
    if not context_sources:
        assumptions.append("no_explicit_context_or_style_files")
    if not request_overrides.get("business_context"):
        assumptions.append("no_project_or_brand_claims_without_sources")

    capsule = {
        "schema_version": 1,
        "artifact_type": "standalone_context_capsule",
        "requested_scope": context_resolution.get("requested_scope"),
        "resolved_scope": "standalone",
        "topic": str(request.get("topic", "")).strip(),
        "family": family,
        "language": str(request_overrides.get("language", applied_defaults["language"])),
        "audience": str(request_overrides.get("audience", applied_defaults["audience"])),
        "intent": str(request_overrides.get("intent", applied_defaults["intent"])),
        "register": str(request_overrides.get("register", applied_defaults["register"])),
        "applied_defaults": applied_defaults,
        "request_overrides": request_overrides,
        "context_sources": context_sources,
        "assumptions": assumptions,
        "context_gaps": list(context_resolution.get("minimal_context_gaps", [])),
        "blocking_gaps": list(
            context_resolution.get("context_gap_scope", {}).get(
                "blocking_now", []
            )
        ),
        "context_gap_scope": context_resolution.get(
            "context_gap_scope",
            _context_gap_scope(
                request,
                list(context_resolution.get("minimal_context_gaps", [])),
            ),
        ),
        "business_claim_policy": context_resolution.get(
            "business_claim_policy",
            infer_business_claim_policy(request),
        ),
        "source_input_manifest_sha256": source_manifest.get("manifest_sha256"),
    }
    capsule["capsule_sha256"] = stable_hash(capsule)
    return capsule


def build_run_context_binding(
    context_resolution: dict[str, Any],
    source_manifest: dict[str, Any],
    *,
    context_snapshot_ref: str,
    context_snapshot_sha256: str,
    bound_at: str,
    project_pack_binding_sha256: str | None = None,
    business_generation_context_ref: str | None = None,
    business_generation_context_sha256: str | None = None,
    business_generation_content_sha256: str | None = None,
    style_policy_snapshot_ref: str | None = None,
    style_policy_snapshot_sha256: str | None = None,
    style_instruction_pack_ref: str | None = None,
    style_instruction_pack_sha256: str | None = None,
    compiled_style_sha256: str | None = None,
    knowledge_retrieval_context_ref: str | None = None,
    knowledge_retrieval_context_sha256: str | None = None,
    knowledge_index_sha256: str | None = None,
    knowledge_context_sha256: str | None = None,
) -> dict[str, Any]:
    if context_resolution.get("resolved_scope") not in {"project", "standalone"}:
        raise ValueError("a blocked context resolution cannot be bound")
    binding = {
        "schema_version": 1,
        "artifact_type": "run_context_binding",
        "requested_scope": context_resolution.get("requested_scope"),
        "resolved_scope": context_resolution.get("resolved_scope"),
        "resolution_reason": context_resolution.get("resolution_reason"),
        "context_resolution_sha256": context_resolution.get("resolution_sha256"),
        "source_input_manifest_sha256": source_manifest.get("manifest_sha256"),
        "project_pack_binding_sha256": project_pack_binding_sha256,
        "context_snapshot_ref": context_snapshot_ref,
        "context_snapshot_sha256": context_snapshot_sha256,
        "bound_at": bound_at,
    }
    style_values = {
        "style_policy_snapshot_ref": style_policy_snapshot_ref,
        "style_policy_snapshot_sha256": style_policy_snapshot_sha256,
        "style_instruction_pack_ref": style_instruction_pack_ref,
        "style_instruction_pack_sha256": style_instruction_pack_sha256,
        "compiled_style_sha256": compiled_style_sha256,
    }
    supplied_style_values = {
        key: value for key, value in style_values.items() if value is not None
    }
    if supplied_style_values and len(supplied_style_values) != len(style_values):
        raise ValueError("style context binding fields must be supplied together")
    binding.update(supplied_style_values)
    business_values = {
        "business_generation_context_ref": business_generation_context_ref,
        "business_generation_context_sha256": business_generation_context_sha256,
        "business_generation_content_sha256": business_generation_content_sha256,
    }
    supplied_business_values = {
        key: value for key, value in business_values.items() if value is not None
    }
    if supplied_business_values and len(supplied_business_values) != len(
        business_values
    ):
        raise ValueError("business generation context fields must be supplied together")
    if (
        context_resolution.get("resolved_scope") == "standalone"
        and supplied_business_values
    ):
        raise ValueError("business generation context is forbidden for standalone scope")
    binding.update(supplied_business_values)
    knowledge_values = {
        "knowledge_retrieval_context_ref": knowledge_retrieval_context_ref,
        "knowledge_retrieval_context_sha256": knowledge_retrieval_context_sha256,
        "knowledge_index_sha256": knowledge_index_sha256,
        "knowledge_context_sha256": knowledge_context_sha256,
    }
    supplied_knowledge_values = {
        key: value for key, value in knowledge_values.items() if value is not None
    }
    if supplied_knowledge_values and len(supplied_knowledge_values) != len(
        knowledge_values
    ):
        raise ValueError("knowledge context binding fields must be supplied together")
    if (
        context_resolution.get("resolved_scope") == "standalone"
        and supplied_knowledge_values
    ):
        raise ValueError("knowledge context is forbidden for standalone scope")
    binding.update(supplied_knowledge_values)
    binding["binding_sha256"] = stable_hash(binding)
    return binding

from __future__ import annotations

from copy import deepcopy
import re
from typing import Any
from urllib.parse import urlparse

from .utils import stable_hash


RESEARCH_LANES = {"general_web", "official_or_primary"}
KNOWLEDGE_INTENT_CATEGORIES = {
    "company_experience",
    "product_knowledge",
    "instructions",
}
SOURCE_SELECTION_PRIORITY = [
    "claim_relevance",
    "evidence_strength",
    "independence",
    "freshness",
    "source_class",
]
PUBLIC_CITATION_FORMATS = {
    "none",
    "inline_markdown",
    "numbered_footnotes",
    "section_source_list",
    "end_source_list",
}
RESEARCH_SOURCE_SELECTION_MODES = {"prefer", "require_when_directly_related"}
RESEARCH_MISSING_EVIDENCE_POLICIES = {
    "omit",
    "qualify",
    "block",
    "disclose_limitations",
}
POLICY_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{2,63}$")
URL_RE = re.compile(r"https?://[^\s)\]>]+", re.IGNORECASE)
MARKDOWN_LINK_RE = re.compile(r"\[[^\]]+\]\(https?://[^)]+\)", re.IGNORECASE)
SITE_FILTER_RE = re.compile(
    r"(?:^|\s)-?site\s*:\s*(?:https?://)?(?:www\.)?"
    r"([a-z0-9.-]+\.[a-z]{2,})(?=$|[\s/])",
    re.IGNORECASE,
)
RATING_REQUIRED_CLAIM_TYPES = {"availability", "capability", "pricing"}
SEARCH_RESULT_HOSTS = {
    "bing.com",
    "duckduckgo.com",
    "google.com",
    "search.yahoo.com",
    "yandex.com",
    "yandex.ru",
}
GENERIC_CANDIDATE_DOMAIN_TOKENS = {
    "ai",
    "app",
    "brand",
    "candidate",
    "geo",
    "hq",
    "platform",
    "search",
    "tool",
    "toolkit",
    "visibility",
}


def _normalized_host(value: Any) -> str:
    text = str(value or "").strip().casefold()
    if not text:
        return ""
    parsed = urlparse(text if "://" in text else f"//{text}")
    host = (parsed.hostname or "").strip(".").casefold()
    return host[4:] if host.startswith("www.") else host


def _host_matches_domain(host: str, domain: str) -> bool:
    normalized_host = _normalized_host(host)
    normalized_domain = _normalized_host(domain)
    return bool(
        normalized_host
        and normalized_domain
        and (
            normalized_host == normalized_domain
            or normalized_host.endswith(f".{normalized_domain}")
        )
    )


def _candidate_domain_tokens(candidate_id: str, name: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", f"{candidate_id} {name}".casefold())
        if len(token) >= 3 and token not in GENERIC_CANDIDATE_DOMAIN_TOKENS
    }


def _query_site_domains(value: Any) -> set[str]:
    return {
        domain
        for match in SITE_FILTER_RE.finditer(str(value or ""))
        if (domain := _normalized_host(match.group(1)))
    }


def default_project_research_policy() -> dict[str, Any]:
    """Return the non-weakenable envelope for project research preferences."""

    return {
        "evidence_rules": [],
        "knowledge_search": {
            "query_strategy": "semantic_information_need",
            "exact_keyword_only": False,
            "topical_similarity_only": False,
            "information_needs": [],
            "gap_policy": "preserve_unknown",
        },
    }


def default_research_profile() -> dict[str, Any]:
    """Return the safe relevance-first profile used by new Project Packs."""

    return {
        "schema_version": 1,
        "profile_version": 1,
        "status": "default",
        "discovery": {
            "strategy": "dual_lane_relevance_first",
            "general_web": {
                "required": True,
                "domain_pinning": "forbidden",
            },
            "official_or_primary": {
                "required": True,
                "domain_pinning": "direct_relevance_only",
                "direct_relation_required": True,
            },
            "source_selection_priority": list(SOURCE_SELECTION_PRIORITY),
            "official_source_default_priority": False,
            "platform_vendor_default": False,
        },
        "project_preferences": {
            "preferred_domains": [],
            "excluded_domains": [],
            "required_domains_by_claim_type": {},
            "max_age_days": None,
            "search_languages": [],
            "search_regions": [],
            "research_policy": default_project_research_policy(),
        },
        "public_projection": {
            "enabled": False,
            "format": "none",
            "selection_status": "default",
            "scope": "material_claims_only",
        },
        "pdf_sources": {"mode": "ask", "selection_status": "default"},
        "evidence": {
            "internal_ledger": "required",
            "fact_checking": "required",
            "contradiction_check": "required",
        },
    }


def resolve_material_research_profile(
    profile: Any,
    request: Any,
) -> dict[str, Any]:
    """Apply an explicit run-local public-projection choice to a base profile."""

    if not isinstance(profile, dict):
        raise ValueError("material_research_profile_object_required")
    resolved = deepcopy(profile)
    base_blockers = validate_research_profile(resolved)
    if base_blockers:
        raise ValueError(
            "material_research_profile_base_invalid:" + ",".join(base_blockers)
        )
    if not isinstance(request, dict):
        raise ValueError("material_request_object_required")
    if "public_projection" not in request:
        return resolved

    projection = request.get("public_projection")
    if not isinstance(projection, dict):
        raise ValueError("material_public_projection_object_required")
    allowed_fields = {
        "enabled",
        "format",
        "selection_status",
        "scope",
        "presentation_rules",
    }
    unknown_fields = sorted(set(projection) - allowed_fields)
    if unknown_fields:
        raise ValueError(
            "material_public_projection_unknown_fields:" + ",".join(unknown_fields)
        )
    enabled = projection.get("enabled")
    if enabled is True:
        required_fields = {"enabled", "format", "selection_status", "scope"}
        missing_fields = sorted(required_fields - set(projection))
        if missing_fields:
            raise ValueError(
                "material_public_projection_fields_required:"
                + ",".join(missing_fields)
            )
        if projection.get("selection_status") != "explicit_user_choice":
            raise ValueError("material_public_projection_explicit_choice_required")
    elif enabled not in {False, None}:
        raise ValueError("material_public_projection_enabled_boolean_required")

    default_projection = deepcopy(resolved["public_projection"])
    default_projection.update(deepcopy(projection))
    if default_projection.get("enabled") is not True:
        default_projection.update({
            "enabled": False,
            "format": "none",
            "selection_status": projection.get("selection_status", "default"),
            "scope": projection.get("scope", "material_claims_only"),
        })
    resolved["public_projection"] = default_projection
    blockers = validate_research_profile(resolved)
    if blockers:
        raise ValueError("material_public_projection_invalid:" + ",".join(blockers))
    return resolved


def validate_research_profile(profile: Any) -> list[str]:
    blockers: list[str] = []
    if not isinstance(profile, dict):
        return ["research_profile_object_required"]
    if profile.get("schema_version") != 1:
        blockers.append("research_profile_schema_version_invalid")
    version = profile.get("profile_version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        blockers.append("research_profile_version_invalid")
    if profile.get("status") not in {"default", "configured", "trained"}:
        blockers.append("research_profile_status_invalid")
    pdf = profile.get("pdf_sources", {"mode": "ask", "selection_status": "default"})
    if not isinstance(pdf, dict) or set(pdf) != {"mode", "selection_status"} or (
        pdf.get("mode") not in {"ask", "allow", "skip"}
        or pdf.get("selection_status") not in {"default", "explicit_user_choice", "project_approved"}
        or (pdf.get("selection_status") == "default" and pdf.get("mode") != "ask")
    ):
        blockers.append("research_pdf_sources_choice_invalid")

    discovery = profile.get("discovery")
    if not isinstance(discovery, dict):
        discovery = {}
        blockers.append("research_discovery_policy_required")
    general = discovery.get("general_web")
    official = discovery.get("official_or_primary")
    if not isinstance(general, dict) or not (
        general.get("required") is True
        and general.get("domain_pinning") == "forbidden"
    ):
        blockers.append("research_general_web_lane_policy_invalid")
    if not isinstance(official, dict) or not (
        official.get("required") is True
        and official.get("domain_pinning") == "direct_relevance_only"
        and official.get("direct_relation_required") is True
    ):
        blockers.append("research_official_lane_policy_invalid")
    if discovery.get("strategy") != "dual_lane_relevance_first":
        blockers.append("research_discovery_strategy_invalid")
    if discovery.get("source_selection_priority") != SOURCE_SELECTION_PRIORITY:
        blockers.append("research_source_selection_priority_invalid")
    if discovery.get("official_source_default_priority") is not False:
        blockers.append("research_official_source_bias_forbidden")
    if discovery.get("platform_vendor_default") is not False:
        blockers.append("research_platform_vendor_default_forbidden")

    preferences = profile.get("project_preferences")
    if not isinstance(preferences, dict):
        blockers.append("research_project_preferences_required")
    else:
        for field in ("preferred_domains", "excluded_domains", "search_languages", "search_regions"):
            value = preferences.get(field)
            if not isinstance(value, list) or not all(
                isinstance(item, str) and item.strip() for item in value
            ):
                blockers.append(f"research_project_preference_invalid:{field}")
        domain_rules = preferences.get("required_domains_by_claim_type")
        if not isinstance(domain_rules, dict) or not all(
            isinstance(domains, list)
            and domains
            and all(isinstance(domain, str) and domain.strip() for domain in domains)
            for domains in domain_rules.values()
        ):
            blockers.append("research_required_domains_by_claim_type_invalid")
        max_age_days = preferences.get("max_age_days")
        if (
            max_age_days is not None
            and (
                isinstance(max_age_days, bool)
                or not isinstance(max_age_days, int)
                or max_age_days < 1
            )
        ):
            blockers.append("research_max_age_days_invalid")
        preferred = {
            str(domain).casefold() for domain in preferences.get("preferred_domains", [])
        }
        excluded = {
            str(domain).casefold() for domain in preferences.get("excluded_domains", [])
        }
        if preferred & excluded:
            blockers.append("research_domain_preference_conflict")

        research_policy = preferences.get("research_policy")
        if not isinstance(research_policy, dict):
            blockers.append("research_project_policy_required")
        else:
            expected_policy_fields = {"evidence_rules", "knowledge_search"}
            if set(research_policy) != expected_policy_fields:
                blockers.append("research_project_policy_fields_invalid")
            evidence_rules = research_policy.get("evidence_rules")
            if not isinstance(evidence_rules, list) or len(evidence_rules) > 30:
                evidence_rules = []
                blockers.append("research_project_evidence_rules_invalid")
            seen_rule_ids: set[str] = set()
            expected_rule_fields = {
                "rule_id",
                "claim_types",
                "preferred_source_classes",
                "source_selection_mode",
                "required_context_fields",
                "missing_evidence_policy",
                "rationale",
            }
            for position, rule in enumerate(evidence_rules):
                if not isinstance(rule, dict):
                    blockers.append(
                        f"research_project_evidence_rule_invalid:{position}"
                    )
                    continue
                rule_id = rule.get("rule_id")
                if not isinstance(rule_id, str) or not POLICY_ID_RE.fullmatch(rule_id):
                    blockers.append(
                        f"research_project_evidence_rule_id_invalid:{position}"
                    )
                    continue
                if rule_id in seen_rule_ids:
                    blockers.append(
                        f"research_project_evidence_rule_duplicate:{rule_id}"
                    )
                seen_rule_ids.add(rule_id)
                if set(rule) != expected_rule_fields:
                    blockers.append(
                        f"research_project_evidence_rule_fields_invalid:{rule_id}"
                    )
                for field, allow_empty in (
                    ("claim_types", False),
                    ("preferred_source_classes", False),
                    ("required_context_fields", True),
                ):
                    value = rule.get(field)
                    if (
                        not isinstance(value, list)
                        or (not allow_empty and not value)
                        or len(value) > 20
                        or any(
                            not isinstance(item, str)
                            or not POLICY_ID_RE.fullmatch(item)
                            for item in value
                        )
                        or len(value) != len(set(value))
                    ):
                        blockers.append(
                            f"research_project_evidence_rule_{field}_invalid:"
                            f"{rule_id}"
                        )
                if rule.get("source_selection_mode") not in (
                    RESEARCH_SOURCE_SELECTION_MODES
                ):
                    blockers.append(
                        "research_project_evidence_source_selection_invalid:"
                        f"{rule_id}"
                    )
                if rule.get("missing_evidence_policy") not in (
                    RESEARCH_MISSING_EVIDENCE_POLICIES
                ):
                    blockers.append(
                        "research_project_missing_evidence_policy_invalid:"
                        f"{rule_id}"
                    )
                rationale = rule.get("rationale")
                if (
                    not isinstance(rationale, str)
                    or not rationale.strip()
                    or len(rationale) > 1000
                ):
                    blockers.append(
                        f"research_project_evidence_rationale_invalid:{rule_id}"
                    )

            knowledge = research_policy.get("knowledge_search")
            expected_knowledge_fields = {
                "query_strategy",
                "exact_keyword_only",
                "topical_similarity_only",
                "information_needs",
                "gap_policy",
            }
            if not isinstance(knowledge, dict):
                blockers.append("research_project_knowledge_policy_required")
            else:
                if set(knowledge) != expected_knowledge_fields:
                    blockers.append("research_project_knowledge_policy_fields_invalid")
                if knowledge.get("query_strategy") != "semantic_information_need":
                    blockers.append("research_project_knowledge_strategy_invalid")
                if knowledge.get("exact_keyword_only") is not False:
                    blockers.append("research_project_knowledge_exact_match_forbidden")
                if knowledge.get("topical_similarity_only") is not False:
                    blockers.append(
                        "research_project_knowledge_topical_similarity_forbidden"
                    )
                information_needs = knowledge.get("information_needs")
                if (
                    not isinstance(information_needs, list)
                    or len(information_needs) > 30
                    or any(
                        not isinstance(item, str)
                        or not POLICY_ID_RE.fullmatch(item)
                        for item in information_needs
                    )
                    or len(information_needs) != len(set(information_needs))
                ):
                    blockers.append(
                        "research_project_knowledge_information_needs_invalid"
                    )
                if knowledge.get("gap_policy") != "preserve_unknown":
                    blockers.append("research_project_knowledge_gap_policy_invalid")

    projection = profile.get("public_projection")
    if not isinstance(projection, dict):
        projection = {}
        blockers.append("research_public_projection_required")
    enabled = projection.get("enabled")
    format_name = projection.get("format")
    if not isinstance(enabled, bool):
        blockers.append("research_public_projection_enabled_invalid")
    if format_name not in PUBLIC_CITATION_FORMATS:
        blockers.append("research_public_projection_format_invalid")
    if enabled is False and format_name != "none":
        blockers.append("research_hidden_projection_requires_none_format")
    if enabled is True and format_name == "none":
        blockers.append("research_visible_projection_requires_format")
    if projection.get("selection_status") not in {
        "default",
        "explicit_user_choice",
        "project_approved",
    }:
        blockers.append("research_public_projection_selection_status_invalid")
    if projection.get("scope") != "material_claims_only":
        blockers.append("research_public_projection_scope_invalid")
    presentation_rules = projection.get("presentation_rules")
    if presentation_rules is not None and (
        not isinstance(presentation_rules, list)
        or not presentation_rules
        or not all(isinstance(rule, str) and rule.strip() for rule in presentation_rules)
        or len(presentation_rules) != len(set(presentation_rules))
    ):
        blockers.append("research_public_projection_presentation_rules_invalid")

    evidence = profile.get("evidence")
    if not isinstance(evidence, dict) or not (
        evidence.get("internal_ledger") == "required"
        and evidence.get("fact_checking") == "required"
        and evidence.get("contradiction_check") == "required"
    ):
        blockers.append("research_evidence_hard_gates_invalid")
    return sorted(set(blockers))


def _validate_single_unit_web_plan(
    plan: Any,
    research_profile: dict[str, Any],
) -> dict[str, Any]:
    """Validate two-lane discovery without judging the generated query wording."""

    blockers = validate_research_profile(research_profile)
    if not isinstance(plan, dict):
        return {
            "schema_version": 1,
            "status": "fail",
            "blockers": sorted(set(blockers + ["research_query_plan_object_required"])),
        }
    if plan.get("schema_version") != 1:
        blockers.append("research_query_plan_schema_version_invalid")
    if plan.get("artifact_type") != "research_query_plan":
        blockers.append("research_query_plan_artifact_type_invalid")
    if not isinstance(plan.get("topic"), str) or not plan["topic"].strip():
        blockers.append("research_query_plan_topic_required")
    if plan.get("context_scope") not in {"project", "standalone"}:
        blockers.append("research_query_plan_context_scope_invalid")
    if plan.get("research_profile_sha256") != stable_hash(research_profile):
        blockers.append("research_query_plan_profile_hash_mismatch")
    if plan.get("source_selection_priority") != SOURCE_SELECTION_PRIORITY:
        blockers.append("research_query_plan_selection_priority_invalid")

    lanes = plan.get("lanes")
    if not isinstance(lanes, list):
        lanes = []
        blockers.append("research_query_plan_lanes_required")
    elif len(lanes) != 2:
        blockers.append("research_query_plan_requires_exactly_two_lanes")
    by_id: dict[str, dict[str, Any]] = {}
    query_site_domains: dict[str, set[str]] = {}
    for index, lane in enumerate(lanes):
        if not isinstance(lane, dict):
            blockers.append(f"research_query_lane_invalid:{index}")
            continue
        lane_id = lane.get("lane_id")
        if lane_id not in RESEARCH_LANES:
            blockers.append(f"research_query_lane_id_invalid:{index}")
            continue
        if lane_id in by_id:
            blockers.append(f"research_query_lane_duplicate:{lane_id}")
        by_id[str(lane_id)] = lane
        query_site_domains[str(lane_id)] = _query_site_domains(lane.get("query"))
        if lane.get("status") != "executed":
            blockers.append(f"research_query_lane_not_executed:{lane_id}")
        if not isinstance(lane.get("query"), str) or not lane["query"].strip():
            blockers.append(f"research_query_lane_query_required:{lane_id}")
        if not isinstance(lane.get("rationale"), str) or not lane["rationale"].strip():
            blockers.append(f"research_query_lane_rationale_required:{lane_id}")
        source_ids = lane.get("source_ids")
        if (
            not isinstance(source_ids, list)
            or not source_ids
            or any(
                not isinstance(source_id, str) or not source_id.strip()
                for source_id in source_ids
            )
            or len(source_ids) != len(set(source_ids))
        ):
            blockers.append(f"research_query_lane_source_ids_required:{lane_id}")
        filters = lane.get("domain_filters")
        if not isinstance(filters, list) or not all(
            isinstance(domain, str) and domain.strip() for domain in filters
        ):
            blockers.append(f"research_query_lane_domain_filters_invalid:{lane_id}")

    if set(by_id) != RESEARCH_LANES:
        blockers.append("research_query_plan_requires_both_lanes")
    general = by_id.get("general_web", {})
    if general.get("domain_filters") not in ([], None):
        blockers.append("research_general_web_lane_must_be_unpinned")
    for domain in sorted(query_site_domains.get("general_web", set())):
        blockers.append(f"research_general_web_site_filter_forbidden:{domain}")
    official = by_id.get("official_or_primary", {})
    justifications = official.get("domain_justifications", [])
    if not isinstance(justifications, list):
        justifications = []
        blockers.append("research_official_domain_justifications_invalid")
    justification_by_domain: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(justifications):
        if not isinstance(row, dict):
            blockers.append(f"research_official_domain_justification_invalid:{index}")
            continue
        domain = str(row.get("domain", "")).strip()
        if not domain:
            blockers.append(f"research_official_domain_required:{index}")
            continue
        domain_key = _normalized_host(domain) or domain.casefold()
        if domain_key in justification_by_domain:
            blockers.append(f"research_official_domain_justification_duplicate:{domain}")
        justification_by_domain[domain_key] = row
        if row.get("direct_relation") is not True:
            blockers.append(f"research_official_domain_not_directly_related:{domain}")
        if not isinstance(row.get("reason"), str) or not row["reason"].strip():
            blockers.append(f"research_official_domain_reason_required:{domain}")
        claims = row.get("claim_ids")
        if not isinstance(claims, list) or not claims:
            blockers.append(f"research_official_domain_claims_required:{domain}")
    declared_official_domains = {
        normalized
        for domain in official.get("domain_filters", []) or []
        if (normalized := _normalized_host(domain))
    }
    inline_official_domains = query_site_domains.get(
        "official_or_primary", set()
    )
    for domain in sorted(inline_official_domains - declared_official_domains):
        blockers.append(
            f"research_official_query_site_filter_undeclared:{domain}"
        )
    effective_official_domains = (
        declared_official_domains | inline_official_domains
    )
    for domain in sorted(effective_official_domains):
        if domain not in justification_by_domain:
            blockers.append(f"research_official_domain_unjustified:{domain}")
    extra_justifications = sorted(
        set(justification_by_domain)
        - effective_official_domains
    )
    for domain in extra_justifications:
        blockers.append(f"research_official_domain_justification_unused:{domain}")

    projection = plan.get("public_projection")
    if projection is not None:
        expected_projection = research_profile.get("public_projection", {})
        if not isinstance(projection, dict) or any(
            projection.get(field) != expected_projection.get(field)
            for field in ("enabled", "format")
        ):
            blockers.append("research_query_plan_public_projection_mismatch")

    claimed_hash = plan.get("plan_sha256")
    unhashed = {key: value for key, value in plan.items() if key != "plan_sha256"}
    if not isinstance(claimed_hash, str) or claimed_hash != stable_hash(unhashed):
        blockers.append("research_query_plan_hash_mismatch")
    return {
        "schema_version": 1,
        "status": "pass" if not blockers else "fail",
        "lane_count": len(by_id),
        "blockers": sorted(set(blockers)),
    }


def validate_research_query_plan(
    plan: Any,
    research_profile: dict[str, Any],
) -> dict[str, Any]:
    """Require two web searches and one eligible KB search per research unit."""

    blockers = validate_research_profile(research_profile)
    if not isinstance(plan, dict):
        return {
            "schema_version": 1,
            "status": "fail",
            "blockers": sorted(set(blockers + ["research_query_plan_object_required"])),
        }
    if plan.get("schema_version") != 2:
        blockers.append("research_query_plan_schema_version_invalid")
    if plan.get("artifact_type") != "research_query_plan":
        blockers.append("research_query_plan_artifact_type_invalid")
    if not isinstance(plan.get("topic"), str) or not plan.get("topic", "").strip():
        blockers.append("research_query_plan_topic_required")
    context_scope = plan.get("context_scope")
    if context_scope not in {"project", "standalone"}:
        blockers.append("research_query_plan_context_scope_invalid")
    if plan.get("research_profile_sha256") != stable_hash(research_profile):
        blockers.append("research_query_plan_profile_hash_mismatch")
    semantic_hash = plan.get("semantic_strategy_sha256")
    if not isinstance(semantic_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", semantic_hash):
        blockers.append("research_query_plan_semantic_strategy_hash_required")
    if plan.get("source_selection_priority") != SOURCE_SELECTION_PRIORITY:
        blockers.append("research_query_plan_selection_priority_invalid")

    assessment = plan.get("knowledge_assessment")
    if not isinstance(assessment, dict):
        assessment = {}
        blockers.append("research_knowledge_assessment_required")
    knowledge_status = assessment.get("status")
    allowed_statuses = (
        {"available", "missing", "insufficient"}
        if context_scope == "project"
        else {"not_applicable"}
    )
    if knowledge_status not in allowed_statuses:
        blockers.append("research_knowledge_assessment_status_invalid")
    if not isinstance(assessment.get("rationale"), str) or not assessment.get("rationale", "").strip():
        blockers.append("research_knowledge_assessment_rationale_required")
    entry_count = assessment.get("entry_count")
    if isinstance(entry_count, bool) or not isinstance(entry_count, int) or entry_count < 0:
        blockers.append("research_knowledge_assessment_entry_count_invalid")
    if knowledge_status == "available" and entry_count == 0:
        blockers.append("research_knowledge_available_requires_entries")

    units = plan.get("research_units")
    if not isinstance(units, list) or not units:
        units = []
        blockers.append("research_query_plan_units_required")
    unit_ids: set[str] = set()
    web_search_count = 0
    knowledge_search_count = 0
    for position, unit in enumerate(units):
        if not isinstance(unit, dict):
            blockers.append(f"research_unit_invalid:{position}")
            continue
        unit_id = str(unit.get("unit_id", "")).strip()
        if not unit_id:
            blockers.append(f"research_unit_id_required:{position}")
            continue
        if unit_id in unit_ids:
            blockers.append(f"research_unit_duplicate:{unit_id}")
        unit_ids.add(unit_id)
        for field in ("block_title", "research_question"):
            if not isinstance(unit.get(field), str) or not unit.get(field, "").strip():
                blockers.append(f"research_unit_{field}_required:{unit_id}")

        web_plan = {
            "schema_version": 1,
            "artifact_type": "research_query_plan",
            "topic": unit.get("research_question") or unit.get("block_title"),
            "context_scope": context_scope,
            "research_profile_sha256": stable_hash(research_profile),
            "source_selection_priority": list(SOURCE_SELECTION_PRIORITY),
            "public_projection": plan.get("public_projection"),
            "lanes": unit.get("web_lanes"),
        }
        web_plan["plan_sha256"] = stable_hash(web_plan)
        web_validation = _validate_single_unit_web_plan(web_plan, research_profile)
        blockers.extend(
            f"research_unit:{unit_id}:{item}"
            for item in web_validation.get("blockers", [])
        )
        if web_validation.get("status") == "pass":
            web_search_count += 2

        knowledge_lane = unit.get("knowledge_lane")
        if not isinstance(knowledge_lane, dict):
            knowledge_lane = {}
            blockers.append(f"research_knowledge_lane_required:{unit_id}")
        if knowledge_status == "available":
            if knowledge_lane.get("status") != "executed":
                blockers.append(f"research_knowledge_lane_not_executed:{unit_id}")
            else:
                knowledge_search_count += 1
            for field in ("query", "rationale"):
                if not isinstance(knowledge_lane.get(field), str) or not knowledge_lane.get(field, "").strip():
                    blockers.append(f"research_knowledge_{field}_required:{unit_id}")
            if knowledge_lane.get("query_strategy") != "semantic_information_need":
                blockers.append(f"research_knowledge_query_strategy_invalid:{unit_id}")
            if knowledge_lane.get("exact_keyword_only") is not False:
                blockers.append(f"research_knowledge_exact_keyword_only_forbidden:{unit_id}")
            categories = knowledge_lane.get("intent_categories")
            if (
                not isinstance(categories, list)
                or not categories
                or not set(categories) <= KNOWLEDGE_INTENT_CATEGORIES
            ):
                blockers.append(f"research_knowledge_intent_categories_invalid:{unit_id}")
            result_ids = knowledge_lane.get("result_chunk_ids")
            if not isinstance(result_ids, list) or any(
                not isinstance(chunk_id, str) or not chunk_id.strip()
                for chunk_id in result_ids
            ):
                blockers.append(f"research_knowledge_result_chunk_ids_invalid:{unit_id}")
        else:
            expected_status = "not_applicable" if context_scope == "standalone" else "skipped"
            expected_reason = {
                "missing": "knowledge_base_missing",
                "insufficient": "knowledge_base_insufficient",
                "not_applicable": "standalone_scope",
            }.get(knowledge_status)
            if knowledge_lane.get("status") != expected_status:
                blockers.append(f"research_knowledge_lane_skip_status_invalid:{unit_id}")
            if knowledge_lane.get("skip_reason") != expected_reason:
                blockers.append(f"research_knowledge_lane_skip_reason_invalid:{unit_id}")

    expected_counts = {
        "research_units": len(unit_ids),
        "web_searches_executed": web_search_count,
        "knowledge_searches_executed": knowledge_search_count,
    }
    if plan.get("coverage_counts") != expected_counts:
        blockers.append("research_query_plan_coverage_counts_mismatch")
    if web_search_count != len(unit_ids) * 2:
        blockers.append("research_web_search_coverage_incomplete")
    if knowledge_search_count != (len(unit_ids) if knowledge_status == "available" else 0):
        blockers.append("research_knowledge_search_coverage_incomplete")

    projection = plan.get("public_projection")
    expected_projection = research_profile.get("public_projection", {})
    if not isinstance(projection, dict) or any(
        projection.get(field) != expected_projection.get(field)
        for field in ("enabled", "format")
    ):
        blockers.append("research_query_plan_public_projection_mismatch")
    claimed_hash = plan.get("plan_sha256")
    unhashed = {key: value for key, value in plan.items() if key != "plan_sha256"}
    if claimed_hash != stable_hash(unhashed):
        blockers.append("research_query_plan_hash_mismatch")
    return {
        "schema_version": 1,
        "status": "pass" if not blockers else "fail",
        "research_unit_count": len(unit_ids),
        "web_search_count": web_search_count,
        "knowledge_search_count": knowledge_search_count,
        "blockers": sorted(set(blockers)),
    }


def seal_research_evidence_bundle(
    value: Any,
    research_profile: dict[str, Any],
    *,
    semantic_strategy_sha256: str,
    business_context_sha256: str,
    context_scope: str,
    context_binding_sha256: str | None = None,
    expected_rating_candidate_count: int | None = None,
) -> dict[str, Any]:
    """Bind model-authored research to trusted runtime context and hashes.

    The model still owns research questions, executed-query evidence, sources,
    claims, contradictions and the writer handoff. The runtime owns policy and
    lineage fields that should never be guessed or filled with placeholders.
    """

    if not isinstance(value, dict):
        raise ValueError("research_evidence_bundle_object_required")
    sealed = deepcopy(value)
    source_ledger = sealed.get("source_ledger")
    if isinstance(source_ledger, list):
        canonical_by_url: dict[str, str] = {}
        duplicate_ids: dict[str, str] = {}
        normalized_sources: list[Any] = []
        for row in source_ledger:
            if not isinstance(row, dict):
                normalized_sources.append(row)
                continue
            source_id = str(row.get("source_id", "")).strip()
            raw_url = str(row.get("url", "")).strip()
            parsed = urlparse(raw_url)
            canonical_url = (
                f"{parsed.scheme.casefold()}://{parsed.netloc.casefold()}"
                f"{parsed.path.rstrip('/') or '/'}"
                f"?{parsed.query}" if parsed.query else
                f"{parsed.scheme.casefold()}://{parsed.netloc.casefold()}"
                f"{parsed.path.rstrip('/') or '/'}"
            )
            existing_id = canonical_by_url.get(canonical_url) if raw_url else None
            if existing_id and source_id:
                duplicate_ids[source_id] = existing_id
                continue
            if raw_url and source_id:
                canonical_by_url[canonical_url] = source_id
            normalized_sources.append(row)

        def rewrite_source_refs(node: Any) -> Any:
            if isinstance(node, dict):
                result: dict[str, Any] = {}
                for key, nested in node.items():
                    if key == "source_id" and isinstance(nested, str):
                        result[key] = duplicate_ids.get(nested, nested)
                    elif key.endswith("source_ids") and isinstance(nested, list):
                        values = [
                            duplicate_ids.get(value, value)
                            if isinstance(value, str)
                            else value
                            for value in nested
                        ]
                        result[key] = list(dict.fromkeys(values))
                    else:
                        result[key] = rewrite_source_refs(nested)
                return result
            if isinstance(node, list):
                return [rewrite_source_refs(item) for item in node]
            return node

        if duplicate_ids:
            sealed = rewrite_source_refs(sealed)
            sealed["source_ledger"] = normalized_sources
    plan = sealed.get("research_query_plan")
    if not isinstance(plan, dict):
        raise ValueError("research_query_plan_object_required")
    handoff = sealed.get("writer_research_handoff")
    if not isinstance(handoff, dict):
        raise ValueError("writer_research_handoff_required")
    if context_scope not in {"standalone", "project"}:
        raise ValueError("research_context_scope_invalid")

    plan["context_scope"] = context_scope
    plan["semantic_strategy_sha256"] = semantic_strategy_sha256
    plan["research_profile_sha256"] = stable_hash(research_profile)
    plan["source_selection_priority"] = list(SOURCE_SELECTION_PRIORITY)
    projection = research_profile.get("public_projection", {})
    plan["public_projection"] = {
        "enabled": projection.get("enabled"),
        "format": projection.get("format"),
    }
    if projection.get("presentation_rules"):
        plan["public_projection"]["presentation_rules"] = deepcopy(
            projection["presentation_rules"]
        )
    if context_binding_sha256:
        plan["context_binding_sha256"] = context_binding_sha256

    units = plan.get("research_units")
    unit_rows = units if isinstance(units, list) else []
    web_search_count = 0
    knowledge_search_count = 0
    knowledge_status = (
        plan.get("knowledge_assessment", {}).get("status")
        if isinstance(plan.get("knowledge_assessment"), dict)
        else None
    )
    for unit in unit_rows:
        if not isinstance(unit, dict):
            continue
        web_plan = {
            "schema_version": 1,
            "artifact_type": "research_query_plan",
            "topic": unit.get("research_question") or unit.get("block_title"),
            "context_scope": context_scope,
            "research_profile_sha256": stable_hash(research_profile),
            "source_selection_priority": list(SOURCE_SELECTION_PRIORITY),
            "public_projection": plan["public_projection"],
            "lanes": unit.get("web_lanes"),
        }
        web_plan["plan_sha256"] = stable_hash(web_plan)
        if _validate_single_unit_web_plan(web_plan, research_profile)["status"] == "pass":
            web_search_count += 2
        knowledge_lane = unit.get("knowledge_lane")
        if (
            knowledge_status == "available"
            and isinstance(knowledge_lane, dict)
            and knowledge_lane.get("status") == "executed"
        ):
            knowledge_search_count += 1
    plan["coverage_counts"] = {
        "research_units": len({
            str(unit.get("unit_id"))
            for unit in unit_rows
            if isinstance(unit, dict) and str(unit.get("unit_id", "")).strip()
        }),
        "web_searches_executed": web_search_count,
        "knowledge_searches_executed": knowledge_search_count,
    }
    plan.pop("plan_sha256", None)
    plan["plan_sha256"] = stable_hash(plan)

    handoff_blocks = handoff.get("blocks")
    handoff_block_rows = handoff_blocks if isinstance(handoff_blocks, list) else []
    block_by_id = {
        str(row.get("unit_id", "")): row
        for row in handoff_block_rows
        if isinstance(row, dict)
        and str(row.get("unit_id", "")).strip()
    }
    for unit in unit_rows:
        if not isinstance(unit, dict):
            continue
        block = block_by_id.get(str(unit.get("unit_id", "")))
        if not isinstance(block, dict):
            continue
        web_source_ids: list[str] = []
        for lane in unit.get("web_lanes", []):
            if not isinstance(lane, dict):
                continue
            for source_id in lane.get("source_ids", []):
                if isinstance(source_id, str) and source_id not in web_source_ids:
                    web_source_ids.append(source_id)
        block["web_source_ids"] = web_source_ids
        knowledge_lane = unit.get("knowledge_lane", {})
        block["knowledge_chunk_ids"] = (
            list(knowledge_lane.get("result_chunk_ids", []))
            if isinstance(knowledge_lane, dict)
            and knowledge_lane.get("status") == "executed"
            else []
        )

    handoff["semantic_strategy_sha256"] = semantic_strategy_sha256
    handoff["business_context_sha256"] = business_context_sha256
    handoff["research_plan_sha256"] = plan["plan_sha256"]
    handoff.pop("handoff_sha256", None)
    handoff["handoff_sha256"] = stable_hash(handoff)
    sealed["writer_research_handoff"] = handoff
    rating_research = sealed.get("rating_research")
    if isinstance(rating_research, dict):
        if expected_rating_candidate_count is not None:
            rating_research["requested_candidate_count"] = (
                expected_rating_candidate_count
            )
        rating_research.pop("rating_research_sha256", None)
        rating_research["rating_research_sha256"] = stable_hash(
            rating_research
        )
    sealed.pop("bundle_sha256", None)
    sealed["bundle_sha256"] = stable_hash(sealed)
    return sealed


def validate_rating_research(
    value: Any,
    research_profile: dict[str, Any],
    *,
    source_ledger: list[Any],
    expected_candidate_count: int | None = None,
) -> dict[str, Any]:
    """Validate a frozen, candidate-complete evidence handoff for ratings."""

    blockers: list[str] = []
    if not isinstance(value, dict):
        return {
            "status": "fail",
            "candidate_count": 0,
            "blockers": ["rating_research_required"],
        }
    if value.get("schema_version") != 1:
        blockers.append("rating_research_schema_version_invalid")
    if value.get("artifact_type") != "rating_research":
        blockers.append("rating_research_artifact_type_invalid")

    requested_count = value.get("requested_candidate_count")
    if (
        isinstance(requested_count, bool)
        or not isinstance(requested_count, int)
        or requested_count < 2
        or requested_count > 100
    ):
        blockers.append("rating_research_candidate_count_invalid")
        requested_count = None
    if (
        expected_candidate_count is not None
        and requested_count != expected_candidate_count
    ):
        blockers.append(
            "rating_research_requested_count_mismatch:"
            f"expected={expected_candidate_count}:actual={requested_count}"
        )

    methodology = value.get("methodology")
    if not isinstance(methodology, dict):
        methodology = {}
        blockers.append("rating_research_methodology_required")
    for field in ("universe_definition", "eligibility_rule", "universe_frozen_at"):
        if not isinstance(methodology.get(field), str) or not methodology.get(
            field, ""
        ).strip():
            blockers.append(f"rating_research_methodology_{field}_required")
    if methodology.get("frozen_before_scoring") is not True:
        blockers.append("rating_research_universe_not_frozen")

    ledger_by_id: dict[str, dict[str, Any]] = {}
    for position, source in enumerate(source_ledger):
        if not isinstance(source, dict):
            continue
        source_id = str(source.get("source_id", "")).strip()
        if not source_id:
            continue
        if source_id in ledger_by_id:
            blockers.append(f"rating_research_source_duplicate:{source_id}")
        ledger_by_id[source_id] = source

    candidates = value.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        candidates = []
        blockers.append("rating_research_candidates_required")
    if requested_count is not None and len(candidates) != requested_count:
        blockers.append(
            "rating_research_candidate_count_mismatch:"
            f"expected={requested_count}:actual={len(candidates)}"
        )

    candidate_ids: set[str] = set()
    candidate_names: set[str] = set()
    referenced_source_ids: set[str] = set()
    for position, candidate in enumerate(candidates):
        if not isinstance(candidate, dict):
            blockers.append(f"rating_research_candidate_invalid:{position}")
            continue
        candidate_id = str(candidate.get("candidate_id", "")).strip()
        name = str(candidate.get("name", "")).strip()
        label = candidate_id or str(position)
        if not candidate_id:
            blockers.append(f"rating_research_candidate_id_required:{position}")
        elif candidate_id in candidate_ids:
            blockers.append(f"rating_research_candidate_duplicate:{candidate_id}")
        candidate_ids.add(candidate_id)
        normalized_name = name.casefold()
        if not name:
            blockers.append(f"rating_research_candidate_name_required:{label}")
        elif normalized_name in candidate_names:
            blockers.append(f"rating_research_candidate_name_duplicate:{name}")
        candidate_names.add(normalized_name)
        if candidate.get("eligible") is not True:
            blockers.append(f"rating_research_candidate_not_eligible:{label}")
        if not isinstance(candidate.get("eligibility_rationale"), str) or not candidate.get(
            "eligibility_rationale", ""
        ).strip():
            blockers.append(
                f"rating_research_eligibility_rationale_required:{label}"
            )
        raw_official_domains = candidate.get("official_domains")
        if (
            not isinstance(raw_official_domains, list)
            or not raw_official_domains
            or any(
                not isinstance(domain, str) or not _normalized_host(domain)
                for domain in raw_official_domains
            )
            or len(raw_official_domains) != len(set(raw_official_domains))
        ):
            blockers.append(f"rating_research_official_domains_required:{label}")
            official_domains: set[str] = set()
        else:
            official_domains = {
                _normalized_host(domain) for domain in raw_official_domains
            }
        candidate_tokens = _candidate_domain_tokens(candidate_id, name)
        for domain in sorted(official_domains):
            compact_domain = re.sub(r"[^a-z0-9]", "", domain)
            if not candidate_tokens or not any(
                token in compact_domain for token in candidate_tokens
            ):
                blockers.append(
                    f"rating_research_official_domain_candidate_mismatch:"
                    f"{label}:{domain}"
                )

        web_plan = {
            "schema_version": 1,
            "artifact_type": "research_query_plan",
            "topic": name or candidate_id,
            "context_scope": "standalone",
            "research_profile_sha256": stable_hash(research_profile),
            "source_selection_priority": list(SOURCE_SELECTION_PRIORITY),
            "public_projection": research_profile.get("public_projection"),
            "lanes": candidate.get("web_lanes"),
        }
        web_plan["plan_sha256"] = stable_hash(web_plan)
        web_validation = _validate_single_unit_web_plan(
            web_plan, research_profile
        )
        blockers.extend(
            f"rating_research_candidate:{label}:{item}"
            for item in web_validation.get("blockers", [])
        )
        declared_lane_sources = {
            str(lane.get("lane_id")): set(lane.get("source_ids", []))
            for lane in candidate.get("web_lanes", [])
            if isinstance(lane, dict) and isinstance(lane.get("source_ids"), list)
        }
        if declared_lane_sources.get("general_web", set()) & declared_lane_sources.get(
            "official_or_primary", set()
        ):
            blockers.append(f"rating_research_lane_sources_not_independent:{label}")

        lane_source_fields = {
            "general_web": "general_web_source_ids",
            "official_or_primary": "official_or_primary_source_ids",
        }
        candidate_source_ids: set[str] = set()
        lane_source_ids: dict[str, set[str]] = {}
        for lane_id, field in lane_source_fields.items():
            raw_source_ids = candidate.get(field)
            if (
                not isinstance(raw_source_ids, list)
                or not raw_source_ids
                or any(
                    not isinstance(source_id, str) or not source_id.strip()
                    for source_id in raw_source_ids
                )
                or len(raw_source_ids) != len(set(raw_source_ids))
            ):
                blockers.append(
                    f"rating_research_{lane_id}_sources_required:{label}"
                )
                source_ids = set()
            else:
                source_ids = set(raw_source_ids)
            lane_source_ids[lane_id] = source_ids
            candidate_source_ids.update(source_ids)
            if declared_lane_sources.get(lane_id, set()) != source_ids:
                blockers.append(
                    f"rating_research_{lane_id}_lane_source_mismatch:{label}"
                )
        if lane_source_ids.get("general_web", set()) & lane_source_ids.get(
            "official_or_primary", set()
        ):
            blockers.append(f"rating_research_lane_sources_not_independent:{label}")
        unknown_source_ids = sorted(candidate_source_ids - set(ledger_by_id))
        blockers.extend(
            f"rating_research_unknown_source:{label}:{source_id}"
            for source_id in unknown_source_ids
        )
        referenced_source_ids.update(candidate_source_ids)
        candidate_owned_source_ids = {
            source_id
            for source_id in lane_source_ids.get("official_or_primary", set())
            if any(
                _host_matches_domain(
                    ledger_by_id.get(source_id, {}).get("url", ""),
                    domain,
                )
                for domain in official_domains
            )
        }
        if not candidate_owned_source_ids:
            blockers.append(
                f"rating_research_candidate_owned_official_source_required:{label}"
            )
        for source_id in sorted(
            lane_source_ids.get("official_or_primary", set())
            - candidate_owned_source_ids
        ):
            source_class = str(
                ledger_by_id.get(source_id, {}).get("source_class", "")
            ).casefold()
            if "official" in source_class:
                blockers.append(
                    f"rating_research_official_source_domain_mismatch:"
                    f"{label}:{source_id}"
                )

        claims = candidate.get("evidence_claims")
        if not isinstance(claims, list) or not claims:
            claims = []
            blockers.append(f"rating_research_claims_required:{label}")
        claim_ids: set[str] = set()
        claim_types: set[str] = set()
        claim_source_union: set[str] = set()
        official_claim_types: set[str] = set()
        for claim_position, claim in enumerate(claims):
            if not isinstance(claim, dict):
                blockers.append(
                    f"rating_research_claim_invalid:{label}:{claim_position}"
                )
                continue
            claim_id = str(claim.get("claim_id", "")).strip()
            claim_type = str(claim.get("claim_type", "")).strip()
            if not claim_id:
                blockers.append(
                    f"rating_research_claim_id_required:{label}:{claim_position}"
                )
            elif claim_id in claim_ids:
                blockers.append(
                    f"rating_research_claim_duplicate:{label}:{claim_id}"
                )
            claim_ids.add(claim_id)
            if claim_type not in RATING_REQUIRED_CLAIM_TYPES | {"limitation"}:
                blockers.append(
                    f"rating_research_claim_type_invalid:{label}:{claim_id}"
                )
            claim_types.add(claim_type)
            if not isinstance(claim.get("claim"), str) or not claim.get(
                "claim", ""
            ).strip():
                blockers.append(
                    f"rating_research_claim_text_required:{label}:{claim_id}"
                )
            if not isinstance(claim.get("observed_at"), str) or not claim.get(
                "observed_at", ""
            ).strip():
                blockers.append(
                    f"rating_research_claim_observed_at_required:{label}:{claim_id}"
                )
            raw_claim_sources = claim.get("source_ids")
            if (
                not isinstance(raw_claim_sources, list)
                or not raw_claim_sources
                or any(
                    not isinstance(source_id, str) or not source_id.strip()
                    for source_id in raw_claim_sources
                )
            ):
                blockers.append(
                    f"rating_research_claim_sources_required:{label}:{claim_id}"
                )
                claim_sources = set()
            else:
                claim_sources = set(raw_claim_sources)
            if not claim_sources <= candidate_source_ids:
                blockers.append(
                    f"rating_research_claim_source_outside_candidate:{label}:"
                    f"{claim_id}"
                )
            claim_source_union.update(claim_sources)
            if claim_sources & lane_source_ids["official_or_primary"]:
                official_claim_types.add(claim_type)
            if (
                claim_type in {"availability", "pricing"}
                and not claim_sources & candidate_owned_source_ids
            ):
                blockers.append(
                    f"rating_research_candidate_owned_evidence_missing:"
                    f"{label}:{claim_type}"
                )
        missing_claim_types = sorted(RATING_REQUIRED_CLAIM_TYPES - claim_types)
        blockers.extend(
            f"rating_research_claim_type_missing:{label}:{claim_type}"
            for claim_type in missing_claim_types
        )
        for claim_type in ("availability", "capability", "pricing"):
            if claim_type not in official_claim_types:
                blockers.append(
                    f"rating_research_official_evidence_missing:{label}:"
                    f"{claim_type}"
                )
        if not lane_source_ids["general_web"] <= claim_source_union:
            blockers.append(
                f"rating_research_general_sources_unused:{label}"
            )
        if not lane_source_ids["official_or_primary"] <= claim_source_union:
            blockers.append(
                f"rating_research_official_sources_unused:{label}"
            )

    for source_id in sorted(referenced_source_ids):
        source = ledger_by_id.get(source_id, {})
        for field in ("title", "url", "retrieved_at", "source_class"):
            if not isinstance(source.get(field), str) or not source.get(
                field, ""
            ).strip():
                blockers.append(
                    f"rating_research_source_{field}_required:{source_id}"
                )

    claimed_hash = value.get("rating_research_sha256")
    unhashed = dict(value)
    unhashed.pop("rating_research_sha256", None)
    if claimed_hash != stable_hash(unhashed):
        blockers.append("rating_research_hash_mismatch")
    return {
        "status": "pass" if not blockers else "fail",
        "candidate_count": len(candidates),
        "requested_candidate_count": requested_count,
        "referenced_source_count": len(referenced_source_ids),
        "blockers": sorted(set(blockers)),
    }


def validate_research_evidence_bundle(
    value: Any,
    research_profile: dict[str, Any],
    *,
    expected_semantic_strategy_sha256: str | None = None,
    expected_business_context_sha256: str | None = None,
    expected_research_unit_ids: set[str] | None = None,
    rating_required: bool = False,
    expected_rating_candidate_count: int | None = None,
) -> dict[str, Any]:
    """Validate the complete, writer-facing handoff produced by research."""

    blockers: list[str] = []
    if not isinstance(value, dict):
        return {"status": "fail", "blockers": ["research_evidence_bundle_object_required"]}
    if value.get("schema_version") != 1 or value.get("artifact_type") != "research_evidence_bundle":
        blockers.append("research_evidence_bundle_identity_invalid")
    plan = value.get("research_query_plan")
    plan_validation = validate_research_query_plan(plan, research_profile)
    blockers.extend(f"plan:{item}" for item in plan_validation["blockers"])
    if not isinstance(plan, dict):
        plan = {}
    if expected_semantic_strategy_sha256 and plan.get("semantic_strategy_sha256") != expected_semantic_strategy_sha256:
        blockers.append("research_semantic_strategy_binding_mismatch")

    source_ledger = value.get("source_ledger")
    if not isinstance(source_ledger, list):
        source_ledger = []
        blockers.append("research_source_ledger_required")
    source_ids: set[str] = set()
    source_urls: set[str] = set()
    for position, row in enumerate(source_ledger):
        if not isinstance(row, dict):
            blockers.append(f"research_source_invalid:{position}")
            continue
        source_id = str(row.get("source_id", "")).strip()
        if not source_id:
            blockers.append(f"research_source_id_required:{position}")
            continue
        if source_id in source_ids:
            blockers.append(f"research_source_duplicate:{source_id}")
        source_ids.add(source_id)
        for field in ("title", "url", "retrieved_at", "source_class"):
            if not isinstance(row.get(field), str) or not row.get(field, "").strip():
                blockers.append(f"research_source_{field}_required:{source_id}")
        url = str(row.get("url", "")).strip()
        if url and not url.startswith(("https://", "http://")):
            blockers.append(f"research_source_url_invalid:{source_id}")
        if url:
            host = _normalized_host(url)
            if host in SEARCH_RESULT_HOSTS:
                blockers.append(
                    f"research_source_search_result_page_forbidden:{source_id}"
                )
            if url in source_urls:
                blockers.append(f"research_source_url_duplicate:{url}")
            source_urls.add(url)
    for field in ("claim_map", "contradiction_log"):
        if not isinstance(value.get(field), list):
            blockers.append(f"research_{field}_required")

    rating_validation: dict[str, Any] | None = None
    if rating_required or value.get("rating_research") is not None:
        rating_validation = validate_rating_research(
            value.get("rating_research"),
            research_profile,
            source_ledger=source_ledger,
            expected_candidate_count=expected_rating_candidate_count,
        )
        blockers.extend(
            f"rating:{item}" for item in rating_validation["blockers"]
        )

    handoff = value.get("writer_research_handoff")
    if not isinstance(handoff, dict):
        handoff = {}
        blockers.append("writer_research_handoff_required")
    if handoff.get("research_plan_sha256") != plan.get("plan_sha256"):
        blockers.append("writer_research_handoff_plan_mismatch")
    if handoff.get("semantic_strategy_sha256") != plan.get("semantic_strategy_sha256"):
        blockers.append("writer_research_handoff_semantic_mismatch")
    if expected_business_context_sha256 and handoff.get("business_context_sha256") != expected_business_context_sha256:
        blockers.append("writer_research_handoff_business_context_mismatch")
    blocks = handoff.get("blocks")
    if not isinstance(blocks, list):
        blocks = []
        blockers.append("writer_research_handoff_blocks_required")
    block_by_id = {
        str(block.get("unit_id")): block
        for block in blocks
        if isinstance(block, dict) and str(block.get("unit_id", "")).strip()
    }
    units = plan.get("research_units", [])
    plan_unit_ids = {
        str(unit.get("unit_id")) for unit in units if isinstance(unit, dict)
    }
    expected_unit_ids = (
        set(expected_research_unit_ids)
        if expected_research_unit_ids is not None
        else set(plan_unit_ids)
    )
    missing_plan_unit_ids = sorted(expected_unit_ids - plan_unit_ids)
    unexpected_plan_unit_ids = sorted(plan_unit_ids - expected_unit_ids)
    if missing_plan_unit_ids or unexpected_plan_unit_ids:
        blockers.append("research_plan_semantic_unit_coverage_mismatch")
        blockers.extend(
            f"research_plan_semantic_unit_missing:{unit_id}"
            for unit_id in missing_plan_unit_ids
        )
        blockers.extend(
            f"research_plan_semantic_unit_unexpected:{unit_id}"
            for unit_id in unexpected_plan_unit_ids
        )
    handoff_unit_ids = set(block_by_id)
    missing_handoff_unit_ids = sorted(plan_unit_ids - handoff_unit_ids)
    unexpected_handoff_unit_ids = sorted(handoff_unit_ids - plan_unit_ids)
    if missing_handoff_unit_ids or unexpected_handoff_unit_ids:
        blockers.append("writer_research_handoff_unit_coverage_mismatch")
        blockers.extend(
            f"writer_research_handoff_unit_missing:{unit_id}"
            for unit_id in missing_handoff_unit_ids
        )
        blockers.extend(
            f"writer_research_handoff_unit_unexpected:{unit_id}"
            for unit_id in unexpected_handoff_unit_ids
        )
    for unit in units:
        if not isinstance(unit, dict):
            continue
        unit_id = str(unit.get("unit_id"))
        block = block_by_id.get(unit_id, {})
        lane_source_sets: dict[str, set[str]] = {}
        for lane in unit.get("web_lanes", []):
            if not isinstance(lane, dict):
                continue
            lane_id = str(lane.get("lane_id", ""))
            raw_lane_sources = lane.get("source_ids")
            lane_sources = (
                set(raw_lane_sources) if isinstance(raw_lane_sources, list) else set()
            )
            lane_source_sets[lane_id] = lane_sources
            if not lane_sources <= source_ids:
                blockers.append(
                    f"research_query_lane_unknown_source:{unit_id}:{lane_id}"
                )
        if lane_source_sets.get("general_web", set()) & lane_source_sets.get(
            "official_or_primary", set()
        ):
            blockers.append(f"research_query_lane_sources_not_independent:{unit_id}")
        expected_web_sources = set().union(*lane_source_sets.values()) if lane_source_sets else set()
        web_sources = block.get("web_source_ids")
        if not isinstance(web_sources, list) or not web_sources:
            blockers.append(f"writer_research_handoff_web_sources_required:{unit_id}")
        elif not set(web_sources) <= source_ids:
            blockers.append(f"writer_research_handoff_unknown_source:{unit_id}")
        elif len(web_sources) != len(set(web_sources)):
            blockers.append(f"writer_research_handoff_source_duplicate:{unit_id}")
        elif set(web_sources) != expected_web_sources:
            blockers.append(f"writer_research_handoff_lane_source_mismatch:{unit_id}")
        if not isinstance(block.get("facts"), list) or not block.get("facts"):
            blockers.append(f"writer_research_handoff_facts_required:{unit_id}")
        knowledge_ids = block.get("knowledge_chunk_ids")
        knowledge_status = unit.get("knowledge_lane", {}).get("status")
        if knowledge_status == "executed" and knowledge_ids != unit.get(
            "knowledge_lane", {}
        ).get("result_chunk_ids"):
            blockers.append(f"writer_research_handoff_knowledge_results_mismatch:{unit_id}")
        if knowledge_status != "executed" and knowledge_ids not in ([], None):
            blockers.append(f"writer_research_handoff_skipped_knowledge_must_be_empty:{unit_id}")
    claimed_handoff_hash = handoff.get("handoff_sha256")
    unhashed_handoff = dict(handoff)
    unhashed_handoff.pop("handoff_sha256", None)
    if claimed_handoff_hash != stable_hash(unhashed_handoff):
        blockers.append("writer_research_handoff_hash_mismatch")

    claimed_bundle_hash = value.get("bundle_sha256")
    unhashed_bundle = dict(value)
    unhashed_bundle.pop("bundle_sha256", None)
    if claimed_bundle_hash != stable_hash(unhashed_bundle):
        blockers.append("research_evidence_bundle_hash_mismatch")
    return {
        "status": "pass" if not blockers else "fail",
        "blockers": sorted(set(blockers)),
        "bundle_sha256": claimed_bundle_hash,
        "writer_research_handoff_sha256": claimed_handoff_hash,
        "expected_research_unit_ids": sorted(expected_unit_ids),
        "plan_research_unit_ids": sorted(plan_unit_ids),
        "handoff_research_unit_ids": sorted(handoff_unit_ids),
        "missing_plan_research_unit_ids": missing_plan_unit_ids,
        "unexpected_plan_research_unit_ids": unexpected_plan_unit_ids,
        "missing_handoff_research_unit_ids": missing_handoff_unit_ids,
        "unexpected_handoff_research_unit_ids": unexpected_handoff_unit_ids,
        "rating_research_status": (
            rating_validation.get("status") if rating_validation else "not_applicable"
        ),
        "rating_research_candidate_count": (
            rating_validation.get("candidate_count") if rating_validation else 0
        ),
    }


def validate_public_citation_projection(
    text: str,
    research_profile: dict[str, Any],
) -> dict[str, Any]:
    blockers = validate_research_profile(research_profile)
    projection = research_profile.get("public_projection", {})
    urls = URL_RE.findall(text)
    markdown_links = MARKDOWN_LINK_RE.findall(text)
    if projection.get("enabled") is False and (urls or markdown_links):
        blockers.append("public_research_links_forbidden")
    return {
        "schema_version": 1,
        "status": "pass" if not blockers else "fail",
        "public_projection": projection,
        "url_count": len(urls),
        "markdown_link_count": len(markdown_links),
        "blockers": sorted(set(blockers)),
    }

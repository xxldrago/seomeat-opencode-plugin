from __future__ import annotations

from copy import deepcopy
from typing import Any

from .utils import stable_hash


ONBOARDING_STATUSES = {"in_progress", "paused", "complete"}
FACT_STATUSES = {"confirmed", "inferred", "unknown"}
PROFILE_CHOICE_FACT_IDS = {
    "language_and_channels",
    "research_preferences",
    "public_projection",
    "punctuation_usage",
}


def _without_hash(value: dict[str, Any]) -> dict[str, Any]:
    return {key: item for key, item in value.items() if key != "state_sha256"}


def empty_onboarding_state() -> dict[str, Any]:
    state: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "project_onboarding_state",
        "status": "in_progress",
        "checkpoint_revision": 0,
        "facts": [],
        "pending_question_groups": [],
        "blocking_unknown_ids": [],
        "last_completed_batch": None,
        "paused_reason": None,
        "production_readiness": "needs_context",
    }
    state["state_sha256"] = stable_hash(state)
    return state


def confirmed_profile_choice_facts(state: Any) -> dict[str, dict[str, Any]]:
    """Return confirmed facts that own authoritative profile preferences."""

    if not isinstance(state, dict) or not isinstance(state.get("facts"), list):
        return {}
    return {
        str(fact["id"]): deepcopy(fact)
        for fact in state["facts"]
        if isinstance(fact, dict)
        and fact.get("status") == "confirmed"
        and fact.get("id") in PROFILE_CHOICE_FACT_IDS
    }


def _valid_text_list(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(item, str) and bool(item.strip()) for item in value
    )


def validate_confirmed_profile_choice_facts(state: Any) -> list[str]:
    """Validate profile-owned onboarding values before they can mark ready."""

    facts = confirmed_profile_choice_facts(state)
    blockers: list[str] = []
    language_fact = facts.get("language_and_channels")
    if language_fact is not None:
        language = language_fact.get("value")
        if not isinstance(language, dict):
            blockers.append("onboarding_language_choices_object_required")
        else:
            code = language.get("language")
            if not isinstance(code, str) or not code.strip():
                blockers.append("onboarding_language_choice_invalid")
            brand = language.get("brand_spelling")
            if brand is not None and not (
                isinstance(brand, str) and bool(brand.strip())
            ) and not _valid_text_list(brand):
                blockers.append("onboarding_brand_spelling_invalid")
            terms = language.get("terms_first_use_explanation")
            if terms is not None and not _valid_text_list(terms):
                blockers.append("onboarding_first_use_terms_invalid")
            channels = language.get("channels")
            if channels is not None and not _valid_text_list(channels):
                blockers.append("onboarding_language_channels_invalid")
            for field in (
                "avoid_unnecessary_anglicisms",
                "preserve_official_product_names",
            ):
                if field in language and not isinstance(language[field], bool):
                    blockers.append(f"onboarding_language_boolean_invalid:{field}")

    research_fact = facts.get("research_preferences")
    if research_fact is not None:
        research = research_fact.get("value")
        if not isinstance(research, dict):
            blockers.append("onboarding_research_choices_object_required")
        else:
            for field in (
                "preferred_source_classes",
                "applies_to",
                "excluded_as_evidence",
                "languages",
                "regions",
                "preferred_domains",
                "excluded_domains",
                "search_languages",
                "search_regions",
            ):
                if field in research and not _valid_text_list(research[field]):
                    blockers.append(f"onboarding_research_list_invalid:{field}")
            months = research.get("max_age_months")
            if months is not None and (
                isinstance(months, bool)
                or not isinstance(months, int)
                or months < 1
            ):
                blockers.append("onboarding_research_max_age_months_invalid")
            days = research.get("max_age_days")
            if days is not None and (
                isinstance(days, bool)
                or not isinstance(days, int)
                or days < 1
            ):
                blockers.append("onboarding_research_max_age_days_invalid")
            if (
                isinstance(months, int)
                and not isinstance(months, bool)
                and isinstance(days, int)
                and not isinstance(days, bool)
                and days != months * 30
            ):
                blockers.append("onboarding_research_freshness_conflict")
            domain_rules = research.get("required_domains_by_claim_type")
            if domain_rules is not None and (
                not isinstance(domain_rules, dict)
                or not all(
                    isinstance(claim_type, str)
                    and claim_type.strip()
                    and _valid_text_list(domains)
                    and bool(domains)
                    for claim_type, domains in domain_rules.items()
                )
            ):
                blockers.append("onboarding_research_domain_rules_invalid")
            for field in ("competitor_blogs_use", "older_fundamental_research"):
                if field in research and not (
                    isinstance(research[field], str) and research[field].strip()
                ):
                    blockers.append(f"onboarding_research_text_invalid:{field}")

    projection_fact = facts.get("public_projection")
    if projection_fact is not None:
        projection = projection_fact.get("value")
        allowed_formats = {
            "none",
            "inline_markdown",
            "numbered_footnotes",
            "section_source_list",
            "end_source_list",
        }
        if not isinstance(projection, dict):
            blockers.append("onboarding_public_projection_object_required")
        else:
            enabled = projection.get("enabled")
            format_name = projection.get("format")
            if not isinstance(enabled, bool):
                blockers.append("onboarding_public_projection_enabled_invalid")
            if format_name not in allowed_formats:
                blockers.append("onboarding_public_projection_format_invalid")
            if enabled is False and format_name != "none":
                blockers.append("onboarding_hidden_projection_requires_none")
            if enabled is True and format_name == "none":
                blockers.append("onboarding_visible_projection_requires_format")
            if "rules" in projection and not _valid_text_list(projection["rules"]):
                blockers.append("onboarding_public_projection_rules_invalid")

    punctuation_fact = facts.get("punctuation_usage")
    if punctuation_fact is not None:
        punctuation = punctuation_fact.get("value")
        if not isinstance(punctuation, dict):
            blockers.append("onboarding_punctuation_choice_object_required")
        elif set(punctuation) != {"mode", "selection_status"} or (
            punctuation.get("mode") not in {"strict", "soft", "free"}
            or punctuation.get("selection_status") != "explicit_user_choice"
        ):
            blockers.append("onboarding_punctuation_choice_invalid")
    return sorted(set(blockers))


def validate_onboarding_state(state: Any) -> list[str]:
    if not isinstance(state, dict):
        return ["onboarding_state_not_object"]
    blockers: list[str] = []
    if state.get("schema_version") != 1:
        blockers.append("onboarding_schema_version_invalid")
    if state.get("artifact_type") != "project_onboarding_state":
        blockers.append("onboarding_artifact_type_invalid")
    if state.get("status") not in ONBOARDING_STATUSES:
        blockers.append("onboarding_status_invalid")
    revision = state.get("checkpoint_revision")
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
        blockers.append("onboarding_checkpoint_revision_invalid")
    facts = state.get("facts")
    if not isinstance(facts, list):
        blockers.append("onboarding_facts_invalid")
        facts = []
    seen: set[str] = set()
    actual_unknown: set[str] = set()
    for position, fact in enumerate(facts, start=1):
        if not isinstance(fact, dict):
            blockers.append(f"onboarding_fact_not_object:{position}")
            continue
        fact_id = fact.get("id")
        if not isinstance(fact_id, str) or not fact_id.strip():
            blockers.append(f"onboarding_fact_id_invalid:{position}")
            continue
        if fact_id in seen:
            blockers.append(f"onboarding_fact_id_duplicate:{fact_id}")
        seen.add(fact_id)
        if fact.get("status") not in FACT_STATUSES:
            blockers.append(f"onboarding_fact_status_invalid:{fact_id}")
        if fact.get("status") == "unknown":
            actual_unknown.add(fact_id)
        if not isinstance(fact.get("value"), (str, int, float, bool, list, dict, type(None))):
            blockers.append(f"onboarding_fact_value_invalid:{fact_id}")
        if not isinstance(fact.get("source_ref"), str) or not fact.get("source_ref", "").strip():
            blockers.append(f"onboarding_fact_source_ref_invalid:{fact_id}")
    pending = state.get("pending_question_groups")
    pending_groups = pending if isinstance(pending, list) else []
    pending_ids = [
        group.get("id")
        for group in pending_groups
        if isinstance(group, dict) and isinstance(group.get("id"), str)
    ]
    if not isinstance(pending, list) or any(
        not isinstance(group, dict)
        or not isinstance(group.get("id"), str)
        or not group.get("id", "").strip()
        or not isinstance(group.get("questions"), list)
        or not group.get("questions")
        or any(
            not isinstance(question, str) or not question.strip()
            for question in group.get("questions", [])
        )
        for group in pending_groups
    ) or len(pending_ids) != len(set(pending_ids)):
        blockers.append("onboarding_pending_question_groups_invalid")
    blocking_unknown = state.get("blocking_unknown_ids")
    if not isinstance(blocking_unknown, list) or any(
        not isinstance(value, str) or not value.strip()
        for value in (blocking_unknown if isinstance(blocking_unknown, list) else [])
    ) or len(blocking_unknown) != len(set(blocking_unknown)):
        blockers.append("onboarding_blocking_unknown_ids_invalid")
        blocking_unknown = []
    if not set(blocking_unknown) <= actual_unknown:
        blockers.append("onboarding_blocking_unknown_not_unknown_fact")
    readiness = state.get("production_readiness")
    expected_readiness = (
        "ready"
        if state.get("status") == "complete"
        and not blocking_unknown
        and not pending_groups
        else "needs_context"
    )
    if readiness != expected_readiness:
        blockers.append("onboarding_production_readiness_mismatch")
    if state.get("status") == "paused" and not str(state.get("paused_reason") or "").strip():
        blockers.append("onboarding_paused_reason_required")
    if state.get("status") != "paused" and state.get("paused_reason") is not None:
        blockers.append("onboarding_paused_reason_forbidden")
    blockers.extend(validate_confirmed_profile_choice_facts(state))
    if state.get("state_sha256") != stable_hash(_without_hash(state)):
        blockers.append("onboarding_state_hash_mismatch")
    return sorted(set(blockers))


def checkpoint_onboarding_state(
    current: dict[str, Any],
    update: dict[str, Any],
    *,
    expected_revision: int,
) -> dict[str, Any]:
    blockers = validate_onboarding_state(current)
    if blockers:
        raise ValueError("invalid onboarding state: " + ",".join(blockers))
    if expected_revision != current["checkpoint_revision"]:
        raise ValueError(
            "onboarding checkpoint conflict: "
            f"expected {expected_revision}, current {current['checkpoint_revision']}"
        )
    if not isinstance(update, dict):
        raise TypeError("onboarding update must be an object")
    allowed = {
        "status",
        "facts",
        "pending_question_groups",
        "blocking_unknown_ids",
        "last_completed_batch",
        "paused_reason",
        "reopen",
    }
    unknown = sorted(set(update) - allowed)
    if unknown:
        raise ValueError("unknown onboarding update fields: " + ",".join(unknown))
    next_state = deepcopy(_without_hash(current))
    requested_status = update.get("status", current["status"])
    if requested_status not in ONBOARDING_STATUSES:
        raise ValueError("onboarding status is invalid")
    if current["status"] == "complete" and requested_status != "complete":
        if update.get("reopen") is not True:
            raise ValueError("completed onboarding requires explicit reopen")
    for field in (
        "facts",
        "pending_question_groups",
        "blocking_unknown_ids",
        "last_completed_batch",
    ):
        if field in update:
            next_state[field] = deepcopy(update[field])
    next_state["status"] = requested_status
    next_state["paused_reason"] = (
        str(update.get("paused_reason") or "").strip()
        if requested_status == "paused"
        else None
    )
    next_state["checkpoint_revision"] = current["checkpoint_revision"] + 1
    next_state["production_readiness"] = (
        "ready"
        if requested_status == "complete"
        and not next_state.get("blocking_unknown_ids")
        and not next_state.get("pending_question_groups")
        else "needs_context"
    )
    next_state["state_sha256"] = stable_hash(next_state)
    blockers = validate_onboarding_state(next_state)
    if blockers:
        raise ValueError("invalid onboarding checkpoint: " + ",".join(blockers))
    return next_state

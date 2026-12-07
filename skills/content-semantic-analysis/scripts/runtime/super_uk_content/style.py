from __future__ import annotations

import re
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any

from .utils import sha256_bytes, sha256_file, stable_hash


STYLE_POLICY_SCHEMA_VERSION = 2
STYLE_POLICY_SEMANTIC_MIGRATION_EPOCH = 1
STYLE_BLOCKS = (
    "context",
    "voice",
    "language_rules",
    "sentence_rules",
    "paragraph_patterns",
    "article_patterns",
    "good_examples",
    "anti_patterns",
    "quality_checks",
)
RULE_BLOCKS = STYLE_BLOCKS[:6]
STYLE_STATUSES = {"neutral", "inactive", "candidate", "active", "archived"}
RULE_STRENGTHS = {"mandatory", "preferred", "situational"}
RULE_ORIGINS = {
    "reference_pattern",
    "company_brief",
    "user_feedback",
    "editorial_decision",
}
ANTI_PATTERN_ORIGINS = {
    "explicit_brief",
    "explicit_user_feedback",
    "rejected_output",
    "derived_from_positive_rule",
    "editorial_decision",
}
SOURCE_TYPES = {
    "reference_text",
    "company_brief",
    "user_feedback",
    "editorial_revision",
    "rejected_output",
}
OVERLAY_DIMENSIONS = (
    "formats",
    "channels",
    "platforms",
    "audiences",
    "authors",
)
RULE_ORIGIN_SOURCE_TYPES = {
    "reference_pattern": "reference_text",
    "company_brief": "company_brief",
    "user_feedback": "user_feedback",
    "editorial_decision": "editorial_revision",
}
ANTI_ORIGIN_SOURCE_TYPES = {
    "explicit_brief": "company_brief",
    "explicit_user_feedback": "user_feedback",
    "editorial_decision": "editorial_revision",
    "rejected_output": "rejected_output",
}
QUALITY_SEVERITIES = {"blocker", "major", "minor", "advisory"}
STYLE_SOURCE_DIR = Path("training/style-sources")

# This policy is deliberately descriptive rather than a scoring rubric.  It is
# embedded in every compiled Style Pack so the blueprint owner and writer see
# it before generation, including in standalone mode with a neutral profile.
# Learned style rules may refine these recommendations, but they cannot turn
# them into quotas or release blockers.
LEGACY_EDITORIAL_RECOMMENDATION_POLICY: dict[str, Any] = {
    "schema_version": 1,
    "policy_id": "natural-editorial-variation-v1",
    "enforcement": "advisory_only",
    "calibration": {
        "during_style_selection": True,
        "uses_approved_references_and_explicit_feedback": True,
        "produces_natural_language_recommendations": True,
        "automatic_profile_activation": False,
        "persistent_change_requires_explicit_consent": True,
        "numeric_fit_scores_and_blending_weights_forbidden": True,
    },
    "recommendations": [
        {
            "recommendation_id": "choose-form-by-reader-need",
            "text": (
                "Choose prose, a list, a table, an example, a mini-case or "
                "another form because it best serves the block's reader job."
            ),
        },
        {
            "recommendation_id": "lists-for-natural-enumerations",
            "text": (
                "Prefer a list for genuine steps, criteria, signs, options or "
                "comparable items; do not invent a list merely to satisfy a quota."
            ),
        },
        {
            "recommendation_id": "vary-rhythm-by-meaning",
            "text": (
                "Let sentence and paragraph length follow meaning and emphasis; "
                "revise repeated openings or syntax only when they make the text "
                "sound monotonous."
            ),
        },
        {
            "recommendation_id": "avoid-mechanical-block-repetition",
            "text": (
                "When neighboring blocks use the same presentation pattern and "
                "the result feels flat, vary a suitable block without changing "
                "its meaning or forcing a different format."
            ),
        },
    ],
    "non_blocking_guarantees": {
        "no_minimum_list_quota": True,
        "no_sentence_length_target": True,
        "no_paragraph_length_target": True,
        "no_syntax_distribution_target": True,
        "no_release_block_from_unapplied_recommendation": True,
        "do_not_rewrite_only_to_satisfy_recommendation": True,
        "clarity_genre_evidence_and_user_intent_take_priority": True,
    },
}

# v2 makes meaning-led rhythm the starting point and keeps the correction
# qualitative.  The v1 body remains supported when an unfinished 1.5.8 Run
# Pack is validated, so updating the plugin does not invalidate already
# hash-bound writer evidence.
EDITORIAL_RECOMMENDATION_POLICY: dict[str, Any] = deepcopy(
    LEGACY_EDITORIAL_RECOMMENDATION_POLICY
)
EDITORIAL_RECOMMENDATION_POLICY["policy_id"] = "natural-editorial-variation-v2"
EDITORIAL_RECOMMENDATION_POLICY["recommendations"] = [
    {
        "recommendation_id": "choose-form-by-reader-need",
        "text": (
            "Choose prose, a real list, a table, an example, a mini-case or "
            "another form because it best serves the block's reader job."
        ),
    },
    {
        "recommendation_id": "lists-for-natural-enumerations",
        "text": (
            "Use a numbered list when order matters and bullets for genuine "
            "criteria, signs, options or comparable items. A functional colon "
            "before a real list is allowed; do not flatten the list into prose "
            "or invent one merely to satisfy a quota."
        ),
    },
    {
        "recommendation_id": "meaning-led-rhythm-by-default",
        "text": (
            "Use natural, meaning-led variation by default. Let compact, "
            "ordinary and developed sentences and paragraphs coexist according "
            "to explanation, emphasis and genre; avoid fixed short-long "
            "patterns, word-count ranges and length distributions."
        ),
    },
    {
        "recommendation_id": "one-microthought-per-paragraph",
        "text": (
            "Let each paragraph develop one micro-thought. Do not split or "
            "merge paragraphs merely to manufacture visible variation."
        ),
    },
    {
        "recommendation_id": "repair-only-genuine-monotony",
        "text": (
            "When neighboring blocks repeat the same opening, syntax, visible "
            "length or presentation pattern and the result feels flat, vary a "
            "suitable passage without changing meaning or forcing a format."
        ),
    },
]
EDITORIAL_RECOMMENDATION_POLICY["non_blocking_guarantees"].update({
    "no_fixed_short_long_alternation": True,
    "no_punctuation_frequency_target": True,
    "no_block_from_missed_list_opportunity": True,
})
SUPPORTED_EDITORIAL_RECOMMENDATION_POLICIES: dict[str, dict[str, Any]] = {
    policy["policy_id"]: policy
    for policy in (
        LEGACY_EDITORIAL_RECOMMENDATION_POLICY,
        EDITORIAL_RECOMMENDATION_POLICY,
    )
}

_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{2,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

# These patterns protect the ownership boundary of Style Policy. They inspect
# authored directives, not quoted evidence, so an article about SEO can still
# be a valid reference while an instruction to repeat a keyword cannot become
# a style rule.
_FORBIDDEN_DIRECTIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "seo_heading_or_metadata",
        re.compile(
            r"(?iu)(?:\bh[1-6]\b|meta[ -]?(?:title|description|keywords?)|"
            r"schema\.org|robots\.txt|canonical(?: url)?|alt[ -]?(?:text|текст))"
        ),
    ),
    (
        "seo_phrase_manipulation",
        re.compile(
            r"(?iu)(?:(?:встав|добав|включ|повтор|размест|употреб|содерж|"
            r"использ|include|insert|repeat|place|use|required|must).{0,90}"
            r"(?:ключев\w* (?:фраз|слов|запрос)|главн\w* ключ|точн\w* вхожд|"
            r"лемм\w*|\blsi\b|keyword(?: density)?|search query)|"
            r"(?:ключев\w* (?:фраз|слов|запрос)|главн\w* ключ|точн\w* вхожд|"
            r"лемм\w*|\blsi\b|keyword(?: density)?|search query).{0,90}"
            r"(?:встав|добав|включ|повтор|размест|употреб|содерж|использ|"
            r"include|insert|repeat|place|use|required|must))"
        ),
    ),
    (
        "seo_scoring_or_density",
        re.compile(
            r"(?iu)(?:тошнот\w*|частотност\w*|плотност\w* ключ|"
            r"keyword density|seo score|semantic[_ -](?:fitness|redundancy)|"
            r"зональн\w* лемм)"
        ),
    ),
    (
        "research_or_citation_policy",
        re.compile(
            r"(?iu)(?:(?:искать|найти|провер|использ|добав|став|показыв|"
            r"search|research|verify|use|add|show|cite).{0,90}"
            r"(?:официальн\w* источник|первоисточник|источник|ссылк|цитат|"
            r"домен|search result|source|citation|reference|domain)|"
            r"(?:официальн\w* источник|первоисточник|источник|ссылк|цитат|"
            r"домен|search result|source|citation|reference|domain).{0,90}"
            r"(?:искать|найти|провер|использ|добав|став|показыв|search|"
            r"research|verify|use|add|show|cite))"
        ),
    ),
    (
        "fact_check_policy",
        re.compile(
            r"(?iu)(?:fact[ -]?check|провер(?:ять|ить|ка) факт|"
            r"верифицир\w* утвержден|evidence ledger)"
        ),
    ),
    (
        "document_length_requirement",
        re.compile(
            r"(?iu)(?:(?:текст|стат|материал|страниц|article|document).{0,45}"
            r"(?:минимум|максимум|не менее|не более|ровно|minimum|maximum|"
            r"at least|at most|exactly).{0,25}\d+.{0,15}(?:слов|знак|word|"
            r"character)|(?:минимум|максимум|не менее|не более|ровно|"
            r"minimum|maximum|at least|at most|exactly).{0,25}\d+.{0,15}"
            r"(?:слов|знак|word|character).{0,45}(?:текст|стат|материал|"
            r"страниц|article|document))"
        ),
    ),
    (
        "numeric_style_blending",
        re.compile(r"(?iu)\b\d{1,3}\s*%"),
    ),
    (
        "technical_markup_policy",
        re.compile(
            r"(?iu)(?:</?(?:html|head|body|main|article|section|div|span|p|a|"
            r"ul|ol|li|table|script)\b|\bhtml\b|json[ -]?ld|microdata|rdfa|"
            r"schema[ .-]?(?:org|markup)|структурированн\w* данн|"
            r"(?:html|schema)\W*разметк\w*)"
        ),
    ),
    (
        "route_or_pipeline_policy",
        re.compile(
            r"(?iu)(?:(?:запуст|маршрутиз|роут|переключ|выбер|назнач|"
            r"использ|run|route|switch|select|assign|use).{0,80}"
            r"(?:маршрут\w*|роут\w*|pipeline|workflow|контур\w*|"
            r"режим\w* (?:standard|simple)|агент\w*|runtime)|"
            r"(?:маршрут\w*|роут\w*|pipeline|workflow|контур\w*|"
            r"режим\w* (?:standard|simple)|агент\w*|runtime).{0,80}"
            r"(?:запуст|маршрутиз|переключ|выбер|назнач|использ|run|route|"
            r"switch|select|assign|use))"
        ),
    ),
    (
        "medical_or_legal_safety_policy",
        re.compile(
            r"(?iu)(?:не является (?:медицинск|юридическ)\w* "
            r"(?:совет|рекомендац|консультац)|not (?:medical|legal) advice|"
            r"(?:медицинск|юридическ)\w* disclaimer|дисклеймер\w*|"
            r"(?:не |запрещено )?(?:ставить|поставить) диагноз|"
            r"обратит\w* к (?:врач|юрист|адвокат)\w*|"
            r"проконсультир\w* с (?:врач|юрист|адвокат)\w*)"
        ),
    ),
    (
        "business_claim_or_positioning",
        re.compile(
            r"(?iu)(?:(?:компан|бренд|продукт|сервис|мы|company|brand|"
            r"product|service|we).{0,45}(?:лидер\w*|лучш\w*|ведущ\w*|"
            r"номер\s*один|№\s*1|уникальн\w*|сам\w* надежн\w*|leader|"
            r"best|leading|number one|#\s*1|unique)|"
            r"(?:назыв|представ|позиционир|описыва|call|present|position|"
            r"describe).{0,45}(?:компан|бренд|продукт|сервис|company|brand|"
            r"product|service).{0,45}(?:лидер\w*|лучш\w*|ведущ\w*|"
            r"leader|best|leading))"
        ),
    ),
    (
        "global_typography_policy",
        re.compile(
            r"(?iu)(?:(?:использ|став|добав|разреш|запрещ|избег|частот|"
            r"количеств|процент|не более|не менее|всегда|никогда|use|add|"
            r"allow|forbid|avoid|frequency|count|always|never).{0,70}"
            r"(?:тире|дефис|кавычк|елочк|ёлочк|guillemet|em dash|en dash|"
            r"hyphen|quotation mark)|(?:тире|дефис|кавычк|елочк|ёлочк|"
            r"guillemet|em dash|en dash|hyphen|quotation mark).{0,70}"
            r"(?:использ|став|добав|разреш|запрещ|избег|частот|количеств|"
            r"процент|не более|не менее|всегда|никогда|use|add|allow|forbid|"
            r"avoid|frequency|count|always|never))"
        ),
    ),
)


def empty_style_policy(
    language: str = "ru",
    *,
    profile_version: int = 1,
    status: str = "neutral",
) -> dict[str, Any]:
    """Return the only supported empty Style Policy v2 shape."""

    return {
        "schema_version": STYLE_POLICY_SCHEMA_VERSION,
        "semantic_migration_epoch": STYLE_POLICY_SEMANTIC_MIGRATION_EPOCH,
        "profile_version": profile_version,
        "status": status,
        "language": str(language or "ru"),
        "activation": None,
        "style_policy": {
            "style_core": {block: [] for block in STYLE_BLOCKS},
            "format_overlays": [],
            "sources": [],
            "evidence": [],
        },
    }


def style_policy_content_sha256(profile: dict[str, Any]) -> str:
    """Hash trainable policy content without its activation envelope."""

    return stable_hash(profile.get("style_policy"))


def style_policy_needs_semantic_migration(profile: Any) -> bool:
    """Return whether a structurally-v2 policy predates current semantics."""

    if not isinstance(profile, dict) or profile.get("schema_version") != 2:
        return False
    epoch = profile.get("semantic_migration_epoch", 0)
    if isinstance(epoch, bool) or not isinstance(epoch, int):
        return True
    return epoch < STYLE_POLICY_SEMANTIC_MIGRATION_EPOCH


def migrate_style_policy_semantics(
    profile: dict[str, Any],
    *,
    migrated_at: str,
    source_profile_ref: str,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Apply deterministic, compatibility-only Style Policy v2 migrations.

    The first semantic epoch makes a quality check advisory whenever at least
    one referenced rule is not mandatory. Older validators accepted these
    checks with release-blocking severities; current validators intentionally
    reject that combination. The migration keeps authored rule/evidence data
    intact and records complete hash lineage.
    """

    if not isinstance(profile, dict) or profile.get("schema_version") != 2:
        raise ValueError("style semantic migration requires Style Policy v2")
    before_epoch = profile.get("semantic_migration_epoch", 0)
    if (
        isinstance(before_epoch, bool)
        or not isinstance(before_epoch, int)
        or before_epoch < 0
    ):
        raise ValueError("style semantic migration epoch is invalid")
    if before_epoch > STYLE_POLICY_SEMANTIC_MIGRATION_EPOCH:
        raise ValueError("style semantic migration epoch is newer than runtime")
    if before_epoch == STYLE_POLICY_SEMANTIC_MIGRATION_EPOCH:
        return deepcopy(profile), None

    migrated = deepcopy(profile)
    policy = migrated.get("style_policy")
    if not isinstance(policy, dict):
        raise ValueError("style semantic migration requires a policy object")

    strength_by_rule_id: dict[str, str] = {}

    def collect_rules(blocks: Any) -> None:
        if not isinstance(blocks, dict):
            return
        for block in RULE_BLOCKS:
            rules = blocks.get(block)
            if not isinstance(rules, list):
                continue
            for rule in rules:
                if isinstance(rule, dict) and isinstance(rule.get("rule_id"), str):
                    strength_by_rule_id[rule["rule_id"]] = str(rule.get("strength", ""))

    collect_rules(policy.get("style_core"))
    overlays = policy.get("format_overlays")
    if isinstance(overlays, list):
        for overlay in overlays:
            if isinstance(overlay, dict):
                collect_rules(overlay.get("blocks"))

    changed_checks: list[dict[str, Any]] = []

    def migrate_checks(blocks: Any, prefix: str) -> None:
        if not isinstance(blocks, dict):
            return
        checks = blocks.get("quality_checks")
        if not isinstance(checks, list):
            return
        for index, check in enumerate(checks):
            if not isinstance(check, dict) or check.get("severity") not in {
                "blocker",
                "major",
                "minor",
            }:
                continue
            refs = check.get("rule_refs")
            if not isinstance(refs, list):
                continue
            nonmandatory = sorted({
                str(ref)
                for ref in refs
                if strength_by_rule_id.get(str(ref)) != "mandatory"
            })
            if not nonmandatory:
                continue
            previous_severity = check.get("severity")
            check["severity"] = "advisory"
            changed_checks.append({
                "check_path": f"{prefix}.quality_checks[{index}]",
                "check_id": check.get("check_id"),
                "previous_severity": previous_severity,
                "next_severity": "advisory",
                "nonmandatory_rule_refs": nonmandatory,
            })

    migrate_checks(policy.get("style_core"), "style_policy.style_core")
    if isinstance(overlays, list):
        for index, overlay in enumerate(overlays):
            if isinstance(overlay, dict):
                migrate_checks(
                    overlay.get("blocks"),
                    f"style_policy.format_overlays[{index}].blocks",
                )

    before_profile_sha256 = stable_hash(profile)
    before_policy_sha256 = style_policy_content_sha256(profile)
    before_approved_sha256 = (
        profile.get("activation", {}).get("approved_policy_sha256")
        if isinstance(profile.get("activation"), dict)
        else None
    )
    migrated["semantic_migration_epoch"] = STYLE_POLICY_SEMANTIC_MIGRATION_EPOCH
    version = migrated.get("profile_version", 1)
    migrated["profile_version"] = (
        version + 1
        if isinstance(version, int) and not isinstance(version, bool) and version >= 1
        else 1
    )
    if migrated.get("status") == "active" and isinstance(
        migrated.get("activation"), dict
    ):
        migrated["activation"]["approved_policy_sha256"] = (
            style_policy_content_sha256(migrated)
        )

    blockers = validate_style_policy(migrated)
    if blockers:
        raise ValueError(
            "style semantic migration produced an invalid policy: "
            + ",".join(blockers)
        )
    after_policy_sha256 = style_policy_content_sha256(migrated)
    after_profile_sha256 = stable_hash(migrated)
    lineage = {
        "schema_version": 1,
        "artifact_type": "style_policy_semantic_migration",
        "migration_id": "style-policy-v2-nonmandatory-checks-advisory",
        "source_profile_ref": source_profile_ref,
        "migrated_at": migrated_at,
        "semantic_epoch": {
            "from": before_epoch,
            "to": STYLE_POLICY_SEMANTIC_MIGRATION_EPOCH,
        },
        "changed_quality_checks": changed_checks,
        "lineage": {
            "previous_profile_sha256": before_profile_sha256,
            "migrated_profile_sha256": after_profile_sha256,
            "previous_policy_sha256": before_policy_sha256,
            "migrated_policy_sha256": after_policy_sha256,
        },
        "activation_lineage": {
            "approval_preserved_by_compatibility_migration": (
                migrated.get("status") == "active"
            ),
            "previous_approved_policy_sha256": before_approved_sha256,
            "migrated_approved_policy_sha256": (
                migrated.get("activation", {}).get("approved_policy_sha256")
                if isinstance(migrated.get("activation"), dict)
                else None
            ),
        },
    }
    lineage["lineage_sha256"] = stable_hash(lineage)
    return migrated, lineage


def _is_plain_int(value: Any, *, minimum: int = 0) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def _is_identifier(value: Any) -> bool:
    return isinstance(value, str) and bool(_ID_RE.fullmatch(value))


def _is_selector(value: Any) -> bool:
    if not isinstance(value, str) or not 1 <= len(value) <= 64:
        return False
    return value[0].isalnum() and all(
        character.isalnum() or character in {"_", "-"}
        for character in value
    )


def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and bool(_SHA256_RE.fullmatch(value))


def _text_ok(value: Any, *, maximum: int = 2000) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= maximum


def _timestamp_ok(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _exact_fields(
    value: Any,
    *,
    required: set[str],
    allowed: set[str],
    path: str,
    blockers: list[str],
) -> bool:
    if not isinstance(value, dict):
        blockers.append(f"style_type_object_required:{path}")
        return False
    missing = sorted(required - set(value))
    unknown = sorted(set(value) - allowed)
    blockers.extend(f"style_field_missing:{path}.{field}" for field in missing)
    blockers.extend(f"style_field_unknown:{path}.{field}" for field in unknown)
    return not missing and not unknown


def _string_list(
    value: Any,
    *,
    path: str,
    blockers: list[str],
    maximum_items: int = 30,
    maximum_text: int = 500,
    identifiers: bool = False,
    selectors: bool = False,
    allow_empty: bool = True,
) -> list[str]:
    if not isinstance(value, list):
        blockers.append(f"style_type_array_required:{path}")
        return []
    if not allow_empty and not value:
        blockers.append(f"style_array_nonempty_required:{path}")
    if len(value) > maximum_items:
        blockers.append(f"style_array_too_large:{path}")
    normalized: list[str] = []
    for index, item in enumerate(value):
        valid = (
            _is_identifier(item)
            if identifiers
            else _is_selector(item)
            if selectors
            else _text_ok(item, maximum=maximum_text)
        )
        if not valid:
            blockers.append(f"style_string_invalid:{path}[{index}]")
            continue
        normalized.append(item)
    if len(normalized) != len(set(normalized)):
        blockers.append(f"style_array_duplicates:{path}")
    return normalized


def _selector_values(value: Any) -> set[str]:
    if not isinstance(value, list):
        return set()
    return {
        _normalize_selector(item)
        for item in value
        if isinstance(item, str) and _normalize_selector(item)
    }


def _overlay_conditions_compatible(
    left: dict[str, Any],
    right: dict[str, Any],
) -> bool:
    for dimension in OVERLAY_DIMENSIONS:
        left_values = _selector_values(left.get(dimension))
        right_values = _selector_values(right.get(dimension))
        if left_values and right_values and not left_values & right_values:
            return False
    return True


def _overlay_matches_request(
    applies_to: dict[str, Any],
    request_dimensions: dict[str, list[str]],
) -> bool:
    for dimension in OVERLAY_DIMENSIONS:
        required = _selector_values(applies_to.get(dimension))
        if required and not required & set(request_dimensions[dimension]):
            return False
    return True


def _source_supports_overlay(
    source: dict[str, Any],
    applies_to: dict[str, Any],
) -> bool:
    """Require evidence for every selector dimension claimed by an overlay."""

    contexts = source.get("contexts")
    if not isinstance(contexts, dict):
        return False
    if source.get("source_type") in {"company_brief", "user_feedback"} and all(
        not _selector_values(contexts.get(dimension))
        for dimension in OVERLAY_DIMENSIONS
    ):
        return True
    for dimension in OVERLAY_DIMENSIONS:
        required = _selector_values(applies_to.get(dimension))
        if not required:
            continue
        supported = _selector_values(contexts.get(dimension))
        if not supported or not required & supported:
            return False
    return True


def _directive_blockers(text: str, path: str) -> list[str]:
    return [
        f"style_scope_forbidden_directive:{path}:{code}"
        for code, pattern in _FORBIDDEN_DIRECTIVE_PATTERNS
        if pattern.search(text)
    ]


def find_forbidden_style_directives(profile: dict[str, Any]) -> list[str]:
    """Return scope violations found in actionable Style Policy text."""

    blockers: list[str] = []

    def scan_blocks(blocks: Any, prefix: str) -> None:
        if not isinstance(blocks, dict):
            return
        for block in RULE_BLOCKS:
            values = blocks.get(block, [])
            if not isinstance(values, list):
                continue
            for index, rule in enumerate(values):
                if not isinstance(rule, dict):
                    continue
                for field in (
                    "instruction",
                    "description",
                    "check",
                ):
                    value = rule.get(field)
                    if isinstance(value, str):
                        blockers.extend(
                            _directive_blockers(
                                value,
                                f"{prefix}.{block}[{index}].{field}",
                            )
                        )
                for field in ("applies_to", "exceptions", "pattern_steps"):
                    values_field = rule.get(field, [])
                    if not isinstance(values_field, list):
                        continue
                    for item_index, value in enumerate(values_field):
                        if isinstance(value, str):
                            blockers.extend(
                                _directive_blockers(
                                    value,
                                    f"{prefix}.{block}[{index}].{field}[{item_index}]",
                                )
                            )
        examples = blocks.get("good_examples", [])
        if isinstance(examples, list):
            for index, item in enumerate(examples):
                if not isinstance(item, dict):
                    continue
                function = item.get("function")
                if isinstance(function, str):
                    blockers.extend(
                        _directive_blockers(
                            function,
                            f"{prefix}.good_examples[{index}].function",
                        )
                    )
        anti_patterns = blocks.get("anti_patterns", [])
        if isinstance(anti_patterns, list):
            for index, item in enumerate(anti_patterns):
                if not isinstance(item, dict):
                    continue
                for field in ("description", "repair"):
                    value = item.get(field)
                    if isinstance(value, str):
                        blockers.extend(
                            _directive_blockers(
                                value,
                                f"{prefix}.anti_patterns[{index}].{field}",
                            )
                        )
        checks = blocks.get("quality_checks", [])
        if isinstance(checks, list):
            for index, item in enumerate(checks):
                if not isinstance(item, dict):
                    continue
                for field in ("question", "repair"):
                    value = item.get(field)
                    if isinstance(value, str):
                        blockers.extend(
                            _directive_blockers(
                                value,
                                f"{prefix}.quality_checks[{index}].{field}",
                            )
                        )

    policy = profile.get("style_policy", {})
    if not isinstance(policy, dict):
        return []
    scan_blocks(policy.get("style_core"), "style_policy.style_core")
    overlays = policy.get("format_overlays", [])
    if isinstance(overlays, list):
        for index, overlay in enumerate(overlays):
            if isinstance(overlay, dict):
                label = overlay.get("label")
                if isinstance(label, str):
                    blockers.extend(
                        _directive_blockers(
                            label,
                            f"style_policy.format_overlays[{index}].label",
                        )
                    )
                scan_blocks(
                    overlay.get("blocks"),
                    f"style_policy.format_overlays[{index}].blocks",
                )
    sources = policy.get("sources", [])
    if isinstance(sources, list):
        for index, source in enumerate(sources):
            if not isinstance(source, dict):
                continue
            role = source.get("role")
            if isinstance(role, str):
                blockers.extend(
                    _directive_blockers(
                        role,
                        f"style_policy.sources[{index}].role",
                    )
                )
    return sorted(set(blockers))


def validate_style_policy(profile: Any) -> list[str]:
    """Validate the closed Style Policy v2 contract and all evidence links."""

    blockers: list[str] = []
    root_fields = {
        "schema_version",
        "profile_version",
        "status",
        "language",
        "activation",
        "style_policy",
    }
    if not _exact_fields(
        profile,
        required=root_fields,
        allowed={*root_fields, "semantic_migration_epoch"},
        path="style_policy",
        blockers=blockers,
    ):
        return sorted(set(blockers))
    assert isinstance(profile, dict)
    if profile.get("schema_version") != STYLE_POLICY_SCHEMA_VERSION:
        blockers.append("style_schema_version_invalid")
    epoch = profile.get("semantic_migration_epoch")
    if epoch is not None and (
        isinstance(epoch, bool)
        or not isinstance(epoch, int)
        or epoch != STYLE_POLICY_SEMANTIC_MIGRATION_EPOCH
    ):
        blockers.append("style_semantic_migration_epoch_invalid")
    if not _is_plain_int(profile.get("profile_version"), minimum=1):
        blockers.append("style_profile_version_invalid")
    status = profile.get("status")
    if status not in STYLE_STATUSES:
        blockers.append("style_status_invalid")
    if not _text_ok(profile.get("language"), maximum=32):
        blockers.append("style_language_invalid")

    policy_fields = {"style_core", "format_overlays", "sources", "evidence"}
    policy = profile.get("style_policy")
    if not _exact_fields(
        policy,
        required=policy_fields,
        allowed=policy_fields,
        path="style_policy",
        blockers=blockers,
    ):
        return sorted(set(blockers))
    assert isinstance(policy, dict)

    source_ids: set[str] = set()
    source_by_id: dict[str, dict[str, Any]] = {}
    sources = policy.get("sources")
    if not isinstance(sources, list):
        blockers.append("style_type_array_required:style_policy.sources")
        sources = []
    elif len(sources) > 100:
        blockers.append("style_array_too_large:style_policy.sources")
    for index, source in enumerate(sources):
        path = f"style_policy.sources[{index}]"
        fields = {
            "source_id",
            "source_ref",
            "source_type",
            "content_sha256",
            "role",
            "contexts",
        }
        if not _exact_fields(
            source,
            required=fields,
            allowed=fields,
            path=path,
            blockers=blockers,
        ):
            continue
        source_id = source.get("source_id")
        if not _is_identifier(source_id):
            blockers.append(f"style_source_id_invalid:{path}")
        elif source_id in source_ids:
            blockers.append(f"style_source_id_duplicate:{source_id}")
        else:
            source_ids.add(source_id)
            source_by_id[source_id] = source
        if not _text_ok(source.get("source_ref"), maximum=2048):
            blockers.append(f"style_source_ref_invalid:{path}")
        if source.get("source_type") not in SOURCE_TYPES:
            blockers.append(f"style_source_type_invalid:{path}")
        if not _is_sha256(source.get("content_sha256")):
            blockers.append(f"style_source_hash_invalid:{path}")
        if not _text_ok(source.get("role"), maximum=500):
            blockers.append(f"style_source_role_invalid:{path}")
        contexts = source.get("contexts")
        if _exact_fields(
            contexts,
            required=set(OVERLAY_DIMENSIONS),
            allowed=set(OVERLAY_DIMENSIONS),
            path=f"{path}.contexts",
            blockers=blockers,
        ):
            assert isinstance(contexts, dict)
            for dimension in OVERLAY_DIMENSIONS:
                _string_list(
                    contexts.get(dimension),
                    path=f"{path}.contexts.{dimension}",
                    blockers=blockers,
                    maximum_items=30,
                    selectors=True,
                )

    evidence_by_id: dict[str, dict[str, Any]] = {}
    evidence = policy.get("evidence")
    if not isinstance(evidence, list):
        blockers.append("style_type_array_required:style_policy.evidence")
        evidence = []
    elif len(evidence) > 500:
        blockers.append("style_array_too_large:style_policy.evidence")
    for index, item in enumerate(evidence):
        path = f"style_policy.evidence[{index}]"
        fields = {
            "evidence_id",
            "source_id",
            "excerpt",
            "locator",
            "excerpt_sha256",
        }
        if not _exact_fields(
            item,
            required=fields,
            allowed=fields,
            path=path,
            blockers=blockers,
        ):
            continue
        evidence_id = item.get("evidence_id")
        if not _is_identifier(evidence_id):
            blockers.append(f"style_evidence_id_invalid:{path}")
        elif evidence_id in evidence_by_id:
            blockers.append(f"style_evidence_id_duplicate:{evidence_id}")
        else:
            evidence_by_id[evidence_id] = item
        if item.get("source_id") not in source_ids:
            blockers.append(f"style_evidence_source_unbound:{path}")
        excerpt = item.get("excerpt")
        if not _text_ok(excerpt, maximum=12000):
            blockers.append(f"style_evidence_excerpt_invalid:{path}")
        elif item.get("excerpt_sha256") != sha256_bytes(excerpt.encode("utf-8")):
            blockers.append(f"style_evidence_excerpt_hash_mismatch:{path}")
        if not _text_ok(item.get("locator"), maximum=500):
            blockers.append(f"style_evidence_locator_invalid:{path}")

    rule_ids: set[str] = set()
    core_rule_ids_by_block: dict[str, set[str]] = {
        block: set() for block in RULE_BLOCKS
    }
    example_ids: set[str] = set()
    anti_pattern_ids: set[str] = set()
    quality_check_ids: set[str] = set()
    pending_rule_refs: list[tuple[str, list[str]]] = []
    pending_evidence_refs: list[tuple[str, list[str]]] = []
    pending_examples: list[tuple[str, dict[str, Any]]] = []
    pending_rule_provenance: list[dict[str, Any]] = []
    pending_anti_provenance: list[dict[str, Any]] = []
    pending_quality_checks: list[dict[str, Any]] = []
    rule_evidence_refs_by_id: dict[str, set[str]] = {}
    rule_policy_by_id: dict[str, dict[str, str]] = {}

    def validate_rule(
        rule: Any,
        path: str,
        *,
        overlay: bool,
        block: str,
        overlay_applies_to: dict[str, Any] | None,
    ) -> None:
        fields = {
            "rule_id",
            "instruction",
            "description",
            "applies_to",
            "exceptions",
            "pattern_steps",
            "strength",
            "evidence_refs",
            "origin",
            "check",
            "replaces_rule_ids",
        }
        if not _exact_fields(
            rule,
            required=fields,
            allowed=fields,
            path=path,
            blockers=blockers,
        ):
            return
        rule_id = rule.get("rule_id")
        if not _is_identifier(rule_id):
            blockers.append(f"style_rule_id_invalid:{path}")
        elif rule_id in rule_ids:
            blockers.append(f"style_rule_id_duplicate:{rule_id}")
        else:
            rule_ids.add(rule_id)
            rule_policy_by_id[rule_id] = {
                "strength": str(rule.get("strength", "")),
                "origin": str(rule.get("origin", "")),
            }
            if not overlay:
                core_rule_ids_by_block[block].add(rule_id)
        for field, maximum in (
            ("instruction", 1000),
            ("description", 2000),
            ("check", 1000),
        ):
            if not _text_ok(rule.get(field), maximum=maximum):
                blockers.append(f"style_rule_text_invalid:{path}.{field}")
        _string_list(
            rule.get("applies_to"),
            path=f"{path}.applies_to",
            blockers=blockers,
            maximum_items=30,
            allow_empty=False,
        )
        _string_list(
            rule.get("exceptions"),
            path=f"{path}.exceptions",
            blockers=blockers,
            maximum_items=30,
        )
        _string_list(
            rule.get("pattern_steps"),
            path=f"{path}.pattern_steps",
            blockers=blockers,
            maximum_items=30,
        )
        evidence_refs = _string_list(
            rule.get("evidence_refs"),
            path=f"{path}.evidence_refs",
            blockers=blockers,
            maximum_items=30,
            identifiers=True,
            allow_empty=False,
        )
        pending_evidence_refs.append((path, evidence_refs))
        if isinstance(rule_id, str):
            rule_evidence_refs_by_id[rule_id] = set(evidence_refs)
        pending_rule_provenance.append({
            "path": path,
            "rule_id": rule_id,
            "origin": rule.get("origin"),
            "strength": rule.get("strength"),
            "evidence_refs": evidence_refs,
            "core": not overlay,
            "overlay_applies_to": overlay_applies_to,
        })
        replacements = _string_list(
            rule.get("replaces_rule_ids"),
            path=f"{path}.replaces_rule_ids",
            blockers=blockers,
            maximum_items=30,
            identifiers=True,
        )
        if replacements and not overlay:
            blockers.append(f"style_core_rule_cannot_replace:{path}")
        if overlay:
            for replacement in replacements:
                if replacement not in core_rule_ids_by_block[block]:
                    blockers.append(
                        "style_overlay_replacement_not_core_same_block:"
                        f"{path}:{replacement}"
                    )
        pending_rule_refs.append((f"{path}.replaces_rule_ids", replacements))
        if rule.get("strength") not in RULE_STRENGTHS:
            blockers.append(f"style_rule_strength_invalid:{path}")
        if rule.get("origin") not in RULE_ORIGINS:
            blockers.append(f"style_rule_origin_invalid:{path}")
        if (
            rule.get("strength") == "mandatory"
            and rule.get("origin") == "reference_pattern"
        ):
            blockers.append(
                f"style_mandatory_rule_requires_explicit_provenance:{path}"
            )

    def validate_good_example(item: Any, path: str) -> None:
        fields = {
            "example_id",
            "text",
            "function",
            "evidence_ref",
            "supports_rule_ids",
        }
        if not _exact_fields(
            item,
            required=fields,
            allowed=fields,
            path=path,
            blockers=blockers,
        ):
            return
        example_id = item.get("example_id")
        if not _is_identifier(example_id):
            blockers.append(f"style_example_id_invalid:{path}")
        elif example_id in example_ids:
            blockers.append(f"style_example_id_duplicate:{example_id}")
        else:
            example_ids.add(example_id)
        if not _text_ok(item.get("text"), maximum=12000):
            blockers.append(f"style_example_text_invalid:{path}")
        if not _text_ok(item.get("function"), maximum=1000):
            blockers.append(f"style_example_function_invalid:{path}")
        evidence_ref = item.get("evidence_ref")
        if not _is_identifier(evidence_ref):
            blockers.append(f"style_example_evidence_ref_invalid:{path}")
        else:
            pending_evidence_refs.append((path, [evidence_ref]))
            pending_examples.append((path, item))
        rule_refs = _string_list(
            item.get("supports_rule_ids"),
            path=f"{path}.supports_rule_ids",
            blockers=blockers,
            maximum_items=30,
            identifiers=True,
            allow_empty=False,
        )
        pending_rule_refs.append((f"{path}.supports_rule_ids", rule_refs))

    def validate_anti_pattern(item: Any, path: str) -> None:
        fields = {
            "anti_pattern_id",
            "description",
            "repair",
            "origin",
            "rule_refs",
            "evidence_refs",
        }
        if not _exact_fields(
            item,
            required=fields,
            allowed=fields,
            path=path,
            blockers=blockers,
        ):
            return
        anti_pattern_id = item.get("anti_pattern_id")
        if not _is_identifier(anti_pattern_id):
            blockers.append(f"style_anti_pattern_id_invalid:{path}")
        elif anti_pattern_id in anti_pattern_ids:
            blockers.append(
                f"style_anti_pattern_id_duplicate:{anti_pattern_id}"
            )
        else:
            anti_pattern_ids.add(anti_pattern_id)
        for field in ("description", "repair"):
            if not _text_ok(item.get(field), maximum=2000):
                blockers.append(f"style_anti_pattern_text_invalid:{path}.{field}")
        origin = item.get("origin")
        if origin not in ANTI_PATTERN_ORIGINS:
            blockers.append(f"style_anti_pattern_origin_invalid:{path}")
        rule_refs = _string_list(
            item.get("rule_refs"),
            path=f"{path}.rule_refs",
            blockers=blockers,
            maximum_items=30,
            identifiers=True,
            allow_empty=origin != "derived_from_positive_rule",
        )
        evidence_refs = _string_list(
            item.get("evidence_refs"),
            path=f"{path}.evidence_refs",
            blockers=blockers,
            maximum_items=30,
            identifiers=True,
            allow_empty=False,
        )
        pending_rule_refs.append((f"{path}.rule_refs", rule_refs))
        pending_evidence_refs.append((path, evidence_refs))
        pending_anti_provenance.append({
            "path": path,
            "origin": origin,
            "rule_refs": rule_refs,
            "evidence_refs": evidence_refs,
        })

    def validate_quality_check(item: Any, path: str) -> None:
        fields = {"check_id", "question", "repair", "severity", "rule_refs"}
        if not _exact_fields(
            item,
            required=fields,
            allowed=fields,
            path=path,
            blockers=blockers,
        ):
            return
        check_id = item.get("check_id")
        if not _is_identifier(check_id):
            blockers.append(f"style_quality_check_id_invalid:{path}")
        elif check_id in quality_check_ids:
            blockers.append(f"style_quality_check_id_duplicate:{check_id}")
        else:
            quality_check_ids.add(check_id)
        for field in ("question", "repair"):
            if not _text_ok(item.get(field), maximum=2000):
                blockers.append(f"style_quality_check_text_invalid:{path}.{field}")
        if item.get("severity") not in QUALITY_SEVERITIES:
            blockers.append(f"style_quality_check_severity_invalid:{path}")
        rule_refs = _string_list(
            item.get("rule_refs"),
            path=f"{path}.rule_refs",
            blockers=blockers,
            maximum_items=30,
            identifiers=True,
            allow_empty=False,
        )
        pending_rule_refs.append((f"{path}.rule_refs", rule_refs))
        pending_quality_checks.append({
            "path": path,
            "severity": item.get("severity"),
            "rule_refs": rule_refs,
        })

    def validate_blocks(
        blocks: Any,
        path: str,
        *,
        overlay: bool,
        overlay_applies_to: dict[str, Any] | None = None,
    ) -> None:
        required = set() if overlay else set(STYLE_BLOCKS)
        if not _exact_fields(
            blocks,
            required=required,
            allowed=set(STYLE_BLOCKS),
            path=path,
            blockers=blockers,
        ):
            return
        assert isinstance(blocks, dict)
        if overlay and not blocks:
            blockers.append(f"style_overlay_blocks_empty:{path}")
        for block, items in blocks.items():
            if not isinstance(items, list):
                blockers.append(f"style_type_array_required:{path}.{block}")
                continue
            if len(items) > 100:
                blockers.append(f"style_array_too_large:{path}.{block}")
            for index, item in enumerate(items):
                item_path = f"{path}.{block}[{index}]"
                if block in RULE_BLOCKS:
                    validate_rule(
                        item,
                        item_path,
                        overlay=overlay,
                        block=block,
                        overlay_applies_to=overlay_applies_to,
                    )
                elif block == "good_examples":
                    validate_good_example(item, item_path)
                elif block == "anti_patterns":
                    validate_anti_pattern(item, item_path)
                else:
                    validate_quality_check(item, item_path)

    validate_blocks(
        policy.get("style_core"),
        "style_policy.style_core",
        overlay=False,
    )

    overlay_ids: set[str] = set()
    overlays = policy.get("format_overlays")
    if not isinstance(overlays, list):
        blockers.append("style_type_array_required:style_policy.format_overlays")
        overlays = []
    elif len(overlays) > 100:
        blockers.append("style_array_too_large:style_policy.format_overlays")
    validated_overlays: list[dict[str, Any]] = []
    for index, overlay in enumerate(overlays):
        path = f"style_policy.format_overlays[{index}]"
        fields = {"overlay_id", "label", "applies_to", "blocks"}
        if not _exact_fields(
            overlay,
            required=fields,
            allowed=fields,
            path=path,
            blockers=blockers,
        ):
            continue
        overlay_id = overlay.get("overlay_id")
        if not _is_identifier(overlay_id):
            blockers.append(f"style_overlay_id_invalid:{path}")
        elif overlay_id in overlay_ids:
            blockers.append(f"style_overlay_id_duplicate:{overlay_id}")
        else:
            overlay_ids.add(overlay_id)
        if not _text_ok(overlay.get("label"), maximum=200):
            blockers.append(f"style_overlay_label_invalid:{path}")
        applies_to = overlay.get("applies_to")
        if _exact_fields(
            applies_to,
            required=set(OVERLAY_DIMENSIONS),
            allowed=set(OVERLAY_DIMENSIONS),
            path=f"{path}.applies_to",
            blockers=blockers,
        ):
            assert isinstance(applies_to, dict)
            nonempty_dimensions = 0
            for dimension in OVERLAY_DIMENSIONS:
                values = _string_list(
                    applies_to.get(dimension),
                    path=f"{path}.applies_to.{dimension}",
                    blockers=blockers,
                    maximum_items=30,
                    selectors=True,
                )
                nonempty_dimensions += bool(values)
            if not nonempty_dimensions:
                blockers.append(f"style_overlay_dimensions_empty:{path}.applies_to")
            else:
                validated_overlays.append(overlay)
        validate_blocks(
            overlay.get("blocks"),
            f"{path}.blocks",
            overlay=True,
            overlay_applies_to=(
                applies_to if isinstance(applies_to, dict) else None
            ),
        )

    replacement_owners: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for overlay in validated_overlays:
        for block, items in overlay.get("blocks", {}).items():
            if block not in RULE_BLOCKS or not isinstance(items, list):
                continue
            seen_in_overlay: set[tuple[str, str]] = set()
            for item in items:
                if not isinstance(item, dict):
                    continue
                for replaced_rule_id in item.get("replaces_rule_ids", []):
                    key = (block, str(replaced_rule_id))
                    if key in seen_in_overlay:
                        blockers.append(
                            "style_overlay_duplicate_replacement:"
                            f"{overlay.get('overlay_id')}:{block}:{replaced_rule_id}"
                        )
                        continue
                    seen_in_overlay.add(key)
                    replacement_owners.setdefault(key, []).append(overlay)
    for (block, rule_id), owners in replacement_owners.items():
        for left_index, left in enumerate(owners):
            for right in owners[left_index + 1 :]:
                if _overlay_conditions_compatible(
                    left.get("applies_to", {}),
                    right.get("applies_to", {}),
                ):
                    blockers.append(
                        "style_overlay_static_replacement_conflict:"
                        f"{block}:{rule_id}:{left.get('overlay_id')}:"
                        f"{right.get('overlay_id')}"
                    )

    for path, refs in pending_evidence_refs:
        for ref in refs:
            if ref not in evidence_by_id:
                blockers.append(f"style_evidence_ref_unbound:{path}:{ref}")
    for path, refs in pending_rule_refs:
        for ref in refs:
            if ref not in rule_ids:
                blockers.append(f"style_rule_ref_unbound:{path}:{ref}")
    for record in pending_quality_checks:
        if record["severity"] == "advisory":
            continue
        nonmandatory = [
            ref
            for ref in record["rule_refs"]
            if rule_policy_by_id.get(ref, {}).get("strength") != "mandatory"
        ]
        if nonmandatory:
            blockers.append(
                "style_nonmandatory_rule_check_must_be_advisory:"
                f"{record['path']}:" + ",".join(sorted(nonmandatory))
            )
    for record in pending_rule_provenance:
        path = record["path"]
        evidence_refs = record["evidence_refs"]
        expected_source_type = RULE_ORIGIN_SOURCE_TYPES.get(record["origin"])
        evidence_source_ids: set[str] = set()
        evidence_formats: set[str] = set()
        overlay_supported = False
        for evidence_ref in evidence_refs:
            evidence_item = evidence_by_id.get(evidence_ref)
            if not evidence_item:
                continue
            source_id = str(evidence_item.get("source_id", ""))
            source_item = source_by_id.get(source_id)
            if not source_item:
                continue
            evidence_source_ids.add(source_id)
            contexts = source_item.get("contexts")
            if isinstance(contexts, dict):
                evidence_formats.update(
                    _selector_values(contexts.get("formats"))
                )
            overlay_applies_to = record.get("overlay_applies_to")
            if isinstance(overlay_applies_to, dict) and _source_supports_overlay(
                source_item,
                overlay_applies_to,
            ):
                overlay_supported = True
            if (
                expected_source_type is not None
                and source_item.get("source_type") != expected_source_type
            ):
                blockers.append(
                    "style_rule_origin_source_type_mismatch:"
                    f"{path}:{record['origin']}:{source_id}:"
                    f"{source_item.get('source_type')}"
                )
        if (
            record["core"]
            and record["strength"] == "preferred"
            and record["origin"] == "reference_pattern"
            and len(evidence_source_ids) < 2
        ):
            blockers.append(
                f"style_preferred_core_requires_two_reference_sources:{path}"
            )
        if (
            record["core"]
            and record["strength"] == "preferred"
            and record["origin"] == "reference_pattern"
            and len(evidence_formats) < 2
        ):
            blockers.append(
                f"style_preferred_core_requires_two_reference_formats:{path}"
            )
        if record.get("overlay_applies_to") is not None and not overlay_supported:
            blockers.append(f"style_overlay_rule_evidence_context_mismatch:{path}")
    for record in pending_anti_provenance:
        path = record["path"]
        origin = record["origin"]
        evidence_refs = set(record["evidence_refs"])
        if origin == "derived_from_positive_rule":
            expected_lineage: set[str] = set()
            for rule_ref in record["rule_refs"]:
                expected_lineage.update(rule_evidence_refs_by_id.get(rule_ref, set()))
            if evidence_refs != expected_lineage:
                blockers.append(
                    f"style_derived_anti_evidence_lineage_mismatch:{path}"
                )
            continue
        expected_source_type = ANTI_ORIGIN_SOURCE_TYPES.get(origin)
        for evidence_ref in evidence_refs:
            evidence_item = evidence_by_id.get(evidence_ref)
            if not evidence_item:
                continue
            source_id = str(evidence_item.get("source_id", ""))
            source_item = source_by_id.get(source_id)
            if (
                source_item is not None
                and expected_source_type is not None
                and source_item.get("source_type") != expected_source_type
            ):
                blockers.append(
                    "style_anti_origin_source_type_mismatch:"
                    f"{path}:{origin}:{source_id}:"
                    f"{source_item.get('source_type')}"
                )
    for path, item in pending_examples:
        evidence_item = evidence_by_id.get(str(item.get("evidence_ref")))
        if evidence_item and item.get("text") != evidence_item.get("excerpt"):
            blockers.append(f"style_example_not_exact_evidence:{path}")

    activation = profile.get("activation")
    if status == "active":
        fields = {
            "approved_by",
            "approved_at",
            "approval_ref",
            "approved_policy_sha256",
        }
        if _exact_fields(
            activation,
            required=fields,
            allowed=fields,
            path="activation",
            blockers=blockers,
        ):
            assert isinstance(activation, dict)
            if not _text_ok(activation.get("approved_by"), maximum=200):
                blockers.append("style_activation_actor_invalid")
            if not _timestamp_ok(activation.get("approved_at")):
                blockers.append("style_activation_time_invalid")
            if not _text_ok(activation.get("approval_ref"), maximum=1000):
                blockers.append("style_activation_ref_invalid")
            expected_hash = style_policy_content_sha256(profile)
            if activation.get("approved_policy_sha256") != expected_hash:
                blockers.append("style_activation_policy_hash_mismatch")
        if not rule_ids:
            blockers.append("style_active_policy_has_no_rules")
    elif activation is not None:
        blockers.append("style_inactive_policy_cannot_have_activation")

    blockers.extend(find_forbidden_style_directives(profile))
    return sorted(set(blockers))


def require_valid_style_policy(profile: Any) -> dict[str, Any]:
    blockers = validate_style_policy(profile)
    if blockers:
        raise ValueError("invalid Style Policy v2: " + ",".join(blockers))
    assert isinstance(profile, dict)
    return profile


def extract_style_evidence(source_text: str, requested_excerpt: str) -> dict[str, Any]:
    """Locate a whitespace-normalized request, then return the exact original span."""
    parts = requested_excerpt.split()
    if not parts:
        raise ValueError("style_evidence_excerpt_empty")
    matches = list(re.finditer(r"\s+".join(re.escape(part) for part in parts), source_text))
    if len(matches) != 1:
        raise ValueError("style_evidence_excerpt_missing_or_ambiguous")
    match = matches[0]
    excerpt = source_text[match.start():match.end()]
    return {"excerpt": excerpt, "excerpt_sha256": sha256_bytes(excerpt.encode("utf-8")),
            "locator": f"characters:{match.start()}:{match.end()}",
            "match_policy": "whitespace_normalized_lookup_exact_source_output",
            "source_char_start": match.start(), "source_char_end": match.end()}


def validate_style_source_snapshots(
    profile: dict[str, Any],
    project_pack_root: str | Path,
) -> list[str]:
    """Verify candidate/active evidence against local Project Pack snapshots."""

    structural = validate_style_policy(profile)
    if structural:
        return [f"style_structure:{value}" for value in structural]
    if profile["status"] not in {"candidate", "active"}:
        return []
    pack_root = Path(project_pack_root).resolve()
    source_root = (pack_root / STYLE_SOURCE_DIR).resolve()
    blockers: list[str] = []
    source_text_by_id: dict[str, str] = {}
    for source in profile["style_policy"]["sources"]:
        source_id = source["source_id"]
        source_ref = source["source_ref"]
        relative = Path(source_ref)
        if relative.is_absolute() or ".." in relative.parts:
            blockers.append(f"style_source_ref_not_local_snapshot:{source_id}")
            continue
        source_path = (pack_root / relative).resolve()
        if source_root not in source_path.parents:
            blockers.append(f"style_source_ref_outside_training_snapshots:{source_id}")
            continue
        if not source_path.is_file():
            blockers.append(f"style_source_snapshot_missing:{source_id}")
            continue
        if sha256_file(source_path) != source["content_sha256"]:
            blockers.append(f"style_source_snapshot_hash_mismatch:{source_id}")
            continue
        try:
            source_text_by_id[source_id] = source_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            blockers.append(f"style_source_snapshot_utf8_required:{source_id}")
    for evidence in profile["style_policy"]["evidence"]:
        source_text = source_text_by_id.get(evidence["source_id"])
        if source_text is None:
            continue
        if evidence["excerpt"] not in source_text:
            blockers.append(
                f"style_evidence_excerpt_not_in_snapshot:{evidence['evidence_id']}"
            )
    return sorted(set(blockers))


def activate_style_policy(
    profile: dict[str, Any],
    *,
    approved_by: str,
    approved_at: str,
    approval_ref: str,
) -> dict[str, Any]:
    """Create an active copy bound to explicit approval metadata."""

    candidate = deepcopy(profile)
    candidate["status"] = "candidate"
    candidate["activation"] = None
    require_valid_style_policy(candidate)
    if not _text_ok(approved_by, maximum=200):
        raise ValueError("approved_by is required")
    if not _timestamp_ok(approved_at):
        raise ValueError("approved_at must be a timezone-aware ISO-8601 timestamp")
    if not _text_ok(approval_ref, maximum=1000):
        raise ValueError("approval_ref is required")
    candidate["status"] = "active"
    candidate["activation"] = {
        "approved_by": approved_by.strip(),
        "approved_at": approved_at,
        "approval_ref": approval_ref.strip(),
        "approved_policy_sha256": style_policy_content_sha256(candidate),
    }
    require_valid_style_policy(candidate)
    return candidate


def validate_style_transition(
    previous: dict[str, Any],
    next_profile: dict[str, Any],
) -> list[str]:
    blockers = [
        *(f"previous:{value}" for value in validate_style_policy(previous)),
        *(f"next:{value}" for value in validate_style_policy(next_profile)),
    ]
    if blockers:
        return sorted(set(blockers))
    before_version = previous["profile_version"]
    after_version = next_profile["profile_version"]
    if after_version != before_version + 1:
        blockers.append("style_transition_version_must_advance_once")
    before_status = previous["status"]
    if before_status == "archived":
        blockers.append("style_archived_profile_is_immutable")
    return sorted(set(blockers))


def _normalize_selector(value: str) -> str:
    normalized = re.sub(r"[^\w-]+", "_", value.casefold(), flags=re.UNICODE)
    return normalized.strip("_-")[:64]


def request_style_dimensions(request: dict[str, Any]) -> dict[str, list[str]]:
    field_map = {
        "formats": (
            "family",
            "format",
            "content_format",
            "material_type",
            "content_type",
            "genre",
        ),
        "channels": ("channel",),
        "platforms": ("platform",),
        "audiences": ("audience",),
        "authors": ("author", "author_id"),
    }
    dimensions: dict[str, list[str]] = {}
    for dimension in OVERLAY_DIMENSIONS:
        values: list[str] = []
        for field in field_map[dimension]:
            raw = request.get(field)
            raw_values = raw if isinstance(raw, list) else [raw]
            for item in raw_values:
                if isinstance(item, str) and item.strip():
                    selector = _normalize_selector(item)
                    if selector:
                        values.append(selector)
        dimensions[dimension] = list(dict.fromkeys(values))
    return dimensions


def request_style_selectors(request: dict[str, Any]) -> list[str]:
    """Return a compatibility-only flat view of typed request dimensions."""

    dimensions = request_style_dimensions(request)
    return [
        value
        for dimension in OVERLAY_DIMENSIONS
        for value in dimensions[dimension]
    ]


def _referenced_evidence_ids(blocks: dict[str, list[dict[str, Any]]]) -> set[str]:
    refs: set[str] = set()
    for block in RULE_BLOCKS:
        for item in blocks.get(block, []):
            refs.update(item.get("evidence_refs", []))
    for item in blocks.get("good_examples", []):
        ref = item.get("evidence_ref")
        if isinstance(ref, str):
            refs.add(ref)
    for item in blocks.get("anti_patterns", []):
        refs.update(item.get("evidence_refs", []))
    return refs


def compile_style_instruction_pack(
    profile: dict[str, Any],
    request: dict[str, Any],
    *,
    source_profile_ref: str,
    source_profile_file_sha256: str,
) -> dict[str, Any]:
    """Compile Style Core plus only format overlays relevant to one request."""

    require_valid_style_policy(profile)
    if not _text_ok(source_profile_ref, maximum=2048):
        raise ValueError("source_profile_ref is required")
    if not _is_sha256(source_profile_file_sha256):
        raise ValueError("source_profile_file_sha256 is invalid")
    policy = profile["style_policy"]
    request_dimensions = request_style_dimensions(request)
    selected = [
        overlay
        for overlay in policy["format_overlays"]
        if _overlay_matches_request(overlay["applies_to"], request_dimensions)
    ]
    if profile["status"] == "active":
        replacement_owners: dict[tuple[str, str], str] = {}
        for overlay in selected:
            for block, items in overlay["blocks"].items():
                if block not in RULE_BLOCKS:
                    continue
                for item in items:
                    for replaced_rule_id in item.get("replaces_rule_ids", []):
                        key = (block, replaced_rule_id)
                        previous_owner = replacement_owners.get(key)
                        if previous_owner is not None:
                            raise ValueError(
                                "unresolved Style Policy overlay conflict: "
                                f"{block}:{replaced_rule_id}:"
                                f"{previous_owner},{overlay['overlay_id']}"
                            )
                        replacement_owners[key] = overlay["overlay_id"]
    blocks: dict[str, list[dict[str, Any]]] = {
        block: [] for block in STYLE_BLOCKS
    }
    if profile["status"] == "active":
        blocks = deepcopy(policy["style_core"])
        for overlay in selected:
            for block, items in overlay["blocks"].items():
                if block in RULE_BLOCKS:
                    replacements = {
                        replaced
                        for item in items
                        for replaced in item.get("replaces_rule_ids", [])
                    }
                    if replacements:
                        blocks[block] = [
                            item
                            for item in blocks[block]
                            if item.get("rule_id") not in replacements
                        ]
                blocks[block].extend(deepcopy(items))
    evidence_ids = _referenced_evidence_ids(blocks)
    evidence = [
        deepcopy(item)
        for item in policy["evidence"]
        if item["evidence_id"] in evidence_ids
    ]
    source_ids = {item["source_id"] for item in evidence}
    sources = [
        deepcopy(item)
        for item in policy["sources"]
        if item["source_id"] in source_ids
    ]
    pack = {
        "schema_version": 1,
        "artifact_type": "compiled_style_instruction_pack",
        "source_profile_ref": source_profile_ref,
        "source_profile_file_sha256": source_profile_file_sha256,
        "source_profile_content_sha256": stable_hash(profile),
        "approved_policy_sha256": (
            profile["activation"]["approved_policy_sha256"]
            if profile["status"] == "active"
            else None
        ),
        "profile_version": profile["profile_version"],
        "policy_status": profile["status"],
        "application_status": (
            "applied" if profile["status"] == "active" else "inactive"
        ),
        "request_dimensions": request_dimensions,
        "selected_overlay_ids": [item["overlay_id"] for item in selected],
        "editorial_recommendation_policy": deepcopy(
            EDITORIAL_RECOMMENDATION_POLICY
        ),
        "blocks": blocks,
        "source_bindings": sources,
        "evidence_bindings": evidence,
    }
    pack["compiled_sha256"] = stable_hash(pack)
    return pack


def validate_compiled_style_instruction_pack(
    pack: Any,
    profile: dict[str, Any],
    request: dict[str, Any],
) -> list[str]:
    blockers: list[str] = []
    if not isinstance(pack, dict):
        return ["compiled_style_pack_object_required"]
    source_ref = pack.get("source_profile_ref")
    file_sha = pack.get("source_profile_file_sha256")
    if not isinstance(source_ref, str) or not _is_sha256(file_sha):
        return ["compiled_style_pack_source_binding_invalid"]
    try:
        expected = compile_style_instruction_pack(
            profile,
            request,
            source_profile_ref=source_ref,
            source_profile_file_sha256=file_sha,
        )
    except (TypeError, ValueError) as exc:
        return [f"compiled_style_pack_rebuild_failed:{type(exc).__name__}"]
    if pack != expected:
        blockers.append("compiled_style_pack_not_canonical")
    return blockers

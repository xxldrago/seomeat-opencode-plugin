from __future__ import annotations

from copy import deepcopy
from typing import Any

from .language import punctuation_usage_editorial_rows
from .style import (
    EDITORIAL_RECOMMENDATION_POLICY,
    SUPPORTED_EDITORIAL_RECOMMENDATION_POLICIES,
)
from .utils import stable_hash


WRITER_POLICY_BUNDLE = "writer_policy_bundle"
WRITER_POLICY_COMPONENTS = (
    "style",
    "language",
    "humanization",
    "author",
    "direct_user_and_project_instructions",
)
MANDATORY_NONEMPTY_COMPONENTS = {"style", "language", "humanization", "author"}


def _instruction_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return str(value.get("text") or value.get("instruction") or "").strip()
    return ""


def _instruction_source(value: Any, fallback: str) -> str:
    if isinstance(value, dict):
        source = str(value.get("source") or fallback).strip()
        return source or fallback
    return fallback


def _normalize_instruction_rows(
    values: Any,
    *,
    fallback_source: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if values is None:
        return [], []
    rows = values if isinstance(values, list) else [values]
    editorial: list[dict[str, Any]] = []
    verbatim: list[dict[str, Any]] = []
    for value in rows:
        text = _instruction_text(value)
        if not text:
            continue
        source = _instruction_source(value, fallback_source)
        is_verbatim = (
            isinstance(value, dict)
            and (value.get("exact") is True or value.get("verbatim") is True)
        )
        if is_verbatim:
            verbatim.append({
                "constraint_id": f"verbatim-{len(verbatim) + 1:03d}",
                "text": text,
                "source": source,
                "exact": True,
            })
        else:
            editorial.append({
                "instruction_id": f"editorial-{len(editorial) + 1:03d}",
                "text": text,
                "source": source,
                "exact": False,
            })
    return editorial, verbatim


def normalize_writer_instructions(value: Any) -> dict[str, list[dict[str, Any]]]:
    """Separate flexible writing requests from explicitly exact constraints.

    A phrase such as ``прямая речь автора`` is an editorial direction by
    default. It becomes a verbatim constraint only when the source row sets
    ``exact: true`` or ``verbatim: true``. A plain string remains editorial
    even if a caller placed it under a legacy ``verbatim_constraints`` key.
    """

    payload = value if isinstance(value, dict) else {
        "editorial_instructions": value,
    }
    editorial: list[dict[str, Any]] = []
    verbatim: list[dict[str, Any]] = []
    for field, fallback in (
        ("direct_user_instructions", "user"),
        ("project_instructions", "project"),
        ("editorial_instructions", "request"),
    ):
        flexible, exact = _normalize_instruction_rows(
            payload.get(field),
            fallback_source=fallback,
        )
        editorial.extend(flexible)
        verbatim.extend(exact)
    flexible, explicit_exact = _normalize_instruction_rows(
        payload.get("verbatim_constraints"),
        fallback_source="request",
    )
    editorial.extend(flexible)
    verbatim.extend(explicit_exact)

    for index, row in enumerate(editorial, start=1):
        row["instruction_id"] = f"editorial-{index:03d}"
    for index, row in enumerate(verbatim, start=1):
        row["constraint_id"] = f"verbatim-{index:03d}"
    return {
        "editorial_instructions": editorial,
        "verbatim_constraints": verbatim,
    }


def _component(payload: Any, source_ref: str) -> dict[str, Any]:
    canonical_payload = deepcopy(payload)
    return {
        "source_refs": [source_ref],
        "payload": canonical_payload,
        "payload_sha256": stable_hash(canonical_payload),
    }


def _editorial_rows_with_style_calibration(
    style: Any,
    direct_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Expose the fixed run-local editorial policy before blueprinting.

    The compiled Style Pack owns this policy.  It is copied as flexible
    natural-language guidance, never as exact text, a score or a gate.  An
    arbitrary style payload without the canonical policy keeps the legacy
    behavior and contributes no implicit instructions.
    """

    rows = deepcopy(direct_rows)
    if not isinstance(style, dict):
        return rows
    policy = style.get("editorial_recommendation_policy")
    if not isinstance(policy, dict):
        return rows
    policy_id = str(policy.get("policy_id", ""))
    if policy != SUPPORTED_EDITORIAL_RECOMMENDATION_POLICIES.get(policy_id):
        return rows
    source = f"style:{policy['policy_id']}"
    for recommendation in policy["recommendations"]:
        rows.append({
            "instruction_id": "",
            "text": recommendation["text"],
            "source": source,
            "exact": False,
        })
    for index, row in enumerate(rows, start=1):
        row["instruction_id"] = f"editorial-{index:03d}"
    return rows


def _editorial_rows_with_punctuation_usage(
    language: Any,
    direct_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Append the selected trusted punctuation preset as flexible guidance."""

    rows = deepcopy(direct_rows)
    try:
        punctuation_rows = punctuation_usage_editorial_rows(language)
    except (FileNotFoundError, KeyError, TypeError, ValueError):
        punctuation_rows = []
    for row in punctuation_rows:
        rows.append({
            "instruction_id": "",
            "text": row["text"],
            "source": row["source"],
            "exact": False,
        })
    for index, row in enumerate(rows, start=1):
        row["instruction_id"] = f"editorial-{index:03d}"
    return rows


def _required_punctuation_instruction_ids(
    language: Any,
    editorial_rows: list[dict[str, Any]],
) -> list[str]:
    """Bind strict punctuation guidance as mandatory first-draft input."""

    try:
        punctuation_rows = punctuation_usage_editorial_rows(language)
    except (FileNotFoundError, KeyError, TypeError, ValueError):
        punctuation_rows = []
    if not punctuation_rows or not all(
        str(row.get("source", "")).endswith(":strict")
        for row in punctuation_rows
    ):
        return []
    strict_texts = {str(row["text"]) for row in punctuation_rows}
    return [
        str(row["instruction_id"])
        for row in editorial_rows
        if row.get("text") in strict_texts
        and str(row.get("source", "")).endswith(":strict")
    ]


def _required_editorial_instruction_ids(
    language: Any,
    direct_rows: list[dict[str, Any]],
    editorial_rows: list[dict[str, Any]],
) -> list[str]:
    """Make every explicit user/project instruction terminally auditable."""

    direct_ids = [
        str(row["instruction_id"])
        for row in editorial_rows[: len(direct_rows)]
    ]
    punctuation_ids = _required_punctuation_instruction_ids(
        language,
        editorial_rows,
    )
    return list(dict.fromkeys([*direct_ids, *punctuation_ids]))


def build_writer_policy_bundle(
    style: Any,
    language: Any,
    humanization: Any,
    author: Any,
    instructions: Any,
    *,
    source_refs: dict[str, str] | None = None,
) -> dict[str, Any]:
    refs = source_refs or {}
    normalized_instructions = normalize_writer_instructions(instructions)
    editorial_instructions = _editorial_rows_with_style_calibration(
        style,
        normalized_instructions["editorial_instructions"],
    )
    editorial_instructions = _editorial_rows_with_punctuation_usage(
        language,
        editorial_instructions,
    )
    required_editorial_ids = _required_editorial_instruction_ids(
        language,
        normalized_instructions["editorial_instructions"],
        editorial_instructions,
    )
    payloads = {
        "style": style,
        "language": language,
        "humanization": humanization,
        "author": author,
        "direct_user_and_project_instructions": normalized_instructions,
    }
    components = {
        name: _component(payloads[name], refs.get(name, f"inline:{name}"))
        for name in WRITER_POLICY_COMPONENTS
    }
    bundle = {
        "schema_version": 1,
        "artifact_type": WRITER_POLICY_BUNDLE,
        "components": components,
        "editorial_instructions": editorial_instructions,
        "verbatim_constraints": normalized_instructions[
            "verbatim_constraints"
        ],
        "application": {
            "required_before": ["build-content-blueprint", "write-content"],
            "apply_during_first_draft": True,
            "at_most_one_post_writer_editorial_semantic_pass": True,
            "required_editorial_instruction_ids": required_editorial_ids,
            "punctuation_repair_contract": {
                "required_when_strict_gate_fails": bool(
                    _required_punctuation_instruction_ids(
                        language,
                        editorial_instructions,
                    )
                ),
                "strategy": "rebuild_affected_sentences",
                "mechanical_deletion_or_glyph_substitution_forbidden": True,
                "preserve": [
                    "facts",
                    "semantic_terms",
                    "citations",
                    "protected_spans",
                    "rhetorical_intent",
                ],
                "recheck_scope": "affected_blocks_plus_global_semantic_coverage",
            },
        },
    }
    bundle["bundle_sha256"] = stable_hash(bundle)
    return bundle


def validate_writer_policy_bundle(value: Any) -> dict[str, Any]:
    blockers: list[str] = []
    if not isinstance(value, dict):
        return {
            "status": "fail",
            "blockers": ["writer_policy_bundle_object_required"],
        }
    if value.get("schema_version") != 1:
        blockers.append("writer_policy_bundle_schema_invalid")
    if value.get("artifact_type") != WRITER_POLICY_BUNDLE:
        blockers.append("writer_policy_bundle_type_invalid")
    expected_top_level = {
        "schema_version",
        "artifact_type",
        "components",
        "editorial_instructions",
        "verbatim_constraints",
        "application",
        "bundle_sha256",
    }
    if set(value) != expected_top_level:
        blockers.append("writer_policy_bundle_shape_invalid")
    components = value.get("components")
    if not isinstance(components, dict) or set(components) != set(
        WRITER_POLICY_COMPONENTS
    ):
        blockers.append("writer_policy_bundle_components_invalid")
        components = {}
    for name in WRITER_POLICY_COMPONENTS:
        component = components.get(name)
        if not isinstance(component, dict) or set(component) != {
            "source_refs",
            "payload",
            "payload_sha256",
        }:
            blockers.append(f"writer_policy_component_shape_invalid:{name}")
            continue
        refs = component.get("source_refs")
        if (
            not isinstance(refs, list)
            or not refs
            or any(not isinstance(ref, str) or not ref.strip() for ref in refs)
        ):
            blockers.append(f"writer_policy_component_sources_invalid:{name}")
        if component.get("payload_sha256") != stable_hash(
            component.get("payload")
        ):
            blockers.append(f"writer_policy_component_hash_mismatch:{name}")
        payload = component.get("payload")
        if name in MANDATORY_NONEMPTY_COMPONENTS and (
            payload is None
            or payload == ""
            or payload == []
            or payload == {}
        ):
            blockers.append(f"writer_policy_component_empty:{name}")

    normalized = normalize_writer_instructions(
        components.get("direct_user_and_project_instructions", {}).get("payload")
        if isinstance(components, dict)
        else {}
    )
    style_payload = components.get("style", {}).get("payload")
    expected_editorial = _editorial_rows_with_style_calibration(
        style_payload,
        normalized["editorial_instructions"],
    )
    expected_editorial = _editorial_rows_with_punctuation_usage(
        components.get("language", {}).get("payload"),
        expected_editorial,
    )
    if value.get("editorial_instructions") != expected_editorial:
        blockers.append("writer_policy_editorial_instructions_mismatch")
    if value.get("verbatim_constraints") != normalized[
        "verbatim_constraints"
    ]:
        blockers.append("writer_policy_verbatim_constraints_mismatch")
    for row in value.get("verbatim_constraints", []):
        if not isinstance(row, dict) or row.get("exact") is not True:
            blockers.append("writer_policy_verbatim_constraint_not_explicit")
            break
    application = value.get("application")
    expected_required_ids = _required_editorial_instruction_ids(
        components.get("language", {}).get("payload"),
        normalized["editorial_instructions"],
        expected_editorial,
    )
    expected_punctuation_ids = _required_punctuation_instruction_ids(
        components.get("language", {}).get("payload"),
        expected_editorial,
    )
    expected_repair_contract = {
        "required_when_strict_gate_fails": bool(expected_punctuation_ids),
        "strategy": "rebuild_affected_sentences",
        "mechanical_deletion_or_glyph_substitution_forbidden": True,
        "preserve": [
            "facts",
            "semantic_terms",
            "citations",
            "protected_spans",
            "rhetorical_intent",
        ],
        "recheck_scope": "affected_blocks_plus_global_semantic_coverage",
    }
    if not isinstance(application, dict) or not (
        set(application.get("required_before", []))
        == {"build-content-blueprint", "write-content"}
        and application.get("apply_during_first_draft") is True
        and application.get("at_most_one_post_writer_editorial_semantic_pass") is True
        and application.get("required_editorial_instruction_ids")
        == expected_required_ids
        and application.get("punctuation_repair_contract")
        == expected_repair_contract
    ):
        blockers.append("writer_policy_bundle_application_invalid")
    claimed = value.get("bundle_sha256")
    unhashed = dict(value)
    unhashed.pop("bundle_sha256", None)
    if claimed != stable_hash(unhashed):
        blockers.append("writer_policy_bundle_hash_mismatch")
    return {
        "status": "pass" if not blockers else "fail",
        "blockers": sorted(set(blockers)),
        "bundle_sha256": claimed,
    }

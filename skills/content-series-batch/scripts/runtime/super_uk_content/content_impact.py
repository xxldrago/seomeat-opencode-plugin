from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from .utils import sha256_bytes, stable_hash


PROSE_PROJECTION_VERSION = "visual-neutral-v1"
SURFACE_PROJECTION_VERSION = "safe-typography-v1"
IMPACT_CLASSES = ("unchanged", "visual_only", "surface_only", "prose")

ALL_EVIDENCE = (
    "prose_qa",
    "language_qa",
    "fact_qa",
    "semantic_qa",
    "visual_qa",
    "document_qa",
    "final_acceptance",
)
ALL_STEPS = (
    "write-content",
    "edit-content",
    "fact-check-claims",
    "verify-commercial-page",
    "verify-semantic-output",
    "verify-content-series",
    "plan-content-visuals",
    "verify-content-visuals",
    "final-quality-check",
    "build-material-report",
    "reflect-on-run",
)

IMPACT_POLICY: dict[str, dict[str, tuple[str, ...]]] = {
    "unchanged": {
        "affected_scopes": (),
        "preserved_evidence": ALL_EVIDENCE,
        "invalidated_evidence": (),
        "preserved_steps": ALL_STEPS,
        "invalidated_steps": (),
    },
    "visual_only": {
        "affected_scopes": ("visual", "document", "final"),
        "preserved_evidence": (
            "prose_qa",
            "language_qa",
            "fact_qa",
            "semantic_qa",
        ),
        "invalidated_evidence": (
            "visual_qa",
            "document_qa",
            "final_acceptance",
        ),
        "preserved_steps": (
            "write-content",
            "edit-content",
            "fact-check-claims",
            "verify-commercial-page",
            "verify-semantic-output",
            "verify-content-series",
            "plan-content-visuals",
        ),
        "invalidated_steps": (
            "verify-content-visuals",
            "final-quality-check",
            "build-material-report",
            "reflect-on-run",
        ),
    },
    "surface_only": {
        "affected_scopes": ("visual", "document", "final"),
        "preserved_evidence": (
            "prose_qa",
            "language_qa",
            "fact_qa",
            "semantic_qa",
        ),
        "invalidated_evidence": (
            "visual_qa",
            "document_qa",
            "final_acceptance",
        ),
        "preserved_steps": (
            "write-content",
            "edit-content",
            "fact-check-claims",
            "verify-commercial-page",
            "verify-semantic-output",
            "verify-content-series",
            "plan-content-visuals",
        ),
        "invalidated_steps": (
            "verify-content-visuals",
            "final-quality-check",
            "build-material-report",
            "reflect-on-run",
        ),
    },
    "prose": {
        "affected_scopes": (
            "prose",
            "language",
            "fact",
            "semantic",
            "document",
            "final",
        ),
        "preserved_evidence": ("visual_qa",),
        "invalidated_evidence": (
            "prose_qa",
            "language_qa",
            "fact_qa",
            "semantic_qa",
            "document_qa",
            "final_acceptance",
        ),
        "preserved_steps": (
            "fact-check-claims",
            "verify-content-visuals",
        ),
        "invalidated_steps": (
            "write-content",
            "edit-content",
            "verify-commercial-page",
            "verify-semantic-output",
            "verify-content-series",
            "plan-content-visuals",
            "final-quality-check",
            "build-material-report",
            "reflect-on-run",
        ),
    },
}

SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
REFERENCE_DEFINITION_RE = re.compile(
    r"^[ \t]{0,3}\[([^\]\r\n]+)\]:[ \t]*.*?(?:\r?\n)?$"
)
HTML_TAG_NAME_RE = re.compile(r"^<\s*/?\s*([A-Za-z][A-Za-z0-9:-]*)")
VISUAL_HTML_TAGS = frozenset({"img", "picture", "source", "figure"})


def _document_bytes(document: str | bytes) -> bytes:
    if isinstance(document, bytes):
        raw = document
    elif isinstance(document, str):
        try:
            raw = document.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ValueError("document must be valid UTF-8 text") from exc
    else:
        raise TypeError("document must be str or bytes")
    try:
        raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("document bytes must be valid UTF-8") from exc
    return raw


def _is_escaped(text: str, index: int) -> bool:
    backslashes = 0
    cursor = index - 1
    while cursor >= 0 and text[cursor] == "\\":
        backslashes += 1
        cursor -= 1
    return backslashes % 2 == 1


def _matching_square_bracket(text: str, opening: int) -> int | None:
    depth = 0
    for index in range(opening, len(text)):
        if _is_escaped(text, index):
            continue
        if text[index] == "[":
            depth += 1
        elif text[index] == "]":
            depth -= 1
            if depth == 0:
                return index
    return None


def _matching_parenthesis(text: str, opening: int) -> int | None:
    depth = 0
    quote: str | None = None
    for index in range(opening, len(text)):
        character = text[index]
        if _is_escaped(text, index):
            continue
        if quote is not None:
            if character == quote:
                quote = None
            continue
        if character in {'"', "'"}:
            quote = character
        elif character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            if depth == 0:
                return index
    return None


def _html_tag_end(text: str, opening: int) -> int | None:
    quote: str | None = None
    for index in range(opening + 1, len(text)):
        character = text[index]
        if quote is not None:
            if character == quote:
                quote = None
            continue
        if character in {'"', "'"}:
            quote = character
        elif character == ">":
            return index
    return None


def _normalize_reference_label(value: str) -> str:
    return " ".join(value.replace("\\", "").split()).casefold()


def _strip_inline_visual_markup(
    line: str,
    known_reference_labels: set[str],
) -> tuple[str, set[str]]:
    output: list[str] = []
    image_reference_labels: set[str] = set()
    index = 0
    while index < len(line):
        character = line[index]
        if character == "`" and not _is_escaped(line, index):
            run_end = index + 1
            while run_end < len(line) and line[run_end] == "`":
                run_end += 1
            delimiter = line[index:run_end]
            closing = line.find(delimiter, run_end)
            if closing == -1:
                output.append(line[index:])
                break
            output.append(line[index : closing + len(delimiter)])
            index = closing + len(delimiter)
            continue

        if (
            character == "!"
            and index + 1 < len(line)
            and line[index + 1] == "["
            and not _is_escaped(line, index)
        ):
            alt_end = _matching_square_bracket(line, index + 1)
            if alt_end is not None:
                alt = line[index + 2 : alt_end]
                cursor = alt_end + 1
                if cursor < len(line) and line[cursor] == "(":
                    destination_end = _matching_parenthesis(line, cursor)
                    if destination_end is not None:
                        index = destination_end + 1
                        continue
                elif cursor < len(line) and line[cursor] == "[":
                    label_end = _matching_square_bracket(line, cursor)
                    if label_end is not None:
                        label = line[cursor + 1 : label_end] or alt
                        image_reference_labels.add(
                            _normalize_reference_label(label)
                        )
                        index = label_end + 1
                        continue
                else:
                    normalized_alt = _normalize_reference_label(alt)
                    if normalized_alt in known_reference_labels:
                        image_reference_labels.add(normalized_alt)
                        index = alt_end + 1
                        continue

        if character == "<" and not _is_escaped(line, index):
            tag_end = _html_tag_end(line, index)
            if tag_end is not None:
                tag = line[index : tag_end + 1]
                match = HTML_TAG_NAME_RE.match(tag)
                if match and match.group(1).casefold() in VISUAL_HTML_TAGS:
                    index = tag_end + 1
                    continue
                output.append(tag)
                index = tag_end + 1
                continue

        output.append(character)
        index += 1
    return "".join(output), image_reference_labels


def _fence_transition(
    line: str,
    fence: tuple[str, int] | None,
) -> tuple[tuple[str, int] | None, bool]:
    match = FENCE_RE.match(line)
    if match is None:
        return fence, fence is not None
    marker = match.group(1)
    marker_state = (marker[0], len(marker))
    if fence is None:
        return marker_state, True
    if marker_state[0] == fence[0] and marker_state[1] >= fence[1]:
        return None, True
    return fence, True


def _reference_labels(text: str) -> set[str]:
    labels: set[str] = set()
    fence: tuple[str, int] | None = None
    for line in text.splitlines(keepends=True):
        next_fence, protected = _fence_transition(line, fence)
        if protected:
            fence = next_fence
            continue
        match = REFERENCE_DEFINITION_RE.match(line)
        if match:
            labels.add(_normalize_reference_label(match.group(1)))
    return labels


def _without_visual_markup(text: str) -> str:
    known_reference_labels = _reference_labels(text)
    image_reference_labels: set[str] = set()
    first_pass: list[str] = []
    fence: tuple[str, int] | None = None
    for line in text.splitlines(keepends=True):
        next_fence, protected = _fence_transition(line, fence)
        if protected:
            first_pass.append(line)
            fence = next_fence
            continue
        stripped, labels = _strip_inline_visual_markup(
            line,
            known_reference_labels,
        )
        first_pass.append(stripped)
        image_reference_labels.update(labels)

    projection: list[str] = []
    fence = None
    for line in first_pass:
        next_fence, protected = _fence_transition(line, fence)
        if protected:
            projection.append(line)
            fence = next_fence
            continue
        match = REFERENCE_DEFINITION_RE.match(line)
        if match and _normalize_reference_label(
            match.group(1)
        ) in image_reference_labels:
            continue
        projection.append(line)
    return "".join(projection)


def _canonical_prose_projection(text: str) -> bytes:
    visual_neutral = _without_visual_markup(
        text.replace("\r\n", "\n").replace("\r", "\n")
    )
    canonical_lines: list[str] = []
    previous_blank = True
    for line in visual_neutral.split("\n"):
        normalized = re.sub(r"[ \t]+", " ", line).strip()
        if not normalized:
            if not previous_blank:
                canonical_lines.append("")
            previous_blank = True
            continue
        canonical_lines.append(normalized)
        previous_blank = False
    while canonical_lines and not canonical_lines[-1]:
        canonical_lines.pop()
    return "\n".join(canonical_lines).encode("utf-8")


def _canonical_surface_projection(text: str) -> bytes:
    """Normalize only presentation-safe typography and Markdown list glyphs.

    Commas, colons, sentence boundaries, heading levels, numbers and words are
    deliberately preserved.  The projection therefore cannot hide a lexical,
    structural or meaning-bearing punctuation edit behind a cheap recheck.
    """

    visual_neutral = _without_visual_markup(
        text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    )
    canonical_lines: list[str] = []
    previous_blank = True
    for line in visual_neutral.split("\n"):
        # Treat the three ordinary unordered-list markers as one Markdown
        # presentation choice while preserving indentation and list content.
        normalized = re.sub(r"^(\s*)[-+*](\s+)", r"\1•\2", line)
        # Quote-glyph and spaced-dash substitutions are typography.  Hyphens
        # inside words and punctuation with semantic force stay untouched.
        normalized = normalized.translate(
            str.maketrans({
                "«": '"',
                "»": '"',
                "„": '"',
                "“": '"',
                "”": '"',
            })
        )
        normalized = re.sub(r"(?<=\s)[-–—](?=\s)", "—", normalized)
        normalized = re.sub(r"[ \t]+", " ", normalized).strip()
        if not normalized:
            if not previous_blank:
                canonical_lines.append("")
            previous_blank = True
            continue
        canonical_lines.append(normalized)
        previous_blank = False
    while canonical_lines and not canonical_lines[-1]:
        canonical_lines.pop()
    return "\n".join(canonical_lines).encode("utf-8")


def content_hashes(document: str | bytes) -> dict[str, Any]:
    """Return exact-document and visual-neutral prose hashes.

    ``document_sha256`` binds the exact UTF-8 bytes supplied by the caller.
    ``prose_sha256`` binds a deterministic projection that removes only
    Markdown images, their reference definitions and the HTML visual tags
    ``img``, ``picture``, ``source`` and ``figure`` outside code spans.
    """

    raw = _document_bytes(document)
    text = raw.decode("utf-8-sig")
    prose = _canonical_prose_projection(text)
    surface = _canonical_surface_projection(text)
    return {
        "prose_projection_version": PROSE_PROJECTION_VERSION,
        "surface_projection_version": SURFACE_PROJECTION_VERSION,
        "document_sha256": sha256_bytes(raw),
        "prose_sha256": sha256_bytes(prose),
        "surface_sha256": sha256_bytes(surface),
        "document_byte_size": len(raw),
        "prose_projection_byte_size": len(prose),
        "surface_projection_byte_size": len(surface),
    }


def _impact_class(before: dict[str, Any], after: dict[str, Any]) -> str:
    if before["document_sha256"] == after["document_sha256"]:
        return "unchanged"
    if before["prose_sha256"] == after["prose_sha256"]:
        return "visual_only"
    if before["surface_sha256"] == after["surface_sha256"]:
        return "surface_only"
    return "prose"


def classify_content_impact(
    before_document: str | bytes,
    after_document: str | bytes,
) -> dict[str, Any]:
    """Classify a document change and return deterministic invalidation policy."""

    before = content_hashes(before_document)
    after = content_hashes(after_document)
    impact_class = _impact_class(before, after)
    policy = IMPACT_POLICY[impact_class]
    report = {
        "schema_version": 1,
        "artifact_type": "content_impact_report",
        "impact_class": impact_class,
        "before": before,
        "after": after,
        "change_flags": {
            "document_changed": (
                before["document_sha256"] != after["document_sha256"]
            ),
            "prose_changed": before["prose_sha256"] != after["prose_sha256"],
            "surface_changed": (
                before["surface_sha256"] != after["surface_sha256"]
            ),
        },
        "affected_scopes": list(policy["affected_scopes"]),
        "evidence": {
            "preserved": list(policy["preserved_evidence"]),
            "invalidated": list(policy["invalidated_evidence"]),
        },
        "steps": {
            "preserved": list(policy["preserved_steps"]),
            "invalidated": list(policy["invalidated_steps"]),
        },
    }
    report["report_sha256"] = stable_hash(report)
    return report


def validate_content_impact_report(value: Any) -> dict[str, Any]:
    """Validate the closed runtime shape, hash binding and policy projection."""

    blockers: list[str] = []
    if not isinstance(value, dict):
        return {
            "status": "fail",
            "blockers": ["content_impact_report_object_required"],
        }
    expected_keys = {
        "schema_version",
        "artifact_type",
        "impact_class",
        "before",
        "after",
        "change_flags",
        "affected_scopes",
        "evidence",
        "steps",
        "report_sha256",
    }
    if set(value) != expected_keys:
        blockers.append("content_impact_report_shape_invalid")
    if value.get("schema_version") != 1:
        blockers.append("content_impact_report_schema_invalid")
    if value.get("artifact_type") != "content_impact_report":
        blockers.append("content_impact_report_type_invalid")

    states: dict[str, dict[str, Any]] = {}
    state_keys = {
        "prose_projection_version",
        "surface_projection_version",
        "document_sha256",
        "prose_sha256",
        "surface_sha256",
        "document_byte_size",
        "prose_projection_byte_size",
        "surface_projection_byte_size",
    }
    for side in ("before", "after"):
        state = value.get(side)
        if not isinstance(state, dict) or set(state) != state_keys:
            blockers.append(f"content_impact_state_shape_invalid:{side}")
            continue
        states[side] = state
        if state.get("prose_projection_version") != PROSE_PROJECTION_VERSION:
            blockers.append(f"content_impact_projection_version_invalid:{side}")
        if state.get("surface_projection_version") != SURFACE_PROJECTION_VERSION:
            blockers.append(
                f"content_impact_surface_projection_version_invalid:{side}"
            )
        for field in ("document_sha256", "prose_sha256", "surface_sha256"):
            if not isinstance(state.get(field), str) or not SHA256_RE.fullmatch(
                state[field]
            ):
                blockers.append(f"content_impact_hash_invalid:{side}:{field}")
        for field in (
            "document_byte_size",
            "prose_projection_byte_size",
            "surface_projection_byte_size",
        ):
            size = state.get(field)
            if not isinstance(size, int) or isinstance(size, bool) or size < 0:
                blockers.append(f"content_impact_size_invalid:{side}:{field}")

    impact_class = value.get("impact_class")
    if impact_class not in IMPACT_CLASSES:
        blockers.append("content_impact_class_invalid")
    elif len(states) == 2:
        expected_class = _impact_class(states["before"], states["after"])
        if impact_class != expected_class:
            blockers.append("content_impact_class_hash_mismatch")
        expected_flags = {
            "document_changed": expected_class != "unchanged",
            "prose_changed": expected_class in {"surface_only", "prose"},
            "surface_changed": expected_class == "prose",
        }
        if value.get("change_flags") != expected_flags:
            blockers.append("content_impact_change_flags_invalid")

    if impact_class in IMPACT_POLICY:
        policy = IMPACT_POLICY[impact_class]
        if value.get("affected_scopes") != list(policy["affected_scopes"]):
            blockers.append("content_impact_scopes_invalid")
        evidence = value.get("evidence")
        expected_evidence = {
            "preserved": list(policy["preserved_evidence"]),
            "invalidated": list(policy["invalidated_evidence"]),
        }
        if evidence != expected_evidence:
            blockers.append("content_impact_evidence_policy_invalid")
        steps = value.get("steps")
        expected_steps = {
            "preserved": list(policy["preserved_steps"]),
            "invalidated": list(policy["invalidated_steps"]),
        }
        if steps != expected_steps:
            blockers.append("content_impact_step_policy_invalid")

    claimed = value.get("report_sha256")
    unhashed = deepcopy(value)
    unhashed.pop("report_sha256", None)
    if not isinstance(claimed, str) or not SHA256_RE.fullmatch(claimed):
        blockers.append("content_impact_report_hash_invalid")
    elif claimed != stable_hash(unhashed):
        blockers.append("content_impact_report_hash_mismatch")
    return {
        "status": "pass" if not blockers else "fail",
        "blockers": sorted(set(blockers)),
        "report_sha256": claimed,
    }

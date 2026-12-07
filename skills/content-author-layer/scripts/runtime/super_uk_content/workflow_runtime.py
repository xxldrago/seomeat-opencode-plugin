from __future__ import annotations

from datetime import datetime, timezone
from difflib import SequenceMatcher
from html.parser import HTMLParser
from itertools import combinations
from pathlib import Path
import re
from typing import Any

from .content_impact import classify_content_impact
from .morphology import check_semantic_coverage
from .semantic_redundancy import segment_markdown
from .utils import read_data, sha256_bytes, stable_hash, write_json


HOST_TELEMETRY_FILE = "inputs/host-model-telemetry.json"

PERFORMANCE_STAGE_BUDGETS: tuple[dict[str, Any], ...] = (
    {
        "stage_id": "import_and_normalization",
        "budget_seconds": 30,
        "step_ids": {
            "detect-seo-tz-format",
            "parse-seomeat-task-report",
            "parse-seomeat-general-report",
            "parse-seomeat-recommended-phrases-report",
            "normalize-seo-tz-contract",
            "build-semantic-query-set",
        },
    },
    {
        "stage_id": "semantic_fitness_and_architecture",
        "budget_seconds": 180,
        "step_ids": {
            "select-semantic-fitness",
            "analyze-semantic-architecture",
            "design-semantic-strategy",
        },
    },
    {
        "stage_id": "research",
        "budget_seconds": 180,
        "step_ids": {
            "research-semantic-competitors",
            "research-content-evidence",
        },
    },
    {
        "stage_id": "writing_and_editing",
        "budget_seconds": 300,
        "step_ids": {
            "build-content-blueprint",
            "write-content",
            "edit-content",
        },
    },
    {
        "stage_id": "seo_acceptance",
        "budget_seconds": 120,
        "step_ids": {"verify-semantic-output"},
    },
    {
        "stage_id": "final_acceptance_and_delivery",
        "budget_seconds": 120,
        "step_ids": {
            "final-quality-check",
            "plan-content-visuals",
            "verify-content-visuals",
            "render-delivery-html",
            "build-material-report",
        },
    },
)

_HTML_BLOCK_TAGS = frozenset({
    "p",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "li",
    "blockquote",
})
_MARKDOWN_BLOCK_RE = re.compile(
    r"^(?:#{1,6}\s+|[-+*]\s+|\d+[.)]\s+|>\s*)"
)
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-ZА-ЯЁ0-9])")
_WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9]+", re.UNICODE)


def _normalized_visible_text(value: str) -> str:
    return " ".join(_WORD_RE.findall(value.casefold()))


class _VisibleBlockParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._depth = 0
        self._parts: list[str] = []
        self.blocks: list[dict[str, str]] = []
        self._kind = "paragraph"
        self._source_tag = "p"

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        del attrs
        normalized = tag.casefold()
        if normalized not in _HTML_BLOCK_TAGS:
            return
        if self._depth == 0:
            self._parts = []
            self._kind = "heading" if normalized.startswith("h") else "paragraph"
            self._source_tag = normalized
        self._depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() not in _HTML_BLOCK_TAGS or self._depth == 0:
            return
        self._depth -= 1
        if self._depth == 0:
            text = " ".join("".join(self._parts).split())
            if text:
                self.blocks.append({
                    "kind": self._kind,
                    "source_tag": self._source_tag,
                    "text": text,
                })
            self._parts = []

    def handle_data(self, data: str) -> None:
        if self._depth:
            self._parts.append(data)


def _visible_content_blocks(text: str) -> list[dict[str, str]]:
    """Extract stable prose blocks from either HTML or Markdown/plain text."""

    if re.search(r"<(?:p|h[1-6]|li|blockquote)\b", text, re.IGNORECASE):
        parser = _VisibleBlockParser()
        parser.feed(text)
        parser.close()
        blocks = parser.blocks
    else:
        blocks = []
        paragraph: list[str] = []

        def flush() -> None:
            if not paragraph:
                return
            value = " ".join(" ".join(paragraph).split())
            if value:
                blocks.append({"kind": "paragraph", "text": value})
            paragraph.clear()

        for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            line = raw_line.strip()
            if not line:
                flush()
                continue
            if re.match(r"^#{1,6}\s+", line):
                flush()
                marker = re.match(r"^(#{1,6})\s+", line)
                blocks.append({
                    "kind": "heading",
                    "source_tag": f"h{len(marker.group(1)) if marker else 2}",
                    "text": re.sub(r"^#{1,6}\s+", "", line).strip(),
                })
            elif _MARKDOWN_BLOCK_RE.match(line):
                flush()
                source_tag = "blockquote" if line.startswith(">") else "li"
                blocks.append({
                    "kind": "paragraph",
                    "source_tag": source_tag,
                    "text": _MARKDOWN_BLOCK_RE.sub("", line).strip(),
                })
            else:
                paragraph.append(line)
        flush()
    return [
        {**row, "normalized": _normalized_visible_text(row["text"])}
        for row in blocks
        if (
            row["kind"] == "heading"
            and bool(_normalized_visible_text(row["text"]))
        )
        or len(_normalized_visible_text(row["text"])) >= 12
    ]


def _unique_update_blocks(text: str) -> tuple[list[dict[str, str]], int]:
    """Collapse exact responsive/template duplicates for update ownership."""

    blocks = _visible_content_blocks(text)
    unique: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for row in blocks:
        signature = (
            row["kind"],
            str(row.get("source_tag") or ""),
            row["normalized"],
        )
        if signature in seen:
            continue
        seen.add(signature)
        unique.append(row)
    return unique, len(blocks) - len(unique)


def _owned_update_blocks(
    text: str,
) -> tuple[list[dict[str, str]], int, int]:
    blocks, duplicate_count = _unique_update_blocks(text)
    first_h1 = next(
        (
            index
            for index, row in enumerate(blocks)
            if str(row.get("source_tag") or "").casefold() == "h1"
        ),
        None,
    )
    if first_h1 is None:
        return blocks, duplicate_count, 0
    owned = [
        row
        for index, row in enumerate(blocks)
        if not (
            index < first_h1
            and str(row.get("source_tag") or "").casefold() == "li"
        )
    ]
    return owned, duplicate_count, len(blocks) - len(owned)


def build_update_editable_seed(source_text: str) -> str:
    """Project an immutable page snapshot into an editable Markdown baseline."""

    lines: list[str] = []
    blocks, _, _ = _owned_update_blocks(source_text)
    for block in blocks:
        tag = str(block.get("source_tag") or "p").casefold()
        if block["kind"] == "heading":
            level = int(tag[1]) if re.fullmatch(r"h[1-6]", tag) else 2
            lines.append(f"{'#' * level} {block['text']}")
        elif tag == "li":
            lines.append(f"- {block['text']}")
        elif tag == "blockquote":
            lines.append(f"> {block['text']}")
        else:
            lines.append(block["text"])
    return "\n\n".join(lines).strip()


def build_update_preservation_manifest(source_text: str) -> dict[str, Any]:
    blocks, duplicate_count, navigation_count = _owned_update_blocks(source_text)
    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "update_preservation_baseline",
        "source_content_sha256": sha256_bytes(source_text.encode("utf-8")),
        "block_count": len(blocks),
        "heading_count": sum(row["kind"] == "heading" for row in blocks),
        "visible_character_count": sum(len(row["normalized"]) for row in blocks),
        "collapsed_exact_duplicate_block_count": duplicate_count,
        "excluded_pre_h1_navigation_block_count": navigation_count,
        "blocks": [
            {
                "block_id": f"source-block-{index:04d}",
                "kind": row["kind"],
                "text_sha256": stable_hash(row["normalized"]),
                "text": row["text"],
            }
            for index, row in enumerate(blocks, start=1)
        ],
    }
    payload["manifest_sha256"] = stable_hash(payload)
    return payload


def evaluate_update_preservation(
    baseline_text: str,
    candidate_text: str,
) -> dict[str, Any]:
    """Reject wholesale rewrites while allowing ordered local edits and additions."""

    (
        baseline,
        baseline_duplicate_count,
        baseline_navigation_count,
    ) = _owned_update_blocks(baseline_text)
    (
        candidate,
        candidate_duplicate_count,
        candidate_navigation_count,
    ) = _owned_update_blocks(candidate_text)
    matches: list[dict[str, Any]] = []
    cursor = 0
    for source_index, source in enumerate(baseline):
        best: tuple[float, int] | None = None
        for candidate_index in range(cursor, len(candidate)):
            target = candidate[candidate_index]
            if source["kind"] == "heading" and target["kind"] != "heading":
                continue
            ratio = SequenceMatcher(
                None,
                source["normalized"],
                target["normalized"],
                autojunk=False,
            ).ratio()
            threshold = 0.72 if source["kind"] == "heading" else 0.56
            if ratio >= threshold and (best is None or ratio > best[0]):
                best = (ratio, candidate_index)
                if ratio >= 0.98:
                    break
        if best is None:
            continue
        ratio, candidate_index = best
        matches.append({
            "source_block_id": f"source-block-{source_index + 1:04d}",
            "candidate_block_index": candidate_index + 1,
            "similarity": round(ratio, 4),
            "kind": source["kind"],
        })
        cursor = candidate_index + 1

    baseline_characters = sum(len(row["normalized"]) for row in baseline)
    preserved_characters = sum(
        int(
            len(baseline[int(row["source_block_id"].rsplit("-", 1)[1]) - 1]["normalized"])
            * float(row["similarity"])
        )
        for row in matches
    )
    block_ratio = len(matches) / len(baseline) if baseline else 1.0
    character_ratio = (
        preserved_characters / baseline_characters
        if baseline_characters
        else 1.0
    )
    heading_total = sum(row["kind"] == "heading" for row in baseline)
    heading_matches = sum(row["kind"] == "heading" for row in matches)
    heading_ratio = heading_matches / heading_total if heading_total else 1.0
    blockers: list[str] = []
    if len(baseline) >= 6:
        if len(candidate) < max(3, int(len(baseline) * 0.4)):
            blockers.append("update_candidate_structure_collapsed")
        if block_ratio < 0.5:
            blockers.append("update_preserved_block_ratio_below_minimum")
        if character_ratio < 0.58:
            blockers.append("update_preserved_character_ratio_below_minimum")
    if heading_total >= 2 and heading_ratio < 0.5:
        blockers.append("update_heading_retention_below_minimum")
    if len(baseline) >= 4 and matches:
        tail_ids = {
            f"source-block-{index:04d}"
            for index in range(max(1, len(baseline) - 2), len(baseline) + 1)
        }
        tail_positions = [
            int(row["candidate_block_index"])
            for row in matches
            if row["source_block_id"] in tail_ids
        ]
        if tail_positions and max(tail_positions) < max(1, int(len(candidate) * 0.7)):
            blockers.append("update_tail_anchor_displaced_by_appended_repair")
    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "update_preservation_report",
        "status": "pass" if not blockers else "fail",
        "baseline_content_sha256": sha256_bytes(baseline_text.encode("utf-8")),
        "candidate_content_sha256": sha256_bytes(candidate_text.encode("utf-8")),
        "metrics": {
            "baseline_block_count": len(baseline),
            "candidate_block_count": len(candidate),
            "matched_block_count": len(matches),
            "preserved_block_ratio": round(block_ratio, 4),
            "preserved_character_ratio": round(character_ratio, 4),
            "heading_retention_ratio": round(heading_ratio, 4),
            "added_or_replaced_block_count": max(0, len(candidate) - len(matches)),
            "baseline_exact_duplicate_block_count": baseline_duplicate_count,
            "candidate_exact_duplicate_block_count": candidate_duplicate_count,
            "baseline_pre_h1_navigation_block_count": baseline_navigation_count,
            "candidate_pre_h1_navigation_block_count": candidate_navigation_count,
        },
        "policy": {
            "minimum_preserved_block_ratio": 0.5,
            "minimum_preserved_character_ratio": 0.58,
            "minimum_heading_retention_ratio": 0.5,
            "tail_anchor_must_remain_in_final_30_percent": True,
        },
        "repair_scope": "edit_only_unmatched_or_low_similarity_blocks",
        "unmatched_source_samples": [
            {
                "source_block_id": f"source-block-{index + 1:04d}",
                "kind": row["kind"],
                "text": row["text"][:240],
            }
            for index, row in enumerate(baseline)
            if f"source-block-{index + 1:04d}" not in {
                match["source_block_id"] for match in matches
            }
        ][:8],
        "matches": matches,
        "blockers": sorted(set(blockers)),
    }
    payload["report_sha256"] = stable_hash(payload)
    return payload


def evaluate_prose_shape(text: str) -> dict[str, Any]:
    """Catch only egregious collapse, repetitive rhythm, and oversized preambles."""

    blocks = _visible_content_blocks(text)
    prose_blocks = [row for row in blocks if row["kind"] == "paragraph"]
    visible_text = " ".join(row["text"] for row in prose_blocks)
    sentences = [
        sentence.strip()
        for sentence in _SENTENCE_RE.split(visible_text)
        if len(_normalized_visible_text(sentence)) >= 12
    ]
    opener_counts: dict[str, int] = {}
    for sentence in sentences:
        words = _WORD_RE.findall(sentence.casefold())[:4]
        if len(words) == 4:
            opener = " ".join(words)
            opener_counts[opener] = opener_counts.get(opener, 0) + 1
    repeated_opener_count = max(opener_counts.values(), default=0)
    first_heading_index = next(
        (index for index, row in enumerate(blocks) if row["kind"] == "heading"),
        None,
    )
    intro_characters = (
        sum(len(row["normalized"]) for row in blocks[:first_heading_index])
        if first_heading_index is not None
        else 0
    )
    total_characters = sum(len(row["normalized"]) for row in blocks)
    blockers: list[str] = []
    if len(visible_text) >= 1200 and len(prose_blocks) <= 1:
        blockers.append("prose_shape_long_single_paragraph")
    if (
        len(sentences) >= 12
        and repeated_opener_count >= 5
        and repeated_opener_count * 4 >= len(sentences)
    ):
        blockers.append("prose_shape_repeated_sentence_opening")
    if (
        total_characters >= 4000
        and intro_characters >= 1800
        and intro_characters * 4 > total_characters
    ):
        blockers.append("prose_shape_oversized_preamble")
    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "prose_shape_report",
        "status": "pass" if not blockers else "fail",
        "content_sha256": sha256_bytes(text.encode("utf-8")),
        "metrics": {
            "block_count": len(blocks),
            "prose_block_count": len(prose_blocks),
            "sentence_count": len(sentences),
            "largest_repeated_four_word_opener_count": repeated_opener_count,
            "intro_character_count": intro_characters,
            "visible_character_count": total_characters,
        },
        "blockers": sorted(set(blockers)),
    }
    payload["report_sha256"] = stable_hash(payload)
    return payload


def _without_hash(value: dict[str, Any], field: str) -> dict[str, Any]:
    return {key: item for key, item in value.items() if key != field}


def _parse_timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"host_telemetry_{field}_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"host_telemetry_{field}_invalid") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"host_telemetry_{field}_timezone_required")
    return parsed.astimezone(timezone.utc)


def _token_value(value: Any, field: str) -> int | None:
    if value is None or value == "unavailable":
        return None
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"host_telemetry_{field}_invalid")
    return value


def normalize_host_telemetry_event(event: Any) -> dict[str, Any]:
    if not isinstance(event, dict):
        raise ValueError("host_telemetry_event_object_required")
    event_type = str(event.get("event_type") or "model_call").strip()
    if event_type not in {"model_call", "subagent", "deterministic_step"}:
        raise ValueError("host_telemetry_event_type_invalid")
    step_id = str(event.get("step_id") or "").strip()
    call_id = str(event.get("call_id") or "").strip()
    if not step_id or not call_id:
        raise ValueError("host_telemetry_step_and_call_id_required")
    started = _parse_timestamp(event.get("started_at"), "started_at")
    finished = _parse_timestamp(event.get("finished_at"), "finished_at")
    if finished < started:
        raise ValueError("host_telemetry_time_order_invalid")
    tokens = event.get("tokens") if isinstance(event.get("tokens"), dict) else {}
    normalized_tokens = {
        "input": _token_value(tokens.get("input"), "input_tokens"),
        "cache_read": _token_value(tokens.get("cache_read"), "cache_read_tokens"),
        "output": _token_value(tokens.get("output"), "output_tokens"),
        "reasoning": _token_value(tokens.get("reasoning"), "reasoning_tokens"),
    }
    context_bytes = event.get("context_bytes")
    if context_bytes is not None and (
        not isinstance(context_bytes, int)
        or isinstance(context_bytes, bool)
        or context_bytes < 0
    ):
        raise ValueError("host_telemetry_context_bytes_invalid")
    subagents = event.get("subagent_ids", [])
    if not isinstance(subagents, list) or any(
        not isinstance(value, str) or not value.strip() for value in subagents
    ):
        raise ValueError("host_telemetry_subagent_ids_invalid")
    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "host_model_telemetry_event",
        "event_type": event_type,
        "step_id": step_id,
        "call_id": call_id,
        "model": str(event.get("model") or "unavailable").strip(),
        "reasoning_effort": str(
            event.get("reasoning_effort") or "unavailable"
        ).strip(),
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "duration_ms": int((finished - started).total_seconds() * 1000),
        "context_bytes": context_bytes,
        "tokens": normalized_tokens,
        "token_reporting": (
            "available"
            if any(value is not None for value in normalized_tokens.values())
            else "unavailable"
        ),
        "subagent_ids": list(dict.fromkeys(value.strip() for value in subagents)),
        "retry_number": int(event.get("retry_number") or 0),
        "retry_reason": (
            str(event["retry_reason"]).strip()
            if event.get("retry_reason") is not None
            else None
        ),
    }
    if payload["retry_number"] < 0:
        raise ValueError("host_telemetry_retry_number_invalid")
    payload["event_sha256"] = stable_hash(payload)
    return payload


def _telemetry_summary(events: list[dict[str, Any]]) -> dict[str, Any]:
    totals = {"input": 0, "cache_read": 0, "output": 0, "reasoning": 0}
    available = {key: False for key in totals}
    for event in events:
        for key in totals:
            value = event.get("tokens", {}).get(key)
            if isinstance(value, int):
                totals[key] += value
                available[key] = True
    return {
        "event_count": len(events),
        "model_call_count": sum(
            event.get("event_type") == "model_call" for event in events
        ),
        "subagent_event_count": sum(
            event.get("event_type") == "subagent" for event in events
        ),
        "retry_count": sum(int(event.get("retry_number") or 0) for event in events),
        "duration_ms": sum(int(event.get("duration_ms") or 0) for event in events),
        "tokens": {
            key: totals[key] if available[key] else None for key in totals
        },
    }


def record_host_telemetry(run_root: str | Path, event: Any) -> dict[str, Any]:
    root = Path(run_root).resolve()
    if not (root / "status.yaml").is_file():
        raise ValueError(f"run_root_missing:{root}")
    normalized = normalize_host_telemetry_event(event)
    path = root / HOST_TELEMETRY_FILE
    if path.is_file():
        ledger = read_data(path)
        if not isinstance(ledger, dict):
            raise ValueError("host_telemetry_ledger_invalid")
        claimed = ledger.get("ledger_sha256")
        if claimed != stable_hash(_without_hash(ledger, "ledger_sha256")):
            raise ValueError("host_telemetry_ledger_hash_mismatch")
        events = ledger.get("events")
        if not isinstance(events, list):
            raise ValueError("host_telemetry_events_invalid")
    else:
        events = []
    existing = {
        (row.get("step_id"), row.get("call_id")): row
        for row in events
        if isinstance(row, dict)
    }
    key = (normalized["step_id"], normalized["call_id"])
    if key in existing and existing[key] != normalized:
        raise ValueError("host_telemetry_call_id_conflict")
    if key not in existing:
        events.append(normalized)
    ledger = {
        "schema_version": 1,
        "artifact_type": "host_model_telemetry_ledger",
        "run_id": root.name,
        "events": events,
        "summary": _telemetry_summary(events),
    }
    ledger["ledger_sha256"] = stable_hash(ledger)
    write_json(path, ledger)
    return ledger


def host_telemetry_report(run_root: str | Path) -> dict[str, Any]:
    root = Path(run_root).resolve()
    path = root / HOST_TELEMETRY_FILE
    if not path.is_file():
        return {
            "schema_version": 1,
            "artifact_type": "host_model_telemetry_report",
            "status": "unavailable",
            "summary": _telemetry_summary([]),
            "steps": [],
            "performance_target": {
                "total_budget_seconds": 900,
                "target_range_minutes": [10, 15],
                "stage_budgets_are_observational": True,
            },
            "stages": [],
        }
    ledger = read_data(path)
    if ledger.get("ledger_sha256") != stable_hash(
        _without_hash(ledger, "ledger_sha256")
    ):
        raise ValueError("host_telemetry_ledger_hash_mismatch")
    all_step_ids = list(dict.fromkeys(event["step_id"] for event in ledger["events"]))
    stage_rows: list[dict[str, Any]] = []
    accounted_step_ids: set[str] = set()
    for stage in PERFORMANCE_STAGE_BUDGETS:
        stage_step_ids = set(stage["step_ids"])
        stage_events = [
            event
            for event in ledger["events"]
            if event["step_id"] in stage_step_ids
        ]
        if not stage_events:
            continue
        accounted_step_ids.update(stage_step_ids)
        summary = _telemetry_summary(stage_events)
        budget_ms = int(stage["budget_seconds"]) * 1000
        stage_rows.append({
            "stage_id": stage["stage_id"],
            "budget_seconds": stage["budget_seconds"],
            "observed_step_ids": list(dict.fromkeys(
                event["step_id"] for event in stage_events
            )),
            **summary,
            "over_budget": summary["duration_ms"] > budget_ms,
            "remaining_budget_ms": budget_ms - summary["duration_ms"],
        })
    ungrouped_events = [
        event
        for event in ledger["events"]
        if event["step_id"] not in accounted_step_ids
    ]
    if ungrouped_events:
        stage_rows.append({
            "stage_id": "runtime_and_other",
            "budget_seconds": None,
            "observed_step_ids": list(dict.fromkeys(
                event["step_id"] for event in ungrouped_events
            )),
            **_telemetry_summary(ungrouped_events),
            "over_budget": None,
            "remaining_budget_ms": None,
        })
    return {
        "schema_version": 1,
        "artifact_type": "host_model_telemetry_report",
        "status": "observed",
        "summary": ledger["summary"],
        "steps": [
            {
                "step_id": step_id,
                **_telemetry_summary([
                    event for event in ledger["events"]
                    if event["step_id"] == step_id
                ]),
            }
            for step_id in all_step_ids
        ],
        "performance_target": {
            "total_budget_seconds": 900,
            "target_range_minutes": [10, 15],
            "stage_budgets_are_observational": True,
        },
        "stages": stage_rows,
        "ledger_sha256": ledger["ledger_sha256"],
    }


def build_content_block_manifest(text: str) -> dict[str, Any]:
    units = segment_markdown(text)
    blocks = [
        {
            "block_id": unit["unit_id"],
            "position": unit["position"],
            "heading": unit.get("heading"),
            "content_sha256": unit["text_sha256"],
            "source_span": unit.get("source_span"),
        }
        for unit in units
    ]
    payload = {
        "schema_version": 1,
        "artifact_type": "content_block_manifest",
        "content_sha256": sha256_bytes(text.encode("utf-8")),
        "blocks": blocks,
    }
    payload["manifest_sha256"] = stable_hash(payload)
    return payload


def build_term_lock_manifest(
    text: str,
    requirements: list[dict[str, Any]],
    language: str = "ru",
    *,
    accepted_semantic_rows: list[dict[str, Any]] | None = None,
    origin_content_sha256: str | None = None,
    lock_revision: int = 1,
    promoted_after_step_id: str = "baseline",
    previous_manifest_sha256: str | None = None,
) -> dict[str, Any]:
    coverage = check_semantic_coverage(text, requirements, language)
    locks_by_id: dict[str, dict[str, Any]] = {}
    for row in coverage.get("rows", []):
        evidence = row.get("primary_evidence")
        if row.get("covered") is not True or not isinstance(evidence, dict):
            continue
        item_id = str(row.get("item_id") or "")
        if not item_id:
            continue
        locks_by_id[item_id] = {
            "item_id": item_id,
            "item_type": row.get("item_type"),
            "text": row.get("text"),
            "match_method": row.get("match_method"),
            "evidence_quote": evidence.get("matched_text"),
            "section_h2": evidence.get("section_h2"),
            "char_start": evidence.get("char_start"),
            "char_end": evidence.get("char_end"),
            "minimum_occurrences": 1,
            "closure_basis": "deterministic_lexical_or_morphological",
        }
    for row in accepted_semantic_rows or []:
        if not isinstance(row, dict) or row.get("closure_proven") is not True:
            continue
        if row.get("final_status") != "covered":
            continue
        item_id = str(row.get("item_id") or "")
        if not item_id or item_id in locks_by_id:
            continue
        review = row.get("semantic_review")
        quote = review.get("evidence_quote") if isinstance(review, dict) else None
        location = (
            review.get("evidence_location")
            if isinstance(review, dict)
            and isinstance(review.get("evidence_location"), dict)
            else None
        )
        if not isinstance(quote, str) or not quote.strip():
            continue
        quote = quote.strip()
        if quote.casefold() not in text.casefold():
            continue
        locks_by_id[item_id] = {
            "item_id": item_id,
            "item_type": row.get("item_type"),
            "text": row.get("text"),
            "match_method": "semantic_verified_span",
            "evidence_quote": quote,
            "section_h2": (
                location.get("section_h2") or location.get("section")
                if location is not None
                else None
            ),
            "char_start": location.get("character_start") if location else None,
            "char_end": location.get("character_end") if location else None,
            "minimum_occurrences": 1,
            "closure_basis": "semantic_verified_span",
        }
    locks = [locks_by_id[item_id] for item_id in sorted(locks_by_id)]
    baseline_content_sha256 = sha256_bytes(text.encode("utf-8"))
    payload = {
        "schema_version": 1,
        "artifact_type": "semantic_term_lock_manifest",
        "language": language,
        "origin_content_sha256": (
            origin_content_sha256 or baseline_content_sha256
        ),
        "baseline_content_sha256": baseline_content_sha256,
        "block_manifest": build_content_block_manifest(text),
        "locks": locks,
        "lock_count": len(locks),
        "lock_revision": lock_revision,
        "promoted_after_step_id": promoted_after_step_id,
        "previous_manifest_sha256": previous_manifest_sha256,
        "policy": {
            "full_deterministic_rescan_after_every_edit": True,
            "model_rechecks_only_changed_blocks": True,
            "locked_item_removal_blocks_patch": True,
            "accepted_content_expands_locks": True,
        },
    }
    payload["manifest_sha256"] = stable_hash(payload)
    return payload


def validate_term_lock_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(manifest, dict):
        raise ValueError("term_lock_manifest_object_required")
    if manifest.get("artifact_type") != "semantic_term_lock_manifest":
        raise ValueError("term_lock_manifest_type_invalid")
    if manifest.get("manifest_sha256") != stable_hash(
        _without_hash(manifest, "manifest_sha256")
    ):
        raise ValueError("term_lock_manifest_hash_mismatch")
    block_manifest = manifest.get("block_manifest")
    if not isinstance(block_manifest, dict):
        raise ValueError("term_lock_block_manifest_required")
    if (
        block_manifest.get("content_sha256")
        != manifest.get("baseline_content_sha256")
    ):
        raise ValueError("term_lock_baseline_block_hash_mismatch")
    locks = manifest.get("locks")
    if not isinstance(locks, list):
        raise ValueError("term_lock_rows_required")
    item_ids = [
        str(row.get("item_id") or "")
        for row in locks
        if isinstance(row, dict)
    ]
    if (
        len(item_ids) != len(locks)
        or any(not item_id for item_id in item_ids)
        or len(set(item_ids)) != len(item_ids)
    ):
        raise ValueError("term_lock_item_ids_invalid")
    if manifest.get("lock_count") != len(locks):
        raise ValueError("term_lock_count_mismatch")
    revision = manifest.get("lock_revision", 1)
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        raise ValueError("term_lock_revision_invalid")
    origin = manifest.get(
        "origin_content_sha256",
        manifest.get("baseline_content_sha256"),
    )
    if not isinstance(origin, str) or len(origin) != 64:
        raise ValueError("term_lock_origin_hash_invalid")
    return manifest


def validate_term_lock_transition(
    manifest: dict[str, Any],
    candidate_text: str,
) -> dict[str, Any]:
    validate_term_lock_manifest(manifest)
    candidate_content_sha256 = sha256_bytes(candidate_text.encode("utf-8"))
    manifest_sha256 = str(manifest["manifest_sha256"])
    if candidate_content_sha256 == manifest.get("baseline_content_sha256"):
        incremental = build_incremental_recheck_plan(
            manifest["block_manifest"],
            manifest["block_manifest"],
            before_text_sha256=candidate_content_sha256,
        )
        pair_count = len(incremental.pop("redundancy_pairs", []))
        incremental["redundancy_pair_count"] = pair_count
        incremental.pop("plan_sha256", None)
        incremental["plan_sha256"] = stable_hash(incremental)
        result = {
            "schema_version": 1,
            "artifact_type": "semantic_term_lock_transition",
            "status": "pass",
            "lost_item_ids": [],
            "locked_item_count": int(manifest.get("lock_count") or 0),
            "baseline_manifest_sha256": manifest_sha256,
            "candidate_content_sha256": candidate_content_sha256,
            "full_deterministic_rescan_performed": False,
            "identity_check_performed": True,
            "model_review_scope": "none",
            "incremental_recheck": incremental,
        }
        result["transition_sha256"] = stable_hash(result)
        return result
    lexical_locks = [
        row for row in manifest.get("locks", [])
        if isinstance(row, dict)
        and row.get("closure_basis") != "semantic_verified_span"
    ]
    semantic_span_locks = [
        row for row in manifest.get("locks", [])
        if isinstance(row, dict)
        and row.get("closure_basis") == "semantic_verified_span"
    ]
    requirements = [
        {
            "item_id": row["item_id"],
            "item_type": row["item_type"],
            "text": row["text"],
            "planned_action": "implement_or_improve",
        }
        for row in lexical_locks
    ]
    coverage = check_semantic_coverage(
        candidate_text,
        requirements,
        str(manifest.get("language") or "ru"),
    )
    rows = {
        str(row.get("item_id") or ""): row
        for row in coverage.get("rows", [])
        if isinstance(row, dict)
    }
    lost = sorted(
        requirement["item_id"]
        for requirement in requirements
        if rows.get(requirement["item_id"], {}).get("covered") is not True
    )
    for lock in semantic_span_locks:
        quote = str(lock.get("evidence_quote") or "").strip()
        minimum = max(1, int(lock.get("minimum_occurrences") or 1))
        if not quote or candidate_text.casefold().count(quote.casefold()) < minimum:
            lost.append(str(lock.get("item_id") or ""))
    lost = sorted(set(value for value in lost if value))
    incremental = build_incremental_recheck_plan(
        manifest["block_manifest"],
        build_content_block_manifest(candidate_text),
        before_text_sha256=manifest["baseline_content_sha256"],
        after_text=candidate_text,
    )
    pair_count = len(incremental.pop("redundancy_pairs", []))
    incremental["redundancy_pair_count"] = pair_count
    incremental.pop("plan_sha256", None)
    incremental["plan_sha256"] = stable_hash(incremental)
    result = {
        "schema_version": 1,
        "artifact_type": "semantic_term_lock_transition",
        "status": "pass" if not lost else "fail",
        "lost_item_ids": lost,
        "locked_item_count": len(requirements),
        "baseline_manifest_sha256": manifest_sha256,
        "candidate_content_sha256": candidate_content_sha256,
        "full_deterministic_rescan_performed": True,
        "identity_check_performed": False,
        "model_review_scope": incremental["model_review_scope"],
        "incremental_recheck": incremental,
    }
    result["transition_sha256"] = stable_hash(result)
    return result


def promote_term_lock_manifest(
    text: str,
    requirements: list[dict[str, Any]],
    previous_manifest: dict[str, Any] | None = None,
    language: str = "ru",
    *,
    promoted_after_step_id: str,
    previous_transition: dict[str, Any] | None = None,
    accepted_semantic_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    previous_locks: list[dict[str, Any]] = []
    previous_ids: set[str] = set()
    origin_content_sha256: str | None = None
    previous_manifest_sha256: str | None = None
    lock_revision = 1
    if previous_manifest is not None:
        validate_term_lock_manifest(previous_manifest)
        candidate_content_sha256 = sha256_bytes(text.encode("utf-8"))
        transition = previous_transition
        transition_valid = bool(
            isinstance(transition, dict)
            and transition.get("artifact_type")
            == "semantic_term_lock_transition"
            and transition.get("status") == "pass"
            and transition.get("baseline_manifest_sha256")
            == previous_manifest.get("manifest_sha256")
            and transition.get("candidate_content_sha256")
            == candidate_content_sha256
            and transition.get("transition_sha256")
            == stable_hash(_without_hash(transition, "transition_sha256"))
        )
        if not transition_valid:
            transition = validate_term_lock_transition(previous_manifest, text)
        if transition.get("status") != "pass":
            raise ValueError(
                "semantic_term_lock_promotion_violation:"
                + ",".join(transition.get("lost_item_ids", []))
            )
        previous_locks = [
            row for row in previous_manifest.get("locks", [])
            if isinstance(row, dict)
        ]
        previous_ids = {
            str(row.get("item_id") or "") for row in previous_locks
        }
        origin_content_sha256 = str(previous_manifest.get(
            "origin_content_sha256",
            previous_manifest.get("baseline_content_sha256"),
        ))
        previous_manifest_sha256 = str(previous_manifest["manifest_sha256"])
        lock_revision = int(previous_manifest.get("lock_revision", 1)) + 1

    merged_requirements: dict[str, dict[str, Any]] = {}
    merged_semantic_rows: list[dict[str, Any]] = []
    for row in previous_locks:
        item_id = str(row.get("item_id") or "")
        if item_id:
            merged_requirements[item_id] = {
                "item_id": item_id,
                "item_type": row.get("item_type"),
                "text": row.get("text"),
                "planned_action": "implement_or_improve",
            }
            if row.get("closure_basis") == "semantic_verified_span":
                merged_semantic_rows.append({
                    "item_id": item_id,
                    "item_type": row.get("item_type"),
                    "text": row.get("text"),
                    "final_status": "covered",
                    "closure_proven": True,
                    "semantic_review": {
                        "evidence_quote": row.get("evidence_quote"),
                    },
                })
    for row in requirements:
        if not isinstance(row, dict):
            continue
        item_id = str(row.get("item_id") or "")
        if item_id and item_id not in merged_requirements:
            merged_requirements[item_id] = row

    merged_semantic_rows.extend(
        row for row in (accepted_semantic_rows or []) if isinstance(row, dict)
    )

    promoted = build_term_lock_manifest(
        text,
        list(merged_requirements.values()),
        language,
        accepted_semantic_rows=merged_semantic_rows,
        origin_content_sha256=origin_content_sha256,
        lock_revision=lock_revision,
        promoted_after_step_id=promoted_after_step_id,
        previous_manifest_sha256=previous_manifest_sha256,
    )
    promoted_ids = {
        str(row.get("item_id") or "") for row in promoted.get("locks", [])
        if isinstance(row, dict)
    }
    lost = sorted(previous_ids - promoted_ids)
    if lost:
        raise ValueError(
            "semantic_term_lock_promotion_lost_items:" + ",".join(lost)
        )
    return promoted


def build_incremental_recheck_plan(
    before_manifest: dict[str, Any],
    after_manifest: dict[str, Any],
    *,
    before_text_sha256: str | None = None,
    after_text: str | None = None,
    before_text: str | None = None,
) -> dict[str, Any]:
    before_blocks = [
        row for row in before_manifest.get("blocks", []) if isinstance(row, dict)
    ]
    after_blocks = [
        row for row in after_manifest.get("blocks", []) if isinstance(row, dict)
    ]
    before_rows = {row["block_id"]: row for row in before_blocks}
    after_rows = {row["block_id"]: row for row in after_blocks}

    unmatched_before = set(range(len(before_blocks)))
    matched: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for after in after_blocks:
        after_heading = _normalized_visible_text(str(after.get("heading") or ""))
        match_index = next(
            (
                index
                for index in sorted(unmatched_before)
                if _normalized_visible_text(
                    str(before_blocks[index].get("heading") or "")
                ) == after_heading
            ),
            None,
        )
        if match_index is None:
            continue
        unmatched_before.remove(match_index)
        matched.append((before_blocks[match_index], after))

    matched_after_ids = {after["block_id"] for _, after in matched}
    changed = sorted(
        after["block_id"]
        for before, after in matched
        if before.get("content_sha256") != after.get("content_sha256")
    )
    added = sorted(set(after_rows) - matched_after_ids)
    removed = sorted(before_blocks[index]["block_id"] for index in unmatched_before)
    before_headings = [row.get("heading") for row in before_blocks]
    after_headings = [row.get("heading") for row in after_blocks]
    structure_changed = bool(added or removed or before_headings != after_headings)
    impact_class = "prose"
    if before_text is not None and after_text is not None:
        impact_class = classify_content_impact(before_text, after_text)["impact_class"]
    elif before_text_sha256 == after_manifest.get("content_sha256"):
        impact_class = "unchanged"
    affected_ids = sorted(set(changed) | set(added))
    all_after_ids = sorted(after_rows)
    affected_pairs = [
        [left, right]
        for left, right in combinations(all_after_ids, 2)
        if left in affected_ids or right in affected_ids
    ]
    preservation_report: dict[str, Any] | None = None
    if before_text is not None and after_text is not None:
        preservation_report = evaluate_update_preservation(before_text, after_text)
    structural_change_ratio = (
        (len(added) + len(removed)) / max(1, len(before_blocks))
    )
    local_structure_change = bool(
        structure_changed
        and preservation_report is not None
        and preservation_report.get("status") == "pass"
        and structural_change_ratio <= 0.35
    )
    if impact_class in {"unchanged", "visual_only", "surface_only"}:
        model_scope = "none"
        affected_pairs = []
    elif structure_changed and not local_structure_change:
        model_scope = "full"
        affected_pairs = [list(pair) for pair in combinations(all_after_ids, 2)]
    else:
        model_scope = "changed_blocks_only"
    payload = {
        "schema_version": 1,
        "artifact_type": "incremental_recheck_plan",
        "impact_class": impact_class,
        "structure_changed": structure_changed,
        "structure_change_scope": (
            "local" if local_structure_change else "global"
            if structure_changed else "none"
        ),
        "structural_change_ratio": round(structural_change_ratio, 4),
        "changed_block_ids": changed,
        "added_block_ids": added,
        "removed_block_ids": removed,
        "preserved_block_ids": sorted(matched_after_ids - set(changed)),
        "model_review_scope": model_scope,
        "semantic_review_block_ids": (
            all_after_ids if model_scope == "full" else changed + added
            if model_scope == "changed_blocks_only" else []
        ),
        "redundancy_pairs": affected_pairs,
        "full_deterministic_semantic_rescan_required": impact_class != "unchanged",
        "unchanged_hash_bound_reviews_reused": model_scope != "full",
        "local_structure_threshold": 0.35,
    }
    payload["plan_sha256"] = stable_hash(payload)
    return payload

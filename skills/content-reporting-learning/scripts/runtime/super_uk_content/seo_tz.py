from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import statistics
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

TASK_REPORT = "task_report_extended"
GENERAL_REPORT = "general_report_compact"
RECOMMENDED_PHRASES_REPORT = "recommended_phrases_semantic_only"
ZONE_SEMANTIC_REPORT = "zone_semantic_only"
NORMALIZED_CONTRACT_V2 = "normalized_contract_v2"
UNKNOWN = "unknown"

SHEET_ALIASES = {
    "competitors": {"конкуренты", "konkurenty", "competitors"},
    "blitz": {"блиц оценка", "blitz otsenka", "blitz", "blitz score"},
    "zonal": {"зональный анализ", "zonal analysis"},
    "volumes": {"средние объемы", "средние объёмы", "average volumes"},
    "phrases": {"рекомендованные фразы", "recommended phrases"},
    "ignored_aspects": {"аспектные кластеры", "aspect clusters"},
    "advisory_comparison": {"сравнение оптимизации", "optimization comparison"},
}

GENERAL_ZONE_HEADERS = {"a", "h", "txt", "ui", "h1", "t"}
RECOMMENDED_PHRASE_HEADERS = {"phrase", "фраза"}
RECOMMENDED_PHRASE_METRIC_HEADERS = {
    "final_score",
    "phrase_freq_competitors_median",
    "phrase_freq_our",
    "phrase_freq_partial_competitors_median",
    "phrase_freq_partial_our",
    "doc_df_top",
    "doc_df_all",
    "df_gap",
}
ZONE_SEMANTIC_HEADERS = {
    "words",
    "importance",
    "our_coverage",
    "competitors_coverage",
    "delta",
    "recommendation",
}
GENERAL_TASK_IDENTITY_HEADERS = {
    "id",
    "id задачи",
    "ид задачи",
    "номер задачи",
    "задача номер",
    "task id",
    "task number",
    "task no",
    "номер тз",
    "тз номер",
    "id тз",
    "тз id",
    "номер техзадания",
    "номер технического задания",
    "tz id",
    "tz number",
    "tz no",
    "brief id",
    "brief number",
}
NUMBER_RE = re.compile(r"^[+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)$")
DELTA_LINE_RE = re.compile(r"^(.*?)([+-]?\s*(?:\d+(?:[.,]\d+)?|[.,]\d+))\s*$")
ZONE_DIRECTIVE_RE = re.compile(
    r"^(?P<zone>[A-Za-zА-Яа-яЁё0-9_-]+)\s*:\s*"
    r"(?P<delta>[+-]?\s*(?:\d+(?:[.,]\d+)?|[.,]\d+))$"
)

NORMALIZED_INTAKE = "normalized_semantic_intake"
CONTRACT_HASH_FIELD = "contract_sha256"
CONTRACT_SCHEMA_VERSION = 2
ROW_LEDGER = "source_rows"
ITEM_LEDGER = "semantic_items"
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
ITEM_ID_RE = re.compile(r"^tz-[a-f0-9]{24}$")
ROW_ID_RE = re.compile(r"^tzrow-[a-f0-9]{24}$")
SOURCE_ID_RE = re.compile(r"^tzsrc-[a-f0-9]{16}$")

ITEM_TYPES = {
    "source_preamble",
    "competitor_evidence",
    "analyzed_competitor_volume",
    "zonal_lemma",
    "zone_directive",
    "zone_volume_guidance",
    "recommended_phrase",
    "ignored_sheet_row",
    "advisory_diagnostic",
    "unclassified_source_row",
    "thematic_phrase",
    "symbol_delta",
    "query_context",
    "task_identity",
    "unclassified_cell",
}

PLANNED_ACTIONS = {
    "use_as_context",
    "use_as_serp_context",
    "exclude_user_page",
    "use_for_weighted_volume",
    "analyze_and_map",
    "implement_or_improve",
    "reduce_or_remove",
    "defer_reduction_ask_user",
    "already_sufficient",
    "use_as_corridor",
    "natural_semantic_coverage",
    "ignored",
    "advisory_only",
    "needs_manual_classification",
}

ITEM_ATTRIBUTE_KEYS = {
    "importance",
    "parent_item_id",
    "zone",
    "zone_delta",
    "metric",
    "delta_formula",
    "url",
    "title",
    "coverage",
    "avg_position",
    "intent_score",
    "strength",
    "category",
    "is_user_page",
    "symbols",
    "tfidf_similarity",
    "sbert_similarity",
    "hybrid_similarity",
    "competitor_value",
    "our_value",
    "comment",
}


def stable_hash(value: Any) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def get_column_letter(index: int) -> str:
    if not isinstance(index, int) or isinstance(index, bool) or index < 1:
        raise ValueError("column index must be a positive integer")
    result = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().lower().replace("ё", "е"))


def _identity_header_key(value: Any) -> str:
    """Normalize harmless punctuation without changing other header matching."""
    text = _norm(value).replace("№", " номер ")
    return re.sub(r"[^0-9a-zа-я]+", " ", text).strip()


def _is_task_identity_header(value: Any) -> bool:
    return _identity_header_key(value) in GENERAL_TASK_IDENTITY_HEADERS


def _task_identity_text(value: Any) -> str:
    """Render spreadsheet identifiers as text without losing zero padding."""
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, float) and math.isfinite(value):
        if value.is_integer():
            return str(int(value))
        return format(value, ".15g")
    return str(value).strip()


def _json_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _row_values(row: Iterable[Any]) -> list[Any]:
    return [_json_value(cell.value) for cell in row]


def _nonempty(values: list[Any]) -> bool:
    return any(value not in (None, "") for value in values)


def _header_columns(values: list[Any]) -> list[dict[str, Any]]:
    """Return one stable identity for every physical column, including blanks.

    Header text is descriptive only.  Consumers address a column by its Excel
    letter, so repeated or empty labels cannot overwrite another cell.
    """
    occurrences: Counter[str] = Counter()
    columns: list[dict[str, Any]] = []
    for index, value in enumerate(values, start=1):
        normalized = _norm(value)
        if normalized:
            occurrences[normalized] += 1
            occurrence = occurrences[normalized]
            semantic_key = normalized if occurrence == 1 else f"{normalized}#{occurrence}"
        else:
            occurrence = 1
            semantic_key = f"__blank_{get_column_letter(index).lower()}"
        columns.append({
            "column_id": get_column_letter(index),
            "column_index": index,
            "normalized_header": normalized,
            "semantic_key": semantic_key,
            "occurrence": occurrence,
        })
    return columns


def _find_header(rows: list[tuple[int, list[Any]]]) -> tuple[int | None, list[dict[str, Any]]]:
    best_row: int | None = None
    best_columns: list[dict[str, Any]] = []
    best_score = -1
    for row_number, values in rows[:50]:
        columns = _header_columns(values)
        normalized = {
            column["normalized_header"]
            for column in columns
            if column["normalized_header"]
        }
        score = len(normalized)
        if score > best_score:
            best_row, best_columns, best_score = row_number, columns, score
        if "url" in normalized or len(normalized & GENERAL_ZONE_HEADERS) >= 2:
            return row_number, columns
    return best_row, best_columns


def _sheet_kind(name: str) -> str | None:
    normalized = _norm(name)
    for kind, aliases in SHEET_ALIASES.items():
        if normalized in aliases or any(alias in normalized for alias in aliases):
            return kind
    return None


def _read_workbook(path: str | Path) -> list[dict[str, Any]]:
    from openpyxl import load_workbook

    source = Path(path)
    workbook = load_workbook(source, read_only=True, data_only=True)
    result: list[dict[str, Any]] = []
    try:
        for sheet_index, sheet in enumerate(workbook.worksheets, start=1):
            rows = [
                (number, values)
                for number, row in enumerate(sheet.iter_rows(), start=1)
                if _nonempty(values := _row_values(row))
            ]
            header_row, columns = _find_header(rows)
            result.append({
                "name": sheet.title,
                "sheet_index": sheet_index,
                "kind": _sheet_kind(sheet.title),
                "rows": rows,
                "header_row": header_row,
                "columns": columns,
                "headers": [
                    column["normalized_header"]
                    for column in columns
                    if column["normalized_header"]
                ],
            })
    finally:
        workbook.close()
    return result


def _detect_from_sheets(source: Path, sheets: list[dict[str, Any]]) -> dict[str, Any]:
    source = Path(source)
    filename = source.name.lower()
    kinds = {sheet["kind"] for sheet in sheets if sheet["kind"]}
    evidence: list[str] = []
    if "task-report" in filename:
        evidence.append("filename:task-report")
    if "general-report" in filename:
        evidence.append("filename:general-report")
    if "recommended-phrases-report" in filename:
        evidence.append("filename:recommended-phrases-report")
    if "zone-semantic-report" in filename:
        evidence.append("filename:zone-semantic-report")
    task_hits = len(kinds & {"competitors", "blitz", "zonal", "volumes", "phrases"})
    if task_hits:
        evidence.append(f"extended_sheet_kinds:{task_hits}")
    general_hits = 0
    for sheet in sheets:
        headers = set(sheet["headers"])
        if len(headers & GENERAL_ZONE_HEADERS) >= 2:
            general_hits += 1
        if any(header.startswith("сим.") or header.startswith("сим ") for header in headers):
            general_hits += 1
    if general_hits:
        evidence.append(f"compact_header_signals:{general_hits}")

    semantic_only_hits = 0
    for sheet in sheets:
        headers = set(sheet["headers"])
        if headers & RECOMMENDED_PHRASE_HEADERS and headers & RECOMMENDED_PHRASE_METRIC_HEADERS:
            semantic_only_hits += 1
    if semantic_only_hits:
        evidence.append(f"recommended_phrase_table_signals:{semantic_only_hits}")

    zone_semantic_hits = sum(
        1
        for sheet in sheets
        if ZONE_SEMANTIC_HEADERS.issubset(set(sheet["headers"]))
    )
    if zone_semantic_hits:
        evidence.append(f"zone_semantic_table_signals:{zone_semantic_hits}")

    if "task-report" in filename or task_hits >= 2:
        detected = TASK_REPORT
    elif "general-report" in filename or general_hits >= 2:
        detected = GENERAL_REPORT
    elif "zone-semantic-report" in filename or zone_semantic_hits >= 1:
        detected = ZONE_SEMANTIC_REPORT
    elif "recommended-phrases-report" in filename or semantic_only_hits >= 1:
        detected = RECOMMENDED_PHRASES_REPORT
    else:
        detected = UNKNOWN
    return {
        "format": detected,
        "evidence": evidence,
        "source_file": str(source.resolve()),
        "source_sha256": sha256_file(source),
        "sheet_names": [sheet["name"] for sheet in sheets],
    }


def detect_seomeat_format(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    if source.suffix.casefold() == ".json":
        try:
            manifest = load_seomeat_tz_bundle(source, hydrate=False)
        except Exception as exc:
            raise ValueError(
                "source_tz_contract_v2_invalid:"
                f"{source}:{type(exc).__name__}:{exc}"
            ) from exc
        if (
            manifest.get("artifact_type") != NORMALIZED_INTAKE
            or manifest.get("schema_version") != CONTRACT_SCHEMA_VERSION
        ):
            raise ValueError(
                "source_tz_json_must_be_normalized_contract_v2:"
                f"{source}"
            )
        source_formats = [str(manifest.get("seomeat_format") or "")]
        source_formats.extend(
            str(row.get("seomeat_format") or "")
            for row in manifest.get("supplementary_sources", [])
            if isinstance(row, dict)
        )
        return {
            "format": NORMALIZED_CONTRACT_V2,
            "source_formats": sorted({value for value in source_formats if value}),
            "evidence": [
                "json:normalized_contract_v2",
                "contract_ledgers_and_reconciliation:verified",
            ],
            "source_file": str(source.resolve()),
            "source_sha256": sha256_file(source),
            "contract_sha256": manifest.get("contract_sha256"),
            "sheet_names": [
                str(row.get("sheet_name") or row.get("name"))
                for row in manifest.get("source_manifest", {}).get("sheets", [])
                if isinstance(row, dict)
                and str(row.get("sheet_name") or row.get("name") or "").strip()
            ],
        }
    if source.suffix.casefold() not in {".xlsx", ".xlsm"}:
        raise ValueError(
            "source_tz_must_be_xlsx_or_normalized_contract_v2_json:"
            f"{source}"
        )
    return _detect_from_sheets(source, _read_workbook(source))


def _get(record: dict[str, dict[str, Any]], *names: str) -> Any:
    wanted = {_norm(name) for name in names}
    for cell in record.values():
        if cell.get("normalized_header") in wanted and cell.get("value") not in (None, ""):
            return cell.get("value")
    return None


def _record_from_row(
    columns: list[dict[str, Any]],
    values: list[Any],
) -> dict[str, dict[str, Any]]:
    record: dict[str, dict[str, Any]] = {}
    width = max(len(columns), len(values))
    by_index = {column["column_index"]: column for column in columns}
    for index in range(1, width + 1):
        column = by_index.get(index) or {
            "column_id": get_column_letter(index),
            "column_index": index,
            "normalized_header": "",
            "semantic_key": f"__blank_{get_column_letter(index).lower()}",
            "occurrence": 1,
        }
        cell = dict(column)
        cell["value"] = values[index - 1] if index <= len(values) else None
        record[column["column_id"]] = cell
    return record


def _number(value: Any, field: str, blockers: list[str], required: bool = False) -> float | None:
    if value in (None, ""):
        if required:
            blockers.append(f"missing_numeric:{field}")
        return None
    if isinstance(value, bool):
        blockers.append(f"invalid_numeric:{field}:{value}")
        return None
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        return float(value)
    text = str(value).strip().replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace(",", ".")
    if not NUMBER_RE.fullmatch(text):
        blockers.append(f"invalid_numeric:{field}:{value}")
        return None
    number = float(text)
    if not math.isfinite(number):
        blockers.append(f"invalid_numeric:{field}:{value}")
        return None
    return number


def _truthy(value: Any) -> bool:
    return _norm(value) in {"1", "true", "yes", "да", "y"}


def _item_id(source_sha: str, sheet: str, row: int, column: str, line: int, raw: Any) -> str:
    return "tz-" + stable_hash({
        "source_sha256": source_sha,
        "sheet": sheet,
        "row": row,
        "column": column,
        "line": line,
        "raw": raw,
    })[:24]


def _source_id(source_sha: str) -> str:
    return f"tzsrc-{source_sha[:16]}"


def _source_row_id(source_sha: str, sheet: str, row: int) -> str:
    return "tzrow-" + stable_hash({
        "source_sha256": source_sha,
        "sheet": sheet,
        "row": row,
    })[:24]


def _payload_without_contract_hash(contract: dict[str, Any]) -> dict[str, Any]:
    payload = copy.deepcopy({
        key: value for key, value in contract.items() if key != CONTRACT_HASH_FIELD
    })
    # A contract binds ledger bytes, not their local filename.  This keeps the
    # same logical import stable when a bundle is moved or renamed.
    if payload.get("schema_version") == CONTRACT_SCHEMA_VERSION:
        for descriptor in payload.get("ledgers", {}).values():
            if isinstance(descriptor, dict):
                descriptor.pop("path", None)
    return payload


def _seal_contract(contract: dict[str, Any]) -> dict[str, Any]:
    contract[CONTRACT_HASH_FIELD] = stable_hash(_payload_without_contract_hash(contract))
    return contract


def _normalized_content_payload(contract: dict[str, Any]) -> dict[str, Any]:
    payload = _payload_without_contract_hash(contract)
    payload.pop("format_detection_evidence", None)
    payload.pop("supplementary_sources", None)
    payload.pop("selection_reason", None)
    manifest = payload.get("source_manifest")
    if isinstance(manifest, dict):
        payload["source_manifest"] = {
            "sha256": manifest.get("sha256"),
            "size": manifest.get("size"),
        }
    return payload


def _supplemental_parsed_summary(parsed: dict[str, Any]) -> dict[str, Any]:
    manifest = parsed.get("source_manifest", {})
    return {
        "schema_version": 1,
        "artifact_type": "supplemental_parsed_summary",
        "seomeat_format": parsed.get("seomeat_format"),
        "source_sha256": manifest.get("sha256"),
        "source_size": manifest.get("size"),
        "inventory_counts": parsed.get("inventory_counts", {}),
        "inventory_is_truncated": parsed.get("inventory_is_truncated"),
        "reconciliation": parsed.get("reconciliation", {}),
        "blockers": parsed.get("blockers", []),
        "content_binding_sha256": stable_hash(_normalized_content_payload(parsed)),
    }


def _parse_detected_source(path: Path, detection: dict[str, Any]) -> dict[str, Any]:
    detected_format = detection.get("format")
    if detected_format == TASK_REPORT:
        return _parse_task_report_v1(path)
    if detected_format == GENERAL_REPORT:
        return _parse_general_report_v1(path)
    raise ValueError(f"unsupported_seomeat_workbook:{path}")


def _supplemental_source_entry(path: Path, detection: dict[str, Any]) -> dict[str, Any]:
    parsed = _parse_detected_source(path, detection)
    if parsed.get("blockers"):
        raise ValueError(
            "supplemental_source_parse_blocked:"
            + str(detection.get("source_sha256"))
            + ":"
            + ",".join(map(str, parsed["blockers"]))
        )
    summary = _supplemental_parsed_summary(parsed)
    entry = dict(detection)
    entry["parsed_summary"] = summary
    entry["parsed_summary_sha256"] = stable_hash(summary)
    return entry


def _detection_binding(detection: dict[str, Any]) -> dict[str, Any]:
    return {
        "format": detection.get("format"),
        "source_sha256": detection.get("source_sha256"),
        "sheet_names": detection.get("sheet_names", []),
        "structure_evidence": [
            value
            for value in detection.get("evidence", [])
            if not str(value).startswith("filename:")
        ],
    }


def _record_column(
    record: dict[str, dict[str, Any]],
    *names: str,
    fallback: str = "ROW",
) -> str:
    normalized_names = {_norm(name) for name in names}
    return next((
        column_id
        for column_id, cell in record.items()
        if cell.get("normalized_header") in normalized_names
        and cell.get("value") not in (None, "")
    ), fallback)


def _importance_from_record(
    record: dict[str, Any],
    field: str,
    blockers: list[str],
) -> float | None:
    raw = _get(record, "importance", "final_score", "strength")
    if raw in (None, ""):
        return None
    number = _number(raw, field, blockers)
    if number is None:
        return None
    return number * 100 if 0 <= number <= 1 else number


def _priority_from_importance(importance: float | None) -> str:
    if importance is None:
        return "context"
    return "important" if importance >= 70 else "medium" if importance >= 30 else "low"


def _priority_from_record(
    record: dict[str, Any],
    field: str,
    blockers: list[str],
) -> str:
    return _priority_from_importance(_importance_from_record(record, field, blockers))


def _directive_action(delta: float | None) -> tuple[str, str]:
    if delta is None:
        return "needs_manual_classification", "The zone directive has no valid signed delta."
    if delta > 0:
        return "implement_or_improve", "Positive zone delta means the term needs additional coverage in this zone."
    if delta < 0:
        return "reduce_or_remove", "Negative zone delta means reduce or remove excess occurrences in this zone."
    return "already_sufficient", "Zero zone delta is already close to the reference."


def _split_zone_directives(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    return [
        part.strip()
        for part in re.split(
            r"\r?\n|\s*;\s*|\s*,\s*(?=[A-Za-zА-Яа-яЁё0-9_-]+\s*:)",
            str(value),
        )
        if part.strip()
    ]


def _disposition(item: dict[str, Any]) -> dict[str, Any]:
    action = item.get("planned_action", "analyze")
    disposition = {
        "item_id": item["item_id"],
        "source_sheet": item["source_sheet"],
        "source_row": item["source_row"],
        "source_column": item.get("source_column"),
        "source_order": item["source_order"],
        "item_type": item["item_type"],
        "text": item.get("text", ""),
        "raw_delta": item.get("raw_delta"),
        "priority": item.get("priority", "context"),
        "planned_action": action,
        "reason": item.get("reason", ""),
        "target_blocks": [],
        "final_status": "pending" if action not in {"ignored", "advisory_only"} else action,
    }
    if "source_line" in item:
        disposition["source_line"] = item["source_line"]
    if "parent_item_id" in item:
        disposition["parent_item_id"] = item["parent_item_id"]
    return disposition


def _weighted_volume(
    blitz_rows: list[dict[str, Any]],
    competitor_rows: list[dict[str, Any]],
    blockers: list[str],
) -> dict[str, Any]:
    competitors_by_url: dict[str, list[dict[str, Any]]] = {}
    for row in competitor_rows:
        competitors_by_url.setdefault(_norm(row.get("url")), []).append(row)
    values: list[tuple[float, float, dict[str, Any]]] = []
    position_issues: list[dict[str, Any]] = []
    for row in blitz_rows:
        if row.get("is_user_page"):
            continue
        symbols = _number(row.get("symbols"), f"blitz.symbols.row{row['source_row']}", blockers, required=True)
        if symbols is None or symbols <= 0:
            blockers.append(f"invalid_blitz_symbols:row{row['source_row']}")
            continue
        strength = _number(row.get("strength"), f"blitz.strength.row{row['source_row']}", blockers)
        matches = competitors_by_url.get(_norm(row.get("url")), [])
        if strength is None and matches:
            strength = _number(matches[0].get("strength"), f"competitor.strength.row{matches[0]['source_row']}", blockers)
        weight = strength if strength is not None and strength > 0 else 1.0
        row_copy = dict(row)
        positions: list[float] = []
        for match in matches:
            position = _number(
                match.get("avg_position"),
                f"competitor.avg_position.row{match['source_row']}",
                blockers,
            )
            if position is not None:
                positions.append(position)
        unique_positions = sorted(set(positions))
        if unique_positions:
            row_copy["avg_position"] = unique_positions[0]
        if not unique_positions:
            position_issues.append({"url": row.get("url"), "reason": "position_missing"})
        elif len(unique_positions) > 1:
            position_issues.append({
                "url": row.get("url"),
                "reason": "ambiguous_duplicate_url_positions",
                "positions": unique_positions,
                "selected_position": unique_positions[0],
            })
        values.append((symbols, weight, row_copy))
    if not values:
        return {
            "status": "blocked",
            "reason": "no_valid_blitz_symbol_rows",
            "top3_status": "insufficient",
            "top3_reason": "no_valid_blitz_symbol_rows",
            "top3_sample_count": 0,
            "top3_symbols": [],
            "top3_shape": "insufficient",
            "position_resolution_issues": position_issues,
        }
    symbols_values = [item[0] for item in values]
    weighted_mean = sum(symbols * weight for symbols, weight, _ in values) / sum(weight for _, weight, _ in values)
    ranked = []
    for symbols, _, row in values:
        position = _number(row.get("avg_position"), f"avg_position.row{row['source_row']}", blockers)
        if position is not None and position <= 3:
            ranked.append((position, symbols))
    ranked.sort()
    top3 = [symbols for _, symbols in ranked[:3]]
    top3_status = "sufficient" if len(top3) == 3 else "insufficient"
    top3_shape = "insufficient"
    if top3_status == "sufficient":
        top3_mean = statistics.mean(top3)
        top3_shape = (
            "shorter" if top3_mean < weighted_mean * 0.8
            else "longer" if top3_mean > weighted_mean * 1.2
            else "mixed_or_typical"
        )
    return {
        "status": "ok",
        "sample_count": len(values),
        "minimum": min(symbols_values),
        "median": statistics.median(symbols_values),
        "weighted_mean": round(weighted_mean, 2),
        "maximum": max(symbols_values),
        "top3_status": top3_status,
        "top3_reason": None if top3_status == "sufficient" else f"only_{len(top3)}_resolved_top3_rows",
        "top3_sample_count": len(top3),
        "top3_symbols": top3,
        "top3_shape": top3_shape,
        "position_resolution_issues": position_issues,
    }


def _parse_task_report_v1(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    source_sha = sha256_file(source)
    sheets = _read_workbook(source)
    blockers: list[str] = []
    row_inventory: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    competitor_rows: list[dict[str, Any]] = []
    blitz_rows: list[dict[str, Any]] = []
    source_order = 0

    def add_item(
        row_entry: dict[str, Any],
        *,
        sheet: str,
        row: int,
        column: str,
        line: int,
        item_type: str,
        text: str,
        priority: str,
        raw_delta: float | None,
        planned_action: str,
        reason: str,
        raw_value: Any,
        raw_record: dict[str, Any],
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        nonlocal source_order
        source_order += 1
        item = {
            "item_id": _item_id(source_sha, sheet, row, column, line, raw_value),
            "source_sheet": sheet,
            "source_row": row,
            "source_column": column,
            "source_line": line,
            "source_order": source_order,
            "item_type": item_type,
            "text": text,
            "priority": priority,
            "raw_delta": raw_delta,
            "planned_action": planned_action,
            "reason": reason,
            "raw_value": raw_value,
            "raw_record": raw_record,
        }
        if extra:
            item.update(extra)
        items.append(item)
        row_entry["atom_ids"].append(item["item_id"])
        row_entry["atom_count"] = len(row_entry["atom_ids"])
        return item

    for sheet in sheets:
        kind = sheet["kind"] or "unclassified"
        header_row = sheet["header_row"]
        for row_number, values in sheet["rows"]:
            if row_number == header_row:
                classification = "header"
            elif header_row is not None and row_number < header_row:
                classification = "preamble"
            elif kind == "ignored_aspects":
                classification = "ignored"
            elif kind == "advisory_comparison":
                classification = "advisory"
            elif kind == "unclassified":
                classification = "unclassified"
            else:
                classification = "data"
            row_entry = {
                "sheet": sheet["name"],
                "row": row_number,
                "classification": classification,
                "raw_values": values,
                "atom_ids": [],
                "atom_count": 0,
            }
            row_inventory.append(row_entry)
            if row_number == header_row:
                continue
            record = _record_from_row(sheet["headers"], values)
            if header_row is not None and row_number < header_row:
                for index, value in enumerate(values, start=1):
                    if value in (None, ""):
                        continue
                    column = get_column_letter(index)
                    add_item(
                        row_entry,
                        sheet=sheet["name"], row=row_number, column=column, line=1,
                        item_type="source_preamble", text=str(value), priority="context",
                        raw_delta=None, planned_action="use_as_context",
                        reason="Non-empty cell before the detected table header.",
                        raw_value=value, raw_record={"value": value},
                    )
            elif kind == "competitors":
                row = {
                    "source_row": row_number,
                    "url": _get(record, "url"),
                    "title": _get(record, "title"),
                    "coverage": _get(record, "coverage"),
                    "avg_position": _get(record, "avg_position"),
                    "intent_score": _get(record, "intent_score"),
                    "strength": _get(record, "strength"),
                    "category": _get(record, "category"),
                    "is_user_page": _truthy(_get(record, "is_user_page")),
                }
                competitor_rows.append(row)
                text = str(row.get("url") or row.get("title") or f"competitor row {row_number}")
                action = "exclude_user_page" if row["is_user_page"] else "use_as_serp_context"
                add_item(
                    row_entry,
                    sheet=sheet["name"], row=row_number,
                    column=_record_column(record, "url", "title"), line=1,
                    item_type="competitor_evidence", text=text,
                    priority=_priority_from_record(
                        record, f"priority.{sheet['name']}.row{row_number}", blockers,
                    ),
                    raw_delta=None, planned_action=action,
                    reason="Full SERP pool; user pages are excluded from calculations.",
                    raw_value=values, raw_record=record,
                )
            elif kind == "blitz":
                row = {
                    "source_row": row_number,
                    "url": _get(record, "url"),
                    "strength": _get(record, "strength"),
                    "symbols": _get(record, "symbols"),
                    "tfidf_similarity": _get(record, "tfidf_similarity"),
                    "sbert_similarity": _get(record, "sbert_similarity"),
                    "hybrid_similarity": _get(record, "hybrid_similarity"),
                    "is_user_page": _truthy(_get(record, "is_user_page")),
                }
                blitz_rows.append(row)
                text = str(row.get("url") or f"blitz row {row_number}")
                action = "exclude_user_page" if row["is_user_page"] else "use_for_weighted_volume"
                add_item(
                    row_entry,
                    sheet=sheet["name"], row=row_number,
                    column=_record_column(record, "symbols", "url"), line=1,
                    item_type="analyzed_competitor_volume", text=text,
                    priority=_priority_from_record(
                        record, f"priority.{sheet['name']}.row{row_number}", blockers,
                    ),
                    raw_delta=None, planned_action=action,
                    reason="Analyzed competitor subset and whole-page volume evidence.",
                    raw_value=values, raw_record=record,
                )
            elif kind == "zonal":
                text = str(_get(record, "words", "word", "терм") or "").strip()
                if not text:
                    blockers.append(f"missing_zonal_term:{sheet['name']}:row{row_number}")
                priority = _priority_from_record(
                    record, f"priority.{sheet['name']}.row{row_number}", blockers,
                )
                raw_delta_value = _get(record, "delta")
                raw_delta = (
                    _number(raw_delta_value, f"delta.{sheet['name']}.row{row_number}", blockers)
                    if raw_delta_value not in (None, "") else None
                )
                lemma = add_item(
                    row_entry,
                    sheet=sheet["name"], row=row_number,
                    column=_record_column(record, "words", "word", "терм"), line=1,
                    item_type="zonal_lemma", text=text, priority=priority,
                    raw_delta=raw_delta, planned_action="analyze_and_map",
                    reason="The lemma needs semantic meaning and an explicit design owner.",
                    raw_value=values, raw_record=record,
                )
                recommendation_column = _record_column(record, "recommendation")
                for directive_line, directive in enumerate(
                    _split_zone_directives(_get(record, "recommendation")), start=1,
                ):
                    match = ZONE_DIRECTIVE_RE.fullmatch(directive)
                    zone = ""
                    zone_delta: float | None = None
                    if match:
                        zone = match.group("zone")
                        zone_delta = _number(
                            match.group("delta").replace(" ", ""),
                            f"zone_directive.{sheet['name']}.row{row_number}.line{directive_line}",
                            blockers,
                            required=True,
                        )
                    else:
                        blockers.append(
                            f"malformed_zone_directive:{sheet['name']}:row{row_number}:line{directive_line}"
                        )
                    action, reason = _directive_action(zone_delta)
                    add_item(
                        row_entry,
                        sheet=sheet["name"], row=row_number,
                        column=recommendation_column, line=directive_line,
                        item_type="zone_directive", text=text, priority=priority,
                        raw_delta=zone_delta, planned_action=action, reason=reason,
                        raw_value=directive,
                        raw_record={"term": text, "zone": zone, "directive": directive},
                        extra={
                            "parent_item_id": lemma["item_id"],
                            "zone": zone,
                            "zone_delta": zone_delta,
                        },
                    )
            elif kind == "volumes":
                zone = str(_get(record, "zone", "зона") or f"volume row {row_number}")
                metrics = (
                    ("characters", "competitors_lens", "our_lens", "delta_lens"),
                    ("words", "competitors_words", "our_words", "delta_words"),
                )
                for metric, competitor_field, our_field, delta_field in metrics:
                    competitor_value = _get(record, competitor_field)
                    our_value = _get(record, our_field)
                    delta_value = _get(record, delta_field)
                    if all(value in (None, "") for value in (competitor_value, our_value, delta_value)):
                        continue
                    raw_delta = (
                        _number(
                            delta_value,
                            f"{delta_field}.{sheet['name']}.row{row_number}",
                            blockers,
                        )
                        if delta_value not in (None, "") else None
                    )
                    add_item(
                        row_entry,
                        sheet=sheet["name"], row=row_number,
                        column=_record_column(record, delta_field, competitor_field, our_field), line=1,
                        item_type="zone_volume_guidance", text=zone, priority="context",
                        raw_delta=raw_delta, planned_action="use_as_corridor",
                        reason="Zone averages are soft guidance, not a hard length command.",
                        raw_value={
                            "competitor": competitor_value,
                            "our": our_value,
                            "delta": delta_value,
                        },
                        raw_record={
                            "zone": zone,
                            "metric": metric,
                            "competitor_value": competitor_value,
                            "our_value": our_value,
                            "delta": delta_value,
                            "comment": _get(record, "comment", "комментарий"),
                        },
                        extra={"metric": metric},
                    )
                if not row_entry["atom_ids"]:
                    blockers.append(f"volume_row_without_metrics:{sheet['name']}:row{row_number}")
            elif kind == "phrases":
                text = str(_get(record, "фраза", "phrase") or "").strip()
                if not text:
                    blockers.append(f"missing_recommended_phrase:{sheet['name']}:row{row_number}")
                add_item(
                    row_entry,
                    sheet=sheet["name"], row=row_number,
                    column=_record_column(record, "фраза", "phrase"), line=1,
                    item_type="recommended_phrase", text=text,
                    priority=_priority_from_record(
                        record, f"priority.{sheet['name']}.row{row_number}", blockers,
                    ),
                    raw_delta=None, planned_action="natural_semantic_coverage",
                    reason="Exact insertion is not required; use score and document frequency.",
                    raw_value=values, raw_record=record,
                )
            elif kind == "ignored_aspects":
                add_item(
                    row_entry,
                    sheet=sheet["name"], row=row_number, column="row", line=1,
                    item_type="ignored_sheet_row", text=f"{sheet['name']} row {row_number}",
                    priority="context", raw_delta=None, planned_action="ignored",
                    reason="Аспектные кластеры are excluded from semantic requirements.",
                    raw_value=values, raw_record=record,
                )
            elif kind == "advisory_comparison":
                text = str(_get(record, "url", "entity_type") or f"comparison row {row_number}")
                add_item(
                    row_entry,
                    sheet=sheet["name"], row=row_number,
                    column=_record_column(record, "url", "entity_type"), line=1,
                    item_type="advisory_diagnostic", text=text,
                    priority=_priority_from_record(
                        record, f"priority.{sheet['name']}.row{row_number}", blockers,
                    ),
                    raw_delta=None, planned_action="advisory_only",
                    reason="Сравнение оптимизации cannot create absolute targets.",
                    raw_value=values, raw_record=record,
                )
            else:
                blockers.append(f"unclassified_sheet:{sheet['name']}:row{row_number}")
                add_item(
                    row_entry,
                    sheet=sheet["name"], row=row_number, column="row", line=1,
                    item_type="unclassified_source_row",
                    text=f"{sheet['name']} row {row_number}", priority="context",
                    raw_delta=None, planned_action="needs_manual_classification",
                    reason="Non-empty source row was preserved but its sheet role is unknown.",
                    raw_value=values, raw_record=record,
                )

            if not row_entry["atom_ids"]:
                blockers.append(f"unaccounted_source_row:{sheet['name']}:row{row_number}")

    weighted_volume = _weighted_volume(blitz_rows, competitor_rows, blockers)
    if weighted_volume.get("status") != "ok":
        blockers.append("weighted_volume_profile_blocked")
    counts = Counter(item["item_type"] for item in items)
    source_data_rows = [row for row in row_inventory if row["classification"] != "header"]
    unaccounted_rows = [
        {"sheet": row["sheet"], "row": row["row"]}
        for row in source_data_rows
        if not row["atom_ids"]
    ]
    result = {
        "schema_version": 1,
        "artifact_type": NORMALIZED_INTAKE,
        "seomeat_format": TASK_REPORT,
        "source_manifest": {
            "path": str(source.resolve()),
            "sha256": source_sha,
            "size": source.stat().st_size,
        },
        "format_detection_evidence": detect_seomeat_format(source)["evidence"],
        "preferred_source": True,
        "source_row_inventory": row_inventory,
        "full_input_inventory": items,
        "term_disposition_seed": [_disposition(item) for item in items],
        "inventory_counts": dict(sorted(counts.items())),
        "inventory_is_truncated": False,
        "weighted_volume_profile": weighted_volume,
        "competitor_rows": competitor_rows,
        "analyzed_competitor_rows": blitz_rows,
        "ignored_sheets": [sheet["name"] for sheet in sheets if sheet["kind"] == "ignored_aspects"],
        "advisory_sheets": [sheet["name"] for sheet in sheets if sheet["kind"] == "advisory_comparison"],
        "reconciliation": {
            "non_header_source_rows": len(source_data_rows),
            "raw_atoms": len(items),
            "normalized_items": len(items),
            "disposition_rows": len(items),
            "unaccounted_rows": unaccounted_rows,
            "duplicate_item_ids": len(items) - len({item["item_id"] for item in items}),
        },
        "blockers": sorted(set(blockers)),
    }
    return _seal_contract(result)


def _split_lines(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    return [part.strip() for part in re.split(r"\n+|\s*;\s*", text) if part.strip()]


def _general_atom(
    source_sha: str,
    sheet: str,
    row_number: int,
    column: str,
    line_number: int,
    raw: Any,
    item_type: str,
    source_order: int,
    blockers: list[str],
) -> dict[str, Any]:
    text = _task_identity_text(raw) if item_type == "task_identity" else str(raw).strip()
    delta: float | None = None
    planned_action = "use_as_context"
    reason = ""
    if item_type in {"zonal_lemma", "thematic_phrase", "symbol_delta"}:
        if item_type == "symbol_delta" and (isinstance(raw, (int, float)) and not isinstance(raw, bool)):
            delta = float(raw)
            text = column
        else:
            match = DELTA_LINE_RE.match(text)
            if not match:
                blockers.append(f"malformed_delta:{sheet}:row{row_number}:{column}:line{line_number}")
            else:
                label, numeric = match.groups()
                parsed = _number(numeric.replace(" ", ""), f"general.{column}.row{row_number}.line{line_number}", blockers, required=True)
                delta = parsed
                text = label.strip() or column
        if delta is not None:
            if delta > 0:
                planned_action = "implement_or_improve"
                reason = "Positive delta means deficit: competitor average minus our page."
            elif delta < 0:
                planned_action = "reduce_or_remove"
                reason = "Negative delta means excess coverage: reduce or remove occurrences in this zone."
            else:
                planned_action = "already_sufficient"
                reason = "Zero delta is close to the competitor average."
    return {
        "item_id": _item_id(source_sha, sheet, row_number, column, line_number, raw),
        "source_sheet": sheet,
        "source_row": row_number,
        "source_column": column,
        "source_line": line_number,
        "source_order": source_order,
        "item_type": item_type,
        "text": text,
        "priority": "context" if item_type in {
            "query_context",
            "competitor_evidence",
            "task_identity",
            "source_preamble",
        } else "medium",
        "raw_delta": delta,
        "delta_formula": "competitor_average_minus_our_page" if delta is not None else None,
        "planned_action": planned_action,
        "reason": reason,
        "raw_value": raw,
    }


def _parse_general_report_v1(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    source_sha = sha256_file(source)
    sheets = _read_workbook(source)
    blockers: list[str] = []
    row_inventory: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    source_order = 0

    for sheet in sheets:
        header_row = sheet["header_row"]
        for row_number, values in sheet["rows"]:
            row_entry = {
                "sheet": sheet["name"],
                "row": row_number,
                "classification": "header" if row_number == header_row else "preamble" if header_row is not None and row_number < header_row else "data",
                "raw_values": values,
                "atom_ids": [],
                "atom_count": 0,
            }
            row_inventory.append(row_entry)
            if row_number == header_row:
                continue
            if header_row is not None and row_number < header_row:
                source_order += 1
                raw = " | ".join(str(value) for value in values if value not in (None, ""))
                item = _general_atom(
                    source_sha, sheet["name"], row_number, "row", 1, raw,
                    "source_preamble", source_order, blockers,
                )
                items.append(item)
                row_entry["atom_ids"].append(item["item_id"])
                row_entry["atom_count"] = len(row_entry["atom_ids"])
                continue
            record = _record_from_row(sheet["columns"], values)
            for column, cell in record.items():
                raw = cell["value"]
                if raw in (None, ""):
                    continue
                normalized_column = cell["normalized_header"]
                if normalized_column in GENERAL_ZONE_HEADERS:
                    item_type = "zonal_lemma"
                elif normalized_column in {"тем. фразы", "тем фразы", "тематические фразы"}:
                    item_type = "thematic_phrase"
                elif normalized_column.startswith("сим.") or normalized_column.startswith("сим "):
                    item_type = "symbol_delta"
                elif normalized_column in {"поисковые запросы", "запросы", "queries"}:
                    item_type = "query_context"
                elif normalized_column in {"конкуренты", "competitors"}:
                    item_type = "competitor_evidence"
                elif _is_task_identity_header(normalized_column):
                    item_type = "task_identity"
                else:
                    item_type = "unclassified_cell"
                if item_type == "task_identity":
                    lines = [raw]
                elif item_type == "symbol_delta" and isinstance(raw, (int, float)):
                    lines = [str(raw)]
                else:
                    lines = _split_lines(raw)
                for line_number, line in enumerate(lines, start=1):
                    source_order += 1
                    item = _general_atom(
                        source_sha,
                        sheet["name"],
                        row_number,
                        column,
                        line_number,
                        line if not (item_type == "symbol_delta" and isinstance(raw, (int, float))) else raw,
                        item_type,
                        source_order,
                        blockers,
                    )
                    if item_type == "unclassified_cell":
                        item["planned_action"] = "needs_manual_classification"
                        item["reason"] = "Filled compact-report cell has an unknown column role."
                        blockers.append(f"unclassified_cell:{sheet['name']}:row{row_number}:{column}")
                    items.append(item)
                    row_entry["atom_ids"].append(item["item_id"])
                    row_entry["atom_count"] = len(row_entry["atom_ids"])
            if not row_entry["atom_ids"]:
                blockers.append(f"unaccounted_source_row:{sheet['name']}:row{row_number}")

    counts = Counter(item["item_type"] for item in items)
    source_data_rows = [row for row in row_inventory if row["classification"] != "header"]
    unaccounted_rows = [
        {"sheet": row["sheet"], "row": row["row"]}
        for row in source_data_rows
        if not row["atom_ids"]
    ]
    result = {
        "schema_version": 1,
        "artifact_type": NORMALIZED_INTAKE,
        "seomeat_format": GENERAL_REPORT,
        "source_manifest": {
            "path": str(source.resolve()),
            "sha256": source_sha,
            "size": source.stat().st_size,
        },
        "format_detection_evidence": detect_seomeat_format(source)["evidence"],
        "preferred_source": False,
        "delta_formula": "competitor_average_minus_our_page",
        "source_row_inventory": row_inventory,
        "full_input_inventory": items,
        "term_disposition_seed": [_disposition(item) for item in items],
        "inventory_counts": dict(sorted(counts.items())),
        "inventory_is_truncated": False,
        "reconciliation": {
            "non_header_source_rows": len(source_data_rows),
            "raw_atoms": len(items),
            "normalized_items": len(items),
            "disposition_rows": len(items),
            "unaccounted_rows": unaccounted_rows,
            "duplicate_item_ids": len(items) - len({item["item_id"] for item in items}),
        },
        "blockers": sorted(set(blockers)),
    }
    return _seal_contract(result)


def _import_seomeat_tz_v1(paths: list[str | Path]) -> dict[str, Any]:
    if not paths:
        raise ValueError("at least one XLSX is required")
    detected = [(Path(path), detect_seomeat_format(path)) for path in paths]
    task = [entry for entry in detected if entry[1]["format"] == TASK_REPORT]
    general = [entry for entry in detected if entry[1]["format"] == GENERAL_REPORT]
    unknown = [entry for entry in detected if entry[1]["format"] not in {TASK_REPORT, GENERAL_REPORT}]
    if len(task) > 1:
        raise ValueError("multiple_task_reports_not_allowed")
    if len(general) > 1:
        raise ValueError("multiple_general_reports_not_allowed")
    if unknown:
        raise ValueError("unsupported_seomeat_workbook:" + str(unknown[0][0]))
    if task:
        primary_path = task[0][0]
        contract = _parse_task_report_v1(primary_path)
        contract["supplementary_sources"] = [
            _supplemental_source_entry(path, detection)
            for path, detection in general
        ]
        contract["selection_reason"] = "task-report extended is primary when both formats are available"
        return _seal_contract(contract)
    if general:
        contract = _parse_general_report_v1(general[0][0])
        contract["supplementary_sources"] = []
        contract["selection_reason"] = "only compact general-report was available"
        return _seal_contract(contract)
    raise ValueError("no supported SEOMeat workbook detected")


def _verify_tz_contract_v1(
    contract: dict[str, Any],
    source_paths: str | Path | list[str | Path],
) -> list[str]:
    blockers: list[str] = []
    paths = [source_paths] if isinstance(source_paths, (str, Path)) else list(source_paths)
    provided_sources: list[tuple[Path, dict[str, Any]]] = []
    for raw_path in paths:
        source = Path(raw_path)
        if not source.is_file():
            blockers.append(f"source_file_missing:{source}")
            continue
        try:
            provided_sources.append((source, detect_seomeat_format(source)))
        except Exception as exc:
            blockers.append(f"source_file_unreadable:{source}:{type(exc).__name__}")
    if not provided_sources:
        blockers.append("primary_source_missing")
        return sorted(set(blockers))

    supported_sources = [
        entry for entry in provided_sources
        if entry[1].get("format") in {TASK_REPORT, GENERAL_REPORT}
    ]
    unsupported_sources = [
        entry for entry in provided_sources
        if entry[1].get("format") not in {TASK_REPORT, GENERAL_REPORT}
    ]
    for source, _ in unsupported_sources:
        blockers.append(f"unsupported_source_supplied:{source}")
    if sum(detection.get("format") == TASK_REPORT for _, detection in supported_sources) > 1:
        blockers.append("multiple_task_reports_not_allowed")
    if sum(detection.get("format") == GENERAL_REPORT for _, detection in supported_sources) > 1:
        blockers.append("multiple_general_reports_not_allowed")

    if contract.get("artifact_type") != NORMALIZED_INTAKE:
        blockers.append("normalized_intake_artifact_type_required")
    claimed_hash = contract.get(CONTRACT_HASH_FIELD)
    if not isinstance(claimed_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", claimed_hash):
        blockers.append("contract_sha256_missing_or_invalid")
    elif stable_hash(_payload_without_contract_hash(contract)) != claimed_hash:
        blockers.append("contract_sha256_mismatch")
    primary_sha = contract.get("source_manifest", {}).get("sha256")
    primary_matches = [
        (source, detection)
        for source, detection in supported_sources
        if detection.get("source_sha256") == primary_sha
    ]
    source: Path | None = None
    primary_detection: dict[str, Any] | None = None
    if primary_matches:
        source, primary_detection = primary_matches[0]
        if primary_detection.get("format") != contract.get("seomeat_format"):
            blockers.append("primary_source_format_mismatch")
    else:
        blockers.append("source_sha256_mismatch" if len(supported_sources) == 1 else "primary_source_missing")

    supplementary = contract.get("supplementary_sources", [])
    if supplementary is None:
        supplementary = []
    if not isinstance(supplementary, list):
        blockers.append("supplementary_sources_invalid")
        supplementary = []
    if len(supplementary) > 1:
        blockers.append("multiple_supplementary_sources_not_allowed")
    declared_supplementary_shas: list[str] = []
    declared_supported_shas = {primary_sha} if isinstance(primary_sha, str) else set()
    for index, declaration in enumerate(supplementary, start=1):
        if not isinstance(declaration, dict):
            blockers.append(f"supplementary_source_declaration_invalid:{index}")
            continue
        declared_sha = declaration.get("source_sha256")
        if not isinstance(declared_sha, str) or not re.fullmatch(r"[a-f0-9]{64}", declared_sha):
            blockers.append(f"supplementary_source_sha_invalid:{index}")
            continue
        declared_supplementary_shas.append(declared_sha)
        declared_supported_shas.add(declared_sha)
        declared_format = declaration.get("format")
        if contract.get("seomeat_format") != TASK_REPORT or declared_format != GENERAL_REPORT:
            blockers.append(f"supplementary_source_role_invalid:{index}")

        parsed_summary = declaration.get("parsed_summary")
        parsed_summary_sha = declaration.get("parsed_summary_sha256")
        if not isinstance(parsed_summary, dict):
            blockers.append(f"supplementary_parsed_summary_missing:{declared_sha}")
        elif (
            not isinstance(parsed_summary_sha, str)
            or not re.fullmatch(r"[a-f0-9]{64}", parsed_summary_sha)
            or stable_hash(parsed_summary) != parsed_summary_sha
        ):
            blockers.append(f"supplementary_parsed_summary_sha256_mismatch:{declared_sha}")

        matches = [
            (provided_path, detection)
            for provided_path, detection in supported_sources
            if detection.get("source_sha256") == declared_sha
        ]
        if not matches:
            blockers.append(f"supplementary_source_missing:{declared_sha}")
            continue
        supplemental_path, fresh_detection = matches[0]
        if _detection_binding(declaration) != _detection_binding(fresh_detection):
            blockers.append(f"supplementary_source_detection_mismatch:{declared_sha}")
        if declared_format == TASK_REPORT:
            fresh_supplemental = _parse_task_report_v1(supplemental_path)
        elif declared_format == GENERAL_REPORT:
            fresh_supplemental = _parse_general_report_v1(supplemental_path)
        else:
            fresh_supplemental = None
        if fresh_supplemental is None:
            blockers.append(f"supplementary_source_format_invalid:{declared_sha}")
            continue
        if fresh_supplemental.get("blockers"):
            blockers.append(f"supplementary_source_parse_blocked:{declared_sha}")
        fresh_summary = _supplemental_parsed_summary(fresh_supplemental)
        if parsed_summary != fresh_summary:
            blockers.append(f"supplementary_source_content_binding_mismatch:{declared_sha}")

    duplicate_supplementary_shas = [
        source_sha
        for source_sha, count in Counter(declared_supplementary_shas).items()
        if count > 1
    ]
    if duplicate_supplementary_shas:
        blockers.append("duplicate_supplementary_source_sha")

    for _, detection in supported_sources:
        supplied_sha = detection.get("source_sha256")
        if supplied_sha not in declared_supported_shas:
            blockers.append(f"undeclared_supported_workbook:{supplied_sha}")

    fmt = contract.get("seomeat_format")
    if source is None:
        return sorted(set(blockers))
    fresh = (
        _parse_task_report_v1(source)
        if fmt == TASK_REPORT
        else _parse_general_report_v1(source)
        if fmt == GENERAL_REPORT
        else None
    )
    if fresh is None:
        blockers.append("unsupported_contract_format")
        return sorted(set(blockers))
    binding_fields = [
        "artifact_type",
        "schema_version",
        "seomeat_format",
        "preferred_source",
        "source_row_inventory",
        "full_input_inventory",
        "term_disposition_seed",
        "inventory_counts",
        "inventory_is_truncated",
        "reconciliation",
        "blockers",
    ]
    if fmt == TASK_REPORT:
        binding_fields.extend([
            "weighted_volume_profile",
            "competitor_rows",
            "analyzed_competitor_rows",
            "ignored_sheets",
            "advisory_sheets",
        ])
    else:
        binding_fields.append("delta_formula")
    contract_manifest = contract.get("source_manifest", {})
    fresh_manifest = fresh.get("source_manifest", {})
    if {
        "sha256": contract_manifest.get("sha256"),
        "size": contract_manifest.get("size"),
    } != {
        "sha256": fresh_manifest.get("sha256"),
        "size": fresh_manifest.get("size"),
    }:
        blockers.append("source_content_binding_mismatch:source_manifest")
    for field in binding_fields:
        if contract.get(field) != fresh.get(field):
            blockers.append(f"source_content_binding_mismatch:{field}")
    expected_ids = [item["item_id"] for item in contract.get("full_input_inventory", [])]
    fresh_ids = [item["item_id"] for item in fresh.get("full_input_inventory", [])]
    if expected_ids != fresh_ids:
        blockers.append("source_item_reconciliation_mismatch")
    if len(contract.get("term_disposition_seed", [])) != len(expected_ids):
        blockers.append("disposition_count_mismatch")
    reconciliation = contract.get("reconciliation", {})
    if reconciliation.get("duplicate_item_ids"):
        blockers.append("duplicate_item_ids")
    if reconciliation.get("unaccounted_rows"):
        blockers.append("unaccounted_source_rows")
    if contract.get("inventory_is_truncated") is not False:
        blockers.append("inventory_truncated_or_unknown")
    blockers.extend(contract.get("blockers", []))
    return sorted(set(blockers))


# ---------------------------------------------------------------------------
# SEO TZ Contract v2
#
# The v1 parser above is intentionally left readable for old inline contracts.
# Public parser/import/verification names below replace its write path with a
# compact manifest plus two hash-bound JSONL ledgers.  Hydration is explicit and
# only recreates the compatibility view in memory for existing semantic code.
# ---------------------------------------------------------------------------


def _source_cells(values: list[Any], *, keep_blanks: bool = False) -> list[dict[str, Any]]:
    return [
        {
            "column_id": get_column_letter(index),
            "column_index": index,
            "value": _json_value(value),
        }
        for index, value in enumerate(values, start=1)
        if keep_blanks or value not in (None, "")
    ]


def _sheet_catalog(sheet: dict[str, Any]) -> dict[str, Any]:
    columns = copy.deepcopy(sheet["columns"])
    issues: list[dict[str, Any]] = []
    for column in columns:
        index = column["column_index"] - 1
        has_data = any(
            row_number != sheet["header_row"]
            and index < len(values)
            and values[index] not in (None, "")
            for row_number, values in sheet["rows"]
        )
        if not column["normalized_header"] and has_data:
            issues.append({
                "column_id": column["column_id"],
                "issue": "blank_header_with_data",
            })
        elif column["occurrence"] > 1:
            issues.append({
                "column_id": column["column_id"],
                "issue": "duplicate_header",
            })
    return {
        "sheet_name": sheet["name"],
        "sheet_index": sheet["sheet_index"],
        "sheet_kind": sheet["kind"] or "unclassified",
        "header_row": sheet["header_row"],
        "columns": columns,
        "header_issues": issues,
    }


def _source_manifest(
    source: Path,
    source_sha: str,
    sheets: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "source_id": _source_id(source_sha),
        "path": str(source.resolve()),
        "sha256": source_sha,
        "size": source.stat().st_size,
        "sheet_count": len(sheets),
        "sheets": [_sheet_catalog(sheet) for sheet in sheets],
    }


def _row_entry_v2(
    source_sha: str,
    source_id: str,
    sheet: dict[str, Any],
    row_number: int,
    row_order: int,
    values: list[Any],
    classification: str,
) -> dict[str, Any]:
    return {
        "source_row_id": _source_row_id(source_sha, sheet["name"], row_number),
        "source_id": source_id,
        "sheet_name": sheet["name"],
        "sheet_index": sheet["sheet_index"],
        "row_number": row_number,
        "row_order": row_order,
        "classification": classification,
        "width": len(values),
        "cells": _source_cells(values, keep_blanks=row_number == sheet["header_row"]),
        "atom_ids": [],
    }


def _clean_attributes(attributes: dict[str, Any] | None) -> dict[str, Any]:
    if not attributes:
        return {}
    return {
        key: _json_value(value)
        for key, value in attributes.items()
        if key in ITEM_ATTRIBUTE_KEYS and value not in (None, "")
    }


def _append_item_v2(
    items: list[dict[str, Any]],
    row_entry: dict[str, Any],
    *,
    source_sha: str,
    column_id: str,
    line: int,
    source_order: int,
    item_type: str,
    text: str,
    priority: str,
    raw_delta: float | None,
    planned_action: str,
    reason: str,
    id_basis: Any,
    attributes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    item = {
        "item_id": _item_id(
            source_sha,
            row_entry["sheet_name"],
            row_entry["row_number"],
            column_id,
            line,
            id_basis,
        ),
        "source_id": row_entry["source_id"],
        "source_row_id": row_entry["source_row_id"],
        "source_column_id": column_id,
        "source_line": line,
        "source_order": source_order,
        "item_type": item_type,
        "text": str(text),
        "priority": priority,
        "raw_delta": raw_delta,
        "planned_action": planned_action,
        "reason": reason,
        "attributes": _clean_attributes(attributes),
    }
    items.append(item)
    row_entry["atom_ids"].append(item["item_id"])
    return item


def _reconciliation_v2(
    rows: list[dict[str, Any]],
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    data_rows = [row for row in rows if row["classification"] != "header"]
    unaccounted = [
        {"source_row_id": row["source_row_id"]}
        for row in data_rows
        if not row["atom_ids"]
    ]
    item_ids = [item["item_id"] for item in items]
    return {
        "non_header_source_rows": len(data_rows),
        "raw_atoms": len(items),
        "normalized_items": len(items),
        "disposition_rows": len(items),
        "unaccounted_rows": unaccounted,
        "duplicate_item_ids": len(item_ids) - len(set(item_ids)),
    }


def _parse_task_report_v2(
    source: Path,
    sheets: list[dict[str, Any]],
    detection: dict[str, Any],
) -> dict[str, Any]:
    source_sha = detection["source_sha256"]
    source_id = _source_id(source_sha)
    blockers: list[str] = []
    rows: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    competitor_rows: list[dict[str, Any]] = []
    blitz_rows: list[dict[str, Any]] = []
    source_order = 0
    row_order = 0

    for sheet in sheets:
        kind = sheet["kind"] or "unclassified"
        header_row = sheet["header_row"]
        for row_number, values in sheet["rows"]:
            row_order += 1
            if row_number == header_row:
                classification = "header"
            elif header_row is not None and row_number < header_row:
                classification = "preamble"
            elif kind == "ignored_aspects":
                classification = "ignored"
            elif kind == "advisory_comparison":
                classification = "advisory"
            elif kind == "unclassified":
                classification = "unclassified"
            else:
                classification = "data"
            row_entry = _row_entry_v2(
                source_sha, source_id, sheet, row_number, row_order, values, classification
            )
            rows.append(row_entry)
            if classification == "header":
                continue
            record = _record_from_row(sheet["columns"], values)

            if classification == "preamble":
                for cell in record.values():
                    value = cell["value"]
                    if value in (None, ""):
                        continue
                    source_order += 1
                    _append_item_v2(
                        items, row_entry, source_sha=source_sha,
                        column_id=cell["column_id"], line=1, source_order=source_order,
                        item_type="source_preamble", text=str(value), priority="context",
                        raw_delta=None, planned_action="use_as_context",
                        reason="Non-empty cell before the detected table header.",
                        id_basis=value,
                    )
            elif kind == "competitors":
                competitor = {
                    "source_row": row_number,
                    "url": _get(record, "url"),
                    "title": _get(record, "title"),
                    "coverage": _get(record, "coverage"),
                    "avg_position": _get(record, "avg_position"),
                    "intent_score": _get(record, "intent_score"),
                    "strength": _get(record, "strength"),
                    "category": _get(record, "category"),
                    "is_user_page": _truthy(_get(record, "is_user_page")),
                }
                competitor_rows.append(competitor)
                source_order += 1
                text_value = str(competitor["url"] or competitor["title"] or f"competitor row {row_number}")
                _append_item_v2(
                    items, row_entry, source_sha=source_sha,
                    column_id=_record_column(record, "url", "title"), line=1,
                    source_order=source_order, item_type="competitor_evidence",
                    text=text_value,
                    priority=_priority_from_record(
                        record, f"priority.{sheet['name']}.row{row_number}", blockers
                    ),
                    raw_delta=None,
                    planned_action="exclude_user_page" if competitor["is_user_page"] else "use_as_serp_context",
                    reason="Full SERP pool; user pages are excluded from calculations.",
                    id_basis=values,
                    attributes={key: value for key, value in competitor.items() if key != "source_row"},
                )
            elif kind == "blitz":
                blitz = {
                    "source_row": row_number,
                    "url": _get(record, "url"),
                    "strength": _get(record, "strength"),
                    "symbols": _get(record, "symbols"),
                    "tfidf_similarity": _get(record, "tfidf_similarity"),
                    "sbert_similarity": _get(record, "sbert_similarity"),
                    "hybrid_similarity": _get(record, "hybrid_similarity"),
                    "is_user_page": _truthy(_get(record, "is_user_page")),
                }
                blitz_rows.append(blitz)
                source_order += 1
                _append_item_v2(
                    items, row_entry, source_sha=source_sha,
                    column_id=_record_column(record, "symbols", "url"), line=1,
                    source_order=source_order, item_type="analyzed_competitor_volume",
                    text=str(blitz["url"] or f"blitz row {row_number}"),
                    priority=_priority_from_record(
                        record, f"priority.{sheet['name']}.row{row_number}", blockers
                    ),
                    raw_delta=None,
                    planned_action="exclude_user_page" if blitz["is_user_page"] else "use_for_weighted_volume",
                    reason="Analyzed competitor subset and whole-page volume evidence.",
                    id_basis=values,
                    attributes={key: value for key, value in blitz.items() if key != "source_row"},
                )
            elif kind == "zonal":
                text_value = str(_get(record, "words", "word", "терм") or "").strip()
                if not text_value:
                    blockers.append(f"missing_zonal_term:{sheet['name']}:row{row_number}")
                importance = _importance_from_record(
                    record, f"importance.{sheet['name']}.row{row_number}", blockers
                )
                priority = _priority_from_importance(importance)
                delta_value = _get(record, "delta")
                raw_delta = (
                    _number(delta_value, f"delta.{sheet['name']}.row{row_number}", blockers)
                    if delta_value not in (None, "") else None
                )
                source_order += 1
                lemma = _append_item_v2(
                    items, row_entry, source_sha=source_sha,
                    column_id=_record_column(record, "words", "word", "терм"), line=1,
                    source_order=source_order, item_type="zonal_lemma", text=text_value,
                    priority=priority, raw_delta=raw_delta, planned_action="analyze_and_map",
                    reason="The lemma needs semantic meaning and an explicit design owner.",
                    id_basis=values,
                    attributes={"importance": importance} if importance is not None else None,
                )
                directive_column = _record_column(record, "recommendation")
                for directive_line, directive in enumerate(
                    _split_zone_directives(_get(record, "recommendation")), start=1
                ):
                    match = ZONE_DIRECTIVE_RE.fullmatch(directive)
                    zone = ""
                    zone_delta: float | None = None
                    if match:
                        zone = match.group("zone")
                        zone_delta = _number(
                            match.group("delta").replace(" ", ""),
                            f"zone_directive.{sheet['name']}.row{row_number}.line{directive_line}",
                            blockers, required=True,
                        )
                    else:
                        blockers.append(
                            f"malformed_zone_directive:{sheet['name']}:row{row_number}:line{directive_line}"
                        )
                    action, reason = _directive_action(zone_delta)
                    source_order += 1
                    _append_item_v2(
                        items, row_entry, source_sha=source_sha,
                        column_id=directive_column, line=directive_line,
                        source_order=source_order, item_type="zone_directive",
                        text=text_value, priority=priority, raw_delta=zone_delta,
                        planned_action=action, reason=reason, id_basis=directive,
                        attributes={
                            "parent_item_id": lemma["item_id"],
                            "zone": zone,
                            "zone_delta": zone_delta,
                            **({"importance": importance} if importance is not None else {}),
                        },
                    )
            elif kind == "volumes":
                zone = str(_get(record, "zone", "зона") or f"volume row {row_number}")
                for metric, competitor_field, our_field, delta_field in (
                    ("characters", "competitors_lens", "our_lens", "delta_lens"),
                    ("words", "competitors_words", "our_words", "delta_words"),
                ):
                    competitor_value = _get(record, competitor_field)
                    our_value = _get(record, our_field)
                    delta_value = _get(record, delta_field)
                    if all(value in (None, "") for value in (competitor_value, our_value, delta_value)):
                        continue
                    raw_delta = (
                        _number(delta_value, f"{delta_field}.{sheet['name']}.row{row_number}", blockers)
                        if delta_value not in (None, "") else None
                    )
                    source_order += 1
                    _append_item_v2(
                        items, row_entry, source_sha=source_sha,
                        column_id=_record_column(record, delta_field, competitor_field, our_field),
                        line=1, source_order=source_order,
                        item_type="zone_volume_guidance", text=zone, priority="context",
                        raw_delta=raw_delta, planned_action="use_as_corridor",
                        reason="Zone averages are soft guidance, not a hard length command.",
                        id_basis={"metric": metric, "values": values},
                        attributes={
                            "metric": metric,
                            "competitor_value": competitor_value,
                            "our_value": our_value,
                            "comment": _get(record, "comment", "комментарий"),
                        },
                    )
                if not row_entry["atom_ids"]:
                    blockers.append(f"volume_row_without_metrics:{sheet['name']}:row{row_number}")
            elif kind == "phrases":
                text_value = str(_get(record, "фраза", "phrase") or "").strip()
                if not text_value:
                    blockers.append(f"missing_recommended_phrase:{sheet['name']}:row{row_number}")
                importance = _importance_from_record(
                    record, f"importance.{sheet['name']}.row{row_number}", blockers
                )
                source_order += 1
                _append_item_v2(
                    items, row_entry, source_sha=source_sha,
                    column_id=_record_column(record, "фраза", "phrase"), line=1,
                    source_order=source_order, item_type="recommended_phrase",
                    text=text_value,
                    priority=_priority_from_importance(importance),
                    raw_delta=None, planned_action="natural_semantic_coverage",
                    reason="Exact insertion is not required; use score and document frequency.",
                    id_basis=values,
                    attributes={"importance": importance} if importance is not None else None,
                )
            elif kind == "ignored_aspects":
                source_order += 1
                _append_item_v2(
                    items, row_entry, source_sha=source_sha, column_id="ROW", line=1,
                    source_order=source_order, item_type="ignored_sheet_row",
                    text=f"{sheet['name']} row {row_number}", priority="context",
                    raw_delta=None, planned_action="ignored",
                    reason="Аспектные кластеры are excluded from semantic requirements.",
                    id_basis=values,
                )
            elif kind == "advisory_comparison":
                source_order += 1
                _append_item_v2(
                    items, row_entry, source_sha=source_sha,
                    column_id=_record_column(record, "url", "entity_type"), line=1,
                    source_order=source_order, item_type="advisory_diagnostic",
                    text=str(_get(record, "url", "entity_type") or f"comparison row {row_number}"),
                    priority=_priority_from_record(
                        record, f"priority.{sheet['name']}.row{row_number}", blockers
                    ),
                    raw_delta=None, planned_action="advisory_only",
                    reason="Сравнение оптимизации cannot create absolute targets.",
                    id_basis=values,
                )
            else:
                blockers.append(f"unclassified_sheet:{sheet['name']}:row{row_number}")
                source_order += 1
                _append_item_v2(
                    items, row_entry, source_sha=source_sha, column_id="ROW", line=1,
                    source_order=source_order, item_type="unclassified_source_row",
                    text=f"{sheet['name']} row {row_number}", priority="context",
                    raw_delta=None, planned_action="needs_manual_classification",
                    reason="Non-empty source row was preserved but its sheet role is unknown.",
                    id_basis=values,
                )
            if not row_entry["atom_ids"]:
                blockers.append(f"unaccounted_source_row:{sheet['name']}:row{row_number}")

    weighted_volume = _weighted_volume(blitz_rows, competitor_rows, blockers)
    if weighted_volume.get("status") != "ok":
        blockers.append("weighted_volume_profile_blocked")
    return {
        "seomeat_format": TASK_REPORT,
        "source_manifest": _source_manifest(source, source_sha, sheets),
        "format_detection_evidence": detection["evidence"],
        "preferred_source": True,
        "rows": rows,
        "items": items,
        "inventory_counts": dict(sorted(Counter(item["item_type"] for item in items).items())),
        "inventory_is_truncated": False,
        "reconciliation": _reconciliation_v2(rows, items),
        "blockers": sorted(set(blockers)),
        "weighted_volume_profile": weighted_volume,
        "ignored_sheets": [sheet["name"] for sheet in sheets if sheet["kind"] == "ignored_aspects"],
        "advisory_sheets": [sheet["name"] for sheet in sheets if sheet["kind"] == "advisory_comparison"],
    }


def _general_item_v2(
    items: list[dict[str, Any]],
    row_entry: dict[str, Any],
    *,
    source_sha: str,
    column_id: str,
    line_number: int,
    raw: Any,
    item_type: str,
    source_order: int,
    blockers: list[str],
    semantic_zone: str | None = None,
) -> dict[str, Any]:
    text_value = (
        _task_identity_text(raw)
        if item_type == "task_identity"
        else str(raw).strip()
    )
    delta: float | None = None
    planned_action = "use_as_context"
    reason = ""
    attributes: dict[str, Any] = {}
    if item_type in {"zonal_lemma", "thematic_phrase", "symbol_delta"}:
        if item_type == "symbol_delta" and isinstance(raw, (int, float)) and not isinstance(raw, bool):
            delta = float(raw)
            text_value = semantic_zone or column_id
        else:
            match = DELTA_LINE_RE.match(text_value)
            if not match:
                blockers.append(
                    f"malformed_delta:{row_entry['sheet_name']}:row{row_entry['row_number']}:{column_id}:line{line_number}"
                )
            else:
                label, numeric = match.groups()
                delta = _number(
                    numeric.replace(" ", ""),
                    f"general.{column_id}.row{row_entry['row_number']}.line{line_number}",
                    blockers, required=True,
                )
                text_value = label.strip() or column_id
        if delta is not None:
            attributes["delta_formula"] = "competitor_average_minus_our_page"
            if item_type == "symbol_delta":
                attributes["zone"] = semantic_zone or column_id
                attributes["metric"] = "characters"
            if delta > 0:
                planned_action = "implement_or_improve"
                reason = "Positive delta means deficit: competitor average minus our page."
            elif delta < 0:
                planned_action = "reduce_or_remove"
                reason = "Negative delta means excess coverage: reduce or remove occurrences in this zone."
            else:
                planned_action = "already_sufficient"
                reason = "Zero delta is close to the competitor average."
    return _append_item_v2(
        items, row_entry, source_sha=source_sha, column_id=column_id,
        line=line_number, source_order=source_order, item_type=item_type,
        text=text_value,
        priority="context" if item_type in {"query_context", "competitor_evidence", "task_identity", "source_preamble"} else "medium",
        raw_delta=delta, planned_action=planned_action, reason=reason,
        id_basis=raw, attributes=attributes,
    )


def _parse_general_report_v2(
    source: Path,
    sheets: list[dict[str, Any]],
    detection: dict[str, Any],
) -> dict[str, Any]:
    source_sha = detection["source_sha256"]
    source_id = _source_id(source_sha)
    blockers: list[str] = []
    rows: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    source_order = 0
    row_order = 0

    for sheet in sheets:
        header_row = sheet["header_row"]
        for row_number, values in sheet["rows"]:
            row_order += 1
            classification = (
                "header" if row_number == header_row
                else "preamble" if header_row is not None and row_number < header_row
                else "data"
            )
            row_entry = _row_entry_v2(
                source_sha, source_id, sheet, row_number, row_order, values, classification
            )
            rows.append(row_entry)
            if classification == "header":
                continue
            record = _record_from_row(sheet["columns"], values)
            if classification == "preamble":
                for cell in record.values():
                    if cell["value"] in (None, ""):
                        continue
                    source_order += 1
                    _general_item_v2(
                        items, row_entry, source_sha=source_sha,
                        column_id=cell["column_id"], line_number=1,
                        raw=cell["value"], item_type="source_preamble",
                        source_order=source_order, blockers=blockers,
                    )
                continue
            for column_id, cell in record.items():
                raw = cell["value"]
                if raw in (None, ""):
                    continue
                normalized_column = cell["normalized_header"]
                if normalized_column in GENERAL_ZONE_HEADERS:
                    item_type = "zonal_lemma"
                elif normalized_column in {"тем. фразы", "тем фразы", "тематические фразы"}:
                    item_type = "thematic_phrase"
                elif normalized_column.startswith("сим.") or normalized_column.startswith("сим "):
                    item_type = "symbol_delta"
                elif normalized_column in {"поисковые запросы", "запросы", "queries"}:
                    item_type = "query_context"
                elif normalized_column in {"конкуренты", "competitors"}:
                    item_type = "competitor_evidence"
                elif _is_task_identity_header(normalized_column):
                    item_type = "task_identity"
                else:
                    item_type = "unclassified_cell"
                lines = (
                    [raw]
                    if item_type == "task_identity"
                    or (
                        item_type == "symbol_delta"
                        and isinstance(raw, (int, float))
                        and not isinstance(raw, bool)
                    )
                    else _split_lines(raw)
                )
                for line_number, line in enumerate(lines, start=1):
                    source_order += 1
                    item = _general_item_v2(
                        items, row_entry, source_sha=source_sha,
                        column_id=column_id, line_number=line_number, raw=line,
                        item_type=item_type, source_order=source_order, blockers=blockers,
                        semantic_zone=(
                            re.sub(r"^сим\.?\s*", "", normalized_column).upper()
                            if item_type == "symbol_delta"
                            else None
                        ),
                    )
                    if item_type == "zonal_lemma":
                        item["attributes"]["zone"] = normalized_column.upper()
                    if item_type == "unclassified_cell":
                        item["planned_action"] = "needs_manual_classification"
                        item["reason"] = "Filled compact-report cell has an unknown column role."
                        blockers.append(
                            f"unclassified_cell:{sheet['name']}:row{row_number}:{column_id}"
                        )
            if not row_entry["atom_ids"]:
                blockers.append(f"unaccounted_source_row:{sheet['name']}:row{row_number}")

    return {
        "seomeat_format": GENERAL_REPORT,
        "source_manifest": _source_manifest(source, source_sha, sheets),
        "format_detection_evidence": detection["evidence"],
        "preferred_source": False,
        "rows": rows,
        "items": items,
        "inventory_counts": dict(sorted(Counter(item["item_type"] for item in items).items())),
        "inventory_is_truncated": False,
        "reconciliation": _reconciliation_v2(rows, items),
        "blockers": sorted(set(blockers)),
        "delta_formula": "competitor_average_minus_our_page",
    }


def _parse_recommended_phrases_report_v2(
    source: Path,
    sheets: list[dict[str, Any]],
    detection: dict[str, Any],
) -> dict[str, Any]:
    """Parse a SEOMeat export that contains semantic phrases and metrics only."""
    source_sha = detection["source_sha256"]
    source_id = _source_id(source_sha)
    blockers: list[str] = []
    rows: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    source_order = 0
    row_order = 0

    for sheet in sheets:
        header_row = sheet["header_row"]
        phrase_table = bool(set(sheet["headers"]) & RECOMMENDED_PHRASE_HEADERS)
        for row_number, values in sheet["rows"]:
            row_order += 1
            if row_number == header_row:
                classification = "header"
            elif header_row is not None and row_number < header_row:
                classification = "preamble"
            elif phrase_table:
                classification = "data"
            else:
                classification = "unclassified"
            row_entry = _row_entry_v2(
                source_sha, source_id, sheet, row_number, row_order, values, classification
            )
            rows.append(row_entry)
            if classification == "header":
                continue
            record = _record_from_row(sheet["columns"], values)
            if classification == "preamble":
                for cell in record.values():
                    if cell["value"] in (None, ""):
                        continue
                    source_order += 1
                    _append_item_v2(
                        items, row_entry, source_sha=source_sha,
                        column_id=cell["column_id"], line=1,
                        source_order=source_order, item_type="source_preamble",
                        text=str(cell["value"]), priority="context", raw_delta=None,
                        planned_action="use_as_context",
                        reason="Non-empty cell before the detected phrase table header.",
                        id_basis=cell["value"],
                    )
                continue
            if classification == "unclassified":
                blockers.append(f"unclassified_sheet:{sheet['name']}:row{row_number}")
                source_order += 1
                _append_item_v2(
                    items, row_entry, source_sha=source_sha, column_id="ROW", line=1,
                    source_order=source_order, item_type="unclassified_source_row",
                    text=f"{sheet['name']} row {row_number}", priority="context",
                    raw_delta=None, planned_action="needs_manual_classification",
                    reason="Non-empty source row was preserved but its sheet role is unknown.",
                    id_basis=values,
                )
                continue

            text_value = str(_get(record, "фраза", "phrase") or "").strip()
            if not text_value:
                blockers.append(f"missing_recommended_phrase:{sheet['name']}:row{row_number}")
            importance = _importance_from_record(
                record, f"importance.{sheet['name']}.row{row_number}", blockers
            )
            source_order += 1
            _append_item_v2(
                items, row_entry, source_sha=source_sha,
                column_id=_record_column(record, "фраза", "phrase"), line=1,
                source_order=source_order, item_type="recommended_phrase",
                text=text_value,
                priority=_priority_from_importance(importance),
                raw_delta=None, planned_action="natural_semantic_coverage",
                reason="Semantic-only export: evaluate meaning and cover naturally after selection.",
                id_basis=values,
                attributes={"importance": importance} if importance is not None else None,
            )
            if not row_entry["atom_ids"]:
                blockers.append(f"unaccounted_source_row:{sheet['name']}:row{row_number}")

    return {
        "seomeat_format": RECOMMENDED_PHRASES_REPORT,
        "source_manifest": _source_manifest(source, source_sha, sheets),
        "format_detection_evidence": detection["evidence"],
        "preferred_source": False,
        "rows": rows,
        "items": items,
        "inventory_counts": dict(sorted(Counter(item["item_type"] for item in items).items())),
        "inventory_is_truncated": False,
        "reconciliation": _reconciliation_v2(rows, items),
        "blockers": sorted(set(blockers)),
    }


def _parse_zone_semantic_report_v2(
    source: Path,
    sheets: list[dict[str, Any]],
    detection: dict[str, Any],
) -> dict[str, Any]:
    """Parse the standalone SEOMeat zonal-semantics export."""
    parsed = _parse_task_report_v2(source, sheets, detection)
    parsed["seomeat_format"] = ZONE_SEMANTIC_REPORT
    parsed["preferred_source"] = False
    parsed["blockers"] = [
        blocker
        for blocker in parsed["blockers"]
        if blocker != "weighted_volume_profile_blocked"
    ]
    parsed.pop("weighted_volume_profile", None)
    parsed.pop("ignored_sheets", None)
    parsed.pop("advisory_sheets", None)
    return parsed


def _parse_preloaded_v2(
    source: Path,
    sheets: list[dict[str, Any]],
    detection: dict[str, Any],
) -> dict[str, Any]:
    if detection["format"] == TASK_REPORT:
        return _parse_task_report_v2(source, sheets, detection)
    if detection["format"] == GENERAL_REPORT:
        return _parse_general_report_v2(source, sheets, detection)
    if detection["format"] == RECOMMENDED_PHRASES_REPORT:
        return _parse_recommended_phrases_report_v2(source, sheets, detection)
    if detection["format"] == ZONE_SEMANTIC_REPORT:
        return _parse_zone_semantic_report_v2(source, sheets, detection)
    raise ValueError(f"unsupported_seomeat_workbook:{source}")


def _load_source_once(path: str | Path) -> tuple[Path, list[dict[str, Any]], dict[str, Any]]:
    source = Path(path)
    sheets = _read_workbook(source)
    detection = _detect_from_sheets(source, sheets)
    return source, sheets, detection


def _import_parsed_v2(paths: list[str | Path]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not paths:
        raise ValueError("at least one XLSX is required")
    loaded = [_load_source_once(path) for path in paths]
    task = [entry for entry in loaded if entry[2]["format"] == TASK_REPORT]
    general = [entry for entry in loaded if entry[2]["format"] == GENERAL_REPORT]
    semantic_only = [
        entry for entry in loaded
        if entry[2]["format"] == RECOMMENDED_PHRASES_REPORT
    ]
    zone_semantic = [
        entry for entry in loaded
        if entry[2]["format"] == ZONE_SEMANTIC_REPORT
    ]
    supported_formats = {
        TASK_REPORT,
        GENERAL_REPORT,
        ZONE_SEMANTIC_REPORT,
        RECOMMENDED_PHRASES_REPORT,
    }
    unknown = [entry for entry in loaded if entry[2]["format"] not in supported_formats]
    if len(task) > 1:
        raise ValueError("multiple_task_reports_not_allowed")
    if len(general) > 1:
        raise ValueError("multiple_general_reports_not_allowed")
    if len(semantic_only) > 1:
        raise ValueError("multiple_recommended_phrases_reports_not_allowed")
    if len(zone_semantic) > 1:
        raise ValueError("multiple_zone_semantic_reports_not_allowed")
    if unknown:
        raise ValueError(f"unsupported_seomeat_workbook:{unknown[0][0]}")
    if task:
        primary_loaded = task[0]
        supplemental_loaded = [*general, *zone_semantic, *semantic_only]
        selection_reason = "task-report extended is primary; other supported exports supplement it"
    elif general:
        primary_loaded = general[0]
        supplemental_loaded = [*zone_semantic, *semantic_only]
        selection_reason = "compact general-report is primary; focused semantic exports supplement it"
    elif zone_semantic:
        primary_loaded = zone_semantic[0]
        supplemental_loaded = semantic_only
        selection_reason = "zone-semantic export is primary; phrase-only export supplements it"
    elif semantic_only:
        primary_loaded = semantic_only[0]
        supplemental_loaded = []
        selection_reason = "only recommended-phrases semantic export was available"
    else:
        raise ValueError("no supported SEOMeat workbook detected")
    primary = _parse_preloaded_v2(*primary_loaded)
    supplements = [_parse_preloaded_v2(*entry) for entry in supplemental_loaded]
    primary["selection_reason"] = selection_reason
    return primary, supplements


def _jsonl_bytes(records: list[dict[str, Any]]) -> bytes:
    return b"".join(
        (json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        for record in records
    )


def _bytes_sha256(payload: bytes) -> str:
    import hashlib
    return hashlib.sha256(payload).hexdigest()


def _ledger_descriptor(path: str, payload: bytes, record_count: int) -> dict[str, Any]:
    return {
        "path": path,
        "sha256": _bytes_sha256(payload),
        "size": len(payload),
        "record_count": record_count,
    }


def _supplemental_summary(parsed: dict[str, Any]) -> dict[str, Any]:
    summary = {
        "source_manifest": parsed["source_manifest"],
        "seomeat_format": parsed["seomeat_format"],
        "format_detection_evidence": parsed["format_detection_evidence"],
        "inventory_counts": parsed["inventory_counts"],
        "inventory_is_truncated": False,
        "reconciliation": parsed["reconciliation"],
        "blockers": parsed["blockers"],
    }
    summary["content_binding_sha256"] = stable_hash(summary)
    return summary


def _manifest_v2(
    primary: dict[str, Any],
    supplements: list[dict[str, Any]],
    row_descriptor: dict[str, Any],
    item_descriptor: dict[str, Any],
) -> dict[str, Any]:
    manifest: dict[str, Any] = {
        "schema_version": CONTRACT_SCHEMA_VERSION,
        "artifact_type": NORMALIZED_INTAKE,
        "seomeat_format": primary["seomeat_format"],
        "source_manifest": primary["source_manifest"],
        "format_detection_evidence": primary["format_detection_evidence"],
        "preferred_source": primary["preferred_source"],
        "ledgers": {
            ROW_LEDGER: row_descriptor,
            ITEM_LEDGER: item_descriptor,
        },
        "inventory_counts": primary["inventory_counts"],
        "inventory_is_truncated": False,
        "reconciliation": primary["reconciliation"],
        "blockers": primary["blockers"],
        "supplementary_sources": [_supplemental_summary(parsed) for parsed in supplements],
        "selection_reason": primary["selection_reason"],
    }
    for key in (
        "delta_formula",
        "weighted_volume_profile",
        "ignored_sheets",
        "advisory_sheets",
    ):
        if key in primary:
            manifest[key] = primary[key]
    return _seal_contract(manifest)


def _bundle_payloads(
    primary: dict[str, Any],
    supplements: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    parsed_sources = [primary, *supplements]
    return (
        [row for parsed in parsed_sources for row in parsed["rows"]],
        [item for parsed in parsed_sources for item in parsed["items"]],
    )


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(payload)
    temporary.replace(path)


def write_seomeat_tz_bundle(
    paths: list[str | Path],
    manifest_path: str | Path,
) -> dict[str, Any]:
    """Parse each workbook once and persist a small manifest plus two ledgers."""
    primary, supplements = _import_parsed_v2(paths)
    rows, items = _bundle_payloads(primary, supplements)
    destination = Path(manifest_path)
    if destination.exists() and destination.is_dir():
        destination = destination / "seo-tz-contract.json"
    stem = destination.stem
    row_path = destination.with_name(f"{stem}.rows.jsonl")
    item_path = destination.with_name(f"{stem}.items.jsonl")
    row_payload = _jsonl_bytes(rows)
    item_payload = _jsonl_bytes(items)
    manifest = _manifest_v2(
        primary,
        supplements,
        _ledger_descriptor(row_path.name, row_payload, len(rows)),
        _ledger_descriptor(item_path.name, item_payload, len(items)),
    )
    shape_blockers = validate_tz_contract(manifest)
    if shape_blockers:
        raise ValueError("invalid_generated_seo_tz_manifest:" + ",".join(shape_blockers))
    _atomic_write(row_path, row_payload)
    _atomic_write(item_path, item_payload)
    _atomic_write(
        destination,
        (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"),
    )
    # Verify the persisted manifest and both ledgers without reopening the
    # source workbooks.  Format detection and parsing above share the single
    # `_load_source_once` snapshot; `verify_tz_bundle` with no source paths is
    # intentionally a post-write bundle check, not a second XLSX parse.
    declared_content_blockers = set(str(value) for value in manifest.get("blockers", []))
    for summary in manifest.get("supplementary_sources", []):
        declared_content_blockers.update(
            f"supplementary:{summary['source_manifest']['source_id']}:{value}"
            for value in summary.get("blockers", [])
        )
    post_write_blockers = [
        blocker
        for blocker in verify_tz_bundle(destination)
        if blocker not in declared_content_blockers
    ]
    if post_write_blockers:
        raise ValueError(
            "invalid_persisted_seo_tz_bundle:" + ",".join(post_write_blockers)
        )
    return manifest


def _memory_manifest(
    primary: dict[str, Any],
    supplements: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    rows, items = _bundle_payloads(primary, supplements)
    row_payload = _jsonl_bytes(rows)
    item_payload = _jsonl_bytes(items)
    manifest = _manifest_v2(
        primary,
        supplements,
        _ledger_descriptor("seo-tz.rows.jsonl", row_payload, len(rows)),
        _ledger_descriptor("seo-tz.items.jsonl", item_payload, len(items)),
    )
    return manifest, rows, items


def import_seomeat_tz(
    paths: list[str | Path],
    output_manifest: str | Path | None = None,
) -> dict[str, Any]:
    """Import SEO TZ.

    With ``output_manifest`` this is the compact persisted Contract v2 API.
    Without it, return an in-memory hydrated compatibility view; no raw source
    payload is duplicated inside semantic items.
    """
    if output_manifest is not None:
        return write_seomeat_tz_bundle(paths, output_manifest)
    primary, supplements = _import_parsed_v2(paths)
    manifest, rows, items = _memory_manifest(primary, supplements)
    return hydrate_seomeat_tz_contract(manifest, rows, items)


def parse_task_report(
    path: str | Path,
    *,
    sheets: list[dict[str, Any]] | None = None,
    detection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    source = Path(path)
    loaded_sheets = sheets if sheets is not None else _read_workbook(source)
    loaded_detection = detection or _detect_from_sheets(source, loaded_sheets)
    parsed = _parse_task_report_v2(source, loaded_sheets, loaded_detection)
    parsed["selection_reason"] = "task-report extended parsed directly"
    manifest, rows, items = _memory_manifest(parsed, [])
    return hydrate_seomeat_tz_contract(manifest, rows, items)


def parse_general_report(
    path: str | Path,
    *,
    sheets: list[dict[str, Any]] | None = None,
    detection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    source = Path(path)
    loaded_sheets = sheets if sheets is not None else _read_workbook(source)
    loaded_detection = detection or _detect_from_sheets(source, loaded_sheets)
    parsed = _parse_general_report_v2(source, loaded_sheets, loaded_detection)
    parsed["selection_reason"] = "general-report compact parsed directly"
    manifest, rows, items = _memory_manifest(parsed, [])
    return hydrate_seomeat_tz_contract(manifest, rows, items)


def _closed_shape(
    value: Any,
    required: set[str],
    optional: set[str],
    path: str,
    blockers: list[str],
) -> dict[str, Any]:
    if not isinstance(value, dict):
        blockers.append(f"{path}:object_required")
        return {}
    missing = sorted(required - set(value))
    unexpected = sorted(set(value) - required - optional)
    blockers.extend(f"{path}:missing:{key}" for key in missing)
    blockers.extend(f"{path}:unexpected:{key}" for key in unexpected)
    return value


def _valid_nonnegative_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _validate_source_manifest(value: Any, path: str, blockers: list[str]) -> None:
    source = _closed_shape(
        value,
        {"source_id", "path", "sha256", "size", "sheet_count", "sheets"},
        set(), path, blockers,
    )
    if not SOURCE_ID_RE.fullmatch(str(source.get("source_id", ""))):
        blockers.append(f"{path}:source_id_invalid")
    if not isinstance(source.get("path"), str) or not source.get("path"):
        blockers.append(f"{path}:path_invalid")
    if not SHA256_RE.fullmatch(str(source.get("sha256", ""))):
        blockers.append(f"{path}:sha256_invalid")
    if not _valid_nonnegative_int(source.get("size")) or source.get("size", 0) < 1:
        blockers.append(f"{path}:size_invalid")
    sheets = source.get("sheets")
    if not isinstance(sheets, list):
        blockers.append(f"{path}:sheets_array_required")
        sheets = []
    if (
        not _valid_nonnegative_int(source.get("sheet_count"))
        or source.get("sheet_count", 0) < 1
        or source.get("sheet_count") != len(sheets)
    ):
        blockers.append(f"{path}:sheet_count_mismatch")
    if not sheets:
        blockers.append(f"{path}:sheets_empty")
    for index, raw_sheet in enumerate(sheets):
        sheet_path = f"{path}.sheets[{index}]"
        sheet = _closed_shape(
            raw_sheet,
            {"sheet_name", "sheet_index", "sheet_kind", "header_row", "columns", "header_issues"},
            set(), sheet_path, blockers,
        )
        if not isinstance(sheet.get("sheet_name"), str) or not sheet.get("sheet_name"):
            blockers.append(f"{sheet_path}:sheet_name_invalid")
        if not _valid_nonnegative_int(sheet.get("sheet_index")) or sheet.get("sheet_index", 0) < 1:
            blockers.append(f"{sheet_path}:sheet_index_invalid")
        if sheet.get("header_row") is not None and (
            not _valid_nonnegative_int(sheet.get("header_row")) or sheet.get("header_row", 0) < 1
        ):
            blockers.append(f"{sheet_path}:header_row_invalid")
        columns = sheet.get("columns")
        if not isinstance(columns, list):
            blockers.append(f"{sheet_path}:columns_array_required")
            columns = []
        column_ids: list[str] = []
        semantic_keys: list[str] = []
        for column_index, raw_column in enumerate(columns):
            column_path = f"{sheet_path}.columns[{column_index}]"
            column = _closed_shape(
                raw_column,
                {"column_id", "column_index", "normalized_header", "semantic_key", "occurrence"},
                set(), column_path, blockers,
            )
            column_ids.append(str(column.get("column_id", "")))
            semantic_keys.append(str(column.get("semantic_key", "")))
            if not _valid_nonnegative_int(column.get("column_index")) or column.get("column_index", 0) < 1:
                blockers.append(f"{column_path}:column_index_invalid")
            elif column.get("column_id") != get_column_letter(column["column_index"]):
                blockers.append(f"{column_path}:column_identity_mismatch")
            if not isinstance(column.get("normalized_header"), str):
                blockers.append(f"{column_path}:normalized_header_invalid")
            if not isinstance(column.get("semantic_key"), str) or not column.get("semantic_key"):
                blockers.append(f"{column_path}:semantic_key_invalid")
            if not _valid_nonnegative_int(column.get("occurrence")) or column.get("occurrence", 0) < 1:
                blockers.append(f"{column_path}:occurrence_invalid")
        if len(column_ids) != len(set(column_ids)):
            blockers.append(f"{sheet_path}:duplicate_column_ids")
        if len(semantic_keys) != len(set(semantic_keys)):
            blockers.append(f"{sheet_path}:duplicate_semantic_keys")
        issues = sheet.get("header_issues")
        if not isinstance(issues, list):
            blockers.append(f"{sheet_path}:header_issues_array_required")
            issues = []
        for issue_index, raw_issue in enumerate(issues):
            issue = _closed_shape(
                raw_issue, {"column_id", "issue"}, set(),
                f"{sheet_path}.header_issues[{issue_index}]", blockers,
            )
            if issue.get("issue") not in {"blank_header_with_data", "duplicate_header"}:
                blockers.append(f"{sheet_path}.header_issues[{issue_index}]:issue_invalid")
            if issue.get("column_id") not in column_ids:
                blockers.append(f"{sheet_path}.header_issues[{issue_index}]:column_id_unknown")


def _validate_reconciliation(value: Any, path: str, blockers: list[str]) -> None:
    reconciliation = _closed_shape(
        value,
        {
            "non_header_source_rows", "raw_atoms", "normalized_items",
            "disposition_rows", "unaccounted_rows", "duplicate_item_ids",
        },
        set(), path, blockers,
    )
    for key in (
        "non_header_source_rows", "raw_atoms", "normalized_items",
        "disposition_rows", "duplicate_item_ids",
    ):
        if not _valid_nonnegative_int(reconciliation.get(key)):
            blockers.append(f"{path}:{key}_invalid")
    unaccounted = reconciliation.get("unaccounted_rows")
    if not isinstance(unaccounted, list):
        blockers.append(f"{path}:unaccounted_rows_array_required")
        unaccounted = []
    for index, raw_row in enumerate(unaccounted):
        row = _closed_shape(
            raw_row, {"source_row_id"}, set(),
            f"{path}.unaccounted_rows[{index}]", blockers,
        )
        if not ROW_ID_RE.fullmatch(str(row.get("source_row_id", ""))):
            blockers.append(f"{path}.unaccounted_rows[{index}]:source_row_id_invalid")


def _validate_ledger_descriptor(value: Any, path: str, blockers: list[str]) -> None:
    descriptor = _closed_shape(
        value, {"path", "sha256", "size", "record_count"}, set(), path, blockers
    )
    ledger_path = descriptor.get("path")
    if not isinstance(ledger_path, str) or not ledger_path or Path(ledger_path).is_absolute() or ".." in Path(ledger_path).parts:
        blockers.append(f"{path}:path_invalid")
    if not SHA256_RE.fullmatch(str(descriptor.get("sha256", ""))):
        blockers.append(f"{path}:sha256_invalid")
    if not _valid_nonnegative_int(descriptor.get("size")):
        blockers.append(f"{path}:size_invalid")
    if not _valid_nonnegative_int(descriptor.get("record_count")):
        blockers.append(f"{path}:record_count_invalid")


def _validate_weighted_profile(value: Any, path: str, blockers: list[str]) -> None:
    required = {
        "status", "top3_status", "top3_reason", "top3_sample_count",
        "top3_symbols", "top3_shape", "position_resolution_issues",
    }
    optional = {"reason", "sample_count", "minimum", "median", "weighted_mean", "maximum"}
    profile = _closed_shape(value, required, optional, path, blockers)
    if profile.get("status") not in {"ok", "blocked"}:
        blockers.append(f"{path}:status_invalid")
    if profile.get("top3_status") not in {"sufficient", "insufficient"}:
        blockers.append(f"{path}:top3_status_invalid")
    if profile.get("top3_shape") not in {"shorter", "longer", "mixed_or_typical", "insufficient"}:
        blockers.append(f"{path}:top3_shape_invalid")
    if not isinstance(profile.get("top3_symbols"), list):
        blockers.append(f"{path}:top3_symbols_array_required")
    issues = profile.get("position_resolution_issues")
    if not isinstance(issues, list):
        blockers.append(f"{path}:position_resolution_issues_array_required")
        issues = []
    for index, raw_issue in enumerate(issues):
        issue = _closed_shape(
            raw_issue, {"url", "reason"}, {"positions", "selected_position"},
            f"{path}.position_resolution_issues[{index}]", blockers,
        )
        if issue.get("reason") not in {"position_missing", "ambiguous_duplicate_url_positions"}:
            blockers.append(f"{path}.position_resolution_issues[{index}]:reason_invalid")


def validate_tz_contract(contract: Any) -> list[str]:
    """Dependency-free strict validation for the persisted v2 manifest."""
    blockers: list[str] = []
    required = {
        "schema_version", "artifact_type", "seomeat_format", "source_manifest",
        "format_detection_evidence", "preferred_source", "ledgers",
        "inventory_counts", "inventory_is_truncated", "reconciliation",
        "blockers", "supplementary_sources", "selection_reason", CONTRACT_HASH_FIELD,
    }
    optional = {
        "delta_formula", "weighted_volume_profile", "ignored_sheets", "advisory_sheets",
    }
    manifest = _closed_shape(contract, required, optional, "contract", blockers)
    if manifest.get("schema_version") != CONTRACT_SCHEMA_VERSION:
        blockers.append("contract:schema_version_invalid")
    if manifest.get("artifact_type") != NORMALIZED_INTAKE:
        blockers.append("contract:artifact_type_invalid")
    fmt = manifest.get("seomeat_format")
    if fmt not in {
        TASK_REPORT,
        GENERAL_REPORT,
        ZONE_SEMANTIC_REPORT,
        RECOMMENDED_PHRASES_REPORT,
    }:
        blockers.append("contract:seomeat_format_invalid")
    if not isinstance(manifest.get("preferred_source"), bool):
        blockers.append("contract:preferred_source_invalid")
    if manifest.get("inventory_is_truncated") is not False:
        blockers.append("contract:inventory_is_truncated_must_be_false")
    evidence = manifest.get("format_detection_evidence")
    if not isinstance(evidence, list) or any(not isinstance(value, str) for value in evidence):
        blockers.append("contract:format_detection_evidence_invalid")
    if not isinstance(manifest.get("selection_reason"), str) or not manifest.get("selection_reason"):
        blockers.append("contract:selection_reason_invalid")
    _validate_source_manifest(manifest.get("source_manifest"), "contract.source_manifest", blockers)
    ledgers = _closed_shape(
        manifest.get("ledgers"), {ROW_LEDGER, ITEM_LEDGER}, set(), "contract.ledgers", blockers
    )
    _validate_ledger_descriptor(ledgers.get(ROW_LEDGER), f"contract.ledgers.{ROW_LEDGER}", blockers)
    _validate_ledger_descriptor(ledgers.get(ITEM_LEDGER), f"contract.ledgers.{ITEM_LEDGER}", blockers)
    counts = manifest.get("inventory_counts")
    if not isinstance(counts, dict) or any(
        not isinstance(key, str) or not _valid_nonnegative_int(value)
        for key, value in (counts.items() if isinstance(counts, dict) else [])
    ):
        blockers.append("contract:inventory_counts_invalid")
    _validate_reconciliation(manifest.get("reconciliation"), "contract.reconciliation", blockers)
    declared_blockers = manifest.get("blockers")
    if not isinstance(declared_blockers, list) or any(not isinstance(value, str) for value in declared_blockers):
        blockers.append("contract:blockers_invalid")
    elif len(declared_blockers) != len(set(declared_blockers)):
        blockers.append("contract:blockers_not_unique")
    supplementary = manifest.get("supplementary_sources")
    if not isinstance(supplementary, list) or len(supplementary) > 3:
        blockers.append("contract:supplementary_sources_invalid")
        supplementary = []
    allowed_supplementary_formats = {
        TASK_REPORT: {
            GENERAL_REPORT,
            ZONE_SEMANTIC_REPORT,
            RECOMMENDED_PHRASES_REPORT,
        },
        GENERAL_REPORT: {ZONE_SEMANTIC_REPORT, RECOMMENDED_PHRASES_REPORT},
        ZONE_SEMANTIC_REPORT: {RECOMMENDED_PHRASES_REPORT},
        RECOMMENDED_PHRASES_REPORT: set(),
    }.get(fmt, set())
    for index, raw_summary in enumerate(supplementary):
        path = f"contract.supplementary_sources[{index}]"
        summary = _closed_shape(
            raw_summary,
            {
                "source_manifest", "seomeat_format", "format_detection_evidence",
                "inventory_counts", "inventory_is_truncated", "reconciliation",
                "blockers", "content_binding_sha256",
            },
            set(), path, blockers,
        )
        _validate_source_manifest(summary.get("source_manifest"), f"{path}.source_manifest", blockers)
        if summary.get("seomeat_format") not in allowed_supplementary_formats:
            blockers.append(f"{path}:source_role_invalid")
        summary_counts = summary.get("inventory_counts")
        if not isinstance(summary_counts, dict) or any(
            not isinstance(key, str) or not _valid_nonnegative_int(value)
            for key, value in (
                summary_counts.items() if isinstance(summary_counts, dict) else []
            )
        ):
            blockers.append(f"{path}:inventory_counts_invalid")
        if summary.get("inventory_is_truncated") is not False:
            blockers.append(f"{path}:inventory_is_truncated_must_be_false")
        summary_blockers = summary.get("blockers")
        if (
            not isinstance(summary_blockers, list)
            or any(not isinstance(value, str) for value in summary_blockers)
            or len(summary_blockers) != len(set(summary_blockers))
        ):
            blockers.append(f"{path}:blockers_invalid")
        _validate_reconciliation(summary.get("reconciliation"), f"{path}.reconciliation", blockers)
        content_hash = summary.get("content_binding_sha256")
        without_hash = {key: value for key, value in summary.items() if key != "content_binding_sha256"}
        if not SHA256_RE.fullmatch(str(content_hash or "")) or stable_hash(without_hash) != content_hash:
            blockers.append(f"{path}:content_binding_sha256_mismatch")
    if fmt == TASK_REPORT:
        for key in ("weighted_volume_profile", "ignored_sheets", "advisory_sheets"):
            if key not in manifest:
                blockers.append(f"contract:missing:{key}")
        _validate_weighted_profile(
            manifest.get("weighted_volume_profile"), "contract.weighted_volume_profile", blockers
        )
        for key in ("ignored_sheets", "advisory_sheets"):
            values = manifest.get(key)
            if (
                not isinstance(values, list)
                or any(not isinstance(value, str) for value in values)
                or len(values) != len(set(values))
            ):
                blockers.append(f"contract:{key}_invalid")
    if fmt == GENERAL_REPORT and manifest.get("delta_formula") != "competitor_average_minus_our_page":
        blockers.append("contract:delta_formula_invalid")
    claimed_hash = manifest.get(CONTRACT_HASH_FIELD)
    if not SHA256_RE.fullmatch(str(claimed_hash or "")):
        blockers.append("contract:contract_sha256_invalid")
    elif stable_hash(_payload_without_contract_hash(manifest)) != claimed_hash:
        blockers.append("contract:contract_sha256_mismatch")
    return sorted(set(blockers))


def _validate_row_record(row: Any, index: int) -> list[str]:
    blockers: list[str] = []
    path = f"row_ledger[{index}]"
    value = _closed_shape(
        row,
        {
            "source_row_id", "source_id", "sheet_name", "sheet_index", "row_number",
            "row_order", "classification", "width", "cells", "atom_ids",
        },
        set(), path, blockers,
    )
    if not ROW_ID_RE.fullmatch(str(value.get("source_row_id", ""))):
        blockers.append(f"{path}:source_row_id_invalid")
    if not SOURCE_ID_RE.fullmatch(str(value.get("source_id", ""))):
        blockers.append(f"{path}:source_id_invalid")
    for key in ("sheet_index", "row_number", "row_order"):
        if not _valid_nonnegative_int(value.get(key)) or value.get(key, 0) < 1:
            blockers.append(f"{path}:{key}_invalid")
    if not _valid_nonnegative_int(value.get("width")):
        blockers.append(f"{path}:width_invalid")
    if value.get("classification") not in {"header", "preamble", "data", "ignored", "advisory", "unclassified"}:
        blockers.append(f"{path}:classification_invalid")
    cells = value.get("cells")
    if not isinstance(cells, list):
        blockers.append(f"{path}:cells_array_required")
        cells = []
    cell_ids: list[str] = []
    for cell_index, raw_cell in enumerate(cells):
        cell = _closed_shape(
            raw_cell, {"column_id", "column_index", "value"}, set(),
            f"{path}.cells[{cell_index}]", blockers,
        )
        cell_ids.append(str(cell.get("column_id", "")))
        if not _valid_nonnegative_int(cell.get("column_index")) or cell.get("column_index", 0) < 1:
            blockers.append(f"{path}.cells[{cell_index}]:column_index_invalid")
    if len(cell_ids) != len(set(cell_ids)):
        blockers.append(f"{path}:duplicate_cell_columns")
    atom_ids = value.get("atom_ids")
    if not isinstance(atom_ids, list) or any(not ITEM_ID_RE.fullmatch(str(item_id)) for item_id in atom_ids):
        blockers.append(f"{path}:atom_ids_invalid")
    elif len(atom_ids) != len(set(atom_ids)):
        blockers.append(f"{path}:atom_ids_not_unique")
    return blockers


def _validate_item_record(item: Any, index: int) -> list[str]:
    blockers: list[str] = []
    path = f"item_ledger[{index}]"
    value = _closed_shape(
        item,
        {
            "item_id", "source_id", "source_row_id", "source_column_id", "source_line",
            "source_order", "item_type", "text", "priority", "raw_delta",
            "planned_action", "reason", "attributes",
        },
        set(), path, blockers,
    )
    if not ITEM_ID_RE.fullmatch(str(value.get("item_id", ""))):
        blockers.append(f"{path}:item_id_invalid")
    if not SOURCE_ID_RE.fullmatch(str(value.get("source_id", ""))):
        blockers.append(f"{path}:source_id_invalid")
    if not ROW_ID_RE.fullmatch(str(value.get("source_row_id", ""))):
        blockers.append(f"{path}:source_row_id_invalid")
    for key in ("source_line", "source_order"):
        if not _valid_nonnegative_int(value.get(key)) or value.get(key, 0) < 1:
            blockers.append(f"{path}:{key}_invalid")
    if value.get("item_type") not in ITEM_TYPES:
        blockers.append(f"{path}:item_type_invalid")
    if value.get("priority") not in {"context", "low", "medium", "important"}:
        blockers.append(f"{path}:priority_invalid")
    if value.get("planned_action") not in PLANNED_ACTIONS:
        blockers.append(f"{path}:planned_action_invalid")
    if value.get("raw_delta") is not None and (
        isinstance(value.get("raw_delta"), bool) or not isinstance(value.get("raw_delta"), (int, float))
    ):
        blockers.append(f"{path}:raw_delta_invalid")
    for key in ("source_column_id", "text", "reason"):
        if not isinstance(value.get(key), str):
            blockers.append(f"{path}:{key}_invalid")
    attributes = value.get("attributes")
    if not isinstance(attributes, dict):
        blockers.append(f"{path}:attributes_object_required")
    else:
        blockers.extend(
            f"{path}.attributes:unexpected:{key}"
            for key in sorted(set(attributes) - ITEM_ATTRIBUTE_KEYS)
        )
        if "parent_item_id" in attributes and not ITEM_ID_RE.fullmatch(
            str(attributes["parent_item_id"])
        ):
            blockers.append(f"{path}.attributes:parent_item_id_invalid")
        if "metric" in attributes and attributes["metric"] not in {"characters", "words"}:
            blockers.append(f"{path}.attributes:metric_invalid")
        if "delta_formula" in attributes and attributes["delta_formula"] != "competitor_average_minus_our_page":
            blockers.append(f"{path}.attributes:delta_formula_invalid")
        for numeric_key in ("zone_delta",):
            if numeric_key in attributes and (
                isinstance(attributes[numeric_key], bool)
                or not isinstance(attributes[numeric_key], (int, float))
            ):
                blockers.append(f"{path}.attributes:{numeric_key}_invalid")
        if "is_user_page" in attributes and not isinstance(attributes["is_user_page"], bool):
            blockers.append(f"{path}.attributes:is_user_page_invalid")
        for string_key in ("zone", "url", "title", "category"):
            if string_key in attributes and not isinstance(attributes[string_key], str):
                blockers.append(f"{path}.attributes:{string_key}_invalid")
    if "raw_value" in value or "raw_record" in value:
        blockers.append(f"{path}:raw_payload_forbidden")
    return blockers


def _read_jsonl_records(
    manifest: dict[str, Any],
    base: Path,
    ledger_name: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    blockers: list[str] = []
    descriptor = manifest.get("ledgers", {}).get(ledger_name, {})
    raw_path = descriptor.get("path")
    if not isinstance(raw_path, str):
        return [], [f"{ledger_name}:path_invalid"]
    path = (base / raw_path).resolve()
    try:
        path.relative_to(base.resolve())
    except ValueError:
        return [], [f"{ledger_name}:path_escapes_bundle"]
    if not path.is_file():
        return [], [f"{ledger_name}:file_missing:{path}"]
    payload = path.read_bytes()
    if len(payload) != descriptor.get("size"):
        blockers.append(f"{ledger_name}:size_mismatch")
    if _bytes_sha256(payload) != descriptor.get("sha256"):
        blockers.append(f"{ledger_name}:sha256_mismatch")
    records: list[dict[str, Any]] = []
    for line_number, raw_line in enumerate(payload.splitlines(), start=1):
        if not raw_line.strip():
            blockers.append(f"{ledger_name}:blank_line:{line_number}")
            continue
        try:
            record = json.loads(raw_line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            blockers.append(f"{ledger_name}:invalid_json:{line_number}")
            continue
        records.append(record)
    if len(records) != descriptor.get("record_count"):
        blockers.append(f"{ledger_name}:record_count_mismatch")
    validator = _validate_row_record if ledger_name == ROW_LEDGER else _validate_item_record
    for index, record in enumerate(records):
        blockers.extend(validator(record, index))
    return records, blockers


def _manifest_and_base(manifest_or_path: dict[str, Any] | str | Path) -> tuple[dict[str, Any], Path]:
    if isinstance(manifest_or_path, dict):
        return copy.deepcopy(manifest_or_path), Path.cwd()
    path = Path(manifest_or_path).resolve()
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("seo_tz_manifest_object_required")
    return payload, path.parent


def load_seomeat_tz_bundle(
    manifest_or_path: dict[str, Any] | str | Path,
    *,
    hydrate: bool = True,
) -> dict[str, Any]:
    """Load and hash-check a Contract v2 bundle, optionally hydrating it."""
    manifest, base = _manifest_and_base(manifest_or_path)
    if manifest.get("schema_version") == 1:
        return manifest
    blockers = validate_tz_contract(manifest)
    rows, row_blockers = _read_jsonl_records(manifest, base, ROW_LEDGER)
    items, item_blockers = _read_jsonl_records(manifest, base, ITEM_LEDGER)
    blockers.extend(row_blockers)
    blockers.extend(item_blockers)
    blockers.extend(_verify_ledger_reconciliation(manifest, rows, items))
    if blockers:
        raise ValueError("seo_tz_bundle_invalid:" + ",".join(sorted(set(blockers))))
    return hydrate_seomeat_tz_contract(manifest, rows, items) if hydrate else manifest


def hydrate_seomeat_tz_contract(
    manifest: dict[str, Any],
    rows: list[dict[str, Any]],
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Create the legacy consumer view in memory without persisting duplicates."""
    primary_source_id = manifest["source_manifest"]["source_id"]
    primary_rows = [row for row in rows if row.get("source_id") == primary_source_id]
    primary_items = [item for item in items if item.get("source_id") == primary_source_id]
    row_by_id = {row["source_row_id"]: row for row in primary_rows}
    legacy_rows: list[dict[str, Any]] = []
    for row in primary_rows:
        raw_values: list[Any] = [None] * row["width"]
        for cell in row["cells"]:
            if 1 <= cell["column_index"] <= len(raw_values):
                raw_values[cell["column_index"] - 1] = cell["value"]
        legacy_rows.append({
            "source_row_id": row["source_row_id"],
            "sheet": row["sheet_name"],
            "row": row["row_number"],
            "classification": row["classification"],
            "raw_values": raw_values,
            "atom_ids": list(row["atom_ids"]),
            "atom_count": len(row["atom_ids"]),
        })
    legacy_items: list[dict[str, Any]] = []
    for item in primary_items:
        row = row_by_id[item["source_row_id"]]
        legacy = {
            "item_id": item["item_id"],
            "source_row_id": item["source_row_id"],
            "source_sheet": row["sheet_name"],
            "source_row": row["row_number"],
            "source_column": item["source_column_id"],
            "source_line": item["source_line"],
            "source_order": item["source_order"],
            "item_type": item["item_type"],
            "text": item["text"],
            "priority": item["priority"],
            "raw_delta": item["raw_delta"],
            "planned_action": item["planned_action"],
            "reason": item["reason"],
        }
        legacy.update(item.get("attributes", {}))
        legacy_items.append(legacy)
    hydrated = copy.deepcopy(manifest)
    hydrated["source_row_inventory"] = legacy_rows
    hydrated["full_input_inventory"] = legacy_items
    hydrated["term_disposition_seed"] = [_disposition(item) for item in legacy_items]
    hydrated["hydrated_from_ledgers"] = True
    hydration_blockers = validate_hydrated_tz_contract(hydrated)
    if hydration_blockers:
        raise ValueError(
            "invalid_hydrated_seo_tz_contract:" + ",".join(hydration_blockers)
        )
    return hydrated


def validate_hydrated_tz_contract(contract: Any) -> list[str]:
    """Validate and bind the in-memory compatibility view of Contract v2.

    Persisted v2 manifests are strictly validated separately.  This validator
    closes the three arrays added during hydration so a damaged compatibility
    item cannot lose its type and then be silently treated as an automatic
    disposition by downstream semantic projections.
    """
    blockers: list[str] = []
    if not isinstance(contract, dict):
        return ["hydrated:object_required"]

    rows = contract.get("source_row_inventory")
    items = contract.get("full_input_inventory")
    dispositions = contract.get("term_disposition_seed")
    if not isinstance(rows, list):
        blockers.append("hydrated.source_row_inventory:array_required")
        rows = []
    if not isinstance(items, list):
        blockers.append("hydrated.full_input_inventory:array_required")
        items = []
    if not isinstance(dispositions, list):
        blockers.append("hydrated.term_disposition_seed:array_required")
        dispositions = []

    row_required = {
        "source_row_id", "sheet", "row", "classification", "raw_values",
        "atom_ids", "atom_count",
    }
    item_required = {
        "item_id", "source_row_id", "source_sheet", "source_row",
        "source_column", "source_line", "source_order", "item_type", "text",
        "priority", "raw_delta", "planned_action", "reason",
    }
    disposition_required = {
        "item_id", "source_sheet", "source_row", "source_column",
        "source_order", "item_type", "text", "raw_delta", "priority",
        "planned_action", "reason", "target_blocks", "final_status",
    }
    disposition_optional = {"source_line", "parent_item_id"}

    row_by_id: dict[str, dict[str, Any]] = {}
    flattened_atom_ids: list[str] = []
    for index, raw_row in enumerate(rows):
        path = f"hydrated.source_row_inventory[{index}]"
        row = _closed_shape(raw_row, row_required, set(), path, blockers)
        row_id = str(row.get("source_row_id", ""))
        if not ROW_ID_RE.fullmatch(row_id):
            blockers.append(f"{path}:source_row_id_invalid")
        elif row_id in row_by_id:
            blockers.append(f"{path}:source_row_id_duplicate")
        else:
            row_by_id[row_id] = row
        if not isinstance(row.get("sheet"), str) or not row.get("sheet"):
            blockers.append(f"{path}:sheet_invalid")
        if not _valid_nonnegative_int(row.get("row")) or row.get("row", 0) < 1:
            blockers.append(f"{path}:row_invalid")
        if row.get("classification") not in {
            "header", "preamble", "data", "ignored", "advisory", "unclassified",
        }:
            blockers.append(f"{path}:classification_invalid")
        if not isinstance(row.get("raw_values"), list):
            blockers.append(f"{path}:raw_values_array_required")
        atom_ids = row.get("atom_ids")
        if not isinstance(atom_ids, list) or any(
            not ITEM_ID_RE.fullmatch(str(item_id)) for item_id in atom_ids
        ):
            blockers.append(f"{path}:atom_ids_invalid")
            atom_ids = []
        elif len(atom_ids) != len(set(atom_ids)):
            blockers.append(f"{path}:atom_ids_not_unique")
        flattened_atom_ids.extend(str(item_id) for item_id in atom_ids)
        if row.get("atom_count") != len(atom_ids):
            blockers.append(f"{path}:atom_count_mismatch")

    item_ids: list[str] = []
    item_by_id: dict[str, dict[str, Any]] = {}
    structurally_complete_items: list[dict[str, Any]] = []
    for index, raw_item in enumerate(items):
        path = f"hydrated.full_input_inventory[{index}]"
        item = _closed_shape(
            raw_item, item_required, ITEM_ATTRIBUTE_KEYS, path, blockers
        )
        complete = item_required <= set(item)
        item_id = str(item.get("item_id", ""))
        item_ids.append(item_id)
        if not ITEM_ID_RE.fullmatch(item_id):
            blockers.append(f"{path}:item_id_invalid")
        elif item_id in item_by_id:
            blockers.append(f"{path}:item_id_duplicate")
        else:
            item_by_id[item_id] = item
        row_id = str(item.get("source_row_id", ""))
        if not ROW_ID_RE.fullmatch(row_id):
            blockers.append(f"{path}:source_row_id_invalid")
        source_row = row_by_id.get(row_id)
        if source_row is None:
            blockers.append(f"{path}:source_row_unbound")
        else:
            if item.get("source_sheet") != source_row.get("sheet"):
                blockers.append(f"{path}:source_sheet_binding_mismatch")
            if item.get("source_row") != source_row.get("row"):
                blockers.append(f"{path}:source_row_binding_mismatch")
            if item_id not in source_row.get("atom_ids", []):
                blockers.append(f"{path}:source_atom_binding_missing")
        for key in ("source_row", "source_line", "source_order"):
            if not _valid_nonnegative_int(item.get(key)) or item.get(key, 0) < 1:
                blockers.append(f"{path}:{key}_invalid")
        for key in ("source_sheet", "source_column", "text", "reason"):
            if not isinstance(item.get(key), str):
                blockers.append(f"{path}:{key}_invalid")
        if item.get("item_type") not in ITEM_TYPES:
            blockers.append(f"{path}:item_type_invalid")
        if item.get("priority") not in {"context", "low", "medium", "important"}:
            blockers.append(f"{path}:priority_invalid")
        if item.get("planned_action") not in PLANNED_ACTIONS:
            blockers.append(f"{path}:planned_action_invalid")
        if item.get("raw_delta") is not None and (
            isinstance(item.get("raw_delta"), bool)
            or not isinstance(item.get("raw_delta"), (int, float))
        ):
            blockers.append(f"{path}:raw_delta_invalid")
        if "parent_item_id" in item and not ITEM_ID_RE.fullmatch(
            str(item.get("parent_item_id", ""))
        ):
            blockers.append(f"{path}:parent_item_id_invalid")
        if "metric" in item and item.get("metric") not in {"characters", "words"}:
            blockers.append(f"{path}:metric_invalid")
        if "delta_formula" in item and item.get("delta_formula") != (
            "competitor_average_minus_our_page"
        ):
            blockers.append(f"{path}:delta_formula_invalid")
        if "zone_delta" in item and (
            isinstance(item.get("zone_delta"), bool)
            or not isinstance(item.get("zone_delta"), (int, float))
        ):
            blockers.append(f"{path}:zone_delta_invalid")
        if "is_user_page" in item and not isinstance(item.get("is_user_page"), bool):
            blockers.append(f"{path}:is_user_page_invalid")
        for key in ("zone", "url", "title", "category"):
            if key in item and not isinstance(item.get(key), str):
                blockers.append(f"{path}:{key}_invalid")
        if complete:
            structurally_complete_items.append(item)

    if flattened_atom_ids != item_ids:
        blockers.append("hydrated:row_item_binding_mismatch")

    disposition_ids: list[str] = []
    for index, raw_disposition in enumerate(dispositions):
        path = f"hydrated.term_disposition_seed[{index}]"
        disposition = _closed_shape(
            raw_disposition,
            disposition_required,
            disposition_optional,
            path,
            blockers,
        )
        disposition_id = str(disposition.get("item_id", ""))
        disposition_ids.append(disposition_id)
        if not ITEM_ID_RE.fullmatch(disposition_id):
            blockers.append(f"{path}:item_id_invalid")
        if not isinstance(disposition.get("target_blocks"), list):
            blockers.append(f"{path}:target_blocks_array_required")
        if disposition.get("final_status") not in {
            "pending", "ignored", "advisory_only",
        }:
            blockers.append(f"{path}:final_status_invalid")

    if disposition_ids != item_ids:
        blockers.append("hydrated:disposition_item_binding_mismatch")
    if len(structurally_complete_items) == len(items):
        expected_dispositions = [
            _disposition(item) for item in structurally_complete_items
        ]
        if dispositions != expected_dispositions:
            blockers.append("hydrated:disposition_payload_binding_mismatch")

    return sorted(set(blockers))


def _verify_ledger_reconciliation(
    manifest: dict[str, Any],
    rows: list[dict[str, Any]],
    items: list[dict[str, Any]],
) -> list[str]:
    blockers: list[str] = []
    declared_sources = [manifest["source_manifest"], *[
        summary["source_manifest"] for summary in manifest.get("supplementary_sources", [])
    ]]
    source_ids = {source["source_id"] for source in declared_sources}
    if any(row.get("source_id") not in source_ids for row in rows):
        blockers.append("row_ledger:undeclared_source_id")
    if any(item.get("source_id") not in source_ids for item in items):
        blockers.append("item_ledger:undeclared_source_id")
    row_by_id = {row.get("source_row_id"): row for row in rows}
    if len(row_by_id) != len(rows):
        blockers.append("row_ledger:duplicate_source_row_ids")
    item_by_id = {item.get("item_id"): item for item in items}
    if len(item_by_id) != len(items):
        blockers.append("item_ledger:duplicate_item_ids")
    for item in items:
        row = row_by_id.get(item.get("source_row_id"))
        if row is None:
            blockers.append(f"item_ledger:missing_source_row:{item.get('item_id')}")
        elif row.get("source_id") != item.get("source_id"):
            blockers.append(f"item_ledger:source_id_mismatch:{item.get('item_id')}")
    for row in rows:
        expected = [
            item["item_id"] for item in items if item.get("source_row_id") == row.get("source_row_id")
        ]
        if row.get("atom_ids") != expected:
            blockers.append(f"row_ledger:atom_binding_mismatch:{row.get('source_row_id')}")
    primary_id = manifest["source_manifest"]["source_id"]
    primary_rows = [row for row in rows if row.get("source_id") == primary_id]
    primary_items = [item for item in items if item.get("source_id") == primary_id]
    if manifest.get("reconciliation") != _reconciliation_v2(primary_rows, primary_items):
        blockers.append("manifest:primary_reconciliation_mismatch")
    counts = dict(sorted(Counter(item["item_type"] for item in primary_items).items()))
    if manifest.get("inventory_counts") != counts:
        blockers.append("manifest:inventory_counts_mismatch")
    for summary in manifest.get("supplementary_sources", []):
        supplemental_id = summary["source_manifest"]["source_id"]
        supplemental_rows = [
            row for row in rows if row.get("source_id") == supplemental_id
        ]
        supplemental_items = [
            item for item in items if item.get("source_id") == supplemental_id
        ]
        if summary.get("reconciliation") != _reconciliation_v2(
            supplemental_rows, supplemental_items
        ):
            blockers.append(
                f"manifest:supplemental_reconciliation_mismatch:{supplemental_id}"
            )
        supplemental_counts = dict(sorted(Counter(
            item["item_type"] for item in supplemental_items
        ).items()))
        if summary.get("inventory_counts") != supplemental_counts:
            blockers.append(
                f"manifest:supplemental_inventory_counts_mismatch:{supplemental_id}"
            )
    return sorted(set(blockers))


def verify_tz_bundle(
    manifest_or_path: dict[str, Any] | str | Path,
    source_paths: str | Path | list[str | Path] | None = None,
) -> list[str]:
    """Verify manifest shape, ledgers and optional source workbook bindings."""
    try:
        manifest, base = _manifest_and_base(manifest_or_path)
    except Exception as exc:
        return [f"manifest_unreadable:{type(exc).__name__}"]
    if manifest.get("schema_version") == 1:
        if source_paths is None:
            return [] if manifest.get("artifact_type") == NORMALIZED_INTAKE else ["v1_artifact_type_invalid"]
        return _verify_v1_contract(manifest, source_paths)
    blockers = validate_tz_contract(manifest)
    rows, row_blockers = _read_jsonl_records(manifest, base, ROW_LEDGER)
    items, item_blockers = _read_jsonl_records(manifest, base, ITEM_LEDGER)
    blockers.extend(row_blockers)
    blockers.extend(item_blockers)
    blockers.extend(_verify_ledger_reconciliation(manifest, rows, items))
    blockers.extend(str(value) for value in manifest.get("blockers", []))
    for summary in manifest.get("supplementary_sources", []):
        blockers.extend(
            f"supplementary:{summary['source_manifest']['source_id']}:{value}"
            for value in summary.get("blockers", [])
        )
    if source_paths is None:
        return sorted(set(blockers))
    paths = [source_paths] if isinstance(source_paths, (str, Path)) else list(source_paths)
    loaded: list[tuple[Path, list[dict[str, Any]], dict[str, Any]]] = []
    for path in paths:
        source = Path(path)
        if not source.is_file():
            blockers.append(f"source_file_missing:{source}")
            continue
        try:
            loaded.append(_load_source_once(source))
        except Exception as exc:
            blockers.append(f"source_file_unreadable:{source}:{type(exc).__name__}")
    declared_summaries = [
        {
            "source_manifest": manifest["source_manifest"],
            "seomeat_format": manifest["seomeat_format"],
        },
        *manifest.get("supplementary_sources", []),
    ]
    declared_by_sha = {
        summary["source_manifest"]["sha256"]: summary for summary in declared_summaries
    }
    loaded_by_sha = {entry[2]["source_sha256"]: entry for entry in loaded}
    for sha in sorted(set(declared_by_sha) - set(loaded_by_sha)):
        blockers.append(f"declared_source_missing:{sha}")
    for sha in sorted(set(loaded_by_sha) - set(declared_by_sha)):
        blockers.append(f"undeclared_supported_workbook:{sha}")
    fresh_parsed: list[dict[str, Any]] = []
    for sha, summary in declared_by_sha.items():
        entry = loaded_by_sha.get(sha)
        if entry is None:
            continue
        parsed = _parse_preloaded_v2(*entry)
        fresh_parsed.append(parsed)
        declared_source = summary["source_manifest"]
        fresh_source = parsed["source_manifest"]
        for field in ("source_id", "sha256", "size", "sheet_count", "sheets"):
            if declared_source.get(field) != fresh_source.get(field):
                blockers.append(f"source_content_binding_mismatch:{sha}:{field}")
        if summary.get("seomeat_format") != parsed.get("seomeat_format"):
            blockers.append(f"source_content_binding_mismatch:{sha}:seomeat_format")
    fresh_rows = [row for parsed in fresh_parsed for row in parsed["rows"]]
    fresh_items = [item for parsed in fresh_parsed for item in parsed["items"]]
    if rows != fresh_rows:
        blockers.append("source_content_binding_mismatch:source_rows_ledger")
    if items != fresh_items:
        blockers.append("source_content_binding_mismatch:semantic_items_ledger")
    return sorted(set(blockers))


def _verify_v1_contract(
    contract: dict[str, Any],
    source_paths: str | Path | list[str | Path],
) -> list[str]:
    blockers: list[str] = []
    if contract.get("artifact_type") != NORMALIZED_INTAKE:
        blockers.append("normalized_intake_artifact_type_required")
    claimed_hash = contract.get(CONTRACT_HASH_FIELD)
    if not SHA256_RE.fullmatch(str(claimed_hash or "")):
        blockers.append("contract_sha256_missing_or_invalid")
    elif stable_hash(_payload_without_contract_hash(contract)) != claimed_hash:
        blockers.append("contract_sha256_mismatch")
    paths = [source_paths] if isinstance(source_paths, (str, Path)) else list(source_paths)
    source_sha = contract.get("source_manifest", {}).get("sha256")
    if not any(Path(path).is_file() and sha256_file(path) == source_sha for path in paths):
        blockers.append("source_sha256_mismatch")
    inventory = contract.get("full_input_inventory")
    rows = contract.get("source_row_inventory")
    dispositions = contract.get("term_disposition_seed")
    if not isinstance(inventory, list):
        blockers.append("v1_full_input_inventory_required")
        inventory = []
    if not isinstance(rows, list):
        blockers.append("v1_source_row_inventory_required")
    if not isinstance(dispositions, list) or len(dispositions) != len(inventory):
        blockers.append("v1_disposition_count_mismatch")
    return sorted(set(blockers))


def verify_tz_contract(
    contract: dict[str, Any] | str | Path,
    source_paths: str | Path | list[str | Path],
) -> list[str]:
    return verify_tz_bundle(contract, source_paths)


def migrate_v1_tz_contract(
    contract: dict[str, Any],
    manifest_path: str | Path,
) -> dict[str, Any]:
    """Externalize a readable v1 inline contract without copying raw into items."""
    if contract.get("schema_version") != 1:
        raise ValueError("v1_contract_required")
    source = contract.get("source_manifest", {})
    source_sha = str(source.get("sha256", ""))
    if not SHA256_RE.fullmatch(source_sha):
        raise ValueError("v1_source_sha256_invalid")
    source_id = _source_id(source_sha)
    legacy_rows = contract.get("source_row_inventory", [])
    row_records: list[dict[str, Any]] = []
    row_id_by_location: dict[tuple[str, int], str] = {}
    sheet_names: list[str] = []
    sheet_index_by_name: dict[str, int] = {}
    for row_order, legacy in enumerate(legacy_rows, start=1):
        sheet_name = str(legacy.get("sheet", ""))
        if sheet_name not in sheet_index_by_name:
            sheet_names.append(sheet_name)
            sheet_index_by_name[sheet_name] = len(sheet_names)
        row_number = int(legacy.get("row", 0))
        values = legacy.get("raw_values", [])
        row_id = _source_row_id(source_sha, sheet_name, row_number)
        row_id_by_location[(sheet_name, row_number)] = row_id
        row_records.append({
            "source_row_id": row_id,
            "source_id": source_id,
            "sheet_name": sheet_name,
            "sheet_index": sheet_index_by_name[sheet_name],
            "row_number": row_number,
            "row_order": row_order,
            "classification": legacy.get("classification", "data"),
            "width": len(values),
            "cells": _source_cells(values, keep_blanks=legacy.get("classification") == "header"),
            "atom_ids": list(legacy.get("atom_ids", [])),
        })
    item_records: list[dict[str, Any]] = []
    for legacy in contract.get("full_input_inventory", []):
        attributes = {
            key: legacy[key]
            for key in ITEM_ATTRIBUTE_KEYS
            if key in legacy and legacy[key] not in (None, "")
        }
        item_records.append({
            "item_id": legacy["item_id"],
            "source_id": source_id,
            "source_row_id": row_id_by_location[(legacy["source_sheet"], legacy["source_row"])],
            "source_column_id": str(legacy.get("source_column", "ROW")),
            "source_line": int(legacy.get("source_line", 1)),
            "source_order": int(legacy["source_order"]),
            "item_type": legacy["item_type"],
            "text": str(legacy.get("text", "")),
            "priority": legacy.get("priority", "context"),
            "raw_delta": legacy.get("raw_delta"),
            "planned_action": legacy.get("planned_action", "use_as_context"),
            "reason": str(legacy.get("reason", "")),
            "attributes": _clean_attributes(attributes),
        })
    sheets = []
    for sheet_name in sheet_names:
        sheet_rows = [row for row in row_records if row["sheet_name"] == sheet_name]
        header = next((row for row in sheet_rows if row["classification"] == "header"), None)
        values: list[Any] = []
        if header:
            values = [None] * header["width"]
            for cell in header["cells"]:
                values[cell["column_index"] - 1] = cell["value"]
        sheets.append({
            "sheet_name": sheet_name,
            "sheet_index": sheet_index_by_name[sheet_name],
            "sheet_kind": _sheet_kind(sheet_name) or "unclassified",
            "header_row": header["row_number"] if header else None,
            "columns": _header_columns(values),
            "header_issues": [],
        })
    primary = {
        "seomeat_format": contract.get("seomeat_format"),
        "source_manifest": {
            "source_id": source_id,
            "path": str(source.get("path", "migrated-v1.xlsx")),
            "sha256": source_sha,
            "size": int(source.get("size", 1)),
            "sheet_count": len(sheets),
            "sheets": sheets,
        },
        "format_detection_evidence": list(contract.get("format_detection_evidence", [])),
        "preferred_source": bool(contract.get("preferred_source")),
        "rows": row_records,
        "items": item_records,
        "inventory_counts": dict(sorted(Counter(item["item_type"] for item in item_records).items())),
        "inventory_is_truncated": False,
        "reconciliation": _reconciliation_v2(row_records, item_records),
        "blockers": list(contract.get("blockers", [])),
        "selection_reason": "migrated from SEO TZ Contract v1",
    }
    for key in ("delta_formula", "weighted_volume_profile", "ignored_sheets", "advisory_sheets"):
        if key in contract:
            primary[key] = copy.deepcopy(contract[key])
    destination = Path(manifest_path)
    stem = destination.stem
    row_path = destination.with_name(f"{stem}.rows.jsonl")
    item_path = destination.with_name(f"{stem}.items.jsonl")
    row_payload = _jsonl_bytes(row_records)
    item_payload = _jsonl_bytes(item_records)
    manifest = _manifest_v2(
        primary, [],
        _ledger_descriptor(row_path.name, row_payload, len(row_records)),
        _ledger_descriptor(item_path.name, item_payload, len(item_records)),
    )
    shape_blockers = validate_tz_contract(manifest)
    if shape_blockers:
        raise ValueError("v1_migration_invalid:" + ",".join(shape_blockers))
    _atomic_write(row_path, row_payload)
    _atomic_write(item_path, item_payload)
    _atomic_write(
        destination,
        (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"),
    )
    return manifest

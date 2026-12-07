#!/usr/bin/env python3
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import math
import os
import re
import shutil
import statistics
import sys
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

# Embedded/isolated Python may omit the script directory from sys.path.
# Load only the installed Director's own modules, before any sibling import.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from host_commands import command_line, python_command, shell_join, shell_quote

from morphology import MorphologyEngine, check_term
from source_adapters import canonical_seo_source, snapshot_project, read_semantic_atoms, project_reference_paths, valid_project_reference, content_asset_inventory
from publication_surface import extract_surface, zone_text, apply_text_patches, surface_markdown, surface_match
from semantic_contract import compile_brief
from collection_adapter import prepare_plan as prepare_collection_plan, prepare_members as prepare_collection_members, verify_review as verify_collection_review, write_bundle as write_collection_bundle, delivery_view as collection_delivery_view
from context_views import build_worker_brief, expand_residual_reviews, model_response
from delivery_reports import write_seo_report
from artifact_shapes import validate_shapes
from recovery_delivery import deliver_recovery, stage_outcomes, director_notice


PLUGIN_ROOT = Path(__file__).resolve().parent.parent
MODULES_ROOT = PLUGIN_ROOT / "modules"
ROUTES_ROOT = PLUGIN_ROOT / "routes"
QUALITY_CHECKLIST_PATH = PLUGIN_ROOT / "references" / "quality-checklist.json"
SAFE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,79}$")
TERMINAL_NODE_STATES = {"pass", "pass_with_warnings", "skipped"}
ACCEPTED_CHECKPOINT_STATES = {"accepted", "accepted_with_limits", "pass", "skipped"}
INITIAL_ARTIFACT_TYPES = {
    "user_request",
    "baseline_content",
    "source_bundle",
    "semantic_source_bundle",
    "project_source_bundle",
    "project_context",
    "html_content",
    "research_source_bundle",
    "quality_checklist",
    "context_source_bundle",
    "content_blueprint",
    "evidence_pack",
    "semantic_brief",
    "term_locks",
    "collection_plan",
    "collection_candidate",
}
RUNTIME_DERIVED_ARTIFACT_TYPES = {"term_locks", "lexical_scan", "language_scan"}
REVIEWER_MODULE_IDS = {"blueprint-reviewer", "publication-reviewer", "semantic-auditor"}
FINAL_DECISIONS = {
    "publication_ready",
    "publication_ready_with_limits",
    "requested_deliverable_ready",
    "requested_deliverable_ready_with_limits",
    "best_effort_not_ready",
    "blocked_by_missing_input",
}
REQUIRED_SCORE_CRITERIA = {
    "task_and_intent",
    "semantic_coverage",
    "lexical_seo_closure",
    "architecture_quality",
    "research_quality",
    "factual_support",
    "project_and_knowledge_use",
    "style_fit",
    "author_eeat",
    "writing_quality",
    "rhythm_and_humanization",
    "opening_quality",
    "punctuation_profile",
    "semantic_preservation",
    "format_and_completeness",
    "publication_readiness",
}
LOCAL_EDIT_SCORE_CRITERIA = {"task_and_intent", "semantic_preservation", "format_and_completeness"}
SCOPED_OPERATIONS = {"edit", "research", "structure", "audit"}
STATE_MUTATING_COMMANDS = {
    "plan-template",
    "plan-custom",
    "skip",
    "prepare",
    "mark-spawned",
    "record-stop",
    "resume-attempt",
    "complete",
    "semantic-scan",
    "lock-terms",
    "punctuation-scan",
    "issue-decision",
    "checkpoint",
    "finish",
    "import-artifact",
    "bind-source",
    "add-source",
    "repair-evidence-bindings",
    "extend-budget",
    "collection-plan",
    "collection-members",
    "bind-collection-member",
}
CONTENT_ARTIFACT_TYPES = {"draft_content", "edited_content", "html_content"}
PROSE_ONLY_SCORE_CRITERIA = {
    "lexical_seo_closure",
    "project_and_knowledge_use",
    "style_fit",
    "author_eeat",
    "writing_quality",
    "rhythm_and_humanization",
    "opening_quality",
    "semantic_preservation",
}
SCORECARD_TARGETS = {
    "task_and_intent": 95,
    "semantic_coverage": 90,
    "lexical_seo_closure": 90,
    "architecture_quality": 90,
    "research_quality": 90,
    "factual_support": 95,
    "project_and_knowledge_use": 90,
    "style_fit": 90,
    "author_eeat": 90,
    "writing_quality": 90,
    "rhythm_and_humanization": 90,
    "opening_quality": 90,
    "punctuation_profile": 100,
    "semantic_preservation": 100,
    "format_and_completeness": 100,
    "publication_readiness": 90,
}
REPAIR_CONTEXT_ARTIFACT_TYPES = {
    "quality_review",
    "term_locks",
    "lexical_scan",
    "language_scan",
}


class RuntimeErrorWithCode(RuntimeError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeErrorWithCode(f"invalid JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise RuntimeErrorWithCode(f"JSON object required: {path}")
    return value


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def write_compact_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


@contextmanager
def run_state_lock(root: Path):
    """Serialize short Run Pack state transactions across host processes."""
    lock_path = root / ".state.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+b")
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            if handle.read(1) == b"":
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def artifact_record(
    artifact_type: str,
    path: Path,
    *,
    producer: str,
    summary: str,
) -> dict[str, Any]:
    return {
        "artifact_type": artifact_type,
        "path": str(path.resolve()),
        "sha256": sha256_path(path),
        "size_bytes": path.stat().st_size,
        "producer": producer,
        "summary": summary,
        "created_at": utc_now(),
    }


def declared_delivery_files(source: Path) -> list[str] | None:
    """Read optional, worker-authored companions beside the contracted primary file."""
    manifest = source.parent / "delivery-files.json"
    if manifest.is_symlink():
        raise RuntimeErrorWithCode("Delivery declaration must be a local file, not a symlink")
    if not manifest.exists():
        return None  # Missing means preserve prior companions; [] is an explicit new set.
    value = read_json(manifest)
    if not isinstance(value, dict) or value.get("schema_version") != 1 or not isinstance(value.get("files"), list):
        raise RuntimeErrorWithCode("delivery-files.json needs schema_version 1 and a files list")
    names = []
    for name in value["files"]:
        if not isinstance(name, str) or not name or Path(name).is_absolute() or ".." in Path(name).parts:
            raise RuntimeErrorWithCode("Delivery companion paths must be relative files inside the module output directory")
        relative = Path(name)
        normalized = relative.as_posix()
        if any(part.startswith('.') for part in relative.parts) or normalized in {
            source.name, "delivery-files.json", "delivery-manifest.json", "result" + source.suffix, "final" + source.suffix,
            "invocation.json", "worker-brief.json", "context-manifest.json", "prepare-packet.json",
        }:
            raise RuntimeErrorWithCode(f"Delivery companion collides with primary or runtime metadata: {name}")
        path = (source.parent / relative).resolve()
        if source.parent.resolve() not in path.parents or not path.is_file():
            raise RuntimeErrorWithCode(f"Delivery companion is missing or outside its module directory: {name}")
        if normalized in names:
            raise RuntimeErrorWithCode(f"Duplicate delivery companion: {normalized}")
        names.append(normalized)
    return names


def capture_content_assets(source: Path, stored: Path, producer: str, *, require_complete=True,
                           companions=None, preserve_from=None) -> dict[str, Any]:
    """Snapshot local dependency closure without rewriting native URLs or fetching remote assets."""
    try:
        inventory = content_asset_inventory(source.read_text(encoding="utf-8"),
                                            "html" if source.suffix.lower() in {".html", ".htm"} else "markdown",
                                            source_path=source)
        companion_names = list(companions or [])
        preserved = {}
        bound_assets = {row["relative_path"]: row for row in (preserve_from or {}).get("assets", [])}
        for name, ref in bound_assets.items() if companions is None else []:
            if ref.get("delivery_role") != "companion":
                continue
            companion_names.append(name)
            paths = [name]
            companion = Path(ref["path"])
            if not companion.is_file() or sha256_path(companion) != ref["sha256"]:
                raise RuntimeErrorWithCode(f"Preserved delivery companion integrity mismatch: {name}")
            if companion.suffix.lower() in {".md", ".html", ".htm"}:
                nested = content_asset_inventory(companion.read_text(encoding="utf-8"),
                    "markdown" if companion.suffix.lower() == ".md" else "html", source_path=companion)
                paths.extend((Path(name).parent / path).as_posix() for path in nested["local_paths"])
                inventory["remote_urls"].extend(nested["remote_urls"])
            for path in paths:
                asset = bound_assets.get(path)
                if not asset or not Path(asset["path"]).is_file() or sha256_path(Path(asset["path"])) != asset["sha256"]:
                    raise RuntimeErrorWithCode(f"Preserved companion dependency is unbound or changed: {path}")
                preserved[path] = asset
                inventory["local_paths"].append(path)
        for name in companions or []:
            companion = source.parent / name
            inventory["local_paths"].append(name)
            if companion.suffix.lower() in {".md", ".html", ".htm"}:
                nested = content_asset_inventory(companion.read_text(encoding="utf-8"),
                    "markdown" if companion.suffix.lower() == ".md" else "html", source_path=companion)
                for key in ("local_paths", "missing_local_paths", "unread_stylesheets"):
                    inventory[key].extend((Path(name).parent / path).as_posix() for path in nested[key])
                inventory["remote_urls"].extend(nested["remote_urls"])
        for key in ("local_paths", "missing_local_paths", "unread_stylesheets", "remote_urls"):
            inventory[key] = list(dict.fromkeys(inventory[key]))
        for key in ("missing_local_paths", "unread_stylesheets"):
            inventory[key] = [path for path in inventory[key] if path not in preserved]
        if companion_names:
            inventory["companion_paths"] = list(dict.fromkeys(companion_names))
    except ValueError as exc:
        raise RuntimeErrorWithCode(str(exc)) from exc
    if require_complete and inventory["missing_local_paths"]:
        content_format = "HTML" if source.suffix.lower() in {".html", ".htm"} else "MARKDOWN"
        raise RuntimeErrorWithCode(f"{content_format} asset is missing: {inventory['missing_local_paths']}")
    if require_complete and inventory["unread_stylesheets"]:
        raise RuntimeErrorWithCode(f"Required local stylesheets are unreadable: {inventory['unread_stylesheets']}")
    transfers = []
    for relative in map(Path, inventory["local_paths"]):
        original = source.parent / relative
        inherited = preserved.get(relative.as_posix())
        if inherited:
            if original.is_file() and sha256_path(original) != inherited["sha256"]:
                raise RuntimeErrorWithCode(f"Preserved companion path changed without a delivery declaration: {relative}")
            original = Path(inherited["path"])
        if not original.is_file(): continue
        target = stored.parent / relative
        if stored.parent.resolve() not in target.resolve().parents:
            raise RuntimeErrorWithCode(f"Asset path escapes the stored content directory: {relative}")
        if target.resolve() == stored.resolve():
            raise RuntimeErrorWithCode(f"Asset path collides with the stored content: {relative}")
        if relative.as_posix() in {"final" + source.suffix, "delivery-manifest.json", "delivery-files.json"}:
            raise RuntimeErrorWithCode(f"Asset path collides with final delivery: {relative}")
        transfers.append((relative, original, target))
    assets = []
    for relative, original, target in transfers:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original, target)
        assets.append({**artifact_record("delivery_asset", target, producer=producer,
                                        summary=f"Native asset {relative}"), "relative_path": relative.as_posix()})
        if relative.as_posix() in companion_names:
            assets[-1]["delivery_role"] = "companion"
    limitations = []
    if inventory["remote_urls"]:
        limitations.append("Remote asset dependencies are preserved as URLs and require network access; offline completeness is not claimed.")
    if inventory["missing_local_paths"] or inventory["unread_stylesheets"]:
        limitations.append("The supplied native document has missing or unreadable local dependencies.")
    return {"assets": assets, "asset_dependencies": inventory, "delivery_limitations": limitations}


def load_modules() -> dict[str, dict[str, Any]]:
    modules: dict[str, dict[str, Any]] = {}
    required = {
        "id", "version", "kind", "description", "prompt", "requires",
        "accepts", "produces", "limits",
    }
    for path in sorted(MODULES_ROOT.glob("*.module.json")):
        module = read_json(path)
        missing = sorted(required - set(module))
        if missing:
            raise RuntimeErrorWithCode(f"module {path.name} misses {missing}")
        module_id = module["id"]
        if module_id in modules:
            raise RuntimeErrorWithCode(f"duplicate module id: {module_id}")
        prompt = PLUGIN_ROOT / module["prompt"]
        if not prompt.is_file():
            raise RuntimeErrorWithCode(f"module prompt is missing: {prompt}")
        produced = module["produces"]
        if not all(key in produced for key in ("artifact_type", "format", "filename")):
            raise RuntimeErrorWithCode(f"invalid output contract: {module_id}")
        modules[module_id] = {**module, "manifest_path": str(path.resolve())}
    if not modules:
        raise RuntimeErrorWithCode("module registry is empty")
    return modules


def load_routes() -> dict[str, dict[str, Any]]:
    routes: dict[str, dict[str, Any]] = {}
    for path in sorted(ROUTES_ROOT.glob("*.route.json")):
        route = read_json(path)
        route_id = route.get("route_id")
        if not isinstance(route_id, str) or not route_id:
            raise RuntimeErrorWithCode(f"route_id is missing: {path}")
        routes[route_id] = {**route, "template_path": str(path.resolve())}
    return routes


def plugin_version() -> str:
    candidates = (
        PLUGIN_ROOT / ".codex-plugin" / "plugin.json",
        PLUGIN_ROOT / ".claude-plugin" / "plugin.json",
        PLUGIN_ROOT.parent / ".codex-plugin" / "plugin.json",
        PLUGIN_ROOT.parent / ".claude-plugin" / "plugin.json",
    )
    manifest_path = next((path for path in candidates if path.is_file()), None)
    if manifest_path is None:
        raise RuntimeErrorWithCode("plugin manifest is missing")
    manifest = read_json(manifest_path)
    version = manifest.get("version")
    if not isinstance(version, str) or not version:
        raise RuntimeErrorWithCode("plugin manifest version is missing")
    return version


def seo_tz_format(path: Path, sheets: list[dict[str, Any]]) -> str:
    name = path.name.casefold()
    sheet_names = {str(row.get("name", "")).strip().casefold() for row in sheets}
    if "recommended-phrases" in name or "recommended_phrases" in name:
        return "phrase_export"
    if "general-report" in name or "general_report" in name:
        return "general_report"
    if "task-report" in name or "task_report" in name:
        return "full_task_report"
    if any("рекомендован" in value for value in sheet_names) and len(sheet_names) > 1:
        return "full_task_report"
    if len(sheet_names) == 1 and any(
        marker in next(iter(sheet_names), "") for marker in ("phrase", "фраз", "term", "терм")
    ):
        return "phrase_export"
    return "unknown_xlsx"


def seo_tz_sheet_role(name: str, tz_format: str) -> str:
    normalized = name.strip().casefold()
    if any(marker in normalized for marker in ("рекомендован", "phrase", "фраз", "term", "терм")):
        return "phrase_inventory"
    if any(marker in normalized for marker in ("зональ", "zone")):
        return "zone_constraints"
    if any(marker in normalized for marker in ("объем", "объём", "volume", "symbols")):
        return "volume_constraints"
    if any(marker in normalized for marker in ("аспект", "cluster", "кластер")):
        return "semantic_clusters"
    if any(marker in normalized for marker in ("конкур", "блиц", "сравнен", "comparison")):
        return "competitor_context"
    if tz_format == "general_report":
        return "mixed_page_constraints_and_competitor_context"
    if tz_format == "phrase_export":
        return "phrase_inventory"
    return "supporting_context"


def _xlsx_text(node: ET.Element) -> str:
    return "".join(part.text or "" for part in node.iter() if part.tag.endswith("}t"))


def extract_xlsx(path: Path, output: Path, max_rows: int = 10000) -> dict[str, Any]:
    main_ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package_rel_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
    sheets: list[dict[str, Any]] = []
    with zipfile.ZipFile(path) as archive:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = [_xlsx_text(node) for node in root.findall(f"{{{main_ns}}}si")]

        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {
            rel.attrib["Id"]: rel.attrib["Target"]
            for rel in relationships.findall(f"{{{package_rel_ns}}}Relationship")
        }
        for sheet in workbook.findall(f".//{{{main_ns}}}sheet"):
            name = sheet.attrib.get("name", "Sheet")
            rel_id = sheet.attrib.get(f"{{{rel_ns}}}id")
            target = targets.get(rel_id or "", "")
            if not target:
                continue
            normalized = target.lstrip("/")
            sheet_path = normalized if normalized.startswith("xl/") else f"xl/{normalized}"
            if sheet_path not in archive.namelist():
                continue
            root = ET.fromstring(archive.read(sheet_path))
            rows: list[list[str]] = []
            truncated = False
            for row_index, row in enumerate(root.findall(f".//{{{main_ns}}}row")):
                if row_index >= max_rows:
                    truncated = True
                    break
                values: list[str] = []
                for cell in row.findall(f"{{{main_ns}}}c"):
                    cell_type = cell.attrib.get("t")
                    value_node = cell.find(f"{{{main_ns}}}v")
                    if cell_type == "inlineStr":
                        value = _xlsx_text(cell)
                    elif value_node is None:
                        value = ""
                    elif cell_type == "s":
                        try:
                            value = shared[int(value_node.text or "0")]
                        except (ValueError, IndexError):
                            value = value_node.text or ""
                    elif cell_type == "b":
                        value = "true" if value_node.text == "1" else "false"
                    else:
                        value = value_node.text or ""
                    coordinate = re.fullmatch(r"([A-Za-z]+)[1-9]\d*", cell.attrib.get("r", ""))
                    column = len(values)
                    if coordinate:
                        column = 0
                        for letter in coordinate.group(1).upper():
                            column = column * 26 + ord(letter) - ord("A") + 1
                        if column > 16384:
                            raise ValueError("XLSX cell exceeds the worksheet column limit")
                        column -= 1
                    # OOXML omits empty cells. Their coordinates, not XML order,
                    # keep sparse row values aligned with the original headers.
                    if column >= len(values):
                        values.extend([""] * (column + 1 - len(values)))
                    values[column] = value
                if any(value.strip() for value in values):
                    rows.append(values)
            sheets.append({"name": name, "rows": rows, "truncated": truncated})
    detected_format = seo_tz_format(path, sheets)
    for sheet in sheets:
        sheet["role"] = seo_tz_sheet_role(str(sheet.get("name", "")), detected_format)
    result = {
        "artifact_type": "xlsx_projection",
        "schema_version": 1,
        "source_path": str(path.resolve()),
        "source_sha256": sha256_path(path),
        "seo_tz_format": detected_format,
        "sheets": sheets,
        "summary": f"Extracted {sum(len(sheet['rows']) for sheet in sheets)} non-empty rows from {len(sheets)} sheets.",
    }
    write_json(output, result)
    return result


def build_xlsx_semantic_projection(extracted: dict[str, Any], output: Path) -> dict[str, Any]:
    column_sets = {
        "конкуренты": {
            "url", "title", "coverage", "intent_score", "strength", "category", "is_user_page",
        },
        "блиц оценка": {"url", "strength", "symbols", "tfidf_similarity", "sbert_similarity"},
        "зональный анализ": {"words", "importance", "delta", "recommendation"},
        "средние объемы": {
            "zone", "competitors_lens", "our_lens", "delta_lens", "competitors_words",
            "our_words", "delta_words", "comment",
        },
        "рекомендованные фразы": {
            "фраза", "phrase", "final_score", "phrase_freq_competitors_median", "phrase_freq_our",
            "phrase_freq_partial_competitors_median", "phrase_freq_partial_our", "doc_df_top",
            "doc_df_all", "df_gap",
        },
        "аспектные кластеры": {"aspect_id", "summary", "core_terms", "stats"},
        "сравнение оптимизации": {
            "url", "entity_type", "optimization_index", "optimization_index_partial",
            "zone_coverage", "ai_phrases_coverage", "ai_phrases_coverage_exact",
            "ai_phrases_coverage_partial", "coverage", "intent_score",
        },
    }
    projected_sheets: list[dict[str, Any]] = []
    retained_rows = 0
    for sheet_index, sheet in enumerate(extracted.get("sheets", []), start=1):
        rows = sheet.get("rows", [])
        if not rows:
            continue
        headers = [str(value).strip() for value in rows[0]]
        wanted = column_sets.get(str(sheet.get("name", "")).strip().casefold())
        indexes = [
            index for index, header in enumerate(headers)
            if wanted is None or header.casefold() in wanted
        ]
        if not indexes:
            indexes = list(range(len(headers)))
        projected_rows = [
            [
                f"sheet-{sheet_index:02d}-row-{row_index:06d}",
                *[
                    str(row[index]).strip() if index < len(row) else ""
                    for index in indexes
                ],
            ]
            for row_index, row in enumerate(rows[1:], start=1)
        ]
        retained_rows += len(projected_rows)
        projected_sheets.append({
            "name": sheet.get("name", "Sheet"),
            "role": sheet.get("role", "supporting_context"),
            "columns": ["item_id", *[headers[index] for index in indexes]],
            "rows": projected_rows,
            "truncated": bool(sheet.get("truncated")),
        })
    result = {
        "artifact_type": "seo_tz_projection",
        "schema_version": 1,
        "source_path": extracted.get("source_path"),
        "source_sha256": extracted.get("source_sha256"),
        "seo_tz_format": extracted.get("seo_tz_format", "unknown_xlsx"),
        "summary": (
            f"Compact SEO-TZ projection with {retained_rows} data rows from "
            f"{len(projected_sheets)} sheets; all phrase rows are retained."
        ),
        "sheets": projected_sheets,
    }
    write_compact_json(output, result)
    return result


def run_root_from_arg(value: str) -> Path:
    root = Path(value).expanduser().resolve()
    if not (root / "state.json").is_file():
        raise RuntimeErrorWithCode(f"Run Pack not found: {root}")
    return root


def load_state(root: Path) -> dict[str, Any]:
    return read_json(root / "state.json")


def save_state(root: Path, state: dict[str, Any]) -> None:
    state["updated_at"] = utc_now()
    write_json(root / "state.json", state)


def recover_preparations(root: Path) -> None:
    """Finish an interrupted commit under the run lock, without calling a host."""
    for path in sorted((root / "transactions").glob("prepare-*.json")):
        state = load_state(root)
        try:
            journal = read_json(path)
            proposed = journal.get("state")
            if (not isinstance(proposed, dict) or not isinstance(journal.get("node_id"), str)
                    or not isinstance(journal.get("attempt"), int)
                    or not re.fullmatch(r"[a-f0-9]{64}", str(journal.get("before_sha256", "")))
                    or journal["node_id"] not in proposed.get("nodes", {})):
                raise RuntimeErrorWithCode("Malformed preparation journal")
        except RuntimeErrorWithCode as exc:
            if isinstance(exc.__cause__, OSError):
                raise
            saved = root / "recovery" / f"invalid-{path.stem}-{uuid.uuid4().hex}.json"
            saved.parent.mkdir(parents=True, exist_ok=True)
            path.rename(saved)
            state.setdefault("preparation_recovery", []).append({
                "preserved_journal": str(saved), "reason": str(exc),
                "rule": "Retained readable state; this journal does not establish a created worker"})
            save_state(root, state)
            continue
        if sha256_path(root / "state.json") == journal["before_sha256"]:
            assert_artifact_integrity(proposed)
            attempt = proposed["nodes"][journal["node_id"]]["attempts"][-1]
            packet = Path(attempt["expected_output"]).parent / "prepare-packet.json"
            if not packet.is_file():
                write_json(packet, build_prepare_packet(root, journal["node_id"],
                                                       attempt["module_id"], attempt))
            save_state(root, proposed)
        else:
            attempts = state.get("nodes", {}).get(journal["node_id"], {}).get("attempts", [])
            committed = next((row for row in attempts if row["attempt"] == journal["attempt"]), None)
            expected = journal["state"]["nodes"][journal["node_id"]]["attempts"][-1]
            if not committed or committed["input_signature"] != expected["input_signature"]:
                # Never roll a newer state backwards. Preserve a stale journal.
                saved = root / "recovery" / f"{path.stem}-{uuid.uuid4().hex}.json"
                saved.parent.mkdir(parents=True, exist_ok=True)
                path.rename(saved)
                continue
        path.unlink(missing_ok=True)


def latest_artifacts(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        artifact_type: records[-1]
        for artifact_type, records in state.get("artifacts", {}).items()
        if records
    }


def reopen_run(root, state, reason):
    if state.get("status") not in {"done", "blocked"}:
        return
    if state.get("final_report"):
        source = Path(state["final_report"])
        if source.is_file():
            digest = sha256_path(source)
            target = root / "reports" / "history" / f"{digest}.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                shutil.copy2(source, target)
            state.setdefault("finalization_history", []).append({"path": str(target), "sha256": digest,
                                                                 "continuation_reason": reason})
    state["status"] = "active"


def effective_limit(state, node_id, module, kind):
    extra = sum(row.get(kind, 0) for row in state.get("budget_extensions", []) if row["node_id"] == node_id)
    return module["limits"]["max_calls" if kind == "calls" else "max_repairs"] + extra


def command_extend_budget(args):
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    if not args.user_authorized or not args.reason.strip() or not SAFE_ID.fullmatch(args.grant_id):
        raise RuntimeErrorWithCode("A budget extension requires an explicit user continuation request, its reason and a stable grant ID; never extend automatically")
    if not 1 <= args.calls <= 4 or not 0 <= args.repairs <= min(2, args.calls):
        raise RuntimeErrorWithCode("A continuation grant allows 1–4 additional calls and 0–2 repairs within those calls")
    request = {"grant_id": args.grant_id, "node_id": args.node, "calls": args.calls,
               "repairs": args.repairs, "reason": args.reason, "attestation": "caller_observed_explicit_user_continuation"}
    prior = next((row for row in state.get("budget_extensions", []) if row["grant_id"] == args.grant_id), None)
    if prior:
        if any(prior.get(key) != value for key, value in request.items()):
            raise RuntimeErrorWithCode("This grant ID was already used for different limits or a different user request")
        return {"budget_extension": prior, "replayed": True, "budgets": state["budgets"]}
    if args.node not in node_map(current_plan(state)):
        raise RuntimeErrorWithCode("Budget extension requires a node in the current plan")
    require_idle_nodes(state)
    assert_artifact_integrity(state)
    request["created_at"] = utc_now()
    state.setdefault("budget_extensions", []).append(request)
    state["budgets"]["max_total_calls"] += args.calls
    state["budgets"]["max_repairs"] += args.repairs
    reopen_run(root, state, args.reason)
    save_state(root, state)
    return {"budget_extension": request, "budgets": state["budgets"],
            "rule": "History and call usage remain intact. Retry only stopped work, or authorize an owner repair for a completed step. Quality is not accepted by this grant."}


def add_artifact(state: dict[str, Any], record: dict[str, Any]) -> None:
    state.setdefault("artifacts", {}).setdefault(record["artifact_type"], []).append(record)


def artifact_integrity_mismatches(state: dict[str, Any]) -> list[dict[str, Any]]:
    mismatches: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    records = list(latest_artifacts(state).values())
    records.extend(
        row["artifact_ref"]
        for row in state.get("nodes", {}).values()
        if isinstance(row.get("artifact_ref"), dict)
    )
    records.extend(ref for invocation in state.get("invocations", [])
                   for ref in invocation.get("worker_context_files", []))
    records.extend(asset for record in list(records) for asset in record.get("assets", []))
    for record in records:
        path_value = record.get("path")
        expected = record.get("sha256")
        if not path_value or not expected:
            continue
        key = (str(path_value), str(expected))
        if key in seen:
            continue
        seen.add(key)
        path = Path(path_value)
        actual = sha256_path(path) if path.is_file() else None
        if actual != expected:
            mismatches.append({
                "artifact_type": record.get("artifact_type"),
                "path": str(path),
                "expected_sha256": expected,
                "actual_sha256": actual,
                "producer": record.get("producer"),
            })
    return mismatches


def assert_artifact_integrity(state: dict[str, Any]) -> None:
    mismatches = artifact_integrity_mismatches(state)
    if mismatches:
        raise RuntimeErrorWithCode(
            "registered artifact integrity mismatch; create a new version through its owner "
            f"instead of editing it in place: {json.dumps(mismatches, ensure_ascii=False)}"
        )


def _canonical_verdict(value: Any) -> tuple[Any, dict[str, Any] | None]:
    raw = str(value or "").strip().casefold().replace("-", "_").replace(" ", "_")
    aliases = {
        "accepted": "pass",
        "accept": "pass",
        "approved": "pass",
        "approve": "pass",
        "ok": "pass",
        "ready": "pass",
        "passed": "pass",
        "warning": "pass_with_warnings",
        "warnings": "pass_with_warnings",
        "accept_with_warning": "pass_with_warnings",
        "accept_with_warnings": "pass_with_warnings",
        "accepted_with_warning": "pass_with_warnings",
        "accepted_with_warnings": "pass_with_warnings",
        "pass_with_warning": "pass_with_warnings",
        "pass_with_minor_issue": "pass_with_warnings",
        "pass_with_minor_issues": "pass_with_warnings",
        "pass_with_limit": "pass_with_warnings",
        "pass_with_limits": "pass_with_warnings",
        "publish_ready": "pass",
        "publication_ready": "pass",
        "publication_ready_with_limits": "pass_with_warnings",
        "requested_deliverable_ready": "pass",
        "requested_deliverable_ready_with_limits": "pass_with_warnings",
        "ready_for_publication": "pass",
        "repair_required": "repair",
        "needs_repair": "repair",
        "revise": "repair",
        "failed": "repair",
        "fail": "repair",
    }
    canonical = aliases.get(raw, raw)
    receipt = None
    if canonical and canonical != raw:
        receipt = {"field": "verdict", "raw": value, "canonical": canonical}
    return canonical or value, receipt


def research_claim_refs(claim: dict[str, Any]) -> Any:
    """Honor explicitly split public/project references; never infer a citation."""
    refs = claim.get("source_refs", claim.get("source_ids", []))
    project_refs = claim.get("project_evidence_ids", [])
    if not isinstance(refs, list) or not isinstance(project_refs, list):
        return None
    return refs + project_refs


def normalize_json_artifact(
    value: dict[str, Any],
    artifact_type: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    try:
        validate_shapes(value, artifact_type)
    except ValueError as exc:
        raise RuntimeErrorWithCode(str(exc)) from exc
    canonical = json.loads(json.dumps(value, ensure_ascii=False))
    receipts: list[dict[str, Any]] = []

    if artifact_type == "semantic_brief":
        for collection in ("concepts", "excluded_items", "uncertain_items"):
            for index, row in enumerate(canonical.get(collection, [])):
                if not isinstance(row, dict): continue
                if (collection == "concepts" and "id" not in row
                        and isinstance(row.get("concept_id"), str) and row["concept_id"].strip()):
                    row["id"] = row.pop("concept_id")
                    receipts.append({"field": f"concepts[{index}].id", "source": "concept_id",
                                     "rule": "Preserve the supplied concept identifier under its canonical key; no new ID or semantic decision."})
                selector = row.get("source_selector")
                nested_reason = selector.pop("reason", None) if isinstance(selector, dict) else None
                reason = nested_reason or row.get("judgment")
                if not row.get("reason") and isinstance(reason, str) and reason.strip():
                    row["reason"] = reason
                    receipts.append({"field": f"{collection}[{index}].reason", "source": "source_selector.reason" if nested_reason else "judgment",
                                     "rule": "Preserve the model's existing rationale; no new relevance decision."})
                elif nested_reason:
                    row["source_selection_reason"] = nested_reason

    if artifact_type == "content_blueprint":
        for index, block in enumerate(canonical.get("blocks", [])):
            if (isinstance(block, dict) and "id" not in block
                    and isinstance(block.get("block_id"), str) and block["block_id"].strip()):
                block["id"] = block.pop("block_id")
                receipts.append({"field": f"blocks[{index}].id", "source": "block_id",
                                 "rule": "Preserve the supplied block identifier under its canonical key; no new ID or structure decision."})
        coverage = canonical.get("concept_coverage")
        if isinstance(coverage, dict):
            rows = []
            for concept_id, assignment in coverage.items():
                if isinstance(assignment, dict):
                    row = {"concept_id": str(concept_id), **assignment}
                else:
                    row = {
                        "concept_id": str(concept_id),
                        "primary_block_ids": assignment if isinstance(assignment, list) else [assignment],
                    }
                rows.append(row)
            canonical["concept_coverage"] = rows
            receipts.append({
                "field": "concept_coverage",
                "raw_shape": "object",
                "canonical_shape": "array",
            })
        if (
            (not isinstance(canonical.get("h1"), str) or not canonical["h1"].strip())
            and isinstance(canonical.get("title"), str)
            and canonical["title"].strip()
        ):
            canonical["h1"] = canonical["title"].strip()
            receipts.append({
                "field": "h1",
                "raw": None,
                "canonical": canonical["h1"],
                "rule": "missing h1 inherits title for backward-compatible explicit structure",
            })
        title = re.sub(r"\W+", " ", str(canonical.get("title", "")).casefold()).strip()
        inferred_levels = 0
        split_primary = 0
        for block in canonical.get("blocks", []):
            if not isinstance(block, dict):
                continue
            level = block.get("heading_level")
            if isinstance(level, str) and re.fullmatch(r"h?[1-6]", level.casefold()):
                block["heading_level"] = int(level.casefold().removeprefix("h"))
            elif not isinstance(level, int) or not 1 <= level <= 6:
                heading = re.sub(r"\W+", " ", str(block.get("heading", "")).casefold()).strip()
                block["heading_level"] = 1 if title and heading == title else 2
                inferred_levels += 1
        for row in canonical.get("concept_coverage", []):
            if not isinstance(row, dict):
                continue
            if "primary_block_ids" not in row and row.get("primary_block_id"):
                row["primary_block_ids"] = [row.pop("primary_block_id")]
                receipts.append({
                    "field": "concept_coverage.primary_block_id",
                    "raw_shape": "scalar",
                    "canonical_shape": "array",
                })
            primary = row.get("primary_block_ids")
            if primary is not None and not isinstance(primary, list):
                row["primary_block_ids"] = [primary]
                primary = row["primary_block_ids"]
                receipts.append({
                    "field": "concept_coverage.primary_block_ids",
                    "raw_shape": "scalar",
                    "canonical_shape": "array",
                })
            if not isinstance(primary, list):
                continue
            primary = [value for value in primary if value]
            if len(primary) <= 1:
                continue
            secondary = row.get("secondary_block_ids")
            secondary = secondary if isinstance(secondary, list) else []
            row["primary_block_ids"] = primary[:1]
            row["secondary_block_ids"] = list(dict.fromkeys([*secondary, *primary[1:]]))
            split_primary += 1
        if inferred_levels:
            receipts.append({
                "field": "blocks.heading_level",
                "inferred_count": inferred_levels,
                "rule": "title match is H1; other blocks default to H2",
            })
        if split_primary:
            receipts.append({
                "field": "concept_coverage.primary_block_ids",
                "normalized_count": split_primary,
                "rule": "first block remains primary; additional blocks become secondary",
            })
    if artifact_type in {"architecture_review", "quality_review", "semantic_audit"}:
        verdict, receipt = _canonical_verdict(canonical.get("verdict"))
        canonical["verdict"] = verdict
        if receipt:
            receipts.append(receipt)

    if artifact_type == "evidence_pack" and isinstance(canonical.get("block_coverage"), dict):
        canonical["block_coverage"] = [
            {"block_id": str(block_id), **(details if isinstance(details, dict) else {"status": details})}
            for block_id, details in canonical["block_coverage"].items()
        ]
        receipts.append({
            "field": "block_coverage",
            "raw_shape": "object",
            "canonical_shape": "array",
        })

    if artifact_type == "evidence_pack" and isinstance(canonical.get("candidate_discovery"), dict):
        discovery = canonical["candidate_discovery"]
        for raw_name, canonical_name in (
            ("considered", "considered_candidates"),
            ("included", "included_candidates"),
        ):
            if canonical_name not in discovery and isinstance(discovery.get(raw_name), list):
                discovery[canonical_name] = discovery.pop(raw_name)
                receipts.append({
                    "field": f"candidate_discovery.{raw_name}",
                    "canonical": canonical_name,
                })

    return canonical, receipts


def blueprint_h2_block_ids(blueprint: dict[str, Any]) -> list[str]:
    title = re.sub(r"\W+", " ", str(blueprint.get("title", "")).casefold()).strip()
    result: list[str] = []
    for row in blueprint.get("blocks", []):
        if not isinstance(row, dict) or not row.get("id"):
            continue
        level = row.get("heading_level")
        if isinstance(level, str) and re.fullmatch(r"h?[1-6]", level.casefold()):
            level = int(level.casefold().removeprefix("h"))
        if level is None:
            heading = re.sub(r"\W+", " ", str(row.get("heading", "")).casefold()).strip()
            level = 1 if title and heading == title else 2
        if level == 2:
            result.append(str(row["id"]))
    return result


def blueprint_review_surface_sha256(blueprint: dict[str, Any]) -> str:
    """Hash only the blueprint fields owned by the all-pairs H2 review."""
    h2_ids = set(blueprint_h2_block_ids(blueprint))
    surface = {
        "blocks": [
            {
                "id": row.get("id"),
                "heading": row.get("heading"),
                "reader_job": row.get("reader_job"),
                "required_points": row.get("required_points"),
                "semantic_concept_ids": row.get("semantic_concept_ids"),
                "expected_scale": row.get("expected_scale"),
            }
            for row in blueprint.get("blocks", [])
            if isinstance(row, dict) and str(row.get("id")) in h2_ids
        ],
        "concept_coverage": blueprint.get("concept_coverage"),
        "volume_plan": blueprint.get("volume_plan"),
    }
    payload = json.dumps(surface, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def externalize_semantic_details(
    root: Path,
    state: dict[str, Any],
    node_id: str,
    value: dict[str, Any],
    working_model: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    ledger: dict[str, Any] = {
        "artifact_type": "semantic_item_ledger",
        "schema_version": 1,
        "summary": "Full item-level semantic evidence externalized from the working brief.",
    }
    changed: list[dict[str, Any]] = []
    compact_canonical = working_model is not None and len(json.dumps(value, ensure_ascii=False)) > 32000
    if compact_canonical:
        canonical = json.loads(json.dumps(value, ensure_ascii=False))
        canonical.pop("canonical_evidence_ref", None)
        ledger["compiled_semantic_brief"] = canonical
        changed.append({"field": "compiled_semantic_brief", "reason": "Full numeric and source-item evidence is machine data; retain the model's compact working brief."})
    coverage = value.get("tz_coverage")
    if isinstance(coverage, dict):
        for field in ("inventory", "items", "rows", "classifications"):
            rows = coverage.get(field)
            if isinstance(rows, list) and rows:
                ledger[f"tz_coverage_{field}"] = rows
                coverage.pop(field)
                changed.append({"field": f"tz_coverage.{field}", "externalized_count": len(rows)})
    excluded = value.get("excluded_items")
    if isinstance(excluded, list) and len(excluded) > 80:
        ledger["excluded_items"] = excluded
        grouped: dict[str, dict[str, Any]] = {}
        for row in excluded:
            if not isinstance(row, dict):
                reason = "Unstructured exclusions"
                text = str(row)
            else:
                reason = str(row.get("reason") or row.get("decision") or "Other exclusions")
                text = str(row.get("text") or row.get("phrase") or row.get("source_item_ref") or "")
            bucket = grouped.setdefault(reason, {"reason": reason, "count": 0, "examples": []})
            bucket["count"] += 1
            if text and len(bucket["examples"]) < 3:
                bucket["examples"].append(text)
        value["excluded_items"] = list(grouped.values())
        changed.append({"field": "excluded_items", "externalized_count": len(excluded)})
    compacted_phrase_fields = 0
    for concept in value.get("concepts", []):
        if not isinstance(concept, dict):
            continue
        compact_phrases = []
        for phrase in concept.get("phrases", []):
            if not isinstance(phrase, dict):
                compact_phrases.append(phrase)
                continue
            keep = {
                key: phrase[key]
                for key in ("item_id", "id", "text", "phrase", "zone", "baseline_count", "delta", "target_count", "max_count", "numeric_required", "numeric_eligible", "assessment_kind", "source_item_ids", "item_type")
                if phrase.get(key) not in (None, "")
            }
            if keep != phrase:
                ledger.setdefault("accepted_phrase_details", []).append({
                    "concept_id": concept.get("id"),
                    **phrase,
                })
                compacted_phrase_fields += 1
            compact_phrases.append(keep)
        if compact_phrases:
            concept["phrases"] = compact_phrases
    if compacted_phrase_fields:
        changed.append({
            "field": "concepts.phrases",
            "compacted_count": compacted_phrase_fields,
        })
    if not changed:
        return value, []

    ledger_path = root / "artifacts" / (
        f"{sum(len(rows) for rows in state.get('artifacts', {}).values()) + 1:03d}-"
        f"{node_id}-item-ledger.json"
    )
    write_compact_json(ledger_path, ledger)
    record = artifact_record(
        "semantic_item_ledger",
        ledger_path,
        producer=f"runtime:compact:{node_id}",
        summary=ledger["summary"],
    )
    add_artifact(state, record)
    ledger_ref = {
        "artifact_type": record["artifact_type"],
        "path": record["path"],
        "sha256": record["sha256"],
        "size_bytes": record["size_bytes"],
    }
    value["item_ledger_ref"] = ledger_ref
    if compact_canonical:
        value.pop("source_decisions", None)
        for field in ("concepts", "excluded_items", "uncertain_items"):
            value[field] = json.loads(json.dumps(working_model.get(field, []), ensure_ascii=False))
        # Mandatory counts remain visible to the writer, with their measured baseline.
        compiled_by_id = {row.get("id"): row for row in canonical.get("concepts", [])}
        for concept in value["concepts"]:
            hard = [p for p in compiled_by_id.get(concept.get("id"), {}).get("phrases", [])
                    if isinstance(p, dict) and p.get("numeric_required") is True]
            hard_ids = {p.get("item_id") for p in hard}
            concept["phrases"] = [p for p in concept.get("phrases", []) if not isinstance(p, dict) or p.get("item_id") not in hard_ids] + hard
        value["canonical_evidence_ref"] = ledger_ref
        value["canonical_phrase_count"] = sum(len(c.get("phrases", [])) for c in canonical.get("concepts", []))
        value["working_brief_policy"] = "Model-selected meanings and realizations; full source IDs, zonal observations and numeric evidence are in the hashed machine sidecar. Do not dump that sidecar into model context."
    if isinstance(coverage, dict):
        coverage["item_ledger_ref"] = ledger_ref
    for row in changed:
        row["sidecar"] = ledger_ref
    return value, changed


def validate_plan(plan: dict[str, Any], modules: dict[str, dict[str, Any]]) -> None:
    if plan.get("schema_version") != 1:
        raise RuntimeErrorWithCode("plan schema_version must equal 1")
    if not isinstance(plan.get("route_id"), str) or not plan["route_id"]:
        raise RuntimeErrorWithCode("plan route_id is required")
    if not isinstance(plan.get("goal"), str) or not plan["goal"].strip():
        raise RuntimeErrorWithCode("plan goal is required")
    nodes = plan.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        raise RuntimeErrorWithCode("plan nodes must be a non-empty list")
    by_id: dict[str, dict[str, Any]] = {}
    for node in nodes:
        if not isinstance(node, dict):
            raise RuntimeErrorWithCode("every plan node must be an object")
        node_id = node.get("id")
        module_id = node.get("module")
        if not isinstance(node_id, str) or not SAFE_ID.fullmatch(node_id):
            raise RuntimeErrorWithCode(f"invalid node id: {node_id!r}")
        if node_id in by_id:
            raise RuntimeErrorWithCode(f"duplicate node id: {node_id}")
        if module_id not in modules:
            raise RuntimeErrorWithCode(f"unknown module {module_id!r} in {node_id}")
        depends_on = node.get("depends_on")
        if not isinstance(depends_on, list) or not all(isinstance(row, str) for row in depends_on):
            raise RuntimeErrorWithCode(f"depends_on must be a string list: {node_id}")
        if not isinstance(node.get("objective"), str) or not node["objective"].strip():
            raise RuntimeErrorWithCode(f"objective is required: {node_id}")
        input_types = node.get("input_types")
        if input_types is not None:
            if not isinstance(input_types, list) or not all(isinstance(row, str) for row in input_types):
                raise RuntimeErrorWithCode(f"input_types must be a string list: {node_id}")
            if len(input_types) != len(set(input_types)):
                raise RuntimeErrorWithCode(f"input_types must be unique: {node_id}")
            module = modules[module_id]
            unsupported = sorted(set(input_types) - set(module["accepts"]))
            if unsupported:
                raise RuntimeErrorWithCode(f"node {node_id} declares unsupported inputs: {unsupported}")
            omitted_required = sorted(set(module["requires"]) - set(input_types))
            if omitted_required:
                raise RuntimeErrorWithCode(f"node {node_id} omits required inputs: {omitted_required}")
            for alternatives in module.get("requires_any", []):
                if not set(alternatives) & set(input_types):
                    raise RuntimeErrorWithCode(
                        f"node {node_id} input_types require one of {alternatives}"
                    )
        by_id[node_id] = node

    for node_id, node in by_id.items():
        for dependency in node["depends_on"]:
            if dependency not in by_id:
                raise RuntimeErrorWithCode(f"unknown dependency {dependency!r} in {node_id}")
            if dependency == node_id:
                raise RuntimeErrorWithCode(f"self dependency in {node_id}")

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node_id: str) -> None:
        if node_id in visiting:
            raise RuntimeErrorWithCode(f"cycle detected at {node_id}")
        if node_id in visited:
            return
        visiting.add(node_id)
        for dependency in by_id[node_id]["depends_on"]:
            visit(dependency)
        visiting.remove(node_id)
        visited.add(node_id)

    for node_id in by_id:
        visit(node_id)

    produced_by_node = {
        node_id: modules[node["module"]]["produces"]["artifact_type"]
        for node_id, node in by_id.items()
    }

    def ancestor_types(node_id: str, seen: set[str] | None = None) -> set[str]:
        seen = set() if seen is None else seen
        result = set(INITIAL_ARTIFACT_TYPES | RUNTIME_DERIVED_ARTIFACT_TYPES)
        for dependency in by_id[node_id]["depends_on"]:
            if dependency in seen:
                continue
            seen.add(dependency)
            result.add(produced_by_node[dependency])
            result.update(ancestor_types(dependency, seen))
        return result

    for node_id, node in by_id.items():
        module = modules[node["module"]]
        available = ancestor_types(node_id)
        missing = sorted(set(module["requires"]) - available)
        if missing:
            raise RuntimeErrorWithCode(f"node {node_id} cannot receive required artifacts: {missing}")
        for alternatives in module.get("requires_any", []):
            if not set(alternatives) & available:
                raise RuntimeErrorWithCode(
                    f"node {node_id} requires one of {alternatives}, available={sorted(available)}"
                )


def install_plan(root: Path, state: dict[str, Any], plan: dict[str, Any], reason: str) -> dict[str, Any]:
    modules = load_modules()
    validate_plan(plan, modules)
    assert_artifact_integrity(state)
    history = state.setdefault("plan_history", [])
    previous_nodes = state.get("nodes", {})
    removed_active = sorted(node_id for node_id, row in previous_nodes.items()
                            if row.get("status") in {"prepared", "running"}
                            and node_id not in {node["id"] for node in plan["nodes"]})
    if removed_active:
        raise RuntimeErrorWithCode(f"Observe and record-stop active workers before removing their nodes: {removed_active}")
    # A node ID names the work that was actually dispatched, even if it was
    # removed from a later plan or reset to pending after a dependency repair.
    prior_definitions = {}
    for revision_record in history:
        for prior_node in read_json(Path(revision_record["path"]))["nodes"]:
            prior_definitions[prior_node["id"]] = prior_node
    for node in plan["nodes"]:
        previous = previous_nodes.get(node["id"])
        if not previous or (previous.get("status") == "pending" and not previous.get("attempts")):
            continue
        if previous.get("module") != node["module"]:
            raise RuntimeErrorWithCode(
                f"replan cannot change the module of started node {node['id']!r}; use a new node id"
            )
        prior = prior_definitions.get(node["id"])
        if prior is None:
            raise RuntimeErrorWithCode(f"Cannot verify the original task of started node {node['id']!r}; use a new node id")
        def execution_contract(value):
            return {
                "objective": value["objective"].strip(),
                "depends_on": sorted(set(value["depends_on"])),
                "input_types": sorted(value.get("input_types") or modules[value["module"]]["accepts"]),
                "input_bindings": value.get("input_bindings", {}),
            }
        if execution_contract(prior) != execution_contract(node):
            raise RuntimeErrorWithCode(
                f"replan cannot change the execution contract of started node {node['id']!r}; use a new node id"
            )
    revision = len(history) + 1
    plan_path = root / "plan" / f"plan-v{revision:03d}.json"
    persisted = {key: value for key, value in plan.items() if key != "template_path"}
    write_json(plan_path, persisted)

    node_state: dict[str, dict[str, Any]] = dict(previous_nodes)
    for node in persisted["nodes"]:
        previous = previous_nodes.get(node["id"])
        if previous and previous.get("module") == node["module"]:
            node_state[node["id"]] = previous
            node_state[node["id"]].setdefault("checkpoint_status", "pending")
        elif previous and previous.get("status") != "pending":
            raise RuntimeErrorWithCode(
                f"replan cannot change the module of started node {node['id']!r}; use a new node id"
            )
        else:
            node_state[node["id"]] = {
                "module": node["module"],
                "status": "pending",
                "checkpoint_status": "pending",
                "attempts": [],
                "last_input_signature": None,
                "artifact_ref": None,
            }
    state["nodes"] = node_state
    state["current_plan"] = {
        "revision": revision,
        "path": str(plan_path.resolve()),
        "route_id": persisted["route_id"],
        "goal": persisted["goal"],
    }
    # An explicit continuation can recheck already completed work after a
    # runtime-only correction. It must not require inventing a pending module.
    reopen_run(root, state, reason)
    if any(row["status"] == "pending" for row in node_state.values()):
        state["status"] = "active"
    if persisted.get("operation"):
        state["operation"] = persisted["operation"]
    if persisted.get("content_kind"):
        state["content_kind"] = persisted["content_kind"]
    history.append({**state["current_plan"], "reason": reason, "installed_at": utc_now()})
    save_state(root, state)
    return compact_status(root, state)


def current_plan(state: dict[str, Any]) -> dict[str, Any]:
    current = state.get("current_plan")
    if not current:
        raise RuntimeErrorWithCode("no plan installed")
    return read_json(Path(current["path"]))


def node_map(plan: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {node["id"]: node for node in plan["nodes"]}


def ancestor_node_ids(plan: dict[str, Any], node_id: str) -> set[str]:
    nodes = node_map(plan)
    result: set[str] = set()

    def collect(current: str) -> None:
        for dependency in nodes.get(current, {}).get("depends_on", []):
            if dependency in result:
                continue
            result.add(dependency)
            collect(dependency)

    collect(node_id)
    return result


def descendant_node_ids(plan: dict[str, Any], node_id: str) -> set[str]:
    nodes = node_map(plan)
    result: set[str] = set()

    def collect(current: str) -> None:
        for candidate_id, candidate in nodes.items():
            if current not in candidate.get("depends_on", []) or candidate_id in result:
                continue
            result.add(candidate_id)
            collect(candidate_id)

    collect(node_id)
    return result


def repair_owner_for_node(plan: dict[str, Any], node_id: str, module_id: str) -> str:
    preferred_modules = {
        "blueprint-reviewer": ("content-architect",),
        "publication-reviewer": ("editor", "writer"),
        "semantic-auditor": ("editor", "writer"),
    }.get(module_id)
    if not preferred_modules:
        return node_id
    ancestors = ancestor_node_ids(plan, node_id)
    for preferred in preferred_modules:
        for node in reversed(plan["nodes"]):
            if node["id"] in ancestors and node["module"] == preferred:
                return node["id"]
    return node_id


def quality_metric_for_module(module_id: str) -> str:
    return {
        "semantic-interpreter": "semantic_coverage",
        "content-architect": "architecture_quality",
        "blueprint-reviewer": "architecture_quality",
        "researcher": "research_quality",
        "writer": "task_and_intent",
        "editor": "writing_quality",
        "publication-reviewer": "publication_readiness",
        "semantic-auditor": "semantic_coverage",
        "project-context": "project_and_style_fit",
    }.get(module_id, "task_and_intent")


def ready_nodes(state: dict[str, Any], plan: dict[str, Any]) -> list[str]:
    result: list[str] = []
    for node in plan["nodes"]:
        status = state["nodes"][node["id"]]["status"]
        if status != "pending":
            continue
        if all(
            state["nodes"][dependency]["status"] in TERMINAL_NODE_STATES
            and state["nodes"][dependency].get("checkpoint_status") in ACCEPTED_CHECKPOINT_STATES
            for dependency in node["depends_on"]
        ):
            result.append(node["id"])
    return result


def scoped_completion(state: dict[str, Any]) -> bool:
    return state.get("operation") in SCOPED_OPERATIONS or bool(state.get("collection_membership"))


def plan_is_finalizable(state: dict[str, Any], plan: dict[str, Any]) -> bool:
    return all(
        node.get("optional", False)
        or (
            state["nodes"][node["id"]]["status"] in TERMINAL_NODE_STATES
            and state["nodes"][node["id"]].get("checkpoint_status")
            in ACCEPTED_CHECKPOINT_STATES
        )
        for node in plan["nodes"]
    )


def recommended_final_artifact_type(
    state: dict[str, Any],
    plan: dict[str, Any],
) -> str | None:
    artifacts = latest_artifacts(state)
    operation = state.get("operation")
    scoped = {"research": ("evidence_pack",), "audit": ("quality_review", "semantic_audit"),
              "structure": ("content_blueprint", "semantic_brief"), "collection": ("collection_candidate",)}
    if operation in scoped:
        return next((kind for kind in scoped[operation] if kind in artifacts), None)
    # Prefer the actual output of the last content-producing plan node. An imported
    # HTML baseline or approved blueprint must not outrank a newer requested output.
    for node in reversed(plan.get("nodes", [])):
        produced = state.get("nodes", {}).get(node["id"], {}).get("artifact_ref") or {}
        if produced.get("artifact_type") in CONTENT_ARTIFACT_TYPES:
            return produced["artifact_type"]
    for artifact_type in (
        "collection_candidate",
        "html_content",
        "edited_content",
        "draft_content",
        "content_blueprint",
        "semantic_brief",
        "evidence_pack",
        "project_context",
    ):
        if artifact_type in artifacts:
            return artifact_type
    module_ids = [node.get("module") for node in plan.get("nodes", [])]
    if "editor" in module_ids:
        return "edited_content"
    if "writer" in module_ids:
        return "draft_content"
    if "content-architect" in module_ids:
        return "content_blueprint"
    if "semantic-interpreter" in module_ids:
        return "semantic_brief"
    return None


def ensure_scorecard_draft(
    root: Path,
    state: dict[str, Any],
    plan: dict[str, Any],
    final_artifact_type: str,
) -> Path:
    path = root / "work" / "quality-scorecard.json"
    has_project_context = any(
        node.get("module") == "project-context" for node in plan.get("nodes", [])
    )
    draft_context = {
        "operation": state.get("operation"),
        "final_artifact_type": final_artifact_type,
        "content_sha256": latest_artifacts(state).get(final_artifact_type, {}).get("sha256"),
        "has_project_context": has_project_context,
        "collection_member": bool(state.get("collection_membership")),
    }
    if path.is_file():
        previous = read_json(path)
        if previous.get("draft_context") == draft_context:
            return path
        # A partial-run checklist must not carry structural N/A decisions into
        # the later publication. Retain that earlier assessment for provenance.
        archive = path.with_name("quality-scorecard-previous-" + sha256_path(path)[:12] + ".json")
        if not archive.exists(): shutil.copyfile(path, archive)
    prose = final_artifact_type in CONTENT_ARTIFACT_TYPES
    criteria: dict[str, dict[str, Any]] = {}
    for criterion_id in sorted(REQUIRED_SCORE_CRITERIA):
        if state.get("operation") == "edit" and criterion_id not in LOCAL_EDIT_SCORE_CRITERIA:
            continue
        applicable = prose or criterion_id not in PROSE_ONLY_SCORE_CRITERIA
        if state.get("operation") in {"edit", "audit"}:
            applicable = criterion_id in {"task_and_intent", "semantic_preservation", "format_and_completeness"}
        if criterion_id == "publication_readiness" and (not prose or state.get("operation") in {"edit", "audit"} or state.get("collection_membership")):
            applicable = False
        if criterion_id in {"project_and_knowledge_use", "style_fit", "author_eeat"}:
            applicable = prose and has_project_context
        if applicable:
            criteria[criterion_id] = {
                "applicable": True,
                "score": None,
                "target": SCORECARD_TARGETS[criterion_id],
                "status": "pending",
                "evidence": [],
                "reason": "",
                "remaining": "",
                "continue_work": False,
            }
        else:
            reason = (
                "No validated project context is bound to this task."
                if criterion_id in {"project_and_knowledge_use", "style_fit", "author_eeat"}
                else "This criterion is outside the requested operation."
            )
            criteria[criterion_id] = {
                "applicable": False,
                "status": "not_applicable",
                "reason": reason,
            }
    write_json(path, {
        "artifact_type": "quality_scorecard",
        "schema_version": 1,
        "template": True,
        "draft_context": draft_context,
        "completion_contract": {
            "applicable_statuses": ["achieved", "partial", "not_achieved"],
            "not_applicable_status": "not_applicable",
            "not_applicable_rule": "When changing a criterion to applicable=false, supply a non-empty reason (remaining is also accepted). Evidence alone does not explain N/A. Do not mark required publication criteria N/A.",
            "score_rule": "achieved requires score greater than or equal to target; otherwise use partial or not_achieved",
            "issue_decisions": ["resolve", "downgrade_minor", "downgrade_note", "retain"],
        },
        "summary": "REPLACE WITH AN EVIDENCE-BASED SUMMARY",
        "delivery_status": "REPLACE WITH THE SELECTED FINISH DECISION",
        "criteria": criteria,
    })
    return path


def finalization_packet(
    root: Path,
    state: dict[str, Any],
    plan: dict[str, Any],
) -> dict[str, Any] | None:
    if not plan_is_finalizable(state, plan):
        return None
    final_artifact_type = recommended_final_artifact_type(state, plan)
    if final_artifact_type is None:
        return None
    scorecard_path = ensure_scorecard_draft(
        root,
        state,
        plan,
        final_artifact_type,
    )
    decisions = (
        [
            "publication_ready",
            "publication_ready_with_limits",
            "best_effort_not_ready",
            "blocked_by_missing_input",
        ]
        if final_artifact_type in CONTENT_ARTIFACT_TYPES and state.get("operation") not in {"edit", "audit"} and not state.get("collection_membership")
        else [
            "requested_deliverable_ready",
            "requested_deliverable_ready_with_limits",
            "best_effort_not_ready",
            "blocked_by_missing_input",
        ]
    )
    scoped = scoped_completion(state)
    prefix = (
        f"{python_command(Path(__file__).resolve())} finish "
        f"--run-root {shell_quote(str(root.resolve()))} "
        f"--final-artifact-type {shell_quote(final_artifact_type)} "
        + ("" if scoped else f"--scorecard {shell_quote(str(scorecard_path.resolve()))} ")
        + "--decision "
    )
    open_issues = [
        {
            "id": issue.get("id"),
            "severity": issue.get("severity"),
            "repair_scope": issue.get("repair_scope"),
            "decision_command_prefix": (
                f"{python_command(Path(__file__).resolve())} issue-decision "
                f"--run-root {shell_quote(str(root.resolve()))} "
                f"--issue {shell_quote(str(issue.get('id')))} --decision "
            ),
        }
        for issue in state.get("issues", {}).values()
        if issue.get("status") == "open"
    ]
    packet = {
        "action": "complete_scorecard_then_finish",
        "final_artifact_type": final_artifact_type,
        "scorecard_path": str(scorecard_path.resolve()),
        "scorecard_contract": {
            "applicable_statuses": ["achieved", "partial", "not_achieved"],
            "not_applicable_status": "not_applicable",
            "not_applicable_rule": "When changing a criterion to applicable=false, supply a non-empty reason (remaining is also accepted). Evidence alone does not explain N/A. Do not mark required publication criteria N/A.",
            "achieved_rule": "score >= target",
            "required_evidence": "at least one non-empty evidence string per applicable criterion",
        },
        "issue_decision_contract": {
            "allowed": ["resolve", "downgrade_minor", "downgrade_note", "retain"],
            "rule": "Use resolve for a disproved finding; downgrade only a real bounded limitation; retain a real unresolved defect.",
        },
        "open_issues": open_issues,
        "scorecard_rule": (
            "Replace every pending field, remove template=true, and use only current artifact, "
            "checkpoint, reviewer, and scanner evidence. Planned omissions are N/A, not limits. "
            "Do not call another model merely to fill this scorecard or correct its schema."
        ),
        "commands": {decision: prefix + decision for decision in decisions},
    }
    if scoped:
        packet.update(action="finish_requested_operation",
                      acceptance_rule="Your accepted checkpoints and their current artifact evidence are the scope acceptance. No separate numerical scorecard is needed. Publication is not assessed.")
        for key in ("scorecard_path", "scorecard_contract", "scorecard_rule"):
            packet.pop(key)
    return packet


def compact_status(root: Path, state: dict[str, Any]) -> dict[str, Any]:
    plan_ref = state.get("current_plan") or {}
    plan = current_plan(state) if plan_ref else None
    artifacts = latest_artifacts(state)
    integrity_mismatches = artifact_integrity_mismatches(state)
    node_rows = []
    if plan:
        for node in plan["nodes"]:
            row = state["nodes"][node["id"]]
            node_rows.append({
                "id": node["id"],
                "module": node["module"],
                "status": row["status"],
                "checkpoint_status": row.get("checkpoint_status"),
                "attempt_count": len(row.get("attempts", [])),
                "recovery": ({
                    "agent_id": row["attempts"][-1].get("agent_id"),
                    "expected_output": row["attempts"][-1].get("expected_output"),
                    "prepare_command": f"{python_command(Path(__file__).resolve())} prepare --run-root {shell_quote(str(root))} --node {node['id']}",
                    "complete_command": f"{python_command(Path(__file__).resolve())} complete --run-root {shell_quote(str(root))} --node {node['id']}",
                } if row.get("attempts") and row["status"] in {"prepared", "running"} else None),
                "artifact_type": row.get("artifact_ref", {}).get("artifact_type") if row.get("artifact_ref") else None,
            })
    result = {
        "schema_version": 1,
        "run_root": str(root.resolve()),
        "status": state["status"],
        "route_id": plan_ref.get("route_id"),
        "goal": plan_ref.get("goal"),
        "stage_outcomes": stage_outcomes(state),
        "nonready_finish_command": command_line([sys.executable, str(Path(__file__).resolve()), "finish",
                                               "--run-root", str(root.resolve()), "--decision", "best_effort_not_ready"])
                                    + " --reason <ACTUAL_LIMITATION>",
        "ready_nodes": ready_nodes(state, plan) if plan else [],
        "nodes": node_rows,
        "workers_outside_current_plan": [
            {"node_id": node_id, "status": row["status"], "agent_id": row["attempts"][-1].get("agent_id"),
             "rule": "Historical active worker retained by an older replan. Observe its actual stop and record-stop before changing source bindings."}
            for node_id, row in state["nodes"].items()
            if plan and node_id not in node_map(plan) and row.get("attempts") and row["status"] in {"prepared", "running"}
        ],
        "latest_artifacts": [
            {"artifact_type": artifact_type, "path": record["path"]}
            for artifact_type, record in artifacts.items()
        ],
        "unresolved_issues": [
            {
                "id": issue.get("id"),
                "severity": issue.get("severity"),
                "repair_scope": issue.get("repair_scope"),
            }
            for issue in state.get("issues", {}).values()
            if issue.get("status") == "open"
        ],
        "artifact_integrity": {
            "status": "mismatch" if integrity_mismatches else "ok",
            "mismatches": integrity_mismatches,
        },
        "budgets": {
            **state["budgets"],
            "used_total_calls": execution_call_count(state.get("invocations", [])),
            "used_repairs": repair_call_count(state.get("invocations", [])),
        },
    }
    if plan:
        packet = finalization_packet(root, state, plan)
        if packet:
            result["finalization"] = packet
    return result


def command_catalog(_: argparse.Namespace) -> dict[str, Any]:
    modules = load_modules()
    routes = load_routes()
    return {
        "schema_version": 1,
        "modules": [
            {
                "id": module["id"],
                "kind": module["kind"],
                "description": module["description"],
                "requires": module["requires"],
                "requires_any": module.get("requires_any", []),
                "accepts": module["accepts"],
                "produces": module["produces"],
                "limits": module["limits"],
            }
            for module in modules.values()
        ],
        "routes": [
            {"route_id": route["route_id"], "goal": route["goal"], "node_count": len(route["nodes"])}
            for route in routes.values()
        ],
    }


def source_roles(source: dict[str, Any]) -> set[str]:
    if source.get("roles"):
        return set(source["roles"])
    name = Path(str(
        source.get("original_path")
        or source.get("path")
        or source.get("url")
        or ""
    )).name.casefold()
    project_pattern = re.compile(
        r"(?:brief|бриф|project|проект|knowledge|бз|kb|author|автор|style|стил|"
        r"confirmed|facts?|факт|unknown|неизвест|instruction|инструкц)"
    )
    seo_pattern = re.compile(
        r"(?:task[-_ ]?report|recommended[-_ ]?phrases|general[-_ ]?report|seo[-_ ]?tz|"
        r"seo[-_ ]?тз|(?:^|[\W_])тз(?:[\W_]|$))"
    )
    if source.get("kind") == "xlsx" or seo_pattern.search(name):
        return {"semantic"}
    if project_pattern.search(name):
        return {"project", "context"}
    return {"semantic", "research"}


def add_source_view(
    root: Path,
    state: dict[str, Any],
    artifact_type: str,
    filename: str,
    sources: list[dict[str, Any]],
) -> None:
    path = root / "inputs" / filename
    value = {
        "artifact_type": artifact_type,
        "schema_version": 1,
        "summary": f"Role-scoped source view with {len(sources)} sources.",
        "sources": sources,
    }
    write_json(path, value)
    add_artifact(
        state,
        artifact_record(
            artifact_type,
            path,
            producer="runtime:source-router",
            summary=value["summary"],
        ),
    )


@contextmanager
def initializing_run(root: Path):
    """Remove only our uncommitted initialization, never a saved run or worker output."""
    root.parent.mkdir(parents=True, exist_ok=True)
    try:
        root.mkdir()  # Exclusive ownership; a concurrent initializer must not clean this root.
    except FileExistsError as exc:
        raise RuntimeErrorWithCode(f"run already exists: {root}") from exc
    try:
        yield
    except BaseException:
        if not (root / "state.json").exists():
            shutil.rmtree(root)
        raise


def checker_fingerprint() -> str:
    """Bind cached checks to their Python implementation and bundled rule inputs."""
    plugin = PLUGIN_ROOT.parent
    core = next((p for p in (plugin / "skills/content-system-router", plugin / "core")
                 if (p / "scripts/runtime/super_uk_content").is_dir()
                 or (p / "runtime/super_uk_content").is_dir()), None)
    paths = list((PLUGIN_ROOT / "scripts").glob("*.py"))
    paths += list(MODULES_ROOT.glob("*.json")) + [QUALITY_CHECKLIST_PATH]
    if core is not None:
        runtime = core / ("runtime" if core.name == "core" else "scripts/runtime")
        system = core / ("system" if core.name == "core" else "references/system")
        paths += list((runtime / "super_uk_content").rglob("*.py"))
        for folder in ("schemas", "registry", "policies"):
            paths += [p for p in (system / folder).rglob("*") if p.is_file()]
    bindings = [(str(p.relative_to(plugin)), sha256_path(p)) for p in sorted(set(paths))]
    return hashlib.sha256(json.dumps(bindings).encode()).hexdigest()


def snapshot_supplied_source(source_value: str, source_dir: Path, index: int) -> dict[str, Any]:
    if source_value.startswith(("http://", "https://")):
        return {"id": f"source-{index:03d}", "kind": "url", "url": source_value}
    source = Path(source_value).expanduser().resolve()
    if not source.is_file():
        raise RuntimeErrorWithCode(f"source not found: {source}")
    target = source_dir / f"{index:03d}-{source.name}"
    shutil.copy2(source, target)
    item: dict[str, Any] = {
        "id": f"source-{index:03d}",
        "kind": source.suffix.lower().lstrip(".") or "file",
        "path": str(target.resolve()),
        "original_path": str(source),
        "sha256": sha256_path(target),
        "size_bytes": target.stat().st_size,
    }
    if source.suffix.lower() == ".xlsx":
        projection = source_dir / f"{index:03d}-{source.stem}.extracted.json"
        try:
            extracted = extract_xlsx(target, projection)
            item["extracted_path"] = str(projection.resolve())
            item["seo_tz_format"] = extracted.get("seo_tz_format", "unknown_xlsx")
            semantic_projection = source_dir / f"{index:03d}-{source.stem}.semantic.json"
            if item["seo_tz_format"] == "unknown_xlsx":
                build_xlsx_semantic_projection(extracted, semantic_projection)
                item["semantic_projection_path"] = str(semantic_projection.resolve())
            else:
                item.update(canonical_seo_source(target, source_dir / f"{index:03d}-canonical" / "manifest.json"))
                if item["seo_tz_format"] == "unknown_xlsx":
                    build_xlsx_semantic_projection(extracted, semantic_projection)
                    item["semantic_projection_path"] = str(semantic_projection.resolve())
        except Exception as exc:
            item["extraction_error"] = str(exc)
    return item


def command_init(args: argparse.Namespace) -> dict[str, Any]:
    if getattr(args, "prepare_first", False) and not getattr(args, "route", None):
        raise RuntimeErrorWithCode("--prepare-first requires an explicitly selected --route")
    if getattr(args, "route", None) and args.route not in load_routes():
        raise RuntimeErrorWithCode(f"Unknown route: {args.route}")
    workspace = Path(args.workspace).expanduser().resolve()
    request_source = Path(args.request).expanduser().resolve()
    baseline_source = Path(args.baseline).expanduser().resolve() if args.baseline else None
    if not workspace.is_dir():
        raise RuntimeErrorWithCode(f"workspace not found: {workspace}")
    if not request_source.is_file():
        raise RuntimeErrorWithCode(f"request not found: {request_source}")
    if baseline_source is not None and not baseline_source.is_file():
        raise RuntimeErrorWithCode(f"baseline not found: {baseline_source}")
    if not SAFE_ID.fullmatch(args.run_id):
        raise RuntimeErrorWithCode("run-id must use 2-80 lowercase letters, digits, and hyphens")
    root = workspace / ".seomeat-director" / "runs" / args.run_id
    if root.exists():
        raise RuntimeErrorWithCode(f"run already exists: {root}")
    with initializing_run(root):
        for directory in ("inputs", "artifacts", "invocations", "plan", "reports", "outputs", "work"):
            (root / directory).mkdir(parents=True, exist_ok=True)

        request_target = root / "inputs" / "request.md"
        shutil.copy2(request_source, request_target)
        checklist_target = root / "inputs" / "quality-checklist.json"
        shutil.copy2(QUALITY_CHECKLIST_PATH, checklist_target)
        state: dict[str, Any] = {
            "schema_version": 1,
            "plugin": "seomeat-content-director",
            "plugin_version": plugin_version(),
            "run_id": args.run_id,
            "workspace": str(workspace),
            "status": "active",
            "operation": getattr(args, "operation", "auto"),
            "content_kind": getattr(args, "content_kind", "article"),
            "output_format": getattr(args, "output_format", "auto"),
            "created_at": utc_now(),
            "updated_at": utc_now(),
            "budgets": {"max_total_calls": args.max_calls, "max_repairs": args.max_repairs},
            "language_policy": {
                "language": "ru",
                "punctuation_usage": args.punctuation_mode or "soft",
                "selection_status": "explicit_user_choice" if args.punctuation_mode else "default_soft",
            },
            "artifacts": {},
            "invocations": [],
            "issues": {},
            "checkpoints": [],
            "nodes": {},
            "plan_history": [],
            "current_plan": None,
        }
        add_artifact(state, artifact_record("user_request", request_target, producer="runtime", summary="Original user request."))
        add_artifact(
            state,
            artifact_record(
                "quality_checklist",
                checklist_target,
                producer="runtime",
                summary="Mandatory director checkpoints for this run.",
            ),
        )
        if baseline_source is not None:
            baseline_target = root / "inputs" / "baseline" / f"baseline{baseline_source.suffix or '.md'}"
            baseline_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(baseline_source, baseline_target)
            add_artifact(
                state,
                {**artifact_record(
                    "baseline_content",
                    baseline_target,
                    producer="runtime:baseline-capture",
                    summary="Immutable existing-page baseline supplied for bounded optimization.",
                ), **capture_content_assets(baseline_source, baseline_target, "runtime:baseline-capture", require_complete=False)},
            )

        source_dir = root / "inputs" / "sources"
        source_dir.mkdir(parents=True, exist_ok=True)
        source_items: list[dict[str, Any]] = []
        for index, source_value in enumerate(args.source or [], start=1):
            source_items.append(snapshot_supplied_source(source_value, source_dir, index))

        project_root = getattr(args, "project_root", None)
        if project_root or (workspace / "project-pack").is_dir():
            try:
                source_items.append(snapshot_project(Path(project_root).resolve() if project_root else workspace, source_dir / "project-snapshot"))
                if not args.punctuation_mode:
                    pack = read_json(Path(source_items[-1]["path"]))["pack"]
                    profile = pack.get("language_profiles", {}).get("default", {})
                    policy = profile.get("punctuation_usage", {})
                    mode = policy.get("mode") if isinstance(policy, dict) else policy
                    if mode in {"strict", "soft", "free"}:
                        state["language_policy"].update(punctuation_usage=mode, selection_status="project_profile")
            except (ValueError, OSError) as exc:
                raise RuntimeErrorWithCode(f"Project Pack import failed: {exc}") from exc
        for binding in getattr(args, "source_role", []) or []:
            role, separator, original = binding.partition("=")
            if not separator or role not in {"semantic", "project", "research", "context"}:
                raise RuntimeErrorWithCode("source-role syntax: semantic|project|research|context=/absolute/source/path")
            original = str(Path(original).expanduser().resolve())
            matches = [row for row in source_items if row.get("original_path") == original]
            if not matches:
                raise RuntimeErrorWithCode(f"source-role refers to unregistered source: {original}")
            for row in matches:
                row["roles"] = [role]
        for row in source_items:
            row["roles"] = sorted(source_roles(row))

        source_bundle_path = root / "inputs" / "source-bundle.json"
        write_json(source_bundle_path, {
            "artifact_type": "source_bundle",
            "schema_version": 1,
            "summary": f"Registered {len(source_items)} supplied sources.",
            "sources": source_items,
        })
        add_artifact(state, artifact_record("source_bundle", source_bundle_path, producer="runtime", summary=f"Registered {len(source_items)} sources."))
        semantic_sources = [row for row in source_items if "semantic" in source_roles(row)]
        project_sources = [row for row in source_items if "project" in source_roles(row)]
        research_sources = [row for row in source_items if "research" in source_roles(row)]
        add_source_view(root, state, "context_source_bundle", "context-source-bundle.json",
                        [row for row in source_items if "context" in source_roles(row) or "project" in source_roles(row)])
        add_source_view(
            root,
            state,
            "semantic_source_bundle",
            "semantic-source-bundle.json",
            semantic_sources,
        )
        add_source_view(
            root,
            state,
            "project_source_bundle",
            "project-source-bundle.json",
            project_sources,
        )
        add_source_view(
            root,
            state,
            "research_source_bundle",
            "research-source-bundle.json",
            research_sources,
        )
        for source_file in source_dir.rglob("*"):
            if source_file.is_file():
                add_artifact(state, artifact_record("input_file", source_file, producer="runtime:source-snapshot", summary="Immutable source or validated adapter ledger."))
        save_state(root, state)
        for spec in getattr(args, "import_artifact", []):
            kind, separator, path = spec.partition("=")
            if not separator or kind not in {"content_blueprint", "evidence_pack", "semantic_brief", "term_locks", "baseline_content", "html_content", "project_context"}:
                raise RuntimeErrorWithCode("--import-artifact needs TYPE=PATH for an approved input artifact")
            command_import_artifact(argparse.Namespace(run_root=str(root), artifact_type=kind, path=path,
                                                     reason="User-supplied approved input registered at initialization."))
        if getattr(args, "route", None):
            planned = command_plan_template(argparse.Namespace(run_root=str(root), route=args.route))
            if getattr(args, "prepare_first", False):
                planned_state = load_state(root)
                ready = ready_nodes(planned_state, current_plan(planned_state))
                if len(ready) != 1:
                    raise RuntimeErrorWithCode("--prepare-first requires exactly one ready node; use prepare with an explicit node")
                return {"run_root": str(root), **command_prepare(argparse.Namespace(run_root=str(root), node=ready[0], repair_issue=[], host=getattr(args, 'host', 'codex')))}
            return {"run_root": str(root), **planned}
        modules = load_modules()
        routes = load_routes()
        return {
            "action": "select_or_build_plan",
            "run_root": str(root.resolve()),
            "catalog": {
                "module_ids": sorted(modules),
                "routes": [
                    {"route_id": route["route_id"], "goal": route["goal"]}
                    for route in routes.values()
                ],
                "full_catalog_command": f"{python_command(Path(__file__).resolve())} catalog",
            },
            "next_commands": {
                "template": f"{python_command(Path(__file__).resolve())} plan-template --run-root {shell_quote(str(root.resolve()))} --route article",
                "custom": f"{python_command(Path(__file__).resolve())} plan-custom --run-root {shell_quote(str(root.resolve()))} --plan /path/to/plan.json --reason 'user-specific plan'",
            },
        }


def command_plan_template(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    routes = load_routes()
    if args.route not in routes:
        raise RuntimeErrorWithCode(f"unknown route {args.route!r}; available={sorted(routes)}")
    state = load_state(root)
    if args.route.startswith("optimize") and "baseline_content" not in latest_artifacts(state):
        raise RuntimeErrorWithCode(
            "optimize route requires --baseline at init; capture the complete existing page or text once"
        )
    if state.get("operation", "auto") == "auto":
        state["operation"] = "optimize" if args.route.startswith("optimize") else "create"
    if args.route.startswith("rating"):
        state["content_kind"] = "rating"
    return install_plan(root, state, routes[args.route], f"template:{args.route}")


def command_plan_custom(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    plan = read_json(Path(args.plan).expanduser().resolve())
    state = load_state(root)
    return install_plan(root, state, plan, args.reason)


def command_status(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    return compact_status(root, load_state(root))


def command_import_artifact(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    assert_artifact_integrity(state)
    source = Path(args.path).expanduser().resolve()
    if not source.is_file():
        raise RuntimeErrorWithCode(f"import source not found: {source}")
    kind = args.artifact_type
    text = source.read_text(encoding="utf-8")
    value = None
    if kind == "content_blueprint" and source.suffix.lower() != ".json":
        surface = extract_surface(text)
        headings = surface["headings"]
        title = next((row["text"] for row in headings if row["level"] == 1), source.stem)
        blocks = [{"id": f"b{i}", "heading": row["text"], "heading_level": row["level"],
                   "reader_job": "Follow the supplied approved structure."}
                  for i, row in enumerate(headings, 1) if row["level"] > 1]
        if not blocks:
            raise RuntimeErrorWithCode("Approved blueprint must contain H2/H3 headings or be supplied as typed JSON")
        value = {"artifact_type": kind, "schema_version": 1, "summary": args.reason,
                 "title": title, "h1": title, "blocks": blocks, "approved_source_text": text,
                 "provenance": "user_supplied", "content_kind": state.get("content_kind", "article")}
    elif kind not in {"baseline_content", "html_content", "user_request"}:
        value, _ = normalize_json_artifact(read_json(source), kind)
        if value.get("artifact_type") != kind or value.get("schema_version") != 1:
            raise RuntimeErrorWithCode(f"Import needs artifact_type={kind}, schema_version=1")
    index = sum(len(rows) for rows in state["artifacts"].values()) + 1
    target = root / "artifacts" / f"{index:03d}-import-{kind}" / f"result{'.json' if value is not None else source.suffix or '.md'}"
    target.parent.mkdir(parents=True, exist_ok=True)
    if value is not None:
        write_json(target, value)
    else:
        shutil.copy2(source, target)
    record = artifact_record(kind, target, producer="runtime:user-import", summary=args.reason)
    if kind in CONTENT_ARTIFACT_TYPES:
        record.update(capture_content_assets(source, target, "runtime:user-import", require_complete=False))
    record["origin"] = {"path": str(source), "sha256": sha256_path(source), "kind": "user_supplied"}
    add_artifact(state, record)
    save_state(root, state)
    return {"imported": record, "next_action": "select a plan using the imported typed artifact"}


def require_idle_nodes(state: dict[str, Any]) -> None:
    if any(row["status"] in {"prepared", "running"} for row in state["nodes"].values()):
        raise RuntimeErrorWithCode("Finish active invocations before changing source bindings; use record-stop for an observed partial, failed or cancelled worker")


def revise_source_views(root, state, bundle, change):
    """Version inputs and require explicit reassessment; never regenerate accepted work."""
    previous = latest_artifacts(state)
    revision = len(state.get("source_binding_history", [])) + 1
    changed_types = set()
    for kind, role in [("source_bundle", None), ("semantic_source_bundle", "semantic"),
                       ("project_source_bundle", "project"), ("research_source_bundle", "research"),
                       ("context_source_bundle", "context")]:
        rows = [row for row in bundle["sources"] if role is None or role in source_roles(row)
                or role == "context" and "project" in source_roles(row)]
        if rows == read_json(Path(previous[kind]["path"])).get("sources", []):
            continue
        add_source_view(root, state, kind, f"{kind}-binding-{revision}.json", rows)
        changed_types.add(kind)
    affected = set()
    if state.get("current_plan"):
        plan = current_plan(state)
        for node in plan["nodes"]:
            saved = state["nodes"][node["id"]]
            if not saved.get("attempts"):
                continue
            invocation = read_json(Path(saved["attempts"][-1]["expected_output"]).parent / "invocation.json")
            if set(invocation["input_artifacts"]) & changed_types:
                affected.add(node["id"])
                affected.update(descendant_node_ids(plan, node["id"]))
        for node_id in sorted(affected):
            saved = state["nodes"][node_id]
            if saved["status"] not in TERMINAL_NODE_STATES:
                continue
            saved["checkpoint_status"] = "pending"
            saved.pop("checkpoint_preview", None)
            issue_id = f"source-binding-{revision}-{node_id}"
            state["issues"][issue_id] = {
                "id": issue_id, "severity": "major", "status": "open", "source_node": node_id,
                "repair_owner_node": node_id, "quality_metric": "task_and_intent",
                "evidence": change,
                "repair_scope": "Compare this saved result with the changed supplied source. Repair only a demonstrated gap; otherwise resolve with specific evidence.",
                "acceptance_criterion": "The Director has explicitly reassessed the saved result against the changed source; original artifacts and call history remain intact.",
                "created_at": utc_now(),
            }
    receipt = {**change, "revision": revision, "changed_types": sorted(changed_types),
               "reassess_nodes": sorted(affected), "created_at": utc_now()}
    state.setdefault("source_binding_history", []).append(receipt)
    state["status"] = "active"
    save_state(root, state)
    return {"binding": receipt,
            "rule": "Stay in this run. Pending workers use the new snapshots. Preserve saved results; resolve reassessment issues with evidence or repair only demonstrated gaps. No worker was rerun."}


def command_add_source(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    assert_artifact_integrity(state)
    require_idle_nodes(state)
    bundle = read_json(Path(latest_artifacts(state)["source_bundle"]["path"]))
    original = args.source if args.source.startswith(("https://", "http://")) else str(Path(args.source).expanduser().resolve())
    if any(original in {row.get("original_path"), row.get("url")} for row in bundle["sources"]):
        raise RuntimeErrorWithCode("Source already registered; use bind-source to correct its role")
    indices = [int(row["id"].removeprefix("source-")) for row in bundle["sources"]
               if re.fullmatch(r"source-\d+", str(row.get("id", "")))]
    index = max(indices, default=0) + 1
    directory = root / "inputs" / f"added-source-{index:03d}"
    if directory.exists():
        abandoned = root / "recovery" / f"{directory.name}-{uuid.uuid4().hex}"
        abandoned.parent.mkdir(parents=True, exist_ok=True)
        directory.rename(abandoned)
        state.setdefault("source_recovery", []).append({"preserved_directory": str(abandoned),
                                                       "reason": "Uncommitted added source preserved before retry"})
    directory.mkdir()  # Do not overwrite any prior snapshot, even after interruption.
    try:
        item = snapshot_supplied_source(original, directory, index)
    except BaseException:
        shutil.rmtree(directory)
        raise
    item["roles"] = sorted(set(args.role or source_roles(item)))
    bundle["sources"].append(item)
    for path in directory.rglob("*"):
        if path.is_file():
            add_artifact(state, artifact_record("input_file", path, producer="runtime:source-snapshot",
                                               summary="Added immutable supplied source or adapter output."))
    return revise_source_views(root, state, bundle, {"action": "add", "source_id": item["id"],
                                "roles": item["roles"], "reason": args.reason})


def command_bind_source(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    assert_artifact_integrity(state)
    require_idle_nodes(state)
    bundle = read_json(Path(latest_artifacts(state)["source_bundle"]["path"]))
    matches = [row for row in bundle["sources"] if row["id"] == args.source_id]
    if not matches:
        raise RuntimeErrorWithCode(f"Unknown source ID: {args.source_id}")
    matches[0]["roles"] = args.role
    return revise_source_views(root, state, bundle, {"action": "bind", "source_id": args.source_id,
                                                     "roles": args.role, "reason": args.reason})


def command_repair_evidence_bindings(args: argparse.Namespace) -> dict[str, Any]:
    """Correct explicit reference metadata, without rewriting research or inventing evidence."""
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    assert_artifact_integrity(state)
    require_idle_nodes(state)
    node = state["nodes"].get(args.node, {})
    baseline = node.get("artifact_ref") or {}
    if node.get("status") not in TERMINAL_NODE_STATES or baseline.get("artifact_type") != "evidence_pack":
        raise RuntimeErrorWithCode("Binding repair requires a completed evidence_pack node")
    patch = read_json(Path(args.patch).expanduser().resolve())
    if not isinstance(patch, dict) or set(patch) != {"baseline_sha256", "claims"} or patch["baseline_sha256"] != baseline["sha256"]:
        raise RuntimeErrorWithCode("Binding patch requires the current baseline_sha256 and claims only")
    if not isinstance(patch["claims"], list) or not patch["claims"]:
        raise RuntimeErrorWithCode("Binding patch needs a nonempty claims list")
    value = read_json(Path(baseline["path"]))
    claims = {row.get("id"): row for row in value.get("claims", []) if isinstance(row, dict)}
    if len(claims) != len(value.get("claims", [])) or None in claims:
        raise RuntimeErrorWithCode("Binding repair requires unique existing claim IDs")
    invocation = read_json(Path(node["attempts"][-1]["expected_output"]).parent / "invocation.json")
    aliases = project_reference_paths(invocation["input_artifacts"])
    source_ids = {str(row["id"]) for row in value.get("sources", []) if isinstance(row, dict) and row.get("id")}
    project_ids = {str(row["id"]) for row in value.get("project_evidence", [])
                   if isinstance(row, dict) and row.get("id") and valid_project_reference(row.get("source_ref"), aliases)}
    seen = set()
    for binding in patch["claims"]:
        if not isinstance(binding, dict) or set(binding) != {"id", "source_refs"}:
            raise RuntimeErrorWithCode("Each binding can change only id-selected source_refs")
        claim_id, refs = binding["id"], binding["source_refs"]
        if not isinstance(claim_id, str) or claim_id not in claims or claim_id in seen:
            raise RuntimeErrorWithCode("Binding patch has an unknown or repeated claim ID")
        if not isinstance(refs, list) or not refs or not all(isinstance(ref, str) and
                (ref in source_ids or ref in project_ids or valid_project_reference(ref, aliases)) for ref in refs):
            raise RuntimeErrorWithCode("Binding refs must name existing evidence or this worker's declared source snapshots")
        seen.add(claim_id)
        claim = claims[claim_id]
        field = "source_refs" if "source_refs" in claim or "source_ids" not in claim else "source_ids"
        claim[field] = refs
        if field == "source_refs" and "source_ids" in claim:
            claim["source_ids"] = refs
    if value == read_json(Path(baseline["path"])):
        raise RuntimeErrorWithCode("Binding patch makes no change")
    index = sum(len(rows) for rows in state["artifacts"].values()) + 1
    target = root / "artifacts" / f"{index:03d}-{args.node}-binding-repair" / "result.json"
    write_json(target, value)
    record = artifact_record("evidence_pack", target, producer=args.node, summary=value.get("summary", ""))
    record["binding_repair"] = {"baseline_sha256": baseline["sha256"], "claim_ids": sorted(seen),
                                "reason": args.reason, "scope": "reference metadata only; no new factual judgment"}
    add_artifact(state, record)
    node["artifact_ref"] = record
    node["checkpoint_status"] = "pending"
    node.pop("checkpoint_preview", None)
    # The research statements are identical. Preserve downstream bytes, but
    # require a fresh Director decision about their changed evidence binding.
    reassess = []
    for node_id in descendant_node_ids(current_plan(state), args.node):
        saved = state["nodes"][node_id]
        if saved["status"] in TERMINAL_NODE_STATES:
            saved["checkpoint_status"] = "pending"
            saved.pop("checkpoint_preview", None)
            reassess.append(node_id)
    state["status"] = "active"
    save_state(root, state)
    return {"repaired": record, "reassess_nodes": sorted(reassess),
            "next_action": "Recheck this saved evidence pack with checkpoint. No source acquisition or worker call occurred; references alone do not prove factual support."}


def command_apply_patches(args: argparse.Namespace) -> dict[str, Any]:
    baseline = Path(args.baseline).expanduser().resolve()
    output = Path(args.output).expanduser().resolve()
    patch = read_json(Path(args.patch).expanduser().resolve())
    if patch.get("baseline_sha256") != sha256_path(baseline):
        raise RuntimeErrorWithCode("Patch precondition failed: baseline SHA256 differs")
    if output == baseline:
        raise RuntimeErrorWithCode("Patch output must differ from the immutable baseline")
    try:
        result = apply_text_patches(baseline.read_text(encoding="utf-8"), patch.get("patches", []))
    except ValueError as exc:
        raise RuntimeErrorWithCode(str(exc)) from exc
    if baseline.suffix.lower() in {".html", ".htm"}:
        errors = extract_surface(result, "html")["errors"]
        if errors:
            raise RuntimeErrorWithCode(f"Patched HTML is invalid: {errors}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(result, encoding="utf-8")
    return {"output": str(output), "sha256": sha256_path(output), "baseline_sha256": sha256_path(baseline),
            "patch_count": len(patch.get("patches", [])), "unchanged_regions": "preserved byte for byte for UTF-8 input"}


def command_collection(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    assert_artifact_integrity(state)
    try:
        if args.command == "collection-plan":
            value = prepare_collection_plan(read_json(Path(args.path).expanduser().resolve()))
        else:
            artifacts = latest_artifacts(state)
            if "collection_plan" not in artifacts:
                raise ValueError("Register and check the shared collection plan before writing members")
            plan = read_json(Path(artifacts["collection_plan"]["path"]))
            members = {}
            for binding in args.member:
                item_id, separator, path = binding.partition("=")
                if not separator or item_id in members:
                    raise ValueError("member syntax: unique-item-id=/absolute/director/run-root")
                members[item_id] = path
            value = prepare_collection_members(plan, members)
    except (ValueError, KeyError, OSError) as exc:
        raise RuntimeErrorWithCode(str(exc)) from exc
    kind = value["artifact_type"]
    index = sum(len(rows) for rows in state["artifacts"].values()) + 1
    target = root / "artifacts" / f"{index:03d}-{kind}.json"
    write_json(target, value)
    record = artifact_record(kind, target, producer="runtime:collection", summary=value["summary"])
    add_artifact(state, record)
    save_state(root, state)
    return {"artifact": record, "structure": value["structure_report"],
            "review_status": value.get("pair_matrix", {}).get("status"),
            "blockers": value.get("pair_matrix", {}).get("blockers", []),
            "next_action": "prepare portfolio-reviewer for all members" if args.command == "collection-members" else "produce isolated members from this shared plan"}


def command_bind_collection_member(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root); state = load_state(root)
    assert_artifact_integrity(state)
    owner_root = run_root_from_arg(args.collection_root); owner = load_state(owner_root)
    assert_artifact_integrity(owner)
    if owner_root == root or owner.get("operation") != "collection":
        raise RuntimeErrorWithCode("Member must bind a distinct operation=collection owner")
    plan_ref = latest_artifacts(owner).get("collection_plan")
    if not plan_ref:
        raise RuntimeErrorWithCode("Register the approved collection-plan before binding a member")
    plan = read_json(Path(plan_ref["path"]))
    if args.item_id not in {row["id"] for row in plan["series_pack"]["items"]}:
        raise RuntimeErrorWithCode("Unknown member ID in the approved collection plan")
    binding = {"collection_root": str(owner_root), "collection_plan": plan_ref,
               "series_id": plan["series_pack"]["series_id"], "item_id": args.item_id}
    if state.get("collection_membership") == binding:
        return {"collection_membership": binding, "replayed": True}
    if state.get("status") == "done" or any(row.get("status") in {"prepared", "running"} for row in state.get("nodes", {}).values()):
        raise RuntimeErrorWithCode("Bind membership before work or between completed steps in an active run")
    state["collection_membership"] = binding
    save_state(root, state)
    return {"collection_membership": binding, "delivery_decision": "requested_deliverable_ready",
            "rule": "Finish this same member run after scope acceptance. The collection owns independent publication and all-pairs review; no numerical member scorecard or second verification run is required."}


def command_skip(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    assert_artifact_integrity(state)
    plan = current_plan(state)
    nodes = node_map(plan)
    if args.node not in nodes:
        raise RuntimeErrorWithCode(f"unknown node: {args.node}")
    node = nodes[args.node]
    if not node.get("optional", False):
        raise RuntimeErrorWithCode(f"node is not optional: {args.node}")
    if state["nodes"][args.node]["status"] not in {"pending", "interrupted"}:
        raise RuntimeErrorWithCode(f"only pending or explicitly interrupted nodes can be skipped: {args.node}")
    state["nodes"][args.node]["status"] = "skipped"
    state["nodes"][args.node]["checkpoint_status"] = "skipped"
    state["nodes"][args.node]["skip_reason"] = args.reason
    save_state(root, state)
    return compact_status(root, state)


def invocation_inputs(
    module: dict[str, Any],
    state: dict[str, Any],
    input_types: list[str] | None = None,
    node: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    latest = latest_artifacts(state)
    if node is not None:
        ancestors = ancestor_node_ids(current_plan(state), node["id"])
        bindings = node.get("input_bindings", {})
        scoped = {}
        for kind, rows in state.get("artifacts", {}).items():
            selector = bindings.get(kind)
            candidates = [row for row in rows if row.get("producer") in ancestors
                          or row.get("producer", "").startswith(("runtime", "checkpoint:"))]
            if selector:
                candidates = [row for row in rows if row.get("producer") == selector or row.get("sha256") == selector]
                if not candidates:
                    raise RuntimeErrorWithCode(f"input binding {kind}={selector!r} has no persisted artifact")
            producers = {row.get("producer") for row in candidates if row.get("producer") in ancestors}
            # An ancestor of another candidate is superseded; parallel producers are ambiguous.
            terminals = producers - {ancestor for producer in producers
                                    for ancestor in ancestor_node_ids(current_plan(state), producer)}
            if len(terminals) > 1 and not selector:
                raise RuntimeErrorWithCode(f"Ambiguous {kind} producers {sorted(terminals)}; set node.input_bindings.{kind} to a producer ID or SHA256")
            if candidates:
                scoped[kind] = candidates[-1]
        latest = scoped
    allowed = input_types if input_types is not None else module["accepts"]
    # Reviewer fallback is a canonical binding, including on older/custom plans
    # whose declared inputs predate source-aware note/audit review. Working views
    # keep these raw packages as targeted references when compiled context exists.
    if module["id"] == "publication-reviewer":
        allowed = list(dict.fromkeys([*allowed, *(
            kind for kind in ("source_bundle", "research_source_bundle", "semantic_brief",
                              "lexical_scan", "term_locks", "language_scan")
            if kind in module["accepts"]
        )]))
    for extra in ("context_source_bundle", "html_content"):
        if extra in module["accepts"] and extra not in allowed:
            allowed = [*allowed, extra]
    if "quality_checklist" in module["accepts"] and "quality_checklist" not in allowed:
        allowed = [*allowed, "quality_checklist"]
    selected = {
        artifact_type: latest[artifact_type]
        for artifact_type in allowed
        if artifact_type in latest
    }
    missing = sorted(set(module["requires"]) - set(selected))
    if missing:
        raise RuntimeErrorWithCode(f"missing required artifacts: {missing}")
    for alternatives in module.get("requires_any", []):
        if not set(alternatives) & set(selected):
            raise RuntimeErrorWithCode(f"requires one artifact from: {alternatives}")
    return selected


def input_signature(module_id: str, inputs: dict[str, dict[str, Any]], issues: list[str], objective: str | None = None) -> str:
    inputs = {kind: value for kind, value in inputs.items() if kind != "previous_review"}
    payload = {
        "module": module_id,
        "inputs": {key: value["sha256"] for key, value in sorted(inputs.items())},
        "repair_issue_ids": sorted(issues),
    }
    if objective is not None:
        payload["objective"] = " ".join(objective.split())
    asset_bindings = {
        kind: sorted(({key: asset.get(key) for key in ("relative_path", "sha256", "delivery_role")}
                      for asset in value.get("assets", [])), key=lambda row: json.dumps(row, sort_keys=True))
        for kind, value in inputs.items() if value.get("assets")
    }
    if asset_bindings:
        # An unchanged primary with a repaired companion is a new review input.
        # Keep historical no-asset signatures stable for prepare/replay guards.
        payload["asset_bindings"] = asset_bindings
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def spawn_task_name(node_id: str, attempt: int) -> str:
    base = re.sub(r"[^a-z0-9_]+", "_", node_id.lower()).strip("_") or "module"
    return f"{base[:48]}_a{attempt}"


def prepare_review_semantics(
    root: Path,
    state: dict[str, Any],
    inputs: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Bind current observations before review, retaining previously accepted locks."""
    brief = inputs.get("semantic_brief")
    if not brief:
        return inputs
    content = (inputs.get("baseline_content") if state.get("operation") == "audit" else
               inputs.get("html_content") or inputs.get("edited_content") or inputs.get("draft_content") or inputs.get("baseline_content"))
    if not content:
        raise RuntimeErrorWithCode("Semantic publication review requires a bound content artifact")
    locks = inputs.get("term_locks")
    if not locks:
        locks, _ = persist_term_locks(root, state, Path(content["path"]), Path(brief["path"]),
                                      "runtime:review-input", policy="semantic_requirements")
    expected = {"text_sha256": content["sha256"], "semantic_brief_sha256": brief["sha256"],
                "term_locks_sha256": locks["sha256"]}
    scan_record = inputs.get("lexical_scan")
    scan = read_json(Path(scan_record["path"])) if scan_record else {}
    if any(scan.get(key) != value for key, value in expected.items()):
        scan = semantic_scan(Path(content["path"]), Path(brief["path"]), Path(locks["path"]))
        scan_path = root / "artifacts" / f"{sum(len(rows) for rows in state['artifacts'].values()) + 1:03d}-review-lexical-scan.json"
        write_json(scan_path, scan)
        scan_record = artifact_record("lexical_scan", scan_path, producer="runtime:review-input", summary=scan["summary"])
        add_artifact(state, scan_record)
    return {**inputs, "term_locks": locks, "lexical_scan": scan_record}


def command_prepare(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    recover_preparations(root)
    state = load_state(root)
    assert_artifact_integrity(state)
    plan = current_plan(state)
    nodes = node_map(plan)
    modules = load_modules()
    if args.node not in nodes:
        raise RuntimeErrorWithCode(f"unknown node: {args.node}")
    node = nodes[args.node]
    node_state = state["nodes"][args.node]
    retry_reason = getattr(args, "retry_reason", None)
    if retry_reason is not None and not retry_reason.strip():
        raise RuntimeErrorWithCode("A fresh retry needs a nonempty execution reason")
    if retry_reason and node_state["status"] != "interrupted":
        raise RuntimeErrorWithCode("--retry-reason is only for an explicitly stopped invocation")
    if node_state["status"] == "interrupted" and not retry_reason:
        return stopped_attempt_response(root, args.node, node_state["attempts"][-1])
    if retry_reason and node_state["attempts"][-1].get("repair_issue_ids"):
        if sorted(set(args.repair_issue or [])) != sorted(node_state["attempts"][-1]["repair_issue_ids"]):
            raise RuntimeErrorWithCode("An interrupted repair cannot become an unscoped retry; preserve its repair issue IDs and authorization/budgets")
    if node_state["status"] in {"prepared", "running"}:
        attempt = node_state["attempts"][-1]
        packet_path = Path(attempt["expected_output"]).parent / "prepare-packet.json"
        if not packet_path.is_file():
            # Older interrupted commits can retain a valid invocation and prompt.
            # Reconstruct only the host packet; never spawn or alter its inputs.
            packet = build_prepare_packet(root, args.node, node_state["module"], attempt)
            write_json(packet_path, packet)
        packet = read_json(packet_path)
        packet["replayed"] = True
        if node_state["status"] == "running":
            packet["action"] = "recover_bound_agent"
            packet["agent_id"] = attempt.get("agent_id")
            packet["recovery_rule"] = "Do not spawn again. Wait for the bound agent, then complete the saved result."
            if attempt.get("host") == "claude_code":
                packet.update(claude_binding_response(root, args.node, attempt, replayed=True))
        elif args.host == "claude_code":
            packet["recovery_rule"] = (
                "Prepared state does not prove that Agent was never called. Recover any prior actual host "
                "result and bind its ID before considering a spawn. If creation is ambiguous, stop and "
                "resolve the host operation; do not create a duplicate worker."
            )
        return packet
    if node_state["status"] in TERMINAL_NODE_STATES and not args.repair_issue:
        raise RuntimeErrorWithCode("repeating a completed node requires --repair-issue")
    if any(
        state["nodes"][dependency]["status"] not in TERMINAL_NODE_STATES
        or state["nodes"][dependency].get("checkpoint_status") not in ACCEPTED_CHECKPOINT_STATES
        for dependency in node["depends_on"]
    ):
        raise RuntimeErrorWithCode(f"node dependencies are incomplete: {args.node}")

    repair_issues = sorted(set(args.repair_issue or []))
    module = modules[node["module"]]
    if state.get("operation") == "audit" and module["id"] == "publication-reviewer":
        baseline_ref = latest_artifacts(state).get("baseline_content")
        if not baseline_ref:
            raise RuntimeErrorWithCode("Existing-content audit requires --baseline or an imported baseline_content")
        current_scan = latest_artifacts(state).get("language_scan")
        if not current_scan or read_json(Path(current_scan["path"])).get("text_sha256") != baseline_ref["sha256"]:
            scan = punctuation_scan(Path(baseline_ref["path"]), state["language_policy"].get("punctuation_usage", "soft"))
            scan_path = root / "artifacts" / f"{sum(len(rows) for rows in state['artifacts'].values()) + 1:03d}-audit-language-scan.json"
            write_json(scan_path, scan)
            add_artifact(state, artifact_record("language_scan", scan_path, producer="runtime:audit-input", summary=scan["summary"]))
    declared_input_types = list(node.get("input_types") or module["accepts"])
    if repair_issues:
        declared_input_types.extend(
            artifact_type
            for artifact_type in REPAIR_CONTEXT_ARTIFACT_TYPES
            if artifact_type in module["accepts"]
        )
        declared_input_types = list(dict.fromkeys(declared_input_types))
    inputs = invocation_inputs(module, state, declared_input_types, node)
    if repair_issues:
        artifacts = latest_artifacts(state)
        for kind in REPAIR_CONTEXT_ARTIFACT_TYPES & set(module["accepts"]):
            if kind in artifacts:
                inputs[kind] = artifacts[kind]
    for issue_id in repair_issues:
        issue = state.get("issues", {}).get(issue_id)
        if not issue or issue.get("status") != "open":
            raise RuntimeErrorWithCode(f"repair issue is not open: {issue_id}")
        owner = issue.get("repair_owner_node")
        if owner and owner != args.node:
            raise RuntimeErrorWithCode(
                f"repair issue {issue_id!r} belongs to node {owner!r}, not {args.node!r}"
            )
        authorization = issue.get("repair_authorization")
        if not isinstance(authorization, dict) or authorization.get("status") != "active":
            raise RuntimeErrorWithCode(
                f"repair issue {issue_id!r} is not authorized by a director repair decision"
            )
        if authorization.get("owner_node") != args.node:
            raise RuntimeErrorWithCode(
                f"repair authorization for {issue_id!r} belongs to "
                f"{authorization.get('owner_node')!r}"
            )
    if repair_issues:
        active_descendants = sorted(
            candidate_id for candidate_id in descendant_node_ids(plan, args.node)
            if state["nodes"][candidate_id]["status"] in {"prepared", "running"}
        )
        if active_descendants:
            raise RuntimeErrorWithCode(
                f"cannot repair {args.node!r} while downstream nodes are active: {active_descendants}"
            )
        baseline = node_state.get("artifact_ref")
        if isinstance(baseline, dict):
            inputs = {
                **inputs,
                "repair_baseline": {
                    **baseline,
                    "artifact_type": "repair_baseline",
                    "original_artifact_type": baseline.get("artifact_type"),
                },
            }
    if execution_call_count(node_state.get("attempts", [])) >= effective_limit(state, args.node, module, "calls"):
        raise RuntimeErrorWithCode(f"node call budget exhausted: {args.node}")
    if execution_call_count(state.get("invocations", [])) >= state["budgets"]["max_total_calls"]:
        raise RuntimeErrorWithCode("global module-call budget exhausted")
    used_repairs = repair_call_count(state.get("invocations", []))
    if repair_issues and used_repairs >= state["budgets"]["max_repairs"]:
        raise RuntimeErrorWithCode("global repair budget exhausted")
    node_repairs = repair_call_count(node_state.get("attempts", []))
    if repair_issues and node_repairs >= effective_limit(state, args.node, module, "repairs"):
        raise RuntimeErrorWithCode(f"module repair budget exhausted: {module['id']}")
    if module["id"] == "publication-reviewer":
        inputs = prepare_review_semantics(root, state, inputs)
        previous = next((row for row in reversed(state.get("artifacts", {}).get("quality_review", []))
                         if row.get("producer") == args.node), None)
        if previous:
            inputs["previous_review"] = {**previous, "artifact_type": "previous_review"}
    signature = input_signature(module["id"], inputs, repair_issues, node["objective"])
    review_input_signature = (
        input_signature(module["id"], inputs, repair_issues, node["objective"])
        if module["id"] in REVIEWER_MODULE_IDS else None
    )
    if any(row["input_signature"] == signature and not (retry_reason and row.get("status") == "interrupted")
           for row in node_state.get("attempts", [])):
        raise RuntimeErrorWithCode("identical module call rejected: unchanged inputs and issue set")
    if module["id"] in REVIEWER_MODULE_IDS and any(
        row.get("module_id") == module["id"]
        and not (retry_reason and row.get("status") == "interrupted")
        and (row.get("review_input_signature", row.get("input_signature")) == review_input_signature
             or ("objective" not in row
                 and row.get("review_input_signature", row.get("input_signature")) == input_signature(module["id"], inputs, repair_issues)
                 and " ".join(read_json(Path(row["invocation_path"])).get("objective", "").split()) == " ".join(node["objective"].split())))
        for row in state.get("invocations", [])
    ):
        raise RuntimeErrorWithCode(
            "reviewer already evaluated this exact artifact set; change the review objective or an owned artifact before review"
        )
    attempt = len(node_state.get("attempts", [])) + 1
    reopen_run(root, state, retry_reason or "Explicit preparation of the next owned work")
    invocation_dir = root / "invocations" / f"{args.node}-attempt-{attempt:02d}"
    if invocation_dir.exists():
        # No state row owns this slot (committed journals are recovered first).
        # Keep every orphan byte for inspection before retrying its preparation.
        abandoned = root / "recovery" / f"{invocation_dir.name}-{uuid.uuid4().hex}"
        abandoned.parent.mkdir(parents=True, exist_ok=True)
        invocation_dir.rename(abandoned)
        state.setdefault("preparation_recovery", []).append({
            "node_id": args.node, "preserved_directory": str(abandoned),
            "reason": "Uncommitted preparation preserved before retry", "created_at": utc_now()})
    invocation_dir.mkdir(parents=True, exist_ok=False)
    module = json.loads(json.dumps(module))
    baseline = inputs.get("html_content") or inputs.get("edited_content") or inputs.get("draft_content") or inputs.get("baseline_content")
    if module["id"] == "editor" and (state.get("output_format") == "html" or state.get("output_format") != "markdown" and baseline and extract_surface(Path(baseline["path"]).read_text(encoding="utf-8"))["format"] == "html"):
        module["produces"] = {"artifact_type": "html_content", "format": "html", "filename": "edited.html"}
    expected_output = invocation_dir / module["produces"]["filename"]
    invocation_path = invocation_dir / "invocation.json"
    invocation = {
        "schema_version": 1,
        "run_id": state["run_id"],
        "node_id": args.node,
        "module": {
            "id": module["id"],
            "kind": module["kind"],
            "description": module["description"],
            "instructions_path": str((PLUGIN_ROOT / module["prompt"]).resolve()),
        },
        "objective": node["objective"],
        "input_artifacts": inputs,
        "repair_issue_ids": repair_issues,
        "repair_issues": [state["issues"][issue_id] for issue_id in repair_issues],
        "repair_intent": {
            "quality_metrics": sorted({
                str(state["issues"][issue_id].get("quality_metric") or quality_metric_for_module(module["id"]))
                for issue_id in repair_issues
            }),
            "change_scopes": [
                state["issues"][issue_id].get("repair_scope") for issue_id in repair_issues
            ],
            "expected_gains": [
                state["issues"][issue_id].get("acceptance_criterion")
                or state["issues"][issue_id].get("expected_change")
                for issue_id in repair_issues
            ],
        } if repair_issues else None,
        "output": {**module["produces"], "path": str(expected_output.resolve())},
        "execution_rules": {
            "fresh_context": True,
            "read_only_declared_inputs": True,
            "do_not_manage_run_pack": True,
            "return_concise_summary": True,
            "repair_in_place": bool(repair_issues),
            "preserve_unaffected_content_and_stable_ids": bool(repair_issues),
        },
        "language_policy": state["language_policy"],
    }
    if retry_reason:
        previous = node_state["attempts"][-1]
        partial = next((row["partial_output"] for row in reversed(previous.get("stops", []))
                        if row.get("partial_output")), None)
        if partial:
            invocation["recovery_context"] = {
                "partial_file": partial, "status": "unreviewed_partial", "reason": retry_reason,
                "previous_invocation_directory": str(Path(previous["expected_output"]).parent),
                "rule": "Read this saved partial before new work, using the bounded reader and its SHA. "
                        "It may be incomplete or malformed JSON; preserve usable findings and stable IDs, "
                        "then correct its format and verify it against the current inputs. It is not accepted evidence. "
                        "Reuse source captures explicitly referenced by it inside its previous invocation; "
                        "do not reread old briefs/state, blindly trust old claims or refetch completed sources."}
    write_json(invocation_path, invocation)
    worker_brief_path = build_worker_brief(invocation, invocation_dir, state.get("operation", "create"), host=getattr(args, 'host', 'codex'))
    prompt_path = invocation_dir / "subagent-task.md"
    brief_reader = command_line([sys.executable, str(Path(__file__).with_name("read_input.py").resolve()),
                              str(worker_brief_path.resolve()), "--offset", "0", "--limit", "12000",
                              "--byte-limit", "24000" if args.host == "claude_code" else "8000"])
    repair_note = (
        "This is a bounded repair. Read repair_baseline first, preserve every stable ID and "
        "unaffected field or passage, and change only the listed repair scopes. "
        if repair_issues else ""
    )
    prompt_path.write_text(
        "# Closed module task\n\n"
        f"Read `{worker_brief_path.resolve()}` completely using `{brief_reader}` and follow next_offset until eof. "
        "The brief may be minified JSON; a truncated single-line Read is not a complete read. It contains your complete module instructions, objective "
        "and selected working inputs; return one page per outer tool response and follow the brief's bounded-reading rule. This task is already routed; "
        "do not load the director/router or other plugin skills. Use its declared inputs and targeted references. "
        "Do not read runtime source code, state or full machine ledgers. Complete exactly this objective and write "
        f"the contracted artifact to `{expected_output.resolve()}`. Do not execute other route "
        f"steps and do not modify Run Pack state. {repair_note}Return one concise completion note with the output "
        "path and any material limitation. Mention a contract ambiguity only if it affected the "
        "result or caused extra work. Do not add a separate retrospective or wait for a follow-up.\n",
        encoding="utf-8",
    )
    invocation_row = {
        "node_id": args.node,
        "module_id": module["id"],
        "attempt": attempt,
        "status": "prepared",
        "prepared_host": args.host,
        "retry_reason": retry_reason,
        "input_signature": signature,
        "review_input_signature": review_input_signature,
        "objective": node["objective"],
        "repair_issue_ids": repair_issues,
        "repair_intent": invocation["repair_intent"],
        "started_at": utc_now(),
        "started_epoch": time.time(),
        "invocation_path": str(invocation_path.resolve()),
        "prompt_path": str(prompt_path.resolve()),
        "expected_output": str(expected_output.resolve()),
        "output_artifact_type": module["produces"]["artifact_type"],
        "spawn_task_name": spawn_task_name(args.node, attempt),
        "worker_context_files": [{"path": str(path.resolve()), "sha256": sha256_path(path)}
                                 for path in [*invocation_dir.glob("*.json"), *invocation_dir.glob("*-view.md")]],
    }
    node_state.setdefault("attempts", []).append(invocation_row)
    node_state["status"] = "prepared"
    state.setdefault("invocations", []).append(invocation_row)
    for issue_id in repair_issues:
        authorization = state["issues"][issue_id]["repair_authorization"]
        authorization["status"] = "consumed"
        authorization["consumed_at"] = utc_now()
        authorization["attempt"] = attempt
    packet = build_prepare_packet(root, args.node, module["id"], invocation_row)
    write_json(invocation_dir / "prepare-packet.json", packet)
    journal = root / "transactions" / f"prepare-{args.node}.json"
    write_json(journal, {"before_sha256": sha256_path(root / "state.json"),
                        "node_id": args.node, "attempt": attempt, "state": state})
    save_state(root, state)
    journal.unlink(missing_ok=True)
    return packet


def build_prepare_packet(root, node_id, module_id, invocation_row):
    prompt_path = Path(invocation_row["prompt_path"])
    expected_output = Path(invocation_row["expected_output"])
    signature = invocation_row["input_signature"]
    attempt = invocation_row["attempt"]
    codex_call = {
        "tool": "spawn_agent",
        "arguments": {
            "task_name": invocation_row["spawn_task_name"],
            "fork_turns": "none",
            "message": prompt_path.read_text(encoding="utf-8"),
        },
    }
    claude_call = {
        "tool": "Agent",
        "arguments": {
            "subagent_type": "seomeat-copywriter-killer:content-module-worker",
            "description": f"{module_id} attempt {attempt}",
            "prompt": prompt_path.read_text(encoding="utf-8"),
        },
    }
    packet = {
        "action": "spawn_clean_subagent",
        "node_id": node_id,
        "module_id": module_id,
        "fork_turns": "none",
        "prompt_path": str(prompt_path.resolve()),
        "expected_output": str(expected_output.resolve()),
        "input_signature": signature,
        "spawn_agent_call": codex_call,
        "claude_agent_call": claude_call,
        "host_calls": {
            "codex": codex_call,
            "claude_code": claude_call,
        },
        "mark_spawned_command": (
            f"{python_command(Path(__file__).resolve())} mark-spawned --run-root {shell_quote(str(root.resolve()))} "
            f"--node {node_id} --agent-id <RETURNED_AGENT_ID>"
        ),
        "mark_spawned_commands": {
            "codex": (
                f"{python_command(Path(__file__).resolve())} mark-spawned --run-root {shell_quote(str(root.resolve()))} "
                f"--node {node_id} --agent-id <RETURNED_AGENT_ID>"
            ),
            "claude_code": (
                f"{python_command(Path(__file__).resolve())} --host claude_code mark-spawned "
                f"--run-root {shell_quote(str(root.resolve()))} --node {shell_quote(node_id)} "
                "--agent-id <ACTUAL_RETURNED_AGENT_ID> --host-status <running|completed>"
            ),
        },
        "wait_rule": (
            "Do not call wait until mark-spawned passes. Keep one module agent active at a time; "
            "Codex multi-agent v2 wait_agent accepts timeout_ms but may wake for a message or timeout. "
            "Complete only after the actual bound worker is confirmed completed and its output is ready."
        ),
        "cleanup_rule": (
            "After the actual worker is confirmed completed and complete successfully persists its result, "
            "close or release only this completed worker if the current host exposes such a tool. Use its "
            "actual returned agent ID and the advertised tool schema; confirm the result before claiming "
            "capacity was released. Keep a worker whose result failed format validation until its result "
            "is accepted. Never invent a close API, substitute interrupt, or close active or unrelated agents. "
            "If no release API is available, report that host limitation without pretending cleanup occurred."
        ),
        "capacity_rule": (
            "If spawn fails for capacity without creating a worker, release only confirmed completed owned "
            "workers with successfully persisted results through an available host release API, then retry "
            "only this unstarted saved spawn once after confirmed capacity release. Do not reprepare, reset "
            "the ledger, start a fresh run, invent an agent ID, or reuse a prior writer as an independent reviewer. "
            "If worker creation is ambiguous, recover the actual host operation before retrying. If release "
            "is unavailable or the retry fails before worker creation, use record-stop --outcome not_started "
            "--reason with the observed failure and no agent ID. An ambiguous creation is never not_started. "
            "Then reuse the run or deliver its non-ready recovery report."
        ),
        "claude_completion_rule": (
            "Call Agent once and inspect its actual result; a tool return is not proof of completion. "
            "A maxTurns/partial notification is a stopped incomplete attempt even if its status says completed. "
            "Bind its actual ID, then record-stop --outcome partial --reason with the observed stop. "
            "Use the returned bounded resume-attempt recovery; never submit a partial artifact to complete. "
            "Record failed or cancelled stops too; an absent artifact is not permission to invent a result or replan. "
            "Bind the actual returned opaque agent ID and observed running or "
            "completed status with mark_spawned_command. Never substitute the invocation/task label. "
            "A running result needs the actual host's completion notification or advertised output/resume "
            "tool, then mark-spawned again with the same ID and completed status before complete. "
            "Do not treat a timeout, partial result or existing output file as completion. If the ID or "
            "creation result is unavailable or ambiguous, recover that host operation without respawning. "
            "These fields are declared runtime bindings; actual host execution is evidenced by host traces."
        ),
    }
    return packet


def execution_call_count(rows: list[dict[str, Any]]) -> int:
    """Every dispatched fresh invocation or reserved host continuation costs a call."""
    return sum(1 + len(row.get("resumptions", [])) for row in rows
               if row.get("stop_outcome") != "not_started")


def repair_call_count(rows):
    return sum(bool(row.get("repair_issue_ids")) for row in rows
               if row.get("stop_outcome") != "not_started")


def update_attempt(state, node_id, attempt):
    matching = next(row for row in reversed(state["invocations"])
                    if row["node_id"] == node_id and row["attempt"] == attempt["attempt"])
    matching.update(attempt)


def stopped_attempt_response(root, node_id, attempt):
    host = attempt.get("host", attempt.get("prepared_host", "codex"))
    command = command_line([sys.executable, str(Path(__file__).resolve()), "--host", host])
    location = shell_join(["--run-root", str(root.resolve()), "--node", node_id])
    return {"action": "resolve_stopped_attempt", "node_id": node_id, "agent_id": attempt.get("agent_id"),
            "outcome": attempt.get("stop_outcome"), "expected_output": attempt["expected_output"],
            "resume_command": (f"{command} resume-attempt {location} --agent-id {shell_quote(attempt['agent_id'])} --reason <CONTINUATION_REASON>"
                               if host == "claude_code" and attempt.get("stop_outcome") == "partial" and not attempt.get("resumptions") else None),
            "retry_command": f"{command} prepare {location} --retry-reason <CORRECTED_EXECUTION_REASON>" +
                ''.join(f" --repair-issue {shell_quote(issue)}" for issue in attempt.get("repair_issue_ids", [])),
            "nonready_finish_command": f"{command} finish --run-root {shell_quote(str(root.resolve()))} --decision best_effort_not_ready --reason <ACTUAL_LIMITATION>",
            "rule": "No artifact was accepted. Preserve this attempt and its saved evidence. Prefer one bounded continuation of the same partial Claude worker. "
                    "A fresh retry requires an explicit reason; both paths consume the existing node/global call budgets. "
                    "Sources may be added while all workers are idle; changed inputs require a fresh retry. "
                    "An optional stopped node may be skipped with a reason; required work remains incomplete. "
                    "No automatic retry or budget reset is authorized by this packet."}


def command_record_stop(args):
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    assert_artifact_integrity(state)
    # Include nodes removed by older replans: their stale running status must
    # not permanently lock source registration for the whole Run Pack.
    node_state = state["nodes"].get(args.node)
    if not node_state or not node_state.get("attempts"):
        raise RuntimeErrorWithCode("No started invocation to stop")
    attempt = node_state["attempts"][-1]
    if args.outcome == "not_started":
        if not args.reason.strip() or args.agent_id or attempt.get("agent_id"):
            raise RuntimeErrorWithCode("not_started requires a confirmed failure before worker creation, a reason, and no agent ID; ambiguous creation must be recovered")
        if attempt.get("prepared_host", args.host) != args.host:
            raise RuntimeErrorWithCode("Use the preparation's host")
        if node_state["status"] == "interrupted" and attempt.get("stop_outcome") == "not_started":
            if attempt.get("stop_reason") != args.reason:
                raise RuntimeErrorWithCode("This stop is already recorded; preserve its original observation")
            return {**stopped_attempt_response(root, args.node, attempt), "replayed": True}
        if node_state["status"] != "prepared":
            raise RuntimeErrorWithCode("not_started is only for a prepared invocation with no created worker")
        observation = {"outcome": "not_started", "reason": args.reason, "observed_at": utc_now(),
                       "attestation": "caller_observed_no_worker_created"}
        attempt.setdefault("stops", []).append(observation)
        attempt.update(status="interrupted", stop_outcome="not_started", stop_reason=args.reason)
        node_state.update(status="interrupted", checkpoint_status="pending")
        for issue_id in attempt.get("repair_issue_ids", []):
            authorization = state["issues"][issue_id].get("repair_authorization", {})
            if authorization.get("attempt") == attempt["attempt"] and authorization.get("status") == "consumed":
                authorization.update(status="active", restored_after_not_started=utc_now())
        update_attempt(state, args.node, attempt)
        save_state(root, state)
        return stopped_attempt_response(root, args.node, attempt)
    if not args.reason.strip() or not attempt.get("agent_id") or attempt["agent_id"] != args.agent_id:
        raise RuntimeErrorWithCode("record-stop needs the exact bound agent ID and observed stop reason")
    if attempt.get("host", "codex") != args.host:
        raise RuntimeErrorWithCode("Use the bound worker's host")
    if node_state["status"] == "interrupted":
        if (attempt.get("stop_outcome"), attempt.get("stop_reason")) != (args.outcome, args.reason):
            raise RuntimeErrorWithCode("This stop is already recorded; preserve its original observation")
        return {**stopped_attempt_response(root, args.node, attempt), "replayed": True}
    if node_state["status"] != "running":
        raise RuntimeErrorWithCode("Only a bound running invocation can be recorded as stopped")
    observation = {"outcome": args.outcome, "reason": args.reason, "observed_at": utc_now(),
                   "agent_id": args.agent_id, "attestation": "caller_observed_host_stop"}
    output = Path(attempt["expected_output"])
    if output.is_file():
        digest = sha256_path(output)
        legacy = output.with_name(f"partial-output-{len(attempt.get('stops', [])) + 1:02d}{output.suffix}")
        snapshot = legacy if legacy.is_file() and sha256_path(legacy) == digest else output.with_name(
            f"partial-output-{len(attempt.get('stops', [])) + 1:02d}-{digest}{output.suffix}")
        if snapshot.exists() and (not snapshot.is_file() or sha256_path(snapshot) != digest):
            snapshot = output.with_name(f"partial-output-{uuid.uuid4().hex}{output.suffix}")
        if not snapshot.exists():
            temporary = snapshot.with_suffix(snapshot.suffix + ".tmp")
            shutil.copy2(output, temporary)
            if sha256_path(temporary) != digest or sha256_path(output) != digest:
                raise RuntimeErrorWithCode("Worker output changed during stop snapshot; observe its actual stop and retry record-stop")
            temporary.replace(snapshot)
        observation["partial_output"] = {"path": str(snapshot), "sha256": digest}
        attempt.setdefault("worker_context_files", []).append(observation["partial_output"])
    attempt.setdefault("stops", []).append(observation)
    attempt.update(status="interrupted", host_status=args.outcome, stop_outcome=args.outcome, stop_reason=args.reason)
    node_state.update(status="interrupted", checkpoint_status="pending")
    update_attempt(state, args.node, attempt)
    save_state(root, state)
    return stopped_attempt_response(root, args.node, attempt)


def command_resume_attempt(args):
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    assert_artifact_integrity(state)
    node = node_map(current_plan(state)).get(args.node)
    node_state = state["nodes"].get(args.node)
    if not node or not node_state or not node_state.get("attempts"):
        raise RuntimeErrorWithCode("Only a current-plan invocation can be resumed")
    attempt = node_state["attempts"][-1]
    if (args.host != "claude_code" or attempt.get("host") != "claude_code"
            or args.agent_id != attempt.get("agent_id") or not args.reason.strip()):
        raise RuntimeErrorWithCode("Resume requires the exact bound Claude worker and a continuation reason")
    if node_state["status"] == "running" and attempt.get("resumptions"):
        return {**attempt["resumptions"][-1]["packet"], "action": "recover_resume_dispatch", "replayed": True,
                "recovery_rule": "A continuation was already reserved. Recover its actual SendMessage result before any dispatch; never resend on an ambiguous result."}
    if node_state["status"] != "interrupted" or attempt.get("stop_outcome") != "partial":
        raise RuntimeErrorWithCode("Only an observed partial stop may resume; failed/cancelled work needs a fresh retry")
    module = load_modules()[node["module"]]
    if (attempt.get("resumptions") or execution_call_count(node_state["attempts"]) >= effective_limit(state, args.node, module, "calls")
            or execution_call_count(state["invocations"]) >= state["budgets"]["max_total_calls"]):
        raise RuntimeErrorWithCode("Continuation budget exhausted; no automatic retry or budget reset")
    invocation = read_json(Path(attempt["invocation_path"]))
    current = invocation_inputs(module, state, node.get("input_types") or module["accepts"], node)
    original = {kind: ref for kind, ref in invocation["input_artifacts"].items() if kind in module["accepts"]}
    if {kind: ref["sha256"] for kind, ref in original.items()} != {kind: ref["sha256"] for kind, ref in current.items()}:
        raise RuntimeErrorWithCode("Input bindings changed since preparation; use a fresh retry to read the new sources")
    packet = {"action": "resume_bound_agent", "node_id": args.node, "agent_id": args.agent_id,
              "host": "claude_code", "expected_output": attempt["expected_output"],
              "host_resume_call": {"tool": "SendMessage", "arguments": {
                  "to": args.agent_id,
                  "message": "Continue your saved closed module task from the last completed read or saved evidence. "
                             "Do not reread completed pages or refetch saved sources. Finish the contracted artifact at "
                             + attempt["expected_output"] + ". Preserve verified findings; mark unsupported needs explicitly. "
                             "This is the one bounded continuation; save progress as you work. Reason: " + args.reason}},
              "rule": "Use the current host's advertised SendMessage schema with this actual ID; do not spawn a new worker. "
                      "Inspect the actual continuation result and bind running/completed status. A repeated partial stop goes to record-stop; it cannot resume again."}
    attempt.setdefault("resumptions", []).append({"reason": args.reason, "reserved_at": utc_now(), "packet": packet})
    reopen_run(root, state, args.reason)
    attempt.update(status="running", host_status="resume_pending", resume_dispatch_pending=True)
    node_state["status"] = "running"
    update_attempt(state, args.node, attempt)
    save_state(root, state)
    return packet


def claude_binding_response(root: Path, node_id: str, attempt: dict[str, Any], *, replayed=False) -> dict[str, Any]:
    completed = attempt.get("host_status") == "completed"
    command = f"{python_command(Path(__file__).resolve())} --host claude_code"
    location = f"--run-root {shell_quote(str(root.resolve()))} --node {shell_quote(node_id)}"
    return {
        "action": "complete_saved_result" if completed else "wait_for_host_completion",
        "node_id": node_id, "host": "claude_code", "agent_id": attempt["agent_id"],
        "host_status": attempt.get("host_status"), "replayed": replayed,
        "complete_command": f"{command} complete {location}",
        "host_completion_command": f"{command} mark-spawned {location} --agent-id {shell_quote(attempt['agent_id'])} --host-status completed",
        "record_stop_command": f"{command} record-stop {location} --agent-id {shell_quote(attempt['agent_id'])} --outcome <partial|failed|cancelled> --reason <OBSERVED_STOP_REASON>",
        "recovery_rule": (
            "Use this actual bound host ID, never a new worker. Complete only after observed host completion. "
            "Use the current host's advertised notification/output/resume interface; no Codex wait tool is implied. "
            "A maxTurns/partial result must go through record-stop even when the host notification says completed. "
            "Binding and status are caller observations, not independent host attestation."
        ),
    }


def command_mark_spawned(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    plan = current_plan(state)
    nodes = node_map(plan)
    if args.node not in nodes and not state["nodes"].get(args.node, {}).get("attempts"):
        raise RuntimeErrorWithCode(f"unknown node: {args.node}")
    node_state = state["nodes"][args.node]
    host_status = getattr(args, "host_status", None)
    if args.host == "claude_code":
        if host_status not in {"running", "completed"}:
            raise RuntimeErrorWithCode("Claude binding requires observed --host-status running|completed from the actual Agent result")
        if (not isinstance(args.agent_id, str) or not args.agent_id.strip()
                or len(args.agent_id) > 256 or any(char.isspace() or ord(char) < 32 for char in args.agent_id)):
            raise RuntimeErrorWithCode("Claude agent-id must be the actual nonempty opaque host ID, without whitespace or control characters")
        if node_state.get("attempts") and args.agent_id == f"claude/{node_state['attempts'][-1]['spawn_task_name']}":
            raise RuntimeErrorWithCode("The generated claude/task label is not an actual returned Agent ID; recover the host result")
    if node_state["status"] == "running" and node_state.get("attempts"):
        current = node_state["attempts"][-1]
        if current.get("agent_id") == args.agent_id:
            if current.get("host") == "claude_code":
                if args.host != "claude_code":
                    raise RuntimeErrorWithCode("Bound Claude worker requires --host claude_code")
                if current.get("host_status") == "completed" and host_status != "completed":
                    raise RuntimeErrorWithCode("Completed host status cannot be demoted to running")
                if current.get("host_status") != host_status or current.get("resume_dispatch_pending"):
                    current["host_status"] = host_status
                    current["resume_dispatch_pending"] = False
                    current["host_status_observed_at"] = utc_now()
                    matching = next(row for row in reversed(state["invocations"])
                                    if row["node_id"] == args.node and row["attempt"] == current["attempt"])
                    matching.update(current)
                    save_state(root, state)
                return claude_binding_response(root, args.node, current, replayed=True)
            if args.host == "claude_code":
                raise RuntimeErrorWithCode("Cannot relabel an existing worker as a Claude host binding")
            return {"action": "wait_for_bound_agent", "agent_id": args.agent_id, "replayed": True,
                    "complete_command": f"{python_command(Path(__file__).resolve())} complete --run-root {shell_quote(str(root))} --node {args.node}"}
        raise RuntimeErrorWithCode("A different agent is already bound to this invocation")
    if node_state["status"] != "prepared" or not node_state.get("attempts"):
        raise RuntimeErrorWithCode(f"node is not prepared: {args.node}")
    attempt = node_state["attempts"][-1]
    expected_task_name = f"/root/{attempt['spawn_task_name']}"
    canonical_task = bool(re.fullmatch(r"/root(?:/[a-z0-9_]+)*/" + re.escape(attempt["spawn_task_name"]), args.agent_id))
    try:
        canonical_uuid = str(uuid.UUID(args.agent_id)) == args.agent_id.lower()
    except (ValueError, AttributeError):
        canonical_uuid = False
    if args.host != "claude_code" and not canonical_task and not canonical_uuid:
        raise RuntimeErrorWithCode(
            "agent-id must be the exact canonical Codex task name "
            "or UUID returned by the host agent tool; "
            f"expected {expected_task_name!r}"
        )
    if any(row.get("agent_id") == args.agent_id for row in state.get("invocations", [])
           if row is not attempt and (row.get("node_id"), row.get("attempt")) != (args.node, attempt["attempt"])):
        raise RuntimeErrorWithCode("Agent ID is already bound to another invocation; an independent module needs its own fresh worker")
    attempt["status"] = "running"
    reopen_run(root, state, "Observed host creation of a prepared worker")
    attempt["agent_id"] = args.agent_id
    if args.host == "claude_code":
        attempt["host"] = "claude_code"
        attempt["host_status"] = host_status
        attempt["host_status_observed_at"] = utc_now()
    attempt["spawned_at"] = utc_now()
    attempt["spawned_epoch"] = time.time()
    matching = next(
        row for row in reversed(state["invocations"])
        if row["node_id"] == args.node and row["attempt"] == attempt["attempt"]
    )
    matching.update(attempt)
    node_state["status"] = "running"
    save_state(root, state)
    if args.host == "claude_code":
        return claude_binding_response(root, args.node, attempt)
    return {
        "action": "wait_for_bound_agent",
        "node_id": args.node,
        "agent_id": args.agent_id,
        "wait_agent_call": {
            "tool": "wait_agent",
            "arguments": {"timeout_ms": 60000},
        },
        "claude_wait_required": False,
        "complete_command": (
            f"{python_command(Path(__file__).resolve())} complete --run-root {shell_quote(str(root.resolve()))} "
            f"--node {args.node}"
        ),
    }


def reviewed_asset_hashes(value: dict[str, Any], assets: list[dict[str, Any]]) -> list[str]:
    """Read exact declared review evidence, including the unambiguous legacy map shape."""
    raw = value.get("reviewed_asset_sha256s", [])
    guidance = (
        "quality_review reviewed_asset_sha256s must be an array of lowercase SHA256 strings "
        "for the declared assets. Correct this field in the existing output slot; "
        "do not repeat the content or substantive review."
    )
    if not isinstance(raw, (list, dict)):
        raise RuntimeErrorWithCode(guidance)
    hashes = list(raw.values()) if isinstance(raw, dict) else list(raw)
    if any(not isinstance(item, str) or not re.fullmatch(r"[0-9a-f]{64}", item) for item in hashes):
        raise RuntimeErrorWithCode(guidance)
    declared = {row["sha256"] for row in assets}
    if not set(hashes) <= declared:
        raise RuntimeErrorWithCode(guidance + " A supplied hash does not match any current declared asset.")
    if isinstance(raw, dict):
        by_path = {row.get("relative_path"): row["sha256"] for row in assets if row.get("relative_path")}
        if any(not isinstance(name, str) or by_path.get(name) != digest for name, digest in raw.items()):
            raise RuntimeErrorWithCode(guidance + " The filename-to-SHA map must match exact declared relative paths and hashes.")
    # Missing or incomplete evidence remains incomplete; never add unreported hashes.
    return hashes


def validate_module_output(
    path: Path,
    module: dict[str, Any],
) -> tuple[str, list[dict[str, Any]], dict[str, Any] | None, list[dict[str, Any]]]:
    if not path.is_file():
        raise RuntimeErrorWithCode(f"module output not found: {path}")
    output_format = module["produces"]["format"]
    expected_type = module["produces"]["artifact_type"]
    if output_format == "json":
        raw_value = read_json(path)
        value, normalizations = normalize_json_artifact(raw_value, expected_type)
        if "schema_version" not in value:
            value["schema_version"] = 1
            normalizations.append({"field": "schema_version", "canonical": 1,
                                   "reason": "Omitted format metadata uses the current module contract; explicit versions are never rewritten."})
        if value.get("artifact_type") != expected_type:
            raise RuntimeErrorWithCode(
                f"artifact_type must be {expected_type!r}, got {value.get('artifact_type')!r}"
            )
        if value.get("schema_version") != 1:
            raise RuntimeErrorWithCode("JSON artifact schema_version must equal 1")
        summary = value.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            raise RuntimeErrorWithCode("JSON artifact summary is required")
        if expected_type in {"architecture_review", "quality_review", "semantic_audit"} and value.get("verdict") not in {"pass", "pass_with_warnings", "repair", "blocked"}:
            raise RuntimeErrorWithCode("Review verdict must be pass, pass_with_warnings, repair or blocked. Correct the existing output slot's enum; an unknown label is a format error, not evidence for another content repair.")
        if expected_type == "quality_review" and not re.fullmatch(
            r"[0-9a-f]{64}", str(value.get("reviewed_content_sha256", ""))
        ):
            raise RuntimeErrorWithCode(
                "quality_review reviewed_content_sha256 must identify the reviewed content"
            )
        issues = value.get("issues", [])
        if not isinstance(issues, list):
            raise RuntimeErrorWithCode("artifact issues must be a list")
        return (
            summary.strip(),
            [row for row in issues if isinstance(row, dict)],
            value,
            normalizations,
        )
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise RuntimeErrorWithCode("text artifact must not be empty")
    word_count = len(re.findall(r"\b[\w-]+\b", text, flags=re.UNICODE))
    return f"{expected_type} with {word_count} words.", [], None, []


def _compact_observation_value(value: Any, depth: int = 0) -> Any:
    """Bound scanner evidence for stdout while preserving the full state ledger."""
    if depth >= 3:
        if isinstance(value, (list, dict)):
            return f"<{type(value).__name__}:{len(value)}>"
        return value
    if isinstance(value, str):
        return value if len(value) <= 500 else value[:497] + "..."
    if isinstance(value, list):
        compact = [_compact_observation_value(row, depth + 1) for row in value[:12]]
        if len(value) > 12:
            compact.append(f"<{len(value) - 12} more>")
        return compact
    if isinstance(value, dict):
        rows = list(value.items())
        compact = {
            str(key): _compact_observation_value(row, depth + 1)
            for key, row in rows[:12]
        }
        if len(rows) > 12:
            compact["_omitted_keys"] = len(rows) - 12
        return compact
    return value


def _warning_digest(value: dict[str, Any]) -> dict[str, Any]:
    return {
        "warning_count": len(value.get("warnings", [])) if isinstance(value.get("warnings"), list) else 0,
        "limitation_count": len(value.get("limitations", [])) if isinstance(value.get("limitations"), list) else 0,
        "issue_ids": [
            {"id": row.get("id"), "severity": row.get("severity")}
            for row in value.get("issues", [])[:12]
            if isinstance(row, dict)
        ],
    }


def artifact_digest(
    record: dict[str, Any],
    canonical_json: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return enough evidence for a director decision without reopening full artifacts."""
    artifact_type = str(record["artifact_type"])
    path = Path(record["path"])
    digest: dict[str, Any] = {
        "artifact_type": artifact_type,
        "sha256": record["sha256"],
        "size_bytes": record["size_bytes"],
        "summary": record["summary"],
    }
    value = canonical_json
    if value is None and path.suffix.casefold() == ".json":
        value = read_json(path)
    if value is not None:
        digest.update(_warning_digest(value))
    if artifact_type == "semantic_brief" and value is not None:
        concepts = [row for row in value.get("concepts", []) if isinstance(row, dict)]
        accepted = [
            row for row in concepts
            if not str(row.get("decision", "accept")).casefold().startswith(
                ("reject", "exclud", "drop", "noise", "irrelevant")
            )
        ]
        coverage = value.get("tz_coverage") if isinstance(value.get("tz_coverage"), dict) else {}
        digest.update({
            "task_intent": value.get("task_intent"),
            "page_function": value.get("page_function"),
            "operation": value.get("operation"),
            "concept_count": len(concepts),
            "accepted_concept_count": len(accepted),
            "accepted_phrase_count": sum(
                len(row.get("phrases", [])) for row in accepted if isinstance(row.get("phrases"), list)
            ),
            "excluded_group_count": len(value.get("excluded_items", [])) if isinstance(value.get("excluded_items"), list) else 0,
            "uncertain_count": len(value.get("uncertain_items", [])) if isinstance(value.get("uncertain_items"), list) else 0,
            "tz_coverage": {
                key: coverage.get(key)
                for key in (
                    "source_item_count", "classified_item_count", "accepted_item_count",
                    "rejected_item_count", "uncertain_item_count", "coverage_complete",
                )
            },
            "concepts": [
                {
                    "id": row.get("id"),
                    "reader_meaning": row.get("reader_meaning"),
                    "decision": row.get("decision"),
                    "phrase_count": len(row.get("phrases", [])) if isinstance(row.get("phrases"), list) else 0,
                }
                for row in concepts
            ],
        })
    elif artifact_type == "content_blueprint" and value is not None:
        blocks = [row for row in value.get("blocks", []) if isinstance(row, dict)]
        digest.update({
            "content_kind": value.get("content_kind"),
            "title": value.get("title"),
            "opening_job": value.get("opening_job"),
            "block_count": len(blocks),
            "blocks": [
                {
                    "id": row.get("id"),
                    "heading_level": row.get("heading_level"),
                    "heading": row.get("heading"),
                    "reader_job": row.get("reader_job"),
                    "expected_scale": row.get("expected_scale"),
                }
                for row in blocks
            ],
            "concept_coverage_count": len(value.get("concept_coverage", [])) if isinstance(value.get("concept_coverage"), list) else 0,
            "volume_plan": value.get("volume_plan"),
        })
    elif artifact_type == "architecture_review" and value is not None:
        review = value.get("h2_pair_review") if isinstance(value.get("h2_pair_review"), dict) else {}
        digest.update({
            "verdict": value.get("verdict"),
            "expected_h2_pairs": review.get("expected_pair_count"),
            "reviewed_h2_pairs": len(review.get("pairs", [])) if isinstance(review.get("pairs"), list) else None,
            "conflicting_pair_count": len(review.get("conflicting_pairs", [])) if isinstance(review.get("conflicting_pairs"), list) else None,
            "accepted_concept_coverage_count": len(value.get("accepted_concept_coverage", [])) if isinstance(value.get("accepted_concept_coverage"), list) else 0,
        })
    elif artifact_type == "evidence_pack" and value is not None:
        discovery = value.get("candidate_discovery") if isinstance(value.get("candidate_discovery"), dict) else {}
        digest.update({
            "source_count": len(value.get("sources", [])) if isinstance(value.get("sources"), list) else 0,
            "claim_count": len(value.get("claims", [])) if isinstance(value.get("claims"), list) else 0,
            "covered_block_count": len(value.get("block_coverage", [])) if isinstance(value.get("block_coverage"), list) else 0,
            "unresolved_need_count": len(value.get("unresolved_needs", [])) if isinstance(value.get("unresolved_needs"), list) else 0,
            "considered_candidate_count": len(discovery.get("considered_candidates", [])) if isinstance(discovery.get("considered_candidates"), list) else 0,
            "included_candidate_count": len(discovery.get("included_candidates", [])) if isinstance(discovery.get("included_candidates"), list) else 0,
            "methodology_present": isinstance(value.get("rating_methodology"), dict),
            "rating_scorecard_count": len(value.get("rating_methodology", {}).get("candidate_scorecards", [])) if isinstance(value.get("rating_methodology"), dict) and isinstance(value.get("rating_methodology", {}).get("candidate_scorecards"), list) else 0,
        })
    elif artifact_type == "project_context" and value is not None:
        selection = value.get("knowledge_selection") if isinstance(value.get("knowledge_selection"), dict) else {}
        digest.update({
            "project_fact_count": len(value.get("project_facts", [])) if isinstance(value.get("project_facts"), list) else 0,
            "product_fact_count": len(value.get("product_facts", [])) if isinstance(value.get("product_facts"), list) else 0,
            "experience_count": len(value.get("experience", [])) if isinstance(value.get("experience"), list) else 0,
            "style_rule_count": len(value.get("style_rules", [])) if isinstance(value.get("style_rules"), list) else 0,
            "author_status": value.get("author_profile", {}).get("status") if isinstance(value.get("author_profile"), dict) else None,
            "knowledge_selected_count": len(selection.get("selected", [])) if isinstance(selection.get("selected"), list) else 0,
        })
    elif artifact_type in {"quality_review", "semantic_audit"} and value is not None:
        semantic = value.get("semantic_coverage") if isinstance(value.get("semantic_coverage"), dict) else {}
        digest.update({
            "verdict": value.get("verdict"),
            "reviewed_content_sha256": value.get("reviewed_content_sha256"),
            "overall_score": value.get("scores", {}).get("overall") if isinstance(value.get("scores"), dict) else None,
            "covered_concepts": semantic.get("covered_concepts_total"),
            "accepted_concepts": semantic.get("accepted_concepts_total"),
            "blocking_semantic_residuals": len(semantic.get("blocking_residuals", [])) if isinstance(semantic.get("blocking_residuals"), list) else 0,
        })
    elif artifact_type in CONTENT_ARTIFACT_TYPES:
        metrics = _text_quality_metrics(path)
        headings = [
            {"level": len(match.group(1)), "text": match.group(2).strip()}
            for match in re.finditer(r"(?m)^(#{1,6})\s+(.+)$", path.read_text(encoding="utf-8"))
        ]
        digest.update({"text_metrics": metrics, "headings": headings})
    return _compact_observation_value(digest)


def command_complete(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    assert_artifact_integrity(state)
    plan = current_plan(state)
    nodes = node_map(plan)
    modules = load_modules()
    if args.node not in nodes:
        raise RuntimeErrorWithCode(f"unknown node: {args.node}")
    node_state = state["nodes"][args.node]
    previous_artifact_ref = node_state.get("artifact_ref")
    if node_state["status"] in TERMINAL_NODE_STATES and node_state.get("artifact_ref"):
        return {"replayed": True, "completed": node_state["artifact_ref"], "checkpoint_status": node_state.get("checkpoint_status")}
    if node_state["status"] != "running" or not node_state.get("attempts"):
        raise RuntimeErrorWithCode(f"node is not running: {args.node}")
    attempt = node_state["attempts"][-1]
    if attempt.get("host") == "claude_code" and attempt.get("host_status") != "completed":
        raise RuntimeErrorWithCode("Claude worker completion has not been observed; recover the bound host ID and mark-spawned --host-status completed before complete")
    module = json.loads(json.dumps(modules[nodes[args.node]["module"]]))
    prepared_invocation = read_json(Path(attempt["expected_output"]).parent / "invocation.json")
    module["produces"] = {k: v for k, v in prepared_invocation["output"].items() if k != "path"}
    output_path = Path(args.artifact).expanduser().resolve() if args.artifact else Path(attempt["expected_output"])
    summary, issues, canonical_json, normalizations = validate_module_output(output_path, module)
    reopen_run(root, state, "Register the observed completed worker result")
    seen_issue_ids = set()
    for issue in issues:
        issue_id = issue.get("id")
        if not isinstance(issue_id, str) or not issue_id:
            continue
        existing = state.get("issues", {}).get(issue_id)
        if issue_id in seen_issue_ids or (existing and existing.get("source_node") != args.node):
            raise RuntimeErrorWithCode(
                f"issue ID collision: {issue_id!r}; use a unique node-prefixed ID in this output and retry complete; "
                "preserve the issue's judgment and all existing artifacts")
        seen_issue_ids.add(issue_id)
    if canonical_json is not None and module["produces"]["artifact_type"] == "quality_review":
        bound = prepared_invocation["input_artifacts"]
        kinds = ("baseline_content",) if state.get("operation") == "audit" else ("html_content", "edited_content", "draft_content", "baseline_content")
        content = next((bound[kind] for kind in kinds if kind in bound), {})
        hashes = reviewed_asset_hashes(canonical_json, content.get("assets", []))
        if isinstance(canonical_json.get("reviewed_asset_sha256s"), dict):
            normalizations.append({"field": "reviewed_asset_sha256s", "raw_shape": "object",
                                   "canonical_shape": "array", "raw": canonical_json["reviewed_asset_sha256s"],
                                   "canonical": hashes, "reason": "Exact declared filename-to-SHA evidence; no new review judgment."})
            canonical_json["reviewed_asset_sha256s"] = hashes
    if canonical_json is not None and module["id"] == "portfolio-reviewer":
        canonical_json["checker_run_id"] = attempt["agent_id"]
        normalizations.append({"field": "checker_run_id", "canonical": attempt["agent_id"], "reason": "Host identity declared by the caller and stored in the invocation binding; not independent host attestation"})
    if canonical_json is not None and module["produces"]["artifact_type"] == "semantic_brief":
        working_model = json.loads(json.dumps(canonical_json, ensure_ascii=False))
        canonical_json.pop("canonical_evidence_ref", None)
        sources = read_json(Path(prepared_invocation["input_artifacts"]["semantic_source_bundle"]["path"])).get("sources", [])
        baseline = prepared_invocation["input_artifacts"].get("baseline_content")
        try:
            canonical_json = compile_brief(canonical_json, read_semantic_atoms(sources),
                Path(baseline["path"]).read_text(encoding="utf-8") if baseline else None)
        except ValueError as exc:
            raise RuntimeErrorWithCode(str(exc)) from exc
        canonical_json, compact_receipts = externalize_semantic_details(
            root,
            state,
            args.node,
            canonical_json,
            working_model,
        )
        normalizations.extend(compact_receipts)

    artifact_index = sum(len(rows) for rows in state.get("artifacts", {}).values()) + 1
    suffix = output_path.suffix or ".txt"
    stored = root / "artifacts" / f"{artifact_index:03d}-{args.node}" / f"result{suffix}"
    stored.parent.mkdir(parents=True, exist_ok=True)
    if canonical_json is not None:
        write_json(stored, canonical_json)
    else:
        shutil.copy2(output_path, stored)
    record = artifact_record(
        module["produces"]["artifact_type"],
        stored,
        producer=args.node,
        summary=summary,
    )
    if record["artifact_type"] in CONTENT_ARTIFACT_TYPES:
        companions = declared_delivery_files(output_path)
        preserve_from = None
        if companions is None and (module["id"] == "editor" or prepared_invocation.get("repair_issue_ids")):
            bound = prepared_invocation["input_artifacts"]
            preserve_from = next((bound[kind] for kind in
                                  ("repair_baseline", "html_content", "edited_content", "draft_content", "baseline_content")
                                  if kind in bound), None)
        # Preserve incomplete candidates; checkpoint and finish retain the readiness boundary.
        record.update(capture_content_assets(output_path, stored, args.node,
                      require_complete=False, companions=companions, preserve_from=preserve_from))
        for asset in record["assets"]:
            add_artifact(state, asset)
    if normalizations:
        record["normalizations"] = normalizations
        state.setdefault("normalization_receipts", []).append({
            "node_id": args.node,
            "module_id": module["id"],
            "source_path": str(output_path),
            "canonical_path": str(stored),
            "changes": normalizations,
            "created_at": utc_now(),
        })
    add_artifact(state, record)
    repair_owner = repair_owner_for_node(plan, args.node, module["id"])
    for issue in issues:
        issue_id = issue.get("id")
        severity = issue.get("severity")
        if not isinstance(issue_id, str) or not issue_id:
            continue
        if severity not in {"critical", "major", "minor", "note"}:
            severity = "major"
        requested_owner = issue.get("repair_owner_node")
        issue_owner = requested_owner if requested_owner in nodes else repair_owner
        state.setdefault("issues", {})[issue_id] = {
            **issue,
            "id": issue_id,
            "severity": severity,
            "status": "open",
            "source_node": args.node,
            "repair_owner_node": issue_owner,
            "quality_metric": issue.get("quality_metric") or quality_metric_for_module(module["id"]),
            "created_at": utc_now(),
        }
        if state.get("operation") == "audit" and record["artifact_type"] in {"quality_review", "semantic_audit"}:
            state["issues"][issue_id]["scope"] = "audited_content"
    for issue_id in args.resolved_issue or []:
        if issue_id in state.get("issues", {}):
            state["issues"][issue_id]["status"] = "resolved"
            state["issues"][issue_id]["resolved_at"] = utc_now()

    completed_at = time.time()
    attempt["status"] = args.status
    attempt["completed_at"] = utc_now()
    execution_started = attempt.get("spawned_epoch", attempt["started_epoch"])
    attempt["duration_seconds"] = round(completed_at - execution_started, 3)
    attempt["duration_scope"] = "host_binding_to_registered_completion"
    if attempt.get("host") == "claude_code":
        # A synchronous Agent returns its ID after it has finished. Its binding
        # time is not its start time; never report registration latency as work.
        attempt["registration_seconds"] = attempt["duration_seconds"]
        attempt["duration_seconds"] = round(completed_at - attempt["started_epoch"], 3)
        attempt["duration_scope"] = "prepare_to_registered_completion_including_wait"
        attempt["host_execution_seconds"] = None
    attempt["artifact_ref"] = record
    matching = next(
        row for row in reversed(state["invocations"])
        if row["node_id"] == args.node and row["attempt"] == attempt["attempt"]
    )
    matching.update(attempt)
    node_state["status"] = args.status
    node_state["checkpoint_status"] = "pending"
    node_state["last_input_signature"] = attempt["input_signature"]
    node_state["artifact_ref"] = record
    invalidated_nodes: list[str] = []
    reused_review_nodes: list[str] = []
    if attempt.get("repair_issue_ids"):
        descendants = descendant_node_ids(plan, args.node)
        if module["id"] == "editor":
            descendants = {
                candidate_id for candidate_id in descendants
                if modules[nodes[candidate_id]["module"]]["produces"]["artifact_type"]
                in {"quality_review", "semantic_audit"}
            }
        for candidate_id in [node["id"] for node in plan["nodes"] if node["id"] in descendants]:
            candidate_state = state["nodes"][candidate_id]
            if candidate_state["status"] not in TERMINAL_NODE_STATES:
                continue
            candidate_module = modules[nodes[candidate_id]["module"]]
            if (
                module["id"] == "content-architect"
                and candidate_module["id"] == "blueprint-reviewer"
                and isinstance(canonical_json, dict)
                and isinstance(previous_artifact_ref, dict)
                and Path(previous_artifact_ref.get("path", "")).is_file()
            ):
                previous_blueprint = read_json(Path(previous_artifact_ref["path"]))
                current_surface = blueprint_review_surface_sha256(canonical_json)
                if blueprint_review_surface_sha256(previous_blueprint) == current_surface:
                    candidate_state.setdefault("reuse_receipts", []).append({
                        "reason": "H2 review surface unchanged after architecture repair",
                        "previous_blueprint_sha256": previous_artifact_ref.get("sha256"),
                        "current_blueprint_sha256": record.get("sha256"),
                        "surface_sha256": current_surface,
                        "created_at": utc_now(),
                    })
                    reused_review_nodes.append(candidate_id)
                    continue
            candidate_state["status"] = "pending"
            candidate_state["checkpoint_status"] = "pending"
            candidate_state["artifact_ref"] = None
            invalidated_nodes.append(candidate_id)
    findings, metrics = _checkpoint_findings(root, state, args.node, module)
    artifact_issue_ids = sorted(
        issue_id for issue_id, issue in state.get("issues", {}).items()
        if issue.get("source_node") == args.node
        and issue.get("status") == "open"
        and issue.get("severity") in {"critical", "major"}
    )
    digest = artifact_digest(record, canonical_json)
    preview = {
        "artifact_sha256": record["sha256"],
        "checker_sha256": checker_fingerprint(),
        "findings": findings,
        "metrics": metrics,
        "artifact_digest": digest,
        "created_at": utc_now(),
    }
    node_state["checkpoint_preview"] = preview
    save_state(root, state)
    return {
        "completed": {
            "node": args.node,
            "status": args.status,
            "artifact_type": record["artifact_type"],
            "artifact_path": record["path"],
            "summary": record["summary"],
        },
        "ready_nodes": ready_nodes(state, plan),
        "checkpoint_required": {
            "node": args.node,
            "command_prefix": (
                f"{python_command(Path(__file__).resolve())} checkpoint --run-root {shell_quote(str(root.resolve()))} "
                f"--node {args.node}"
            ),
            "allowed_decisions": ["accept", "accept_with_limits", "repair", "block"],
            "required_arguments": ["--director-decision", "--reason"],
        },
        "checkpoint_observation": {
            "scanner_status": "findings" if findings or artifact_issue_ids else "clear",
            "findings": [_compact_observation_value(row) for row in findings],
            "artifact_issue_ids": artifact_issue_ids,
            "metrics": metrics,
            "artifact_digest": digest,
            "note": "This is the complete decision view. Open the full artifact only for a cited ambiguity.",
        },
        "normalizations": normalizations,
        "invalidated_nodes": invalidated_nodes,
        "reused_review_nodes": reused_review_nodes,
        "open_issue_ids": sorted(
            issue_id for issue_id, issue in state.get("issues", {}).items()
            if issue.get("status") == "open"
        ),
        "budgets": {
            "used_total_calls": execution_call_count(state.get("invocations", [])),
            "max_total_calls": state["budgets"]["max_total_calls"],
            "used_repairs": repair_call_count(state.get("invocations", [])),
            "max_repairs": state["budgets"]["max_repairs"],
        },
    }


def semantic_evidence_brief(brief: dict[str, Any]) -> dict[str, Any]:
    reference = brief.get("canonical_evidence_ref")
    if not reference:
        return brief
    path = Path(reference["path"])
    if not path.is_file() or sha256_path(path) != reference.get("sha256"):
        raise RuntimeErrorWithCode("Canonical semantic evidence sidecar is missing or changed")
    value = read_json(path).get("compiled_semantic_brief")
    if not isinstance(value, dict):
        raise RuntimeErrorWithCode("Canonical semantic evidence sidecar has no compiled brief")
    return value


def phrases_from_brief(brief: dict[str, Any]) -> list[dict[str, str]]:
    brief = semantic_evidence_brief(brief)
    rows: list[dict[str, str]] = []
    for concept_index, concept in enumerate(brief.get("concepts", []), start=1):
        if not isinstance(concept, dict):
            continue
        decision = str(concept.get("decision", "accept")).strip().casefold()
        rejected = decision.startswith(("reject", "exclud", "drop", "noise", "irrelevant"))
        if rejected:
            continue
        concept_id = str(concept.get("id") or f"concept-{concept_index}")
        for phrase_index, phrase in enumerate(concept.get("phrases", []), start=1):
            if isinstance(phrase, str):
                text = phrase
                item_id = f"{concept_id}-phrase-{phrase_index}"
            elif isinstance(phrase, dict):
                text = str(phrase.get("text") or phrase.get("phrase") or "")
                item_id = str(phrase.get("item_id") or phrase.get("id") or f"{concept_id}-phrase-{phrase_index}")
            else:
                continue
            if text.strip():
                row = {**(phrase if isinstance(phrase, dict) else {}), "item_id": item_id, "concept_id": concept_id, "text": text.strip()}
                obligation = concept.get("lexical_obligation")
                if isinstance(obligation, dict) and obligation.get("exact_match_required") is True:
                    row["exact_match_required"] = True
                rows.append(row)
    return rows


def semantic_scan(text_path: Path, brief_path: Path, lock_path: Path | None = None) -> dict[str, Any]:
    text = text_path.read_text(encoding="utf-8")
    brief = read_json(brief_path)
    surface = extract_surface(text)
    engine = MorphologyEngine("ru")
    rows = []
    for phrase in phrases_from_brief(brief):
        result = surface_match(surface, phrase["text"], engine, phrase.get("zone"))
        row = {**phrase, **result, "lexical_present": result["covered"]}
        target = phrase.get("target_count")
        if target is None and isinstance(phrase.get("baseline_count"), (int, float)) and isinstance(phrase.get("delta"), (int, float)):
            target = max(0, phrase["baseline_count"] + phrase["delta"])
        numeric = phrase.get("numeric_required", target is not None)
        row["numeric_required"] = numeric
        if isinstance(target, (int, float)):
            row.update(target_count=target, deficit=max(0, target-result["count"]),
                       excess=max(0, result["count"]-phrase["max_count"]) if phrase.get("max_count") is not None else 0)
            row["numeric_satisfied"] = row["deficit"] == 0 and row["excess"] == 0
            if numeric:
                row["covered"] = row["numeric_satisfied"]
        rows.append(row)
    locked = read_json(lock_path) if lock_path else None
    lost_locks = []
    if locked:
        for lock in locked.get("locks", []):
            current = surface_match(surface, lock["text"], engine, lock.get("zone"))["count"]
            if current < lock.get("accepted_count", 0):
                lost_locks.append({
                    "item_id": lock["item_id"],
                    "text": lock["text"],
                    "accepted_count": lock.get("accepted_count", 0),
                    "current_count": current,
                })
    return {
        "artifact_type": "lexical_scan",
        "schema_version": 1,
        "summary": f"Deterministically matched {sum(row['covered'] for row in rows)} of {len(rows)} accepted phrases.",
        "text_sha256": sha256_path(text_path),
        "surface_version": 2,
        "surface_sha256": hashlib.sha256(surface["text"].encode("utf-8")).hexdigest(),
        "surface_errors": surface["errors"],
        "semantic_brief_sha256": sha256_path(brief_path),
        "term_locks_sha256": sha256_path(lock_path) if lock_path else None,
        "morphology_backend": engine.backend.name,
        "rows": rows,
        "lost_locks": lost_locks,
        "warnings": ["term_locks_lost"] if lost_locks else [],
        "limitations": ["Lexical presence is evidence; semantic realization still requires AI judgment."],
    }


def punctuation_scan(text_path: Path, mode: str = "strict") -> dict[str, Any]:
    surface = extract_surface(text_path.read_text(encoding="utf-8"))
    prose_surface = {**surface, "units": [row for row in surface["units"] if row["zone"] not in {"T", "DESCRIPTION", "UI"}]}
    text = surface_markdown(prose_surface, include_reference_metadata=False)
    raw_lines = text.splitlines()
    authored_lines: list[tuple[str, bool, bool]] = []
    in_fence = False
    for index, raw in enumerate(raw_lines):
        stripped = raw.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence or not stripped:
            continue
        if re.fullmatch(r"\|?[\s:|-]+\|?", stripped):
            continue
        is_heading = bool(re.match(r"^#{1,6}\s+", stripped))
        clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", stripped)
        clean = re.sub(r"`[^`]*`", "", clean)
        clean = re.sub(r"https?://\S+", "", clean)
        clean = re.sub(r"^#{1,6}\s+", "", clean)
        clean = re.sub(r"^[-*+]\s+", "", clean)
        clean = re.sub(r"^\d+[.)]\s+", "", clean)
        next_nonempty = next((line.strip() for line in raw_lines[index + 1:] if line.strip()), "")
        functional_list_colon = clean.rstrip().endswith(":") and bool(
            re.match(r"^(?:[-*+]|\d+[.)])\s+", next_nonempty)
        )
        authored_lines.append((clean.strip(), functional_list_colon, is_heading))

    units: list[tuple[str, bool, bool]] = []
    for line, functional_list_colon, is_heading in authored_lines:
        segments = [segment.strip() for segment in re.split(r"(?<=[.!?])\s+", line) if segment.strip()]
        for segment_index, segment in enumerate(segments):
            if is_heading or len(re.findall(r"\b[\w-]+\b", segment, flags=re.UNICODE)) >= 3:
                units.append((
                    segment,
                    functional_list_colon and segment_index == len(segments) - 1,
                    is_heading,
                ))

    restricted_units = 0
    restricted_constructions = 0
    malformed_quotes: list[str] = []
    heading_violations: list[dict[str, Any]] = []
    if mode == "strict":
        for row in surface["units"]:
            if row["zone"] != "T": continue
            marks = re.findall(r"—|–|(?<=\s)-(?=\s)|:|;|«|»|“|”|„|\"", row["text"])
            if marks: heading_violations.append({"heading": row["text"], "forbidden_marks": marks,
                                               "repair": "Rewrite the actual Title while preserving its reader promise."})
    examples: list[dict[str, Any]] = []
    for unit, functional_list_colon, is_heading in units:
        forbidden_heading_marks = re.findall(r"—|–|(?<=\s)-(?=\s)|:|;|«|»|“|”|„|\"", unit)
        if mode == "strict" and is_heading and forbidden_heading_marks:
            heading_violations.append({
                "heading": unit,
                "forbidden_marks": forbidden_heading_marks,
                "repair": "Rewrite as a plain natural heading without replacing one forbidden mark with another.",
            })
        dash_count = len(re.findall(r"—|(?<=\s)[–-](?=\s)", unit))
        colon_count = unit.count(":") - (1 if functional_list_colon else 0)
        colon_count = max(0, colon_count)
        quote_pairs = min(unit.count("«"), unit.count("»"))
        quote_pairs += min(unit.count("“"), unit.count("”"))
        quote_pairs += min(unit.count("„"), unit.count("“"))
        quote_pairs += unit.count('"') // 2
        if unit.count("«") != unit.count("»") or unit.count("“") != unit.count("”"):
            malformed_quotes.append(unit)
        if unit.count('"') % 2:
            malformed_quotes.append(unit)
        count = dash_count + colon_count + quote_pairs
        if count:
            restricted_units += 1
            restricted_constructions += count
            if len(examples) < 8:
                examples.append({
                    "text": unit,
                    "dashes": dash_count,
                    "colons": colon_count,
                    "quote_pairs": quote_pairs,
                })

    denominator = len(units)
    unit_ratio = restricted_units / denominator if denominator else 0.0
    construction_ratio = restricted_constructions / denominator if denominator else 0.0
    obvious_overuse = denominator >= 2 and (
        (restricted_units >= 2 and unit_ratio > 0.20)
        or (restricted_constructions >= 2 and construction_ratio > 0.30)
    )
    # Punctuation frequency cannot distinguish required grammar from decoration.
    # The model judges prose; only concrete format/heading observations block.
    style_attention = mode == "strict" and obvious_overuse
    verdict = "repair" if malformed_quotes or heading_violations else "pass"
    return {
        "artifact_type": "language_scan",
        "schema_version": 1,
        "summary": (
            f"Punctuation scan ({mode}) {verdict}: {restricted_units}/{denominator} authored units "
            f"contain {restricted_constructions} restricted constructions."
        ),
        "mode": mode,
        "text_sha256": sha256_path(text_path),
        "verdict": verdict,
        "style_attention": style_attention,
        "style_note": "Frequency is advisory. Judge decorative repetition in context; preserve required grammar, quotations, names and functional lists.",
        "metrics": {
            "eligible_units": denominator,
            "restricted_units": restricted_units,
            "restricted_constructions": restricted_constructions,
            "restricted_unit_ratio": round(unit_ratio, 4),
            "restricted_construction_ratio": round(construction_ratio, 4),
            "maximum_restricted_unit_ratio": 0.20,
            "maximum_restricted_construction_ratio": 0.30,
            "strict_heading_violations": len(heading_violations),
        },
        "heading_violations": heading_violations[:20],
        "malformed_quote_units": malformed_quotes[:8],
        "examples": examples,
        "repair_instruction": (
            "Rebuild the affected sentences while preserving facts and term locks; do not delete or replace glyphs mechanically."
            if verdict == "repair" else None
        ),
    }


def runtime_issue_id(state: dict[str, Any], source: str, local_id: str) -> str:
    """Keep deterministic findings from replacing an unrelated worker's concern."""
    candidate = local_id
    while candidate in state.get("issues", {}) and state["issues"][candidate].get("source_node") != source:
        candidate = f"{source}:{candidate}"
    return candidate


def command_punctuation_scan(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    text_path = Path(args.text).expanduser().resolve()
    mode = state.get("language_policy", {}).get("punctuation_usage", "strict")
    result = punctuation_scan(text_path, mode)
    output = root / "artifacts" / f"{sum(len(rows) for rows in state['artifacts'].values()) + 1:03d}-language-scan.json"
    write_json(output, result)
    record = artifact_record("language_scan", output, producer="runtime:punctuation-scan", summary=result["summary"])
    add_artifact(state, record)
    issue_id = runtime_issue_id(state, "runtime:punctuation-scan", "strict-punctuation-profile")
    if result["verdict"] == "repair":
        state.setdefault("issues", {})[issue_id] = {
            "id": issue_id,
            "severity": "major",
            "status": "open",
            "source_node": "runtime:punctuation-scan",
            "evidence": result["metrics"],
            "repair_scope": "Only the example sentences reported by the strict punctuation scan.",
            "expected_change": result["repair_instruction"],
            "created_at": utc_now(),
        }
    elif state.get("issues", {}).get(issue_id, {}).get("status") == "open":
        state["issues"][issue_id]["status"] = "resolved"
        state["issues"][issue_id]["resolved_at"] = utc_now()
    save_state(root, state)
    return {
        "artifact": record,
        "verdict": result["verdict"],
        "issue_id": issue_id if result["verdict"] == "repair" else None,
        "metrics": result["metrics"],
    }


def command_semantic_scan(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    text_path = Path(args.text).expanduser().resolve()
    brief_path = Path(args.brief).expanduser().resolve()
    lock_path = Path(args.lock_file).expanduser().resolve() if args.lock_file else None
    result = semantic_scan(text_path, brief_path, lock_path)
    output = root / "artifacts" / f"{sum(len(rows) for rows in state['artifacts'].values()) + 1:03d}-lexical-scan.json"
    write_json(output, result)
    record = artifact_record("lexical_scan", output, producer="runtime:semantic-scan", summary=result["summary"])
    add_artifact(state, record)
    save_state(root, state)
    return {"artifact": record, "lost_locks": result["lost_locks"], "summary": result["summary"]}


def persist_term_locks(
    root: Path,
    state: dict[str, Any],
    text_path: Path,
    brief_path: Path,
    producer: str,
    policy: str = "accepted_occurrences",
) -> tuple[dict[str, Any], dict[str, Any]]:
    scan = semantic_scan(text_path, brief_path)
    def lock_count(row: dict[str, Any]) -> int | float:
        observed = min(row["count"], row.get("max_count", row["count"]))
        if policy == "baseline_presence":
            return min(observed, 1)
        if policy == "semantic_requirements":
            if row.get("numeric_required") and isinstance(row.get("target_count"), (int, float)):
                return min(observed, row["target_count"])
            # Meaning-level coverage remains the independent reviewer's job.
            # Only explicitly lexical requirements become automatic locks.
            return min(observed, 1) if row.get("exact_match_required") else 0
        return observed
    locks = [
        {
            "item_id": row["item_id"],
            "concept_id": row["concept_id"],
            "text": row["text"],
            "accepted_count": lock_count(row),
            "observed_baseline_count": row["count"],
            "zone": row.get("zone"),
            "match_method": row["match_method"],
            "primary_evidence": row["primary_evidence"],
        }
        for row in scan["rows"] if row.get("lexical_present", row["covered"]) and row.get("assessment_kind") != "planning" and lock_count(row) > 0
    ]
    value = {
        "artifact_type": "term_locks",
        "schema_version": 1,
        "summary": f"Locked {len(locks)} accepted phrase realizations.",
        "text_sha256": sha256_path(text_path),
        "policy": policy,
        "locks": locks,
    }
    output = root / "artifacts" / f"{sum(len(rows) for rows in state['artifacts'].values()) + 1:03d}-term-locks.json"
    write_json(output, value)
    record = artifact_record("term_locks", output, producer=producer, summary=value["summary"])
    add_artifact(state, record)
    return record, scan


def command_lock_terms(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    record, _ = persist_term_locks(
        root,
        state,
        Path(args.text).expanduser().resolve(),
        Path(args.brief).expanduser().resolve(),
        "runtime:lock-terms",
    )
    save_state(root, state)
    return {"artifact": record, "summary": record["summary"]}


def _strict_heading_violations_from_blueprint(value: dict[str, Any]) -> list[dict[str, Any]]:
    headings: list[tuple[str, str]] = []
    if isinstance(value.get("title"), str):
        headings.append(("title", value["title"]))
    if isinstance(value.get("h1"), str):
        headings.append(("h1", value["h1"]))
    for block in value.get("blocks", []):
        if isinstance(block, dict) and isinstance(block.get("heading"), str):
            headings.append((str(block.get("id") or "block"), block["heading"]))
    violations = []
    for location, heading in headings:
        marks = re.findall(r"—|–|(?<=\s)-(?=\s)|:|;|«|»|“|”|„|\"", heading)
        if marks:
            violations.append({"location": location, "heading": heading, "forbidden_marks": marks})
    return violations


def _text_quality_metrics(path: Path) -> dict[str, Any]:
    surface = extract_surface(path.read_text(encoding="utf-8"))
    # The document title cannot satisfy a requested minimum for the main text.
    # Section headings (H2-H6) remain part of the body; SEO zones stay unchanged.
    text = surface_markdown({**surface, "units": [row for row in surface["units"] if row["zone"] not in {"T", "DESCRIPTION", "UI", "H1"}]}, include_reference_metadata=False)
    without_fences = re.sub(r"```.*?```|~~~.*?~~~", "", text, flags=re.DOTALL)
    words = re.findall(r"\b[\w-]+\b", without_fences, flags=re.UNICODE)
    first_h2 = re.search(r"(?m)^##\s+", without_fences)
    opening = without_fences[:first_h2.start()] if first_h2 else ""
    opening = re.sub(r"(?m)^#\s+.*$", "", opening)
    opening_words = re.findall(r"\b[\w-]+\b", opening, flags=re.UNICODE)
    prose = re.sub(r"(?m)^#{1,6}\s+.*$", "", without_fences)
    sentences = [
        row.strip() for row in re.split(r"(?<=[.!?])\s+", prose)
        if len(re.findall(r"\b[\w-]+\b", row, flags=re.UNICODE)) >= 3
    ]
    lengths = [len(re.findall(r"\b[\w-]+\b", row, flags=re.UNICODE)) for row in sentences]
    rhythm_stddev = statistics.pstdev(lengths) if len(lengths) >= 2 else 0.0
    return {
        "word_count": len(words),
        "opening_word_count": len(opening_words),
        "opening_ratio": round(len(opening_words) / len(words), 4) if words else 0.0,
        "sentence_count": len(lengths),
        "sentence_length_min": min(lengths) if lengths else 0,
        "sentence_length_max": max(lengths) if lengths else 0,
        "sentence_length_stddev": round(rhythm_stddev, 3),
    }


def command_text_check(args: argparse.Namespace) -> dict[str, Any]:
    path = Path(args.text).expanduser().resolve()
    metrics = _text_quality_metrics(path)
    minimum, maximum = _requested_word_range(Path(args.request)) if args.request else (None, None)
    language = punctuation_scan(path, args.punctuation_mode)
    baseline_metrics = _text_quality_metrics(Path(args.baseline)) if args.baseline else None
    return {"text_sha256": sha256_path(path), "body_metrics": metrics,
            "baseline_body_metrics": baseline_metrics,
            "body_word_delta": metrics["word_count"] - baseline_metrics["word_count"] if baseline_metrics else None,
            "requested_words": {"minimum": minimum, "maximum": maximum},
            "shortfall": max(0, minimum - metrics["word_count"]) if minimum is not None else 0,
            "excess": max(0, metrics["word_count"] - maximum) if maximum is not None else 0,
            "heading_violations": language["heading_violations"], "malformed_quote_units": language["malformed_quote_units"],
            "style_attention": language["style_attention"], "style_note": language["style_note"],
            "rule": "Read-only observations; no route mutation or acceptance. Check requested fields and factual quality yourself."}


def _normalize_volume_numbers(text: str) -> str:
    """Preserve quantity meaning while accepting conventional thousands spaces."""
    return re.sub(r"(?<!\d)\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)",
                  lambda match: re.sub(r"[ \u00a0\u202f]", "", match.group()), text)


def _requested_word_range(request_path: Path) -> tuple[int | None, int | None]:
    request = _normalize_volume_numbers(request_path.read_text(encoding="utf-8", errors="replace"))
    word_unit = r"(?:(?:содержательных|полноценных|основных|meaningful|substantive)\s+)?(?:слов|words?)\b"
    match = re.search(rf"(?<!\d)(\d{{2,5}})\s*(?:[-–—]|до|to)\s*(\d{{2,5}})\s*{word_unit}", request, flags=re.IGNORECASE)
    if match:
        return int(match.group(1)), int(match.group(2))
    minimum = re.search(rf"(?:минимум|не менее|не меньше|at least)\s*(\d{{2,5}})\s*{word_unit}", request, flags=re.IGNORECASE)
    maximum = re.search(rf"(?:максимум|не более|не больше|at most)\s*(\d{{2,5}})\s*{word_unit}", request, flags=re.IGNORECASE)
    return (
        int(minimum.group(1)) if minimum else None,
        int(maximum.group(1)) if maximum else None,
    )


def _blueprint_block_word_range(value: dict[str, Any]) -> tuple[int | None, int | None]:
    minimum_total = 0
    maximum_total = 0
    parsed = 0
    for block in value.get("blocks", []):
        if not isinstance(block, dict):
            continue
        scale = _normalize_volume_numbers(str(block.get("expected_scale") or ""))
        words = re.search(r"(?<!\d)(\d{2,5})(?:\s*(?:[-–—]|до|to)\s*(\d{2,5}))?\s*(?:слов|words?)\b", scale, re.IGNORECASE)
        # Prefer an explicit word estimate when a parenthetical character
        # estimate is also supplied. Character-only scales are not words.
        if words:
            numbers = [int(row) for row in words.groups() if row is not None]
        elif re.search(r"\b(?:символ\w*|знак\w*|characters?|chars?)\b", scale, re.IGNORECASE):
            continue
        else:
            numbers = [int(row) for row in re.findall(r"(?<!\d)\d{2,5}(?!\d)", scale)]
        if not numbers:
            continue
        parsed += 1
        minimum_total += numbers[0]
        maximum_total += numbers[1] if len(numbers) > 1 else numbers[0]
    return (minimum_total, maximum_total) if parsed else (None, None)


def advisory_residual_ids(brief: dict[str, Any], scan: dict[str, Any], reviews: list[dict[str, Any]]) -> set[str]:
    """Recognize declared optional variants without waiving a missing concept or count."""
    optional_concepts = set()
    for concept in brief.get("concepts", []):
        if not isinstance(concept, dict) or not concept.get("id") or concept.get("numeric_required"):
            continue
        obligation = concept.get("lexical_obligation")
        if obligation is not None and not isinstance(obligation, dict):
            continue
        obligation = obligation or {}
        mode = obligation.get("mode")
        # Normalize the legacy explicit decision only when no mode contradicts it.
        if mode is None and concept.get("decision") == "accept_illustrative_context":
            mode = "optional_illustrative_examples"
        if mode == "optional_illustrative_examples" and obligation.get("exact_match_required") is not True:
            optional_concepts.add(str(concept.get("id")))
    items = {str(row["item_id"]): row for row in scan.get("rows", [])
             if isinstance(row, dict) and row.get("item_id") and row.get("assessment_kind") != "planning"
             and row.get("numeric_required") is False}
    supported_concepts = {str(row.get("concept_id")) for row in items.values() if row.get("covered") is True}
    for review in reviews:
        item = items.get(str(review.get("item_id")))
        evidence = review.get("evidence")
        if item and review.get("verdict") == "covered_by_meaning" and isinstance(evidence, str) and evidence.strip():
            supported_concepts.add(str(item.get("concept_id")))
    return {
        str(review["item_id"]) for review in reviews
        if review.get("verdict") == "missing" and review.get("blocking") is False
        and str(review.get("item_id")) in items
        and str(items[str(review["item_id"])].get("concept_id")) in optional_concepts & supported_concepts
        and all(isinstance(review.get(key), str) and review[key].strip() for key in ("reason", "evidence"))
    }


def _checkpoint_findings(
    root: Path,
    state: dict[str, Any],
    node_id: str,
    module: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    metrics: dict[str, Any] = {}
    node_state = state["nodes"][node_id]
    artifact = node_state.get("artifact_ref")
    if not artifact:
        return [{
            "id": f"checkpoint-{node_id}-artifact-missing",
            "severity": "critical",
            "evidence": "The node has no persisted artifact.",
            "repair_scope": "Produce and persist the contracted artifact.",
            "acceptance_criterion": "A current artifact_ref exists.",
        }], metrics
    path = Path(artifact["path"])
    module_id = module["id"]
    latest = latest_artifacts(state)
    attempts = node_state.get("attempts", [])
    if attempts:
        invocation_file = Path(attempts[-1]["expected_output"]).parent / "invocation.json"
        if invocation_file.is_file():
            bound = read_json(invocation_file)["input_artifacts"]
            latest = {**bound, artifact["artifact_type"]: artifact}

    def add(
        code: str,
        evidence: Any,
        scope: str,
        criterion: str,
        severity: str = "major",
        repair_owner_node: str | None = None,
    ) -> None:
        finding = {
            "id": f"checkpoint-{node_id}-{code}",
            "severity": severity,
            "evidence": evidence,
            "repair_scope": scope,
            "acceptance_criterion": criterion,
            "quality_metric": quality_metric_for_module(module_id),
        }
        if repair_owner_node:
            finding["repair_owner_node"] = repair_owner_node
        findings.append(finding)

    value: dict[str, Any] | None = None
    if module["produces"]["format"] == "json":
        value = read_json(path)

    if module_id == "portfolio-reviewer" and value is not None:
        candidate = read_json(Path(latest["collection_candidate"]["path"]))
        agent_id = node_state["attempts"][-1]["agent_id"]
        value["checker_run_id"] = agent_id
        try:
            report = verify_collection_review(candidate, value, agent_id)
            metrics["collection_status"] = report["status"]
            if report["status"] != "pass":
                add("collection-review", report.get("blockers", []), "Repair only named members or pair judgments.", "The existing all-pairs series verifier passes.")
            member_quality = value.get("member_quality", {})
            expected_ids = {row["id"] for row in candidate["members"]}
            if set(member_quality) != expected_ids or any(not isinstance(row, dict) or row.get("verdict") != "pass" or not row.get("evidence") for row in member_quality.values()):
                add("collection-member-quality", member_quality, "Review each member's actual quality and requested scope.", "Every member has an evidence-backed quality verdict.")
        except ValueError as exc:
            add("collection-binding", str(exc), "Bind the review to the current complete collection.", "Collection review binding is valid.", "critical")

    elif module_id == "semantic-interpreter" and value is not None:
        concepts = [row for row in value.get("concepts", []) if isinstance(row, dict)]
        concept_ids = [str(row.get("id", "")) for row in concepts]
        if not concepts or any(not row for row in concept_ids) or len(concept_ids) != len(set(concept_ids)):
            add("semantic-concept-ids", concept_ids, "Repair concept IDs only.", "Concept IDs are non-empty and unique.")
        phrase_owners: dict[str, list[str]] = {}
        for concept in concepts:
            for phrase in concept.get("phrases", []):
                phrase_text = phrase if isinstance(phrase, str) else phrase.get("text", "") if isinstance(phrase, dict) else ""
                normalized = re.sub(r"\s+", " ", str(phrase_text).strip().casefold())
                if normalized:
                    phrase_owners.setdefault(normalized, []).append(str(concept.get("id")))
        duplicates = {phrase: owners for phrase, owners in phrase_owners.items() if len(set(owners)) > 1}
        if duplicates:
            minor_limit = max(3, (len(phrase_owners) + 19) // 20)
            add(
                "semantic-duplicates",
                duplicates,
                "Assign only the duplicated phrases to one primary semantic concept.",
                "No normalized phrase belongs to multiple primary concepts.",
                "minor" if len(duplicates) <= minor_limit else "major",
            )
        source_bundle = read_json(Path((latest.get("semantic_source_bundle") or latest["source_bundle"])["path"]))
        seo_tz_sources = [
            source for source in source_bundle.get("sources", [])
            if isinstance(source, dict) and (
                source.get("kind") == "xlsx"
                or re.search(
                    r"(?:^|[\W_])(?:тз|tz)(?:[\W_]|$)|task[-_ ]?report|recommended[-_ ]?phrases|general[-_ ]?report",
                    str(source.get("original_path") or source.get("path") or source.get("url") or ""),
                    flags=re.IGNORECASE,
                )
            )
        ]
        if seo_tz_sources:
            coverage = value.get("tz_coverage")
            if not isinstance(coverage, dict) or coverage.get("coverage_complete") is not True or coverage.get("unclassified_items"):
                add(
                    "tz-classification",
                    coverage,
                    "Classify every supplied TZ item without adding obligations.",
                    "tz_coverage.coverage_complete is true and unclassified_items is empty.",
                )
        metrics["concept_count"] = len(concepts)
        metrics["unique_phrase_count"] = len(phrase_owners)
        metrics["seo_tz_source_count"] = len(seo_tz_sources)
        if (state.get("operation") == "optimize" or state.get("current_plan", {}).get("route_id", "").startswith("optimize")) and "baseline_content" in latest:
            baseline_path = Path(latest["baseline_content"]["path"])
            lock_record = latest.get("term_locks")
            if lock_record is None:
                lock_record, baseline_scan = persist_term_locks(
                    root,
                    state,
                    baseline_path,
                    path,
                    f"checkpoint:{node_id}:baseline",
                    policy="baseline_presence",
                )
            else:
                baseline_scan = semantic_scan(baseline_path, path, Path(lock_record["path"]))
            metrics["baseline_term_locks"] = len(read_json(Path(lock_record["path"])).get("locks", []))
            metrics["baseline_semantic_phrases"] = len(baseline_scan["rows"])

    elif module_id == "content-architect" and value is not None:
        blocks = [row for row in value.get("blocks", []) if isinstance(row, dict)]
        if not isinstance(value.get("h1"), str) or not value["h1"].strip():
            add(
                "architecture-h1",
                value.get("h1"),
                "Add only the explicit H1 field; do not redesign accepted H2 blocks.",
                "The content_blueprint has a non-empty explicit h1 field.",
            )
        block_ids = [str(row.get("id", "")) for row in blocks]
        if not blocks or any(not row for row in block_ids) or len(block_ids) != len(set(block_ids)):
            add("architecture-block-ids", block_ids, "Repair block IDs only.", "Block IDs are non-empty and unique.")
        headings = [re.sub(r"\W+", " ", str(row.get("heading", "")).casefold()).strip() for row in blocks]
        if any(not row for row in headings) or len(headings) != len(set(headings)):
            add("architecture-duplicate-headings", headings, "Rewrite only duplicate headings and reader jobs.", "Every normalized heading is non-empty and unique.")
        if state.get("language_policy", {}).get("punctuation_usage") == "strict":
            violations = _strict_heading_violations_from_blueprint(value)
            if violations:
                add("strict-headings", violations, "Rewrite only the listed headings as plain phrases.", "No strict heading contains a forbidden mark.")
        brief = read_json(Path(latest["semantic_brief"]["path"]))
        accepted_ids = {row["concept_id"] for row in phrases_from_brief(brief)}
        accepted_ids.update(
            str(row.get("id")) for row in brief.get("concepts", [])
            if isinstance(row, dict) and not str(row.get("decision", "accept")).casefold().startswith(("reject", "exclud", "drop", "noise", "irrelevant"))
        )
        covered_ids: set[str] = set()
        for row in value.get("concept_coverage", []):
            if not isinstance(row, dict):
                continue
            primary = row.get("primary_block_ids") or ([row.get("primary_block_id")] if row.get("primary_block_id") else [])
            if primary:
                covered_ids.add(str(row.get("concept_id")))
        missing = sorted(accepted_ids - covered_ids)
        if missing:
            add("architecture-concept-coverage", missing, "Map only the missing accepted concepts to primary blocks.", "Every accepted concept has primary block coverage.")
        metrics["block_count"] = len(blocks)
        metrics["accepted_concepts"] = len(accepted_ids)
        block_min, block_max = _blueprint_block_word_range(value)
        metrics["block_word_range_total"] = {"minimum": block_min, "maximum": block_max}
        volume_plan = value.get("volume_plan")
        requested_min, requested_max = _requested_word_range(Path(latest["user_request"]["path"]))
        if (requested_min is not None or requested_max is not None) and not isinstance(volume_plan, dict):
            add(
                "architecture-volume-plan",
                {"requested_min": requested_min, "requested_max": requested_max, "block_min": block_min, "block_max": block_max},
                "Add only a reconciled volume_plan; do not redesign the blocks.",
                "The block ranges and non-body allowance fit the supplied total word range.",
            )
        elif isinstance(volume_plan, dict) and volume_plan.get("consistent") is False:
            add(
                "architecture-volume-plan",
                volume_plan,
                "Reconcile only block scales and the non-body allowance.",
                "volume_plan.consistent is true and its arithmetic fits the supplied target.",
            )

    elif module_id == "blueprint-reviewer" and value is not None:
        blueprint = read_json(Path(latest["content_blueprint"]["path"]))
        block_ids = blueprint_h2_block_ids(blueprint)
        expected_pairs = len(block_ids) * (len(block_ids) - 1) // 2
        review = value.get("h2_pair_review") if isinstance(value.get("h2_pair_review"), dict) else {}
        pairs = [row for row in review.get("pairs", []) if isinstance(row, dict)]
        canonical_pairs = {
            tuple(sorted((str(row.get("block_a")), str(row.get("block_b")))))
            for row in pairs if row.get("block_a") and row.get("block_b") and row.get("block_a") != row.get("block_b")
        }
        expected_set = {
            tuple(sorted((block_ids[left], block_ids[right])))
            for left in range(len(block_ids)) for right in range(left + 1, len(block_ids))
        }
        if len(pairs) != expected_pairs or canonical_pairs != expected_set:
            add(
                "h2-pair-coverage",
                {"expected": expected_pairs, "received": len(pairs), "missing": sorted(expected_set - canonical_pairs)},
                "Review only missing or duplicate H2 pairs.",
                "Every unordered H2 pair appears exactly once.",
            )
        conflicts = review.get("conflicting_pairs", [])
        artifact_blocking = [
            row for row in value.get("issues", [])
            if isinstance(row, dict) and row.get("severity") in {"critical", "major"}
        ]
        if conflicts and not artifact_blocking:
            add("h2-overlap", conflicts or value.get("verdict"), "Repair only the conflicting blueprint blocks.", "No H2 pair requires merge and verdict passes.")
        metrics["expected_h2_pairs"] = expected_pairs
        metrics["reviewed_h2_pairs"] = len(pairs)

    elif module_id == "researcher" and value is not None:
        block_ids: set[str] = set()
        covered: set[str] = set()
        if "content_blueprint" in latest:
            blueprint = read_json(Path(latest["content_blueprint"]["path"]))
            block_ids = {
                str(row.get("id")) for row in blueprint.get("blocks", [])
                if isinstance(row, dict)
            }
            coverage = [row for row in value.get("block_coverage", []) if isinstance(row, dict)]
            covered = {str(row.get("block_id")) for row in coverage}
            if block_ids - covered:
                add(
                    "research-block-coverage",
                    sorted(block_ids - covered),
                    "Research or explicitly justify no research for the missing blocks.",
                    "Every blueprint block has one block_coverage decision.",
                )
        elif state.get("content_kind") == "rating" or state.get("current_plan", {}).get("route_id", "").startswith("rating"):
            discovery = value.get("candidate_discovery")
            methodology = value.get("rating_methodology")
            missing_rating_fields = []
            if not isinstance(discovery, dict):
                missing_rating_fields.append("candidate_discovery")
            else:
                for field in ("inclusion_criteria", "considered_candidates", "included_candidates"):
                    if not isinstance(discovery.get(field), list) or not discovery.get(field):
                        missing_rating_fields.append(f"candidate_discovery.{field}")
            if not isinstance(methodology, dict):
                missing_rating_fields.append("rating_methodology")
            if missing_rating_fields:
                add(
                    "rating-discovery",
                    missing_rating_fields,
                    "Complete only candidate eligibility, identity, and rating-method evidence.",
                    "Rating discovery has criteria, considered and included candidates, and methodology.",
                )
            if isinstance(methodology, dict):
                criteria = [row for row in methodology.get("criteria", []) if isinstance(row, dict)]
                numeric = any(isinstance(row.get("weight"), (int, float)) for row in criteria)
                if numeric:
                    contract_errors: list[Any] = []
                    criterion_ids: list[str] = []
                    weights: dict[str, float] = {}
                    max_raw: dict[str, float] = {}
                    for row in criteria:
                        criterion_id = str(row.get("id") or "")
                        if not criterion_id:
                            contract_errors.append("criterion.id")
                            continue
                        criterion_ids.append(criterion_id)
                        if not isinstance(row.get("weight"), (int, float)):
                            contract_errors.append(f"{criterion_id}.weight")
                        else:
                            weights[criterion_id] = float(row["weight"])
                        if not isinstance(row.get("max_raw_score"), (int, float)) or float(row.get("max_raw_score", 0)) <= 0:
                            contract_errors.append(f"{criterion_id}.max_raw_score")
                        else:
                            max_raw[criterion_id] = float(row["max_raw_score"])
                        if not isinstance(row.get("scoring_levels"), (list, dict)):
                            contract_errors.append(f"{criterion_id}.scoring_levels")
                    if not isinstance(methodology.get("normalization_formula"), str):
                        contract_errors.append("rating_methodology.normalization_formula")
                    if not isinstance(methodology.get("rounding_rule"), str):
                        contract_errors.append("rating_methodology.rounding_rule")
                    scorecards = methodology.get("candidate_scorecards")
                    if not isinstance(scorecards, list) or not scorecards:
                        contract_errors.append("rating_methodology.candidate_scorecards")
                    else:
                        for card in scorecards:
                            if not isinstance(card, dict) or not card.get("candidate"):
                                contract_errors.append("candidate_scorecards.candidate")
                                continue
                            scores = card.get("criterion_scores")
                            if not isinstance(scores, list):
                                contract_errors.append(f"{card.get('candidate')}.criterion_scores")
                                continue
                            score_by_id = {
                                str(row.get("criterion_id")): row
                                for row in scores if isinstance(row, dict) and row.get("criterion_id")
                            }
                            if set(score_by_id) != set(criterion_ids):
                                contract_errors.append({
                                    "candidate": card.get("candidate"),
                                    "missing_or_extra_criteria": sorted(set(criterion_ids) ^ set(score_by_id)),
                                })
                                continue
                            calculated_total = 0.0
                            arithmetic_ok = True
                            unranked_unknown = (
                                card.get("ranked_in_primary_scenario") is False
                                and card.get("total_score") is None
                                and isinstance(card.get("exclusion_from_ranking_reason"), str)
                                and bool(card["exclusion_from_ranking_reason"].strip())
                            )
                            has_unknown = False
                            for criterion_id in criterion_ids:
                                row = score_by_id[criterion_id]
                                raw_score = row.get("raw_score")
                                weighted_score = row.get("weighted_score")
                                if unranked_unknown and raw_score is None and weighted_score is None:
                                    has_unknown = True
                                    continue
                                if not isinstance(raw_score, (int, float)) or not isinstance(weighted_score, (int, float)):
                                    arithmetic_ok = False
                                    contract_errors.append(f"{card.get('candidate')}.{criterion_id}.numeric_scores")
                                    continue
                                if criterion_id in weights and criterion_id in max_raw:
                                    expected = float(raw_score) / max_raw[criterion_id] * weights[criterion_id]
                                    if abs(float(weighted_score) - expected) > 0.11:
                                        arithmetic_ok = False
                                        contract_errors.append({
                                            "candidate": card.get("candidate"),
                                            "criterion": criterion_id,
                                            "expected_weighted": round(expected, 3),
                                            "reported_weighted": weighted_score,
                                        })
                                calculated_total += float(weighted_score)
                            total = card.get("total_score")
                            if arithmetic_ok and not (unranked_unknown and has_unknown) and (
                                not isinstance(total, (int, float))
                                or abs(float(total) - calculated_total) > 0.11
                            ):
                                contract_errors.append({
                                    "candidate": card.get("candidate"),
                                    "expected_total": round(calculated_total, 3),
                                    "reported_total": total,
                                })
                    if contract_errors:
                        add(
                            "rating-scoring-contract",
                            contract_errors,
                            "Complete only the structured scoring scales, candidate scorecards, and arithmetic.",
                            "Every published numeric score is reproducible from structured raw levels, weights, normalization, and rounding.",
                        )
                    metrics["rating_criterion_count"] = len(criteria)
                    metrics["rating_scorecard_count"] = len(scorecards) if isinstance(scorecards, list) else 0
        source_rows = [row for row in value.get("sources", []) if isinstance(row, dict)]
        source_ids = {str(row.get("id")) for row in source_rows if row.get("id")}
        project_paths = project_reference_paths(latest)
        project_ids = {str(row['id']) for row in value.get('project_evidence', [])
                       if isinstance(row, dict) and row.get('id') and valid_project_reference(row.get('source_ref'), project_paths)}
        urls = [str(row.get("url")) for row in source_rows if row.get("url")]
        if len(urls) != len(set(urls)):
            add("research-source-duplicates", urls, "Deduplicate source records only.", "Source URLs are unique.")
        unsupported_claims: list[dict[str, Any]] = []
        supported_claim_count = 0
        methodological_claim_count = 0
        for claim in value.get("claims", []):
            if not isinstance(claim, dict):
                unsupported_claims.append({"reason": "claim is not an object"})
                continue
            refs = research_claim_refs(claim)
            excerpt = claim.get("evidence_excerpt")
            valid_refs = (
                isinstance(refs, list)
                and bool(refs)
                and all(isinstance(ref, str) and (ref in source_ids or ref in project_ids or valid_project_reference(ref, project_paths)) for ref in refs)
                and all(isinstance(ref, str) and ref in project_ids for ref in claim.get("project_evidence_ids", []))
            )
            valid_excerpt = isinstance(excerpt, str) and len(excerpt.strip()) >= 20
            methodological = (claim.get("claim_type") in {"operational_definition", "operational_formula"}
                              and isinstance(refs, list) and not refs and valid_excerpt
                              and isinstance(claim.get("uncertainty"), str) and bool(claim["uncertainty"].strip()))
            if valid_refs and valid_excerpt:
                supported_claim_count += 1
            elif methodological:
                methodological_claim_count += 1
            else:
                unsupported_claims.append({
                    "claim_id": claim.get("id"),
                    "invalid_source_refs": refs if not valid_refs else [],
                    "missing_source_refs": not isinstance(refs, list) or not refs,
                    "missing_evidence_excerpt": not valid_excerpt,
                })
        if unsupported_claims:
            add(
                "research-claim-evidence",
                unsupported_claims,
                "For a missing binding with evidence already present, use repair-evidence-bindings on these claim IDs and the current SHA; preserve all research statements and excerpts. Otherwise repair only the actual evidence gap. An operational definition/formula needs explicit rationale and boundaries, not an invented citation.",
                "External factual claims have valid source refs; proposed operational definitions/formulas have explicit type, rationale and uncertainty.",
            )
        metrics["block_count"] = len(block_ids)
        metrics["covered_blocks"] = len(covered & block_ids)
        metrics["source_count"] = len(urls)
        metrics["supported_claim_count"] = supported_claim_count
        metrics["methodological_claim_count"] = methodological_claim_count

    elif module_id in {"writer", "editor"}:
        dependency_gaps = {key: artifact.get("asset_dependencies", {}).get(key, [])
                           for key in ("missing_local_paths", "unread_stylesheets")}
        if any(dependency_gaps.values()):
            add("native-dependencies", dependency_gaps,
                "Restore available bound local assets; otherwise preserve the candidate with an explicit missing-input or best-effort outcome. Do not invent replacements or hide references.",
                "Every declared local dependency is present and every local stylesheet is readable before claiming readiness.")
        surface = extract_surface(path.read_text(encoding="utf-8"))
        if surface["errors"]:
            add("publication-surface", surface["errors"], "Repair the actual deliverable format.", "The final publication surface is parseable.", "critical")
        baseline = latest.get("baseline_content")
        if baseline and extract_surface(Path(baseline["path"]).read_text(encoding="utf-8"))["format"] == "html":
            if surface["format"] != "html":
                add("html-format-loss", str(path), "Preserve the supplied HTML document and apply only bounded edits.", "The output remains working HTML.", "critical")
            previous = extract_surface(Path(baseline["path"]).read_text(encoding="utf-8"))["structure"]
            missing_structure = {key: [item for item in previous[key] if item not in surface["structure"].get(key, [])]
                                 for key in ("hrefs", "images", "ids")}
            for key in ("forms", "tables"):
                if previous[key] > surface["structure"].get(key, 0): missing_structure[key] = previous[key] - surface["structure"].get(key, 0)
            if any(missing_structure.values()):
                add("html-structure-change", missing_structure, "Verify each removal against the requested change scope; restore unintended losses.", "Removed HTML structures are explicitly requested or restored.")
        language = punctuation_scan(path, state.get("language_policy", {}).get("punctuation_usage", "strict"))
        language_path = root / "artifacts" / f"{sum(len(rows) for rows in state['artifacts'].values()) + 1:03d}-language-scan.json"
        write_json(language_path, language)
        add_artifact(state, artifact_record("language_scan", language_path, producer=f"checkpoint:{node_id}", summary=language["summary"]))
        metrics.update(_text_quality_metrics(path))
        metrics["punctuation"] = language["metrics"]
        punctuation_requires_repair = (
            language["verdict"] != "pass"
            if module_id == "editor"
            else bool(language.get("heading_violations"))
        )
        if punctuation_requires_repair:
            add(
                "strict-punctuation",
                {"metrics": language["metrics"], "headings": language.get("heading_violations"), "examples": language.get("examples")},
                "Rebuild only the listed headings and sentences while preserving facts and semantic terms.",
                "The current text passes punctuation-scan in the selected mode.",
            )
        minimum, maximum = _requested_word_range(Path(latest["user_request"]["path"]))
        if minimum is not None and metrics["word_count"] < minimum:
            shortfall = minimum - metrics["word_count"]
            tolerance = max(10, math.ceil(minimum * 0.01))
            add(
                "word-count-min",
                {"actual": metrics["word_count"], "minimum": minimum, "shortfall": shortfall},
                "Expand only underdeveloped blueprint blocks.",
                f"Word count is at least {minimum}.",
                "minor" if shortfall <= tolerance else "major",
            )
        if maximum is not None and metrics["word_count"] > maximum:
            excess = metrics["word_count"] - maximum
            tolerance = max(10, math.ceil(maximum * 0.01))
            add(
                "word-count-max",
                {"actual": metrics["word_count"], "maximum": maximum, "excess": excess},
                "Tighten only repetitive or low-value passages.",
                f"Word count is at most {maximum}.",
                "minor" if excess <= tolerance else "major",
            )
        if module_id == "editor" and metrics["word_count"] >= 400 and (
            metrics["opening_word_count"] > 160 or metrics["opening_ratio"] > 0.20
        ):
            add(
                "long-opening",
                {"words": metrics["opening_word_count"], "ratio": metrics["opening_ratio"]},
                "Assess whether the opening earns its length for this audience and task; shorten only demonstrated repetition.",
                "Director or reviewer judges opening usefulness in context. The 160-word/20% heuristic is advisory, not a required publication limit.",
                "note",
            )
        if module_id == "editor" and metrics["sentence_count"] >= 8 and metrics["sentence_length_stddev"] < 3.0:
            add(
                "monotone-rhythm",
                metrics,
                "Vary sentence and paragraph construction without changing facts or term locks.",
                "Editor or reviewer judges rhythm in context; dispersion is advisory evidence.",
                "note",
            )
        if module_id == "editor" and ("semantic_brief" in latest or "term_locks" in latest):
            if "semantic_brief" in latest:
                brief_path = Path(latest["semantic_brief"]["path"])
            else:
                brief_path = root / "work" / "lock-only-brief.json"
                write_json(brief_path, {"concepts": [], "summary": "No new SEO interpretation; validate the supplied locks only."})
            lock_record = latest.get("term_locks")
            if lock_record is None:
                lock_record, _ = persist_term_locks(
                    root,
                    state,
                    path,
                    brief_path,
                    f"checkpoint:{node_id}",
                    policy="semantic_requirements",
                )
            lexical = semantic_scan(path, brief_path, Path(lock_record["path"]))
            lexical_path = root / "artifacts" / f"{sum(len(rows) for rows in state['artifacts'].values()) + 1:03d}-lexical-scan.json"
            write_json(lexical_path, lexical)
            add_artifact(state, artifact_record("lexical_scan", lexical_path, producer=f"checkpoint:{node_id}", summary=lexical["summary"]))
            metrics["semantic_phrases"] = len(lexical["rows"])
            metrics["deterministically_covered_phrases"] = sum(row["covered"] for row in lexical["rows"])
            if lexical["lost_locks"]:
                add("lost-term-locks", lexical["lost_locks"], "Restore only the lost protected terms in their accepted contexts.", "No accepted term lock is lost.")
            deficits = [row for row in lexical["rows"] if row.get("numeric_required") and row.get("numeric_satisfied") is False]
            if deficits:
                add("numeric-seo", deficits, "Apply the accepted numeric deltas in their declared zones.", "Required numeric deficits and excesses are zero.")

    elif module_id == "publication-reviewer" and value is not None:
        content = latest.get("html_content") or latest.get("edited_content") or latest.get("draft_content")
        if state.get("operation") == "audit": content = latest.get("baseline_content")
        if not content or value.get("reviewed_content_sha256") != content["sha256"]:
            add("stale-final-review", value.get("reviewed_content_sha256"), "Review the current final candidate once.", "Review hash equals the final content hash.", "critical")
        required_assets = {row["sha256"] for row in (content or {}).get("assets", [])}
        asset_format_error = None
        try:
            reviewed_assets = set(reviewed_asset_hashes(value, (content or {}).get("assets", [])))
        except RuntimeErrorWithCode as exc:
            reviewed_assets = set()
            asset_format_error = str(exc)
        if asset_format_error or not required_assets <= reviewed_assets:
            add("unreviewed-assets", asset_format_error or sorted(required_assets - reviewed_assets),
                "Inspect the declared assets and record their exact hashes in the existing review output.",
                "Review covers all current native assets.", repair_owner_node=node_id)
        blocking = [
            row for row in value.get("issues", [])
            if isinstance(row, dict) and row.get("severity") in {"critical", "major"}
        ]
        if state.get("operation") == "audit":
            incomplete_findings = [row.get("id") for row in blocking if
                not any(row.get(key) for key in ("evidence_excerpt", "evidence", "finding")) or
                not any(row.get(key) for key in ("repair_scope", "recommendation", "recommendations", "proposed_change"))]
            if incomplete_findings:
                add("incomplete-audit-findings", incomplete_findings,
                    "Add the concrete evidence and bounded recommendation to the existing audit findings.",
                    "Major findings include evidence and a recommendation; no article rewrite is required.", repair_owner_node=node_id)
        if value.get("verdict") not in {"pass", "pass_with_warnings"} and not blocking:
            add("final-review-verdict", blocking or value.get("verdict"), "Repair only bounded critical or major findings.", "Final verdict passes with no critical or major issues.")
        lexical = read_json(Path(latest["lexical_scan"]["path"])) if "lexical_scan" in latest else {"rows": []}
        numeric_deficits = [row for row in lexical.get("rows", []) if isinstance(row, dict)
                            and row.get("numeric_required") is True and row.get("numeric_satisfied") is False]
        if numeric_deficits and state.get("operation") != "audit":
            add("numeric-seo", numeric_deficits, "Apply the accepted numeric quantities in their declared zones.",
                "Required numeric deficits and excesses are zero.")
        residual_rows = [
            row for row in lexical.get("rows", [])
            if isinstance(row, dict) and not row.get("covered") and row.get("item_id") and row.get("assessment_kind") != "planning"
        ]
        expected_residual_ids = {str(row["item_id"]) for row in residual_rows}
        semantic = value.get("semantic_coverage") if isinstance(value.get("semantic_coverage"), dict) else {}
        submitted_reviews = [
            row for row in semantic.get("residual_reviews", [])
            if isinstance(row, dict)
        ]
        reviews, group_errors = expand_residual_reviews(submitted_reviews, lexical)
        reviewed_ids = [str(row.get("item_id")) for row in reviews if row.get("item_id")]
        invalid_verdicts = [
            {"item_id": row.get("item_id"), "verdict": row.get("verdict")}
            for row in reviews
            if row.get("verdict") not in {"covered_by_meaning", "missing"}
        ]
        missing_review_ids = sorted(expected_residual_ids - set(reviewed_ids))
        extra_review_ids = sorted(set(reviewed_ids) - expected_residual_ids)
        duplicate_review_ids = sorted({item_id for item_id in reviewed_ids if reviewed_ids.count(item_id) > 1})
        if missing_review_ids or extra_review_ids or duplicate_review_ids or invalid_verdicts or group_errors:
            add(
                "semantic-residual-review-contract",
                {
                    "expected": len(expected_residual_ids),
                    "received": len(reviews),
                    "missing": missing_review_ids,
                    "extra": extra_review_ids,
                    "duplicates": duplicate_review_ids,
                    "invalid_verdicts": invalid_verdicts,
                    "group_errors": group_errors,
                },
                "Review the unmatched meanings using exact group IDs with shared evidence, or exact item IDs for exceptions.",
                "Every machine-unmatched accepted phrase has exactly one covered_by_meaning or missing decision.",
                repair_owner_node=node_id,
            )
        brief = read_json(Path(latest["semantic_brief"]["path"])) if "semantic_brief" in latest else {}
        advisory_ids = advisory_residual_ids(brief, lexical, reviews)
        advisory_content = [row for row in reviews if str(row.get("item_id")) in advisory_ids]
        missing_content = [row for row in reviews if row.get("verdict") == "missing"
                           and str(row.get("item_id")) not in advisory_ids]
        if missing_content and state.get("operation") != "audit":
            add(
                "semantic-residual-missing",
                missing_content,
                "Add only the genuinely missing meanings in their assigned blocks without removing term locks.",
                "No accepted unmatched phrase remains semantically missing.",
            )
        if advisory_content and state.get("operation") != "audit":
            add("semantic-residual-advisory", advisory_content,
                "Keep these explicitly optional missing variants visible in the coverage report; no insertion is required solely to exhaust examples.",
                "The accepted concept is supported, every omitted variant remains missing, and no mandatory count or meaning is waived.", "minor")
        metrics["advisory_semantic_residual_count"] = len(advisory_content)
        metrics["blocking_semantic_residual_count"] = len(missing_content)
        metrics["machine_matched_phrases"] = sum(
            bool(row.get("covered")) for row in lexical.get("rows", []) if isinstance(row, dict)
        )
        metrics["semantic_residual_count"] = len(expected_residual_ids)
        metrics["reviewed_semantic_residual_count"] = len(reviews)
        metrics["semantic_judgment_count"] = len(submitted_reviews)
        metrics["review_verdict"] = value.get("verdict")

    return findings, metrics


def command_checkpoint(args: argparse.Namespace) -> dict[str, Any]:
    started = time.time()
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    assert_artifact_integrity(state)
    plan = current_plan(state)
    nodes = node_map(plan)
    modules = load_modules()
    if args.node not in nodes:
        raise RuntimeErrorWithCode(f"unknown node: {args.node}")
    node_state = state["nodes"][args.node]
    if node_state["status"] not in {"pass", "pass_with_warnings"}:
        raise RuntimeErrorWithCode(f"node must have a completed artifact before checkpoint: {args.node}")
    module = modules[nodes[args.node]["module"]]
    artifact_ref = node_state.get("artifact_ref") or {}
    preview = node_state.get("checkpoint_preview")
    preview_reused = bool(
        isinstance(preview, dict)
        and preview.get("artifact_sha256") == artifact_ref.get("sha256")
        and preview.get("checker_sha256") == checker_fingerprint()
        and isinstance(preview.get("findings"), list)
        and isinstance(preview.get("metrics"), dict)
    )
    if preview_reused:
        findings = preview["findings"]
        metrics = preview["metrics"]
    else:
        findings, metrics = _checkpoint_findings(root, state, args.node, module)
        preview = {
            "artifact_sha256": artifact_ref.get("sha256"),
            "checker_sha256": checker_fingerprint(),
            "findings": findings,
            "metrics": metrics,
            "artifact_digest": artifact_digest(artifact_ref) if artifact_ref else None,
            "created_at": utc_now(),
        }
        node_state["checkpoint_preview"] = preview
    decision = args.director_decision
    if not decision:
        legacy = getattr(args, "director_verdict", None)
        decision = {
            "pass": "accept",
            "pass_with_warnings": "accept_with_limits",
            "repair": "repair",
            "blocked": "block",
        }.get(legacy)
    if not decision:
        raise RuntimeErrorWithCode("checkpoint requires --director-decision")
    selected_repair_owner = getattr(args, "repair_owner", None)
    if selected_repair_owner:
        if decision != "repair":
            raise RuntimeErrorWithCode("--repair-owner requires a repair decision")
        eligible_owners = ancestor_node_ids(plan, args.node) | {args.node}
        if selected_repair_owner not in eligible_owners:
            raise RuntimeErrorWithCode("repair owner must be this node or one of its dependencies")

    artifact_issue_ids = {
        issue_id for issue_id, issue in state.get("issues", {}).items()
        if issue.get("source_node") == args.node
        and issue.get("status") == "open"
        and issue.get("severity") in {"critical", "major", "minor", "note"}
        and not (state.get("operation") == "audit" and issue.get("scope") == "audited_content")
    }
    if decision == "repair" and not findings and not artifact_issue_ids:
        findings.append({
            "id": f"director-{args.node}-attempt-{len(node_state.get('attempts', [])):02d}",
            "severity": getattr(args, "repair_severity", None) or "minor",
            "evidence": args.reason,
            "repair_scope": "The smallest text or artifact scope identified by the director.",
            "acceptance_criterion": "The director checklist concern is absent in the next current artifact.",
            "quality_metric": quality_metric_for_module(module["id"]),
        })
    source_node = f"checkpoint:{args.node}"
    findings = [{**row, "id": runtime_issue_id(state, source_node, row["id"])} for row in findings]
    finding_ids = {row["id"] for row in findings}
    observed_issue_ids = finding_ids | artifact_issue_ids
    source_node = f"checkpoint:{args.node}"
    for issue_id, issue in state.get("issues", {}).items():
        if issue.get("source_node") == source_node and issue.get("status") == "open" and issue_id not in finding_ids:
            issue["status"] = "resolved"
            issue["resolved_at"] = utc_now()
    for finding in findings:
        state.setdefault("issues", {})[finding["id"]] = {
            **finding,
            "status": "open",
            "source_node": source_node,
            "repair_owner_node": finding.get("repair_owner_node")
            or repair_owner_for_node(plan, args.node, module["id"]),
            "created_at": utc_now(),
        }
    for issue_id in sorted(observed_issue_ids):
        issue = state["issues"][issue_id]
        if selected_repair_owner and issue.get("repair_owner_node") != selected_repair_owner:
            issue.setdefault("repair_owner_decisions", []).append({
                "previous": issue.get("repair_owner_node"),
                "selected": selected_repair_owner,
                "reason": args.reason,
                "created_at": utc_now(),
            })
            issue["repair_owner_node"] = selected_repair_owner
        previous_authorization = issue.get("repair_authorization")
        if isinstance(previous_authorization, dict) and previous_authorization.get("status") == "active":
            previous_authorization["status"] = "superseded"
            previous_authorization["superseded_at"] = utc_now()
        if decision == "repair":
            issue["repair_authorization"] = {
                "status": "active",
                "owner_node": str(issue.get("repair_owner_node") or args.node),
                "checkpoint_node": args.node,
                "reason": args.reason,
                "authorized_at": utc_now(),
            }
    checkpoint_status = {
        "accept": "accepted",
        "accept_with_limits": "accepted_with_limits",
        "repair": "repair_requested",
        "block": "blocked",
    }[decision]
    node_state["checkpoint_status"] = checkpoint_status
    record = {
        "node": args.node,
        "module": module["id"],
        "scanner_status": "findings" if observed_issue_ids else "clear",
        "checkpoint_status": checkpoint_status,
        "director_decision": decision,
        "director_verdict": decision,
        "director_reason": args.reason,
        "finding_ids": sorted(finding_ids),
        "artifact_issue_ids": sorted(artifact_issue_ids),
        "metrics": metrics,
        "preview_reused": preview_reused,
        "duration_seconds": round(time.time() - started, 3),
        "created_at": utc_now(),
    }
    if selected_repair_owner:
        record["selected_repair_owner"] = selected_repair_owner
    state.setdefault("checkpoints", []).append(record)
    save_state(root, state)
    result = {
        "checkpoint": record,
        "ready_nodes": ready_nodes(state, plan),
        "repair_options": [],
    }
    if observed_issue_ids and decision == "repair":
        grouped: dict[str, list[str]] = {}
        for issue_id in sorted(observed_issue_ids):
            issue = state["issues"][issue_id]
            owner = str(issue.get("repair_owner_node") or args.node)
            grouped.setdefault(owner, []).append(issue_id)
        result["repair_options"] = [
            {
                "owner_node": owner,
                "issue_ids": issue_ids,
                "quality_metrics": sorted({
                    str(state["issues"][issue_id].get("quality_metric") or "task_and_intent")
                    for issue_id in issue_ids
                }),
                "change_scopes": [state["issues"][issue_id].get("repair_scope") for issue_id in issue_ids],
                "note": "Optional director choice. Do not repeat unless expected quality gain justifies the call.",
            }
            for owner, issue_ids in grouped.items()
        ]
    packet = finalization_packet(root, state, plan)
    if packet:
        result["finalization"] = packet
    if getattr(args, "finish", None):
        if not scoped_completion(state):
            raise RuntimeErrorWithCode("checkpoint --finish is for scoped operations; publication requires its scorecard and independent review")
        if decision not in {"accept", "accept_with_limits"} or not plan_is_finalizable(state, plan):
            raise RuntimeErrorWithCode("checkpoint --finish requires accepted completed scope")
        result["finished"] = command_finish(argparse.Namespace(run_root=str(root), decision=args.finish,
                              final_artifact_type=recommended_final_artifact_type(state, plan), scorecard=None))
    if getattr(args, "prepare_next", False) and decision in {"accept", "accept_with_limits"}:
        ready = ready_nodes(state, plan)
        if len(ready) == 1:
            result["next_invocation"] = command_prepare(argparse.Namespace(run_root=str(root), node=ready[0], repair_issue=[], host=getattr(args, 'host', 'codex')))
    return result


def command_issue_decision(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    assert_artifact_integrity(state)
    issue = state.get("issues", {}).get(args.issue)
    if not issue:
        raise RuntimeErrorWithCode(f"unknown issue: {args.issue}")
    previous = {"status": issue.get("status"), "severity": issue.get("severity")}
    authorization = issue.get("repair_authorization")
    if isinstance(authorization, dict) and authorization.get("status") == "active":
        authorization["status"] = "cancelled"
        authorization["cancelled_at"] = utc_now()
    if args.decision == "resolve":
        issue["status"] = "resolved"
        issue["resolved_at"] = utc_now()
    elif args.decision == "downgrade_minor":
        issue["severity"] = "minor"
        issue["status"] = "open"
    elif args.decision == "downgrade_note":
        issue["severity"] = "note"
        issue["status"] = "open"
    elif args.decision == "retain":
        issue["status"] = "open"
    disposition = {
        "issue_id": args.issue,
        "decision": args.decision,
        "reason": args.reason,
        "previous": previous,
        "current": {"status": issue.get("status"), "severity": issue.get("severity")},
        "created_at": utc_now(),
    }
    state.setdefault("issue_decisions", []).append(disposition)
    issue.setdefault("director_dispositions", []).append(disposition)
    save_state(root, state)
    return {"issue": issue, "decision": disposition}


def validate_scorecard(
    path: Path,
    decision: str,
    final_artifact_type: str | None = None,
    operation: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    value = read_json(path)
    if value.get("artifact_type") != "quality_scorecard" or value.get("schema_version") != 1:
        raise RuntimeErrorWithCode("scorecard must be a quality_scorecard schema_version 1 object")
    summary = value.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise RuntimeErrorWithCode("scorecard summary is required")
    if value.get("template") is True or summary.startswith("REPLACE WITH"):
        raise RuntimeErrorWithCode("scorecard template must be completed with current evidence")
    raw_criteria = value.get("criteria")
    normalizations: list[dict[str, Any]] = []
    if isinstance(raw_criteria, dict):
        raw_criteria = [
            {"id": criterion_id, **(row if isinstance(row, dict) else {})}
            for criterion_id, row in raw_criteria.items()
        ]
        value["criteria"] = raw_criteria
        normalizations.append({
            "field": "criteria",
            "raw_shape": "object",
            "canonical_shape": "array",
        })
    if not isinstance(raw_criteria, list):
        raise RuntimeErrorWithCode("scorecard criteria must be an array or object map")
    criteria_by_id: dict[str, dict[str, Any]] = {}
    for row in raw_criteria:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            raise RuntimeErrorWithCode("every scorecard criterion needs a string id")
        criterion_id = row["id"]
        if criterion_id in criteria_by_id:
            raise RuntimeErrorWithCode(f"duplicate scorecard criterion: {criterion_id}")
        if (
            final_artifact_type
            and final_artifact_type not in CONTENT_ARTIFACT_TYPES
            and criterion_id in PROSE_ONLY_SCORE_CRITERIA
            and row.get("applicable") is not False
        ):
            row["applicable"] = False
            row["reason"] = "The requested final deliverable is structural, not publishable prose."
            normalizations.append({
                "field": f"criteria.{criterion_id}.applicable",
                "raw": True,
                "canonical": False,
                "reason": "non-prose final artifact",
            })
        applicable = row.get("applicable") is not False
        row["applicable"] = applicable
        if (not applicable and decision in {"publication_ready", "publication_ready_with_limits"}
                and final_artifact_type in CONTENT_ARTIFACT_TYPES
                and criterion_id in {"task_and_intent", "writing_quality", "format_and_completeness", "publication_readiness"}):
            raise RuntimeErrorWithCode(f"Publication acceptance must assess {criterion_id}; an earlier partial-operation N/A cannot certify prose")
        if applicable:
            score = row.get("score")
            target = row.get("target", 100)
            if not isinstance(score, (int, float)) or not 0 <= score <= 100:
                raise RuntimeErrorWithCode(f"criterion {criterion_id} needs score 0..100")
            if not isinstance(target, (int, float)) or not 0 <= target <= 100:
                raise RuntimeErrorWithCode(f"criterion {criterion_id} needs target 0..100")
            rounded = int(round(float(score) / 5.0) * 5)
            if rounded != score:
                normalizations.append({
                    "field": f"criteria.{criterion_id}.score",
                    "raw": score,
                    "canonical": rounded,
                })
                row["score"] = rounded
            row["target"] = int(round(float(target) / 5.0) * 5)
            evidence = row.get("evidence")
            if not isinstance(evidence, list) or not evidence or not all(
                isinstance(item, str) and item.strip() for item in evidence
            ):
                raise RuntimeErrorWithCode(f"criterion {criterion_id} needs evidence")
            status = row.get("status")
            if status not in {"achieved", "partial", "not_achieved"}:
                raise RuntimeErrorWithCode(
                    f"criterion {criterion_id} has invalid status {status!r}; "
                    "allowed applicable statuses are: achieved, partial, not_achieved"
                )
            target_met = row["score"] >= row["target"]
            if (status == "achieved") != target_met:
                raise RuntimeErrorWithCode(
                    f"criterion {criterion_id} status contradicts score and target"
                )
        else:
            row["score"] = None
            row["target"] = None
            row["status"] = "not_applicable"
            if not row.get("reason") and not row.get("remaining"):
                raise RuntimeErrorWithCode(f"criterion {criterion_id} needs an N/A reason")
        criteria_by_id[criterion_id] = row
    missing = sorted(REQUIRED_SCORE_CRITERIA - set(criteria_by_id))
    if operation == "edit" and decision in {"requested_deliverable_ready", "requested_deliverable_ready_with_limits"}:
        for criterion_id in list(missing):
            if criterion_id in LOCAL_EDIT_SCORE_CRITERIA:
                continue
            row = {"id": criterion_id, "applicable": False, "score": None, "target": None,
                   "status": "not_applicable", "reason": "Outside the requested local edit; publication quality was not reassessed."}
            raw_criteria.append(row); criteria_by_id[criterion_id] = row; missing.remove(criterion_id)
            normalizations.append({"field": f"criteria.{criterion_id}", "canonical": "not_applicable", "reason": "local edit scope"})
        if any(criteria_by_id.get(key, {}).get("applicable") is False for key in LOCAL_EDIT_SCORE_CRITERIA):
            raise RuntimeErrorWithCode("Local edit acceptance must assess the requested change, preservation and delivery")
    if missing:
        raise RuntimeErrorWithCode(f"scorecard misses required criteria: {missing}")
    if value.get("delivery_status") != decision:
        raise RuntimeErrorWithCode(
            f"scorecard delivery_status must equal finish decision {decision!r}"
        )
    if decision in {"publication_ready", "requested_deliverable_ready"}:
        below_target = sorted(
            criterion_id for criterion_id, row in criteria_by_id.items()
            if row.get("applicable", True) and row.get("status") != "achieved"
        )
        if below_target:
            raise RuntimeErrorWithCode(
                f"fully ready scorecard has goals below target: {below_target}"
            )
    return value, normalizations


def _render_blueprint_scale(scale: Any, default_unit: str | None = None) -> str:
    """Render declared quantities only; do not infer targets or convert units."""
    if not isinstance(scale, dict):
        return str(scale)
    legacy_words = any(key in scale for key in ("min_words", "max_words", "body_words"))
    unit = "words" if legacy_words else str(scale.get("unit") or default_unit or "").strip()
    unit = {"words": "слов", "characters": "символов", "chars": "символов"}.get(unit, unit)
    minimum = scale.get("min_words") if legacy_words else scale.get("min")
    maximum = scale.get("max_words") if legacy_words else scale.get("max")
    body = scale.get("body_words") if legacy_words else scale.get("value")
    def number(item):
        return isinstance(item, (int, float)) and not isinstance(item, bool)
    if number(minimum) and number(maximum):
        quantity = f"{minimum:g}–{maximum:g}"
    elif number(body):
        quantity = f"{body:g}"
    elif number(minimum):
        quantity = f"от {minimum:g}"
    elif number(maximum):
        quantity = f"до {maximum:g}"
    else:
        quantity = ""
    rendered = f"{quantity} {unit}".strip() if quantity else "объём определяется задачей блока"
    if quantity and number(scale.get("anchor")):
        rendered += f" (ориентир {scale['anchor']:g} {unit})".rstrip()
    format_name = str(scale.get("format") or "").strip()
    if format_name:
        rendered += f", формат: {format_name}"
    return rendered


def render_blueprint_markdown(value: dict[str, Any]) -> str:
    """Render a structural deliverable with real Markdown heading levels."""
    title = str(value.get("title") or "Структура материала").strip()
    h1 = str(value.get("h1") or title).strip()
    lines = [f"# {h1}", ""]
    opening = str(value.get("opening_job") or "").strip()
    if opening:
        lines.extend(["**Задача вступления**", "", opening, ""])
    volume = value.get("volume_plan")
    if isinstance(volume, dict):
        volume_lines = []
        for label, key, unit in (("Общий объём", "overall_target_words", "words"),
                                 ("Общий объём", "overall_target", volume.get("metric_primary")),
                                 ("Сумма объёмов блоков", "block_word_range_sum", "words"),
                                 ("Сумма объёмов блоков", "block_sum_range", volume.get("metric_primary"))):
            if volume.get(key) is not None:
                volume_lines.append(f"{label}: {_render_blueprint_scale(volume[key], unit)}.")
        for key in ("non_body_words", "reconciliation_note", "scale_reasoning"):
            note = volume.get(key)
            if isinstance(note, str) and note.strip():
                volume_lines.append(note.strip())
        headings = volume.get("headings_budget")
        if isinstance(headings, dict) and headings.get("target_total_words") is not None:
            scale = {"unit": "words", "value": headings["target_total_words"]}
            label = "Ориентир для заголовков" if headings.get("status") == "advisory" else "Объём заголовков"
            volume_lines.append(f"{label}: {_render_blueprint_scale(scale)}.")
            if isinstance(headings.get("note"), str) and headings["note"].strip():
                volume_lines.append(headings["note"].strip())
        if volume_lines:
            lines.extend(["**План объёма**", "", "\n\n".join(volume_lines), ""])
    for block in value.get("blocks", []):
        if not isinstance(block, dict):
            continue
        heading = str(block.get("heading") or block.get("id") or "Раздел").strip()
        level = block.get("heading_level", 2)
        if not isinstance(level, int) or not 1 <= level <= 6:
            level = 2
        if level == 1 and re.sub(r"\W+", " ", heading.casefold()).strip() == re.sub(r"\W+", " ", title.casefold()).strip():
            continue
        level = max(2, level)
        lines.extend([f"{'#' * level} {heading}", ""])
        reader_job = str(block.get("reader_job") or "").strip()
        if reader_job:
            lines.extend([reader_job, ""])
        points = block.get("required_points")
        if isinstance(points, list) and points:
            lines.extend([f"- {str(point).strip()}" for point in points if str(point).strip()])
            lines.append("")
        scale = block.get("expected_scale")
        if scale:
            lines.extend([f"Объём блока: {_render_blueprint_scale(scale)}", ""])
    return "\n".join(lines).rstrip() + "\n"


def command_finish(args: argparse.Namespace) -> dict[str, Any]:
    root = run_root_from_arg(args.run_root)
    state = load_state(root)
    decision = {"pass": "publication_ready", "pass_with_warnings": "publication_ready_with_limits",
                "blocked": "best_effort_not_ready"}.get(args.decision, args.decision)
    if state.get("status") in {"done", "blocked"} and state.get("final_report"):
        report = read_json(Path(state["final_report"]))
        requested = report.get("requested_final_artifact_type", report["final_artifact"]["artifact_type"])
        if report["decision"] == decision and requested == args.final_artifact_type:
            return {**report, "replayed": True}
        raise RuntimeErrorWithCode("Run is already finished; install a continuation plan before changing its result")
    if decision in {"best_effort_not_ready", "blocked_by_missing_input"} and (
            not args.final_artifact_type or args.final_artifact_type not in latest_artifacts(state)):
        report = deliver_recovery(root, state, decision=decision, final_type=args.final_artifact_type,
                                  reason=getattr(args, "reason", None), write_json=write_json,
                                  sha256_path=sha256_path, now=utc_now)
        state.update(status="done", final_report=report["report_path"],
                     final_artifact=report["final_artifact"]["path"],
                     final_presentation=report["presentation_artifact"]["path"], quality_scorecard=None)
        save_state(root, state)
        return report
    if not args.final_artifact_type:
        raise RuntimeErrorWithCode("A ready decision requires --final-artifact-type and completed quality checks")
    assert_artifact_integrity(state)
    legacy = {
        "pass": "publication_ready",
        "pass_with_warnings": "publication_ready_with_limits",
        "blocked": "best_effort_not_ready",
    }
    decision = legacy.get(decision, decision)
    scoped_types = {"edit": CONTENT_ARTIFACT_TYPES, "research": {"evidence_pack"}, "audit": {"quality_review", "semantic_audit"},
                    "structure": {"content_blueprint", "semantic_brief"}, "collection": {"collection_candidate"}}
    allowed = scoped_types.get(state.get("operation"))
    if allowed and args.final_artifact_type not in allowed:
        raise RuntimeErrorWithCode(f"Operation {state['operation']} requires a final artifact from {sorted(allowed)}; an input artifact is not the requested deliverable")
    artifacts = latest_artifacts(state)
    membership = state.get("collection_membership")
    if membership:
        if args.final_artifact_type not in CONTENT_ARTIFACT_TYPES:
            raise RuntimeErrorWithCode("A collection member final deliverable must be native prose content")
        owner = load_state(Path(membership["collection_root"]))
        owner_plan = latest_artifacts(owner).get("collection_plan")
        if not owner_plan or owner_plan["sha256"] != membership["collection_plan"]["sha256"] or sha256_path(Path(owner_plan["path"])) != owner_plan["sha256"]:
            raise RuntimeErrorWithCode("Collection plan changed; rebind the member and assess the changed scope before finishing")
    if args.final_artifact_type not in artifacts:
        raise RuntimeErrorWithCode(f"final artifact type not found: {args.final_artifact_type}")
    plan = current_plan(state)
    incomplete = [
        node["id"] for node in plan["nodes"]
        if (
            state["nodes"][node["id"]]["status"] not in TERMINAL_NODE_STATES
            or state["nodes"][node["id"]].get("checkpoint_status") not in ACCEPTED_CHECKPOINT_STATES
        ) and not node.get("optional", False)
    ]
    ready_claim = decision in {
        "publication_ready",
        "publication_ready_with_limits",
        "requested_deliverable_ready",
        "requested_deliverable_ready_with_limits",
    }
    publication_claim = decision in {"publication_ready", "publication_ready_with_limits"}
    if ready_claim and any(row["status"] in {"prepared", "running"} for row in state["nodes"].values()):
        raise RuntimeErrorWithCode("A ready decision requires settling all prepared/running workers; a non-ready delivery remains available")
    # Resolving or downgrading an issue cannot waive the selected file's dependency gaps.
    if ready_claim and args.final_artifact_type in CONTENT_ARTIFACT_TYPES:
        dependencies = artifacts[args.final_artifact_type].get("asset_dependencies", {})
        dependency_gaps = {key: dependencies[key] for key in ("missing_local_paths", "unread_stylesheets")
                           if dependencies.get(key)}
        if dependency_gaps:
            raise RuntimeErrorWithCode("ready decision has missing or unreadable local dependencies: "
                                       + json.dumps(dependency_gaps, ensure_ascii=False))
    if incomplete and ready_claim:
        raise RuntimeErrorWithCode(f"ready decision has incomplete nodes: {incomplete}")
    if publication_claim and args.final_artifact_type not in CONTENT_ARTIFACT_TYPES | {"collection_candidate"}:
        raise RuntimeErrorWithCode("Publication readiness requires native prose content or a verified collection; use a scoped decision for research, structure or audit outputs")
    if ready_claim and not publication_claim and not scoped_completion(state) and state.get("operation") != "collection":
        raise RuntimeErrorWithCode("requested_deliverable_ready requires a scoped operation or bound collection member; full publication work requires publication readiness checks")
    open_issues = [row for row in state.get("issues", {}).values() if row.get("status") == "open"]
    severe = [row for row in open_issues if row.get("severity") in {"critical", "major"}
              and not (state.get("operation") == "audit" and row.get("scope") == "audited_content")]
    if severe and ready_claim:
        raise RuntimeErrorWithCode(
            "ready decision requires resolving or explicitly downgrading critical and major issues"
        )

    scorecard = None
    scorecard_normalizations = []
    if args.scorecard:
        scorecard_source = Path(args.scorecard).expanduser().resolve()
        scorecard, scorecard_normalizations = validate_scorecard(
            scorecard_source, decision, args.final_artifact_type, state.get("operation"))
    elif ready_claim and (not scoped_completion(state) or publication_claim):
        raise RuntimeErrorWithCode("A publication or collection finish requires --scorecard")

    selected = artifacts[args.final_artifact_type]
    verified_collection = None
    if args.final_artifact_type == "collection_candidate" and ready_claim:
        review_record = artifacts.get("collection_review")
        if not review_record:
            raise RuntimeErrorWithCode("Collection readiness requires one completed portfolio review")
        candidate = read_json(Path(selected["path"]))
        review = read_json(Path(review_record["path"]))
        review_node = state["nodes"][review_record["producer"]]
        agent_id = review_node["attempts"][-1]["agent_id"]
        review["checker_run_id"] = agent_id
        result = verify_collection_review(candidate, review, agent_id)
        verified_collection = result
        if result["status"] != "pass":
            raise RuntimeErrorWithCode(f"Collection review failed: {result.get('blockers')}")
        quality = review.get("member_quality", {})
        if set(quality) != {row["id"] for row in candidate["members"]} or any(not isinstance(row, dict) or row.get("verdict") != "pass" or not row.get("evidence") for row in quality.values()):
            raise RuntimeErrorWithCode("Collection readiness requires evidence-backed quality review for every member")
    final_check_warnings: list[str] = []
    if args.final_artifact_type in CONTENT_ARTIFACT_TYPES:
        missing_checks = [
            artifact_type for artifact_type in (["language_scan", "quality_review"] if publication_claim else ["language_scan"])
            if artifact_type not in artifacts
        ]
        if "semantic_brief" in artifacts or "term_locks" in artifacts:
            missing_checks.extend(
                artifact_type for artifact_type in ("term_locks", "lexical_scan")
                if artifact_type not in artifacts
            )
        if missing_checks:
            final_check_warnings.append(f"missing final checks: {sorted(set(missing_checks))}")
        else:
            selected_sha = selected["sha256"]
            quality_review = read_json(Path(artifacts["quality_review"]["path"])) if publication_claim else {}
            language_scan = read_json(Path(artifacts["language_scan"]["path"]))
            if publication_claim and quality_review.get("reviewed_content_sha256") != selected_sha:
                final_check_warnings.append("quality review is stale for selected content")
            required_assets = {row["sha256"] for row in selected.get("assets", [])}
            if publication_claim:
                try:
                    covered_assets = set(reviewed_asset_hashes(quality_review, selected.get("assets", [])))
                    if not required_assets <= covered_assets:
                        final_check_warnings.append("quality review does not cover every final asset")
                except RuntimeErrorWithCode as exc:
                    final_check_warnings.append("quality review asset evidence is invalid: " + str(exc))
            if language_scan.get("text_sha256") != selected_sha:
                final_check_warnings.append("language scan is stale for selected content")
            if publication_claim and language_scan.get("verdict") != "pass":
                final_check_warnings.append("strict punctuation scan does not pass")
            if "semantic_brief" in artifacts or "term_locks" in artifacts:
                lexical_scan = read_json(Path(artifacts["lexical_scan"]["path"]))
                if lexical_scan.get("text_sha256") != selected_sha:
                    final_check_warnings.append("lexical scan is stale for selected content")
                if lexical_scan.get("lost_locks"):
                    final_check_warnings.append("term locks were lost")
        if final_check_warnings and publication_claim:
            raise RuntimeErrorWithCode("; ".join(final_check_warnings))

    # Preflight actual final destinations before any delivery or scorecard write.
    # Generated reports must not overwrite already reviewed companion bytes.
    generated_names = {f"final{Path(selected['path']).suffix or '.txt'}", "delivery-manifest.json"}
    if args.final_artifact_type in CONTENT_ARTIFACT_TYPES and "semantic_brief" in artifacts:
        generated_names.update({"seo-report.md", "seo-coverage.json"})
    if args.final_artifact_type == "collection_candidate":
        generated_names.add("collection.zip")
    if state.get("operation") == "audit" and args.final_artifact_type == "quality_review":
        generated_names.add("audit.md")
    if args.final_artifact_type == "content_blueprint":
        generated_names.add("final.md")
    occupied = [Path(name) for name in generated_names]
    for asset in selected.get("assets", []):
        relative = Path(asset["relative_path"])
        if relative.is_absolute() or ".." in relative.parts or relative == Path('.'):
            raise RuntimeErrorWithCode(f"Invalid delivery asset destination: {relative}")
        if any(relative == other or relative in other.parents or other in relative.parents for other in occupied):
            raise RuntimeErrorWithCode(f"Delivery asset collides with another final destination: {relative}")
        occupied.append(relative)

    scorecard_record = None
    if scorecard is not None:
        scorecard_path = root / "reports" / "quality-scorecard.json"
        write_json(scorecard_path, scorecard)
        scorecard_record = artifact_record("quality_scorecard", scorecard_path,
                                          producer="director:finish", summary=scorecard["summary"])
        if scorecard_normalizations: scorecard_record["normalizations"] = scorecard_normalizations
        add_artifact(state, scorecard_record)

    extension = Path(selected["path"]).suffix or ".txt"
    final_path = root / "outputs" / f"final{extension}"
    shutil.copy2(selected["path"], final_path)
    if verified_collection is not None:
        write_json(final_path, collection_delivery_view(candidate, verified_collection, selected['sha256']))
    for asset in selected.get("assets", []):
        target_asset = root / "outputs" / asset["relative_path"]
        target_asset.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(asset["path"], target_asset)
    delivered_assets = [{**asset, "path": str((root / "outputs" / asset["relative_path"]).resolve())} for asset in selected.get("assets", [])]
    companion_artifacts = []
    if args.final_artifact_type in CONTENT_ARTIFACT_TYPES and "semantic_brief" in artifacts:
        lexical = read_json(Path(artifacts["lexical_scan"]["path"])) if "lexical_scan" in artifacts else {}
        if lexical.get("text_sha256") != sha256_path(final_path):
            lexical = semantic_scan(final_path, Path(artifacts["semantic_brief"]["path"]),
                                    Path(artifacts["term_locks"]["path"]) if "term_locks" in artifacts else None)
        review = read_json(Path(artifacts["quality_review"]["path"])) if "quality_review" in artifacts else None
        companion_artifacts = write_seo_report(root / "outputs", lexical,
                                               read_json(Path(artifacts["semantic_brief"]["path"])), review)
    if args.final_artifact_type == "collection_candidate":
        candidate = read_json(Path(selected["path"]))
        bundle_path = root / "outputs" / "collection.zip"
        review_ref = artifacts.get("collection_review")
        write_collection_bundle(candidate, final_path, Path(review_ref["path"]) if review_ref else None, bundle_path)
        state["delivery_bundle"] = str(bundle_path)
        companion_artifacts.append(artifact_record("collection_bundle", bundle_path, producer="runtime:finish",
                                                   summary="Native files from the selected collection candidate."))
    presentation_record = None
    if state.get("operation") == "audit" and args.final_artifact_type == "quality_review":
        from audit_delivery import render_audit_markdown
        presentation_path = root / "outputs" / "audit.md"
        presentation_path.write_text(render_audit_markdown(read_json(Path(selected["path"]))), encoding="utf-8")
        presentation_record = artifact_record("audit_presentation", presentation_path, producer="runtime:finish",
                                              summary="Readable findings about the supplied content; audit completion does not certify that content.")
        add_artifact(state, presentation_record)
    if args.final_artifact_type == "content_blueprint":
        presentation_path = root / "outputs" / "final.md"
        presentation_path.write_text(
            render_blueprint_markdown(read_json(Path(selected["path"]))),
            encoding="utf-8",
        )
        presentation_record = artifact_record(
            "content_blueprint_presentation",
            presentation_path,
            producer="runtime:finish",
            summary="Human-readable structure with canonical Markdown heading levels.",
        )
        add_artifact(state, presentation_record)
    if presentation_record:
        companion_artifacts.append(presentation_record)
    # Bind every generated user-facing file after presentations and bundles exist.
    # A directory link and a direct presentation link must carry the same bytes.
    delivery_manifest_path = root / "outputs" / "delivery-manifest.json"
    write_json(delivery_manifest_path, {"schema_version": 1, "final_sha256": sha256_path(final_path),
               "final_filename": final_path.name, "assets": delivered_assets, "companion_artifacts": companion_artifacts,
               "asset_dependencies": selected.get("asset_dependencies", {}),
               "limitations": selected.get("delivery_limitations", [])})
    durations = [
        row.get("duration_seconds", 0)
        for row in state.get("invocations", [])
        if row.get("status") in TERMINAL_NODE_STATES
    ]
    module_telemetry = [
        {
            "node_id": row.get("node_id"),
            "module_id": row.get("module_id"),
            "attempt": row.get("attempt"),
            "status": row.get("status"),
            "duration_seconds": row.get("duration_seconds"),
            "duration_scope": row.get("duration_scope", "legacy_unspecified"),
            "registration_seconds": row.get("registration_seconds"),
            "host_execution_seconds": row.get("host_execution_seconds"),
            "repair_issue_ids": row.get("repair_issue_ids", []),
            "repair_intent": row.get("repair_intent"),
            "input_signature": row.get("input_signature"),
        }
        for row in state.get("invocations", [])
    ]
    checkpoint_telemetry = list(state.get("checkpoints", []))
    artifact_telemetry = [
        {
            "artifact_type": artifact_type,
            "producer": row.get("producer"),
            "size_bytes": Path(row["path"]).stat().st_size if Path(row["path"]).is_file() else None,
            "sha256": row.get("sha256"),
        }
        for artifact_type, rows in state.get("artifacts", {}).items()
        for row in rows
    ]
    decision_evidence = {
        "operation": state.get("operation"), "request_sha256": artifacts["user_request"]["sha256"],
        "node_evidence": [{"node_id": node["id"], "artifact": state["nodes"][node["id"]].get("artifact_ref"),
                           "acceptance": next((row["director_reason"] for row in reversed(state.get("checkpoints", []))
                                               if row["node"] == node["id"]), None)} for node in plan["nodes"]],
        "publication_assessment": "not_assessed",
    }
    report = {
        "artifact_type": "material_report",
        "schema_version": 1,
        "summary": f"Run finished as {decision} with {len(open_issues)} open issues.",
        "run_id": state["run_id"],
        "route_id": state["current_plan"]["route_id"],
        "decision": decision,
        "execution_status": "completed" if not incomplete else "incomplete",
        "task_status": "completed" if ready_claim else "limited_or_blocked",
        "publication_status": decision if publication_claim else "not_assessed",
        "operation": state.get("operation", "auto"),
        "collection_membership": state.get("collection_membership"),
        "delivery_bundle": state.get("delivery_bundle"),
        "final_artifact": {**artifact_record(args.final_artifact_type, final_path, producer="runtime:finish", summary="User-facing final artifact."), "assets": delivered_assets},
        "presentation_artifact": presentation_record,
        "companion_artifacts": companion_artifacts,
        "delivery_limitations": selected.get("delivery_limitations", []),
        "quality_scorecard": scorecard_record,
        "scope_acceptance": decision_evidence if scorecard is None and ready_claim else None,
        "recovery_evidence": decision_evidence if scorecard is None and not ready_claim else None,
        "open_issues": open_issues,
        "incomplete_nodes": incomplete,
        "stage_outcomes": stage_outcomes(state),
        "director_notice": director_notice(stage_outcomes(state), ready=ready_claim),
        "final_check_warnings": final_check_warnings,
        "issue_decisions": state.get("issue_decisions", []),
        "normalization_receipts": state.get("normalization_receipts", []),
        "metrics": {
            "module_calls": execution_call_count(state.get("invocations", [])),
            "repair_calls": repair_call_count(state.get("invocations", [])),
            "recorded_module_seconds": round(sum(durations), 3),
            "checkpoint_count": len(checkpoint_telemetry),
            "checkpoints_with_findings": sum(row.get("scanner_status") == "findings" for row in checkpoint_telemetry),
            "repair_decisions": sum(row.get("director_decision") == "repair" for row in checkpoint_telemetry),
            "recorded_checkpoint_seconds": round(
                sum(float(row.get("duration_seconds", 0)) for row in checkpoint_telemetry), 3
            ),
            "plan_revisions": len(state.get("plan_history", [])),
            "artifact_count": len(artifact_telemetry),
            "artifact_bytes": sum(row.get("size_bytes") or 0 for row in artifact_telemetry),
        },
        "module_telemetry": module_telemetry,
        "checkpoint_telemetry": checkpoint_telemetry,
        "artifact_telemetry": artifact_telemetry,
        "host_telemetry": {
            "status": "external",
            "note": "Host token, cache, and subagent-session metrics must be joined from the Codex or Claude execution export.",
        },
        "finished_at": utc_now(),
    }
    report_path = root / "reports" / "material-report.json"
    report["report_path"] = str(report_path.resolve())
    write_json(report_path, report)
    score_rows = [
        f"| {row['id']} | {'N/A' if not row.get('applicable', True) else row.get('score')} | {row.get('status', '')} |"
        for row in scorecard["criteria"]
    ] if scorecard else [
        f"- {row['node_id']}: {row['acceptance']}" for row in decision_evidence["node_evidence"]
    ]
    markdown = (
        f"# Material report\n\n"
        f"- Decision: `{decision}`\n"
        f"- Route: `{state['current_plan']['route_id']}`\n"
        f"- Module calls: {report['metrics']['module_calls']}\n"
        f"- Repair calls: {report['metrics']['repair_calls']}\n"
        f"- Open issues: {len(open_issues)}\n"
        f"- Final artifact: `{final_path.resolve()}`\n\n"
        + ("## Goal scorecard\n\n| Criterion | Score | Status |\n| --- | ---: | --- |\n" if scorecard else "## Requested scope acceptance\n\n" if ready_claim else "## Incomplete recovery evidence\n\n")
        + "\n".join(score_rows)
        + "\n"
    )
    (root / "reports" / "material-report.md").write_text(markdown, encoding="utf-8")
    state["status"] = "blocked" if decision == "blocked_by_missing_input" else "done"
    state["final_report"] = str(report_path.resolve())
    state["final_artifact"] = str(final_path.resolve())
    state["final_presentation"] = presentation_record["path"] if presentation_record else None
    state["quality_scorecard"] = scorecard_record
    save_state(root, state)
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="SEOMEAT Content Director durable module runtime")
    parser.add_argument("--response-view", choices=["compact", "full"], default="compact")
    parser.add_argument("--host", choices=["codex", "claude_code"],
                        default="codex" if (PLUGIN_ROOT.parent / ".codex-plugin").is_dir() else "claude_code")
    subparsers = parser.add_subparsers(dest="command", required=True)

    catalog = subparsers.add_parser("catalog")
    catalog.set_defaults(handler=command_catalog)

    collection_plan = subparsers.add_parser("collection-plan")
    collection_plan.add_argument("--run-root", required=True)
    collection_plan.add_argument("--path", required=True)
    collection_plan.set_defaults(handler=command_collection)
    collection_members = subparsers.add_parser("collection-members")
    collection_members.add_argument("--run-root", required=True)
    collection_members.add_argument("--member", action="append", required=True)
    collection_members.set_defaults(handler=command_collection)
    member_binding = subparsers.add_parser("bind-collection-member")
    member_binding.add_argument("--run-root", required=True)
    member_binding.add_argument("--collection-root", required=True)
    member_binding.add_argument("--item-id", required=True)
    member_binding.set_defaults(handler=command_bind_collection_member)

    imported = subparsers.add_parser("import-artifact")
    imported.add_argument("--run-root", required=True)
    imported.add_argument("--artifact-type", choices=["content_blueprint", "evidence_pack", "semantic_brief", "term_locks", "baseline_content", "html_content", "project_context", "user_request"], required=True)
    imported.add_argument("--path", required=True)
    imported.add_argument("--reason", required=True)
    imported.set_defaults(handler=command_import_artifact)

    binding = subparsers.add_parser("bind-source")
    binding.add_argument("--run-root", required=True)
    binding.add_argument("--source-id", required=True)
    binding.add_argument("--role", action="append", choices=["semantic", "project", "research", "context"], required=True)
    binding.add_argument("--reason", required=True)
    binding.set_defaults(handler=command_bind_source)

    added = subparsers.add_parser("add-source")
    added.add_argument("--run-root", required=True)
    added.add_argument("--source", required=True)
    added.add_argument("--role", action="append", choices=["semantic", "project", "research", "context"])
    added.add_argument("--reason", required=True)
    added.set_defaults(handler=command_add_source)

    evidence_binding = subparsers.add_parser("repair-evidence-bindings")
    evidence_binding.add_argument("--run-root", required=True)
    evidence_binding.add_argument("--node", required=True)
    evidence_binding.add_argument("--patch", required=True)
    evidence_binding.add_argument("--reason", required=True)
    evidence_binding.set_defaults(handler=command_repair_evidence_bindings)

    patches = subparsers.add_parser("apply-patches")
    patches.add_argument("--baseline", required=True)
    patches.add_argument("--patch", required=True)
    patches.add_argument("--output", required=True)
    patches.set_defaults(handler=command_apply_patches)

    text_check = subparsers.add_parser("text-check")
    text_check.add_argument("--text", required=True)
    text_check.add_argument("--request")
    text_check.add_argument("--baseline")
    text_check.add_argument("--punctuation-mode", choices=["strict", "soft", "free"], default="soft")
    text_check.set_defaults(handler=command_text_check)

    init = subparsers.add_parser("init")
    init.add_argument("--workspace", required=True)
    init.add_argument("--request", required=True)
    init.add_argument("--run-id", required=True)
    init.add_argument("--source", action="append", default=[])
    init.add_argument("--baseline")
    init.add_argument("--route", help="Install this chosen preset during initialization.")
    init.add_argument("--prepare-first", action="store_true", help="With --route, prepare its single first node in the same call.")
    init.add_argument("--import-artifact", action="append", default=[], help="Register a user-approved TYPE=PATH before preparing the first node.")
    init.add_argument("--project-root")
    init.add_argument("--source-role", action="append", default=[])
    init.add_argument("--operation", choices=["auto", "create", "optimize", "audit", "edit", "research", "structure", "collection", "project_transaction"], default="auto")
    init.add_argument("--content-kind", choices=["article", "commercial", "rating"], default="article")
    init.add_argument("--output-format", choices=["auto", "markdown", "html"], default="auto")
    init.add_argument("--max-calls", type=int, default=16)
    init.add_argument("--max-repairs", type=int, default=2)
    init.add_argument("--punctuation-mode", choices=["strict", "soft", "free"])
    init.set_defaults(handler=command_init)

    template = subparsers.add_parser("plan-template")
    template.add_argument("--run-root", required=True)
    template.add_argument("--route", required=True)
    template.set_defaults(handler=command_plan_template)

    custom = subparsers.add_parser("plan-custom")
    custom.add_argument("--run-root", required=True)
    custom.add_argument("--plan", required=True)
    custom.add_argument("--reason", required=True)
    custom.set_defaults(handler=command_plan_custom)

    status = subparsers.add_parser("status")
    status.add_argument("--run-root", required=True)
    status.set_defaults(handler=command_status)

    skip = subparsers.add_parser("skip")
    skip.add_argument("--run-root", required=True)
    skip.add_argument("--node", required=True)
    skip.add_argument("--reason", required=True)
    skip.set_defaults(handler=command_skip)

    prepare = subparsers.add_parser("prepare")
    prepare.add_argument("--run-root", required=True)
    prepare.add_argument("--node", required=True)
    prepare.add_argument("--repair-issue", action="append", default=[])
    prepare.add_argument("--retry-reason", help="Explicit bounded fresh retry after record-stop; preserves prior attempts")
    prepare.set_defaults(handler=command_prepare)

    stopped = subparsers.add_parser("record-stop", help="Record an observed incomplete host stop; never accepts a partial artifact")
    stopped.add_argument("--run-root", required=True)
    stopped.add_argument("--node", required=True)
    stopped.add_argument("--agent-id", help="Exact bound ID, except for a confirmed not_started outcome")
    stopped.add_argument("--outcome", choices=["partial", "failed", "cancelled", "not_started"], required=True)
    stopped.add_argument("--reason", required=True, help="Actual host stop evidence, not an inferred timeout")
    stopped.set_defaults(handler=command_record_stop)

    extension = subparsers.add_parser("extend-budget", help="Apply one explicit user continuation grant without resetting history")
    extension.add_argument("--run-root", required=True)
    extension.add_argument("--node", required=True)
    extension.add_argument("--grant-id", required=True)
    extension.add_argument("--calls", type=int, required=True)
    extension.add_argument("--repairs", type=int, default=0)
    extension.add_argument("--reason", required=True)
    extension.add_argument("--user-authorized", action="store_true", help="Caller observed an explicit user request to continue beyond exhausted limits")
    extension.set_defaults(handler=command_extend_budget)

    resumed = subparsers.add_parser("resume-attempt", help="Reserve one budgeted continuation of the same partial Claude worker")
    resumed.add_argument("--run-root", required=True)
    resumed.add_argument("--node", required=True)
    resumed.add_argument("--agent-id", required=True)
    resumed.add_argument("--reason", required=True)
    resumed.set_defaults(handler=command_resume_attempt)

    spawned = subparsers.add_parser("mark-spawned")
    spawned.add_argument("--run-root", required=True)
    spawned.add_argument("--node", required=True)
    spawned.add_argument("--agent-id", required=True)
    spawned.add_argument("--host-status", choices=["running", "completed"], help="Claude only: observed status from the actual host result, not runtime attestation")
    spawned.set_defaults(handler=command_mark_spawned)

    complete = subparsers.add_parser("complete")
    complete.add_argument("--run-root", required=True)
    complete.add_argument("--node", required=True)
    complete.add_argument("--artifact")
    complete.add_argument("--status", choices=["pass", "pass_with_warnings"], default="pass")
    complete.add_argument("--resolved-issue", action="append", default=[])
    complete.set_defaults(handler=command_complete)

    scan = subparsers.add_parser("semantic-scan")
    scan.add_argument("--run-root", required=True)
    scan.add_argument("--text", required=True)
    scan.add_argument("--brief", required=True)
    scan.add_argument("--lock-file")
    scan.set_defaults(handler=command_semantic_scan)

    locks = subparsers.add_parser("lock-terms")
    locks.add_argument("--run-root", required=True)
    locks.add_argument("--text", required=True)
    locks.add_argument("--brief", required=True)
    locks.set_defaults(handler=command_lock_terms)

    punctuation = subparsers.add_parser("punctuation-scan")
    punctuation.add_argument("--run-root", required=True)
    punctuation.add_argument("--text", required=True)
    punctuation.set_defaults(handler=command_punctuation_scan)

    issue = subparsers.add_parser("issue-decision")
    issue.add_argument("--run-root", required=True)
    issue.add_argument("--issue", required=True)
    issue.add_argument(
        "--decision",
        choices=["resolve", "downgrade_minor", "downgrade_note", "retain"],
        required=True,
    )
    issue.add_argument("--reason", required=True)
    issue.set_defaults(handler=command_issue_decision)

    checkpoint = subparsers.add_parser("checkpoint")
    checkpoint.add_argument("--run-root", required=True)
    checkpoint.add_argument("--node", required=True)
    checkpoint.add_argument(
        "--director-decision",
        choices=["accept", "accept_with_limits", "repair", "block"],
    )
    checkpoint.add_argument(
        "--director-verdict",
        choices=["pass", "pass_with_warnings", "repair", "blocked"],
        help="Deprecated compatibility alias for --director-decision.",
    )
    checkpoint.add_argument("--reason", required=True)
    checkpoint.add_argument("--repair-owner", help="Explicit repair owner: this node or an ancestor; preserves the default artifact owner when omitted")
    checkpoint.add_argument("--repair-severity", choices=["critical", "major", "minor", "note"],
                            help="Severity of a new Director-only finding; existing findings retain their severity. Default minor.")
    checkpoint.add_argument("--prepare-next", action="store_true", help="Prepare the single ready next node after this explicit acceptance")
    checkpoint.add_argument("--finish", choices=["requested_deliverable_ready", "requested_deliverable_ready_with_limits"], help="Finish an accepted scoped operation in this same command")
    checkpoint.set_defaults(handler=command_checkpoint)

    finish = subparsers.add_parser("finish")
    finish.add_argument("--run-root", required=True)
    finish.add_argument("--final-artifact-type", help="Required for a ready decision; omit for saved partials and a non-ready report")
    finish.add_argument("--reason", help="Actual limitation to disclose with a non-ready delivery")
    finish.add_argument("--scorecard", help="Required for publication and collections; optional for an accepted scoped operation")
    finish.add_argument(
        "--decision",
        choices=sorted(FINAL_DECISIONS | {"pass", "pass_with_warnings", "blocked"}),
        required=True,
    )
    finish.set_defaults(handler=command_finish)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.command in STATE_MUTATING_COMMANDS:
            root = run_root_from_arg(args.run_root)
            with run_state_lock(root):
                # An unavailable/corrupt preparation journal must not prevent
                # delivery of the last readable state as an explicit non-ready report.
                if not (args.command == "finish" and args.decision in {"best_effort_not_ready", "blocked_by_missing_input", "blocked"}):
                    recover_preparations(root)
                result = args.handler(args)
        else:
            result = args.handler(args)
    except RuntimeErrorWithCode as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        # A malformed result or interrupted filesystem operation must not look
        # like a successful step. Keep saved state/files available for recovery.
        print(json.dumps({"status": "error", "error": f"{type(exc).__name__}: {exc}",
                          "command": args.command, "recovery":
                          "Inspect status and the saved attempt. Retry an interrupted preparation/stop after the external error is resolved; "
                          "correct a malformed output in its existing slot, or record its observed stop. "
                          "If work cannot continue, finish --decision best_effort_not_ready --reason ACTUAL_LIMITATION; "
                          "do not claim task or publication readiness."}, ensure_ascii=False))
        return 2
    print(json.dumps(model_response(result, args.host) if args.response_view == "compact" else result,
                     ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())

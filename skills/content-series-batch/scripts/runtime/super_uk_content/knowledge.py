from __future__ import annotations

import re
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from .utils import (
    confined_path,
    read_data,
    safe_identifier,
    sha256_bytes,
    sha256_file,
    stable_hash,
    write_json,
)


PROJECT_PACK_DIR = "project-pack"
KNOWLEDGE_DIR = "knowledge"
KNOWLEDGE_INDEX = "knowledge/index.json"
KNOWLEDGE_SOURCE_DIR = "knowledge/sources"
ALLOWED_SCOPES = {"team", "personal", "client", "official", "reference"}
DEFAULT_RETRIEVAL_SCOPES = {"team", "client", "official", "reference"}
SUPPORTED_SUFFIXES = {
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".csv",
    ".html",
    ".htm",
    ".docx",
}
TOKEN_RE = re.compile(r"[0-9A-Za-zА-Яа-яЁё]{3,}", re.UNICODE)
TAG_RE = re.compile(r"<[^>]+>")
SPACE_RE = re.compile(r"[ \t\u00a0]+")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def empty_knowledge_index() -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "project_knowledge_index",
        "entries": [],
    }
    payload["index_sha256"] = stable_hash(payload)
    return payload


def _index_without_hash(index: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in index.items() if key != "index_sha256"}


def validate_knowledge_index(index: dict[str, Any]) -> list[str]:
    blockers: list[str] = []
    if not isinstance(index, dict):
        return ["knowledge_index_not_object"]
    if index.get("schema_version") != 1:
        blockers.append("knowledge_index_schema_version_invalid")
    if index.get("artifact_type") != "project_knowledge_index":
        blockers.append("knowledge_index_artifact_type_invalid")
    if index.get("index_sha256") != stable_hash(_index_without_hash(index)):
        blockers.append("knowledge_index_hash_mismatch")
    entries = index.get("entries")
    if not isinstance(entries, list):
        blockers.append("knowledge_index_entries_invalid")
        return blockers
    seen: set[str] = set()
    required = {
        "source_id",
        "title",
        "source_scope",
        "snapshot_ref",
        "sha256",
        "size_bytes",
        "format",
        "tags",
        "indexed_at",
    }
    allowed = required | {"original_ref"}
    for position, row in enumerate(entries):
        prefix = f"knowledge_entry_{position}"
        if not isinstance(row, dict):
            blockers.append(f"{prefix}_not_object")
            continue
        if set(row) - allowed:
            blockers.append(f"{prefix}_unknown_fields")
        if required - set(row):
            blockers.append(f"{prefix}_missing_fields")
            continue
        source_id = str(row.get("source_id", ""))
        try:
            safe_identifier(source_id, "knowledge source_id")
        except ValueError:
            blockers.append(f"{prefix}_source_id_invalid")
        if source_id in seen:
            blockers.append(f"knowledge_source_id_duplicate:{source_id}")
        seen.add(source_id)
        if row.get("source_scope") not in ALLOWED_SCOPES:
            blockers.append(f"{prefix}_scope_invalid")
        if not isinstance(row.get("title"), str) or not row["title"].strip():
            blockers.append(f"{prefix}_title_invalid")
        snapshot_ref = row.get("snapshot_ref")
        if not isinstance(snapshot_ref, str) or not snapshot_ref.startswith(
            f"{KNOWLEDGE_SOURCE_DIR}/"
        ):
            blockers.append(f"{prefix}_snapshot_ref_invalid")
        if not isinstance(row.get("tags"), list) or any(
            not isinstance(tag, str) for tag in row.get("tags", [])
        ):
            blockers.append(f"{prefix}_tags_invalid")
        if not isinstance(row.get("size_bytes"), int) or isinstance(
            row.get("size_bytes"), bool
        ) or row.get("size_bytes", -1) < 0:
            blockers.append(f"{prefix}_size_invalid")
        digest = row.get("sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            blockers.append(f"{prefix}_sha256_invalid")
    return blockers


def load_knowledge_index(root: str | Path) -> dict[str, Any]:
    project_root = Path(root).resolve()
    path = project_root / PROJECT_PACK_DIR / KNOWLEDGE_INDEX
    if not path.is_file():
        return empty_knowledge_index()
    payload = read_data(path)
    blockers = validate_knowledge_index(payload)
    if blockers:
        raise ValueError("invalid knowledge index: " + ",".join(blockers))
    return payload


def _source_id(source: dict[str, Any], path: Path, digest: str) -> str:
    explicit = str(source.get("source_id", "")).strip()
    if explicit:
        return safe_identifier(explicit, "knowledge source_id")
    stem = re.sub(r"[^0-9A-Za-z]+", "-", path.stem).strip("-").casefold()
    stem = stem[:72] or "source"
    return safe_identifier(f"{stem}-{digest[:12]}", "knowledge source_id")


def index_knowledge_sources(
    root: str | Path,
    sources: list[dict[str, Any]],
    *,
    indexed_at: str | None = None,
) -> dict[str, Any]:
    """Snapshot explicitly supplied sources and persist their provenance.

    This function never scans the workspace. A caller must enumerate every
    source and classify whether it describes team, personal, client, official,
    or general reference knowledge.
    """

    if not isinstance(sources, list) or not sources:
        raise ValueError("knowledge sources must be a non-empty list")
    project_root = Path(root).resolve()
    pack_root = project_root / PROJECT_PACK_DIR
    if not (pack_root / "project.yaml").is_file():
        raise FileNotFoundError("Project Pack is required for knowledge indexing")
    from .project_pack import refresh_project_manifest, verify_project_manifest

    verification = verify_project_manifest(project_root)
    if verification.get("status") != "pass":
        raise ValueError("Project Pack manifest must pass before knowledge indexing")
    current = load_knowledge_index(project_root)
    by_id = {entry["source_id"]: entry for entry in current["entries"]}
    source_root = pack_root / KNOWLEDGE_SOURCE_DIR
    source_root.mkdir(parents=True, exist_ok=True)
    timestamp = indexed_at or _now()
    try:
        parsed_timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("indexed_at must be ISO-8601") from exc
    if parsed_timestamp.tzinfo is None:
        raise ValueError("indexed_at must include a timezone")
    timestamp = parsed_timestamp.isoformat()
    added: list[str] = []
    prepared: list[tuple[Path, Path, str, str]] = []
    for position, source in enumerate(sources):
        if not isinstance(source, dict):
            raise TypeError(f"knowledge source {position} must be an object")
        allowed_input = {"path", "source_id", "title", "source_scope", "tags"}
        unknown = set(source) - allowed_input
        if unknown:
            raise ValueError(
                f"knowledge source {position} has unknown fields: {sorted(unknown)}"
            )
        source_path = Path(str(source.get("path", ""))).resolve()
        if not source_path.is_file():
            raise FileNotFoundError(source_path)
        suffix = source_path.suffix.casefold()
        if suffix not in SUPPORTED_SUFFIXES:
            raise ValueError(f"unsupported knowledge source format: {suffix}")
        scope = str(source.get("source_scope", "")).strip().lower()
        if scope not in ALLOWED_SCOPES:
            raise ValueError(f"unsupported knowledge source_scope: {scope}")
        tags = source.get("tags", [])
        if not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags):
            raise ValueError("knowledge source tags must be a string array")
        digest = sha256_file(source_path)
        source_id = _source_id(source, source_path, digest)
        target = source_root / f"{source_id}{suffix}"
        existing = by_id.get(source_id)
        if existing:
            if existing.get("sha256") != digest:
                raise ValueError(
                    f"knowledge source_id already names different bytes: {source_id}"
                )
            continue
        if target.exists():
            raise FileExistsError(target)
        title = str(source.get("title") or source_path.stem).strip()
        if not title:
            raise ValueError("knowledge source title must be non-empty")
        entry = {
            "source_id": source_id,
            "title": title,
            "source_scope": scope,
            "snapshot_ref": target.relative_to(pack_root).as_posix(),
            "original_ref": str(source_path),
            "sha256": digest,
            "size_bytes": source_path.stat().st_size,
            "format": suffix.lstrip("."),
            "tags": sorted({tag.strip() for tag in tags if tag.strip()}),
            "indexed_at": timestamp,
        }
        by_id[source_id] = entry
        added.append(source_id)
        prepared.append((source_path, target, digest, source_id))
    updated = {
        "schema_version": 1,
        "artifact_type": "project_knowledge_index",
        "entries": sorted(by_id.values(), key=lambda row: row["source_id"]),
    }
    updated["index_sha256"] = stable_hash(updated)
    index_path = pack_root / KNOWLEDGE_INDEX
    index_existed = index_path.is_file()
    try:
        for source_path, target, digest, source_id in prepared:
            shutil.copy2(source_path, target)
            if (
                sha256_file(target) != digest
                or target.stat().st_size != source_path.stat().st_size
            ):
                raise RuntimeError(f"knowledge snapshot mismatch: {source_id}")
        write_json(index_path, updated)
        manifest = refresh_project_manifest(project_root)
    except Exception:
        for _, target, _, _ in prepared:
            target.unlink(missing_ok=True)
        if index_existed:
            write_json(index_path, current)
        else:
            index_path.unlink(missing_ok=True)
        try:
            refresh_project_manifest(project_root)
        except Exception:
            pass
        raise
    return {
        "status": "indexed",
        "added_source_ids": added,
        "source_count": len(updated["entries"]),
        "index_sha256": updated["index_sha256"],
        "project_pack_sha256": manifest["pack_sha256"],
    }


def _extract_docx(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        xml = archive.read("word/document.xml")
    root = ElementTree.fromstring(xml)
    paragraphs: list[str] = []
    for paragraph in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"):
        text = "".join(
            node.text or ""
            for node in paragraph.iter(
                "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
            )
        ).strip()
        if text:
            paragraphs.append(text)
    return "\n\n".join(paragraphs)


def _extract_text(path: Path) -> str:
    if path.suffix.casefold() == ".docx":
        return _extract_docx(path)
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.casefold() in {".html", ".htm"}:
        text = TAG_RE.sub(" ", text)
    return text


def _tokens(value: str) -> set[str]:
    return {match.group(0).casefold() for match in TOKEN_RE.finditer(value)}


def _chunks(text: str, *, max_chars: int = 1400) -> list[str]:
    paragraphs = [
        SPACE_RE.sub(" ", paragraph).strip()
        for paragraph in re.split(r"\n\s*\n+", text)
        if paragraph.strip()
    ]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if len(paragraph) > max_chars:
            parts = [
                paragraph[offset : offset + max_chars].strip()
                for offset in range(0, len(paragraph), max_chars)
            ]
        else:
            parts = [paragraph]
        for part in parts:
            candidate = f"{current}\n\n{part}".strip() if current else part
            if current and len(candidate) > max_chars:
                chunks.append(current)
                current = part
            else:
                current = candidate
    if current:
        chunks.append(current)
    return chunks


def retrieve_knowledge_context(
    root: str | Path,
    query: str,
    *,
    max_chunks: int = 6,
    allowed_scopes: list[str] | None = None,
) -> dict[str, Any]:
    if not isinstance(max_chunks, int) or isinstance(max_chunks, bool) or max_chunks < 1:
        raise ValueError("max_chunks must be a positive integer")
    project_root = Path(root).resolve()
    pack_root = project_root / PROJECT_PACK_DIR
    from .project_pack import verify_project_manifest

    verification = verify_project_manifest(project_root)
    if verification.get("status") != "pass":
        raise ValueError("Project Pack manifest must pass before retrieval")
    index = load_knowledge_index(project_root)
    requested_scopes = (
        set(allowed_scopes) if allowed_scopes is not None else DEFAULT_RETRIEVAL_SCOPES
    )
    if not requested_scopes or not requested_scopes <= ALLOWED_SCOPES:
        raise ValueError("knowledge retrieval scopes are invalid")
    query_tokens = _tokens(query)
    ranked: list[dict[str, Any]] = []
    for entry in index["entries"]:
        if entry["source_scope"] not in requested_scopes:
            continue
        snapshot = confined_path(pack_root, entry["snapshot_ref"])
        if not snapshot.is_file():
            raise FileNotFoundError(snapshot)
        if sha256_file(snapshot) != entry["sha256"]:
            raise ValueError(f"knowledge snapshot hash mismatch: {entry['source_id']}")
        metadata_tokens = _tokens(entry["title"] + " " + " ".join(entry["tags"]))
        for position, chunk in enumerate(_chunks(_extract_text(snapshot))):
            chunk_tokens = _tokens(chunk)
            overlap = query_tokens & chunk_tokens
            metadata_overlap = query_tokens & metadata_tokens
            if query_tokens and not overlap and not metadata_overlap:
                continue
            score = len(overlap) * 3 + len(metadata_overlap) * 2
            if not query_tokens:
                score = 1
            ranked.append({
                "source_id": entry["source_id"],
                "source_scope": entry["source_scope"],
                "title": entry["title"],
                "snapshot_ref": entry["snapshot_ref"],
                "snapshot_sha256": entry["sha256"],
                "chunk_index": position,
                "chunk_sha256": sha256_bytes(chunk.encode("utf-8")),
                "score": score,
                "text": chunk,
            })
    ranked.sort(
        key=lambda row: (-row["score"], row["source_id"], row["chunk_index"])
    )
    selected = ranked[:max_chunks]
    payload: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "knowledge_retrieval_context",
        "query": query,
        "allowed_scopes": sorted(requested_scopes),
        "personal_sources_require_explicit_scope": True,
        "index_sha256": index["index_sha256"],
        "project_pack_sha256": verification["pack_sha256"],
        "chunks": selected,
        "retrieved_chunk_count": len(selected),
    }
    payload["context_sha256"] = stable_hash(payload)
    return payload


def validate_knowledge_retrieval_context(context: Any) -> list[str]:
    """Validate a closed retrieval snapshot before writer/research consume it."""

    if not isinstance(context, dict):
        return ["knowledge_context_not_object"]
    blockers: list[str] = []
    expected_keys = {
        "schema_version",
        "artifact_type",
        "query",
        "allowed_scopes",
        "personal_sources_require_explicit_scope",
        "index_sha256",
        "project_pack_sha256",
        "chunks",
        "retrieved_chunk_count",
        "context_sha256",
    }
    if set(context) != expected_keys:
        blockers.append("knowledge_context_shape_invalid")
    if context.get("schema_version") != 1:
        blockers.append("knowledge_context_schema_version_invalid")
    if context.get("artifact_type") != "knowledge_retrieval_context":
        blockers.append("knowledge_context_artifact_type_invalid")
    if not isinstance(context.get("query"), str):
        blockers.append("knowledge_context_query_invalid")
    scopes = context.get("allowed_scopes")
    if (
        not isinstance(scopes, list)
        or not scopes
        or len(scopes) != len(set(scopes))
        or not set(scopes) <= ALLOWED_SCOPES
    ):
        blockers.append("knowledge_context_scopes_invalid")
    if context.get("personal_sources_require_explicit_scope") is not True:
        blockers.append("knowledge_context_personal_policy_invalid")
    for field in ("index_sha256", "project_pack_sha256"):
        value = context.get(field)
        if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
            blockers.append(f"knowledge_context_{field}_invalid")
    chunks = context.get("chunks")
    if not isinstance(chunks, list):
        blockers.append("knowledge_context_chunks_invalid")
        chunks = []
    expected_chunk_keys = {
        "source_id",
        "source_scope",
        "title",
        "snapshot_ref",
        "snapshot_sha256",
        "chunk_index",
        "chunk_sha256",
        "score",
        "text",
    }
    for position, chunk in enumerate(chunks, start=1):
        prefix = f"knowledge_context_chunk_{position}"
        if not isinstance(chunk, dict) or set(chunk) != expected_chunk_keys:
            blockers.append(f"{prefix}_shape_invalid")
            continue
        if chunk.get("source_scope") not in set(scopes or []):
            blockers.append(f"{prefix}_scope_not_allowed")
        if not isinstance(chunk.get("text"), str) or not chunk.get("text", "").strip():
            blockers.append(f"{prefix}_text_invalid")
        elif chunk.get("chunk_sha256") != sha256_bytes(
            chunk["text"].encode("utf-8")
        ):
            blockers.append(f"{prefix}_text_hash_mismatch")
        if not isinstance(chunk.get("snapshot_ref"), str) or not chunk.get(
            "snapshot_ref", ""
        ).startswith(f"{KNOWLEDGE_SOURCE_DIR}/"):
            blockers.append(f"{prefix}_snapshot_ref_invalid")
    if context.get("retrieved_chunk_count") != len(chunks):
        blockers.append("knowledge_context_chunk_count_mismatch")
    claimed = context.get("context_sha256")
    unhashed = dict(context)
    unhashed.pop("context_sha256", None)
    if claimed != stable_hash(unhashed):
        blockers.append("knowledge_context_hash_mismatch")
    return sorted(set(blockers))


def knowledge_query_from_request(request: dict[str, Any]) -> str:
    """Build one bounded retrieval query from the material contract."""

    if not isinstance(request, dict):
        raise TypeError("material request must be an object")
    explicit = request.get("knowledge_query")
    if explicit is not None:
        if not isinstance(explicit, str) or not explicit.strip():
            raise ValueError("knowledge_query must be a non-empty string")
        return explicit.strip()

    values: list[str] = []
    for field in ("topic", "intent", "audience", "family", "target_url"):
        value = request.get(field)
        if isinstance(value, str) and value.strip():
            values.append(value.strip())
    business = request.get("business_context")
    if isinstance(business, dict):
        for field in (
            "offer",
            "products_and_services",
            "proof",
            "conversion_action",
        ):
            value = business.get(field)
            if isinstance(value, str) and value.strip():
                values.append(value.strip())
            elif isinstance(value, list):
                values.extend(
                    str(item).strip()
                    for item in value
                    if isinstance(item, (str, int, float)) and str(item).strip()
                )
    query = " ".join(dict.fromkeys(values))
    return query[:4000]


def knowledge_scopes_from_request(request: dict[str, Any]) -> list[str] | None:
    """Return explicit retrieval scopes or None for the safe non-personal default."""

    raw = request.get("knowledge_scopes")
    if raw is None:
        return None
    if (
        not isinstance(raw, list)
        or not raw
        or any(not isinstance(scope, str) for scope in raw)
    ):
        raise ValueError("knowledge_scopes must be a non-empty string array")
    scopes = list(dict.fromkeys(scope.strip().lower() for scope in raw))
    if not set(scopes) <= ALLOWED_SCOPES:
        raise ValueError("knowledge_scopes contain an unsupported scope")
    if "personal" in scopes and request.get("include_personal_knowledge") is not True:
        raise ValueError(
            "personal knowledge requires include_personal_knowledge=true"
        )
    return scopes

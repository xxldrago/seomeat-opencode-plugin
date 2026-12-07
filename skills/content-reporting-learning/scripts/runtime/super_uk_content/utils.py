from __future__ import annotations

import hashlib
import json
import os
import re
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml


SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$")
RAW_TEXT_SUFFIXES = {
    ".htm",
    ".html",
    ".markdown",
    ".md",
    ".rst",
    ".svg",
    ".txt",
}
STRUCTURED_ARTIFACT_SUFFIXES = {".json", ".yaml", ".yml"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    file_path = Path(path)
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def stable_hash(value: Any) -> str:
    return sha256_bytes(canonical_json(value))


def read_data(path: str | Path) -> Any:
    source = Path(path)
    try:
        text = source.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"file is not valid UTF-8: {source}") from exc
    suffix = source.suffix.casefold()
    if suffix in RAW_TEXT_SUFFIXES:
        return text
    if suffix == ".json":
        return json.loads(text)
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"file is not valid YAML: {source}") from exc


def read_artifact(path: str | Path) -> Any:
    """Read an immutable candidate according to its serialized artifact type.

    Structured JSON/YAML candidates retain their parsed representation and
    explicit text formats (including SVG markup) remain text.  Every other
    suffix is treated as opaque bytes, so a new binary/media format cannot be
    misrouted through a UTF-8 or YAML parser during integrity navigation.
    """

    source = Path(path)
    suffix = source.suffix.casefold()
    if suffix in STRUCTURED_ARTIFACT_SUFFIXES or suffix in RAW_TEXT_SUFFIXES:
        return read_data(source)
    return source.read_bytes()


def _static_file_fingerprint(source: Path) -> tuple[int, int, int, int, int]:
    """Return a cheap identity/version fingerprint for a release-owned file."""

    stat = source.stat()
    return (
        stat.st_mtime_ns,
        stat.st_ctime_ns,
        stat.st_size,
        stat.st_dev,
        stat.st_ino,
    )


@lru_cache(maxsize=128)
def _read_static_data_cached(
    absolute_path: str,
    fingerprint: tuple[int, int, int, int, int],
) -> Any:
    # ``fingerprint`` is intentionally part of the key. The loader itself only
    # needs the canonical path once the caller has established that version.
    del fingerprint
    return read_data(absolute_path)


def read_static_data(path: str | Path) -> Any:
    """Read immutable registry/runtime data with file-version invalidation.

    This is an explicit opt-in for release-owned static files. Project Pack,
    Run Pack and other live profiles must continue to use :func:`read_data`.
    Cached values are copied on return so a caller cannot mutate shared state.
    """

    source = Path(path).resolve(strict=True)
    for _ in range(3):
        fingerprint = _static_file_fingerprint(source)
        payload = _read_static_data_cached(str(source), fingerprint)
        if _static_file_fingerprint(source) == fingerprint:
            return deepcopy(payload)
    raise RuntimeError(f"static data changed repeatedly while being read: {source}")


def write_yaml(path: str | Path, value: Any) -> None:
    target = Path(path)
    serialized = yaml.safe_dump(value, allow_unicode=True, sort_keys=False)
    round_tripped = yaml.safe_load(serialized)
    if round_tripped != value:
        raise ValueError("YAML semantic round-trip mismatch")
    atomic_write_text(target, serialized)


def write_json(path: str | Path, value: Any) -> None:
    target = Path(path)
    serialized = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if json.loads(serialized) != value:
        raise ValueError("JSON semantic round-trip mismatch")
    atomic_write_text(target, serialized)


def safe_identifier(value: str, field: str = "identifier") -> str:
    if not SAFE_ID_RE.fullmatch(value):
        raise ValueError(f"unsafe {field}: {value!r}")
    return value


def confined_path(root: str | Path, relative: str | Path) -> Path:
    base = Path(root).resolve()
    target = (base / relative).resolve()
    if target != base and base not in target.parents:
        raise ValueError(f"path escapes project root: {relative}")
    return target


def atomic_write_text(path: str | Path, text: str) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, target)


def atomic_write_bytes(path: str | Path, payload: bytes) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    temporary.write_bytes(payload)
    os.replace(temporary, target)
def runtime_cli_entrypoint(anchor: str | Path) -> Path:
    """Resolve the public CLI in both Codex and staged Claude layouts."""

    source = Path(anchor).resolve()
    candidates = (
        source.parents[2] / "super_uk_content_cli.py",
        source.parents[3] / "scripts" / "super_uk_content_cli.py",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("runtime_cli_entrypoint_missing")

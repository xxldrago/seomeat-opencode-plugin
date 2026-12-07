#!/usr/bin/env python3
"""Keep user-facing content writes inside the active Run Pack owner step."""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
import re
import shlex
from pathlib import Path
import sys
from typing import Any


SCRIPT_ROOT = Path(__file__).resolve().parent
if str(SCRIPT_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPT_ROOT))

from seomeat_stop_guard import MARKER_NAME, _active_run, _read_payload  # noqa: E402


CONTENT_SUFFIXES = frozenset({".htm", ".html", ".markdown", ".md", ".rtf", ".txt"})
CONTENT_WRITE_STEPS = frozenset({
    "edit-content",
    "final-quality-check",
    "render-delivery-html",
    "write-content",
})
PATCH_PATH = re.compile(r"^\*\*\* (?:Add|Delete|Update) File: (.+?)\s*$", re.MULTILINE)
SHELL_MUTATION_COMMANDS = frozenset({"mv", "rm", "rmdir", "unlink"})
SHELL_COPY_COMMANDS = frozenset({"cp", "install"})
PLUGIN_SHELL_MUTATION_COMMANDS = frozenset({
    "apply_patch",
    "chmod",
    "chown",
    "patch",
    "touch",
    "truncate",
})
RUNTIME_CONTROL_FILENAMES = frozenset({
    "request.yaml",
    "route-card.yaml",
    "status.yaml",
})
SHELL_TOOL_NAMES = frozenset({"Bash", "bash", "exec", "exec_command", "shell"})
SHELL_CONTROL_TOKENS = frozenset({"&", "&&", ";", "|", "||"})
CONTENT_EDIT_TOOL_NAMES = frozenset({"Edit", "Write", "apply_patch"})
MANAGED_REVIEW_FILES = {
    "design-semantic-strategy": ("independent-review-",),
    "build-content-blueprint": ("independent-review-",),
    "final-quality-check": ("independent-review-",),
}
MANAGED_REVIEW_TASK_PREFIXES = {
    "design-semantic-strategy": "semantic_strategy_review",
    "build-content-blueprint": "blueprint_review",
    "final-quality-check": "final_review",
}
MANAGED_REVIEW_STATE_TYPES = {
    "design-semantic-strategy": "strategy_review_preparation",
    "build-content-blueprint": "blueprint_review_preparation",
    "final-quality-check": "final_review_preparation",
}
MANAGED_REVIEW_NAME = re.compile(r"^independent-review-([1-9][0-9]*)\.json$")
CODEX_WEB_SEARCH_TELEMETRY_NAME = "codex-web-search-telemetry.json"
SERIALIZED_RUNTIME_COMMAND = re.compile(
    r"^(?:plan|advance-until-model|next-action|record-step|content-register|"
    r"text-handoff|telemetry-record|telemetry-report|"
    r"[a-z0-9-]+-(?:prepare|submit|finalize|merge|restore))$"
)
SERIALIZED_RUNTIME_COMMAND_IN_TEXT = re.compile(
    r"(?<![A-Za-z0-9_-])"
    r"(plan|advance-until-model|next-action|record-step|content-register|"
    r"text-handoff|telemetry-record|telemetry-report|"
    r"[a-z0-9-]+-(?:prepare|submit|finalize|merge|restore))"
    r"(?![A-Za-z0-9_-])"
)
SHELL_CONTENT_REDIRECT = re.compile(
    r"(?:^|\s)(?:\d?>>?)\s*(?:'([^']+)'|\"([^\"]+)\"|([^\s;&|]+))"
)
SHELL_CONTENT_TEE = re.compile(
    r"(?:^|[;&|]\s*|\s)tee(?:\s+-a)?\s+"
    r"(?:'([^']+)'|\"([^\"]+)\"|([^\s;&|]+))"
)


def _patch_paths(command: str) -> list[str]:
    return [match.group(1).strip() for match in PATCH_PATH.finditer(command)]


def _content_paths(command: str) -> list[str]:
    paths: list[str] = []
    for value in _patch_paths(command):
        if Path(value).suffix.lower() in CONTENT_SUFFIXES:
            paths.append(value)
    return paths


def _shell_redirect_paths(command: str) -> list[str]:
    paths: list[str] = []
    for pattern in (SHELL_CONTENT_REDIRECT, SHELL_CONTENT_TEE):
        for match in pattern.finditer(command):
            value = next((group for group in match.groups() if group), "").strip()
            if value:
                paths.append(value)
    return paths


def _shell_content_paths(command: str) -> list[str]:
    return [
        value
        for value in _shell_redirect_paths(command)
        if Path(value).suffix.lower() in CONTENT_SUFFIXES
    ]


def _tool_write_paths(
    tool_name: str,
    tool_input: dict[str, Any],
    command: str,
) -> list[str]:
    paths = _patch_paths(command)
    for field in ("file_path", "filePath", "path"):
        value = tool_input.get(field)
        if isinstance(value, str) and value:
            paths.append(value)
    if tool_name in SHELL_TOOL_NAMES:
        paths.extend(_shell_redirect_paths(command))
    return list(dict.fromkeys(paths))


def _tool_content_paths(
    tool_name: str,
    tool_input: dict[str, Any],
    command: str,
) -> list[str]:
    paths = _content_paths(command)
    for field in ("file_path", "filePath", "path"):
        value = tool_input.get(field)
        if isinstance(value, str) and Path(value).suffix.lower() in CONTENT_SUFFIXES:
            paths.append(value)
    if tool_name in SHELL_TOOL_NAMES:
        paths.extend(_shell_content_paths(command))
    return list(dict.fromkeys(paths))


def _workspace_content_paths(paths: list[str], cwd: Path) -> list[str]:
    """Limit deliverable ownership checks to writes inside the workspace."""

    workspace = cwd.resolve()
    retained: list[str] = []
    for value in paths:
        candidate = Path(os.path.expandvars(value)).expanduser()
        if not candidate.is_absolute():
            candidate = workspace / candidate
        try:
            candidate.resolve(strict=False).relative_to(workspace)
        except ValueError:
            continue
        retained.append(value)
    return retained


def _shell_tokens(command: str) -> list[str]:
    try:
        lexer = shlex.shlex(
            command,
            posix=True,
            punctuation_chars=";&|",
        )
        lexer.whitespace_split = True
        lexer.commenters = ""
        return list(lexer)
    except ValueError:
        return command.split()


def _path_without_glob(value: str) -> str:
    positions = [
        value.find(marker)
        for marker in ("*", "?", "[")
        if marker in value
    ]
    if positions:
        value = value[:min(positions)]
    return value.rstrip("/") or "."


def _protected_path_argument(
    value: str,
    *,
    cwd: Path,
    run_root: Path,
) -> bool:
    if not value or value.startswith("-"):
        return False
    expanded = value.replace("${PWD}", str(cwd)).replace("$PWD", str(cwd))
    expanded = os.path.expandvars(expanded)
    if "$" in expanded or "`" in expanded:
        # A mutation target that cannot be resolved cannot be proven unrelated
        # to the active Run Pack, so fail closed while the run is active.
        return True
    candidate = Path(_path_without_glob(expanded))
    if not candidate.is_absolute():
        candidate = cwd / candidate
    try:
        resolved = candidate.resolve(strict=False)
    except OSError:
        return False
    marker_path = (cwd / MARKER_NAME).resolve(strict=False)
    return (
        resolved == marker_path
        or resolved == run_root
        or resolved in run_root.parents
        or run_root in resolved.parents
    )


def _protected_shell_mutation(
    command: str,
    *,
    cwd: Path,
    run_root: Path,
) -> tuple[str, str] | None:
    active_mutation: str | None = None
    for token in _shell_tokens(command):
        if token in SHELL_CONTROL_TOKENS:
            active_mutation = None
            continue
        command_name = Path(token).name
        if command_name in SHELL_MUTATION_COMMANDS:
            active_mutation = command_name
            continue
        if active_mutation and _protected_path_argument(
            token,
            cwd=cwd,
            run_root=run_root,
        ):
            return active_mutation, token
    return None


def _path_is_inside(value: str, root: Path, cwd: Path) -> bool:
    if not value or value.startswith("-"):
        return False
    expanded = value.replace("${PWD}", str(cwd)).replace("$PWD", str(cwd))
    expanded = os.path.expandvars(expanded)
    if "$" in expanded or "`" in expanded:
        return False
    candidate = Path(_path_without_glob(expanded)).expanduser()
    if not candidate.is_absolute():
        candidate = cwd / candidate
    try:
        candidate.resolve(strict=False).relative_to(root)
    except (OSError, ValueError):
        return False
    return True


def _plugin_root_mutation(
    command: str,
    write_paths: list[str],
    *,
    cwd: Path,
) -> str | None:
    """Reject in-place writes to the installed plugin during an active run."""

    plugin_root = SCRIPT_ROOT.parent.resolve()
    for value in write_paths:
        if _path_is_inside(value, plugin_root, cwd):
            return value

    tokens = _shell_tokens(command)
    path_tokens = [
        token for token in tokens if _path_is_inside(token, plugin_root, cwd)
    ]
    if not path_tokens:
        return None
    command_names = {Path(token).name for token in tokens}
    if command_names & (
        SHELL_MUTATION_COMMANDS
        | SHELL_COPY_COMMANDS
        | PLUGIN_SHELL_MUTATION_COMMANDS
    ):
        return path_tokens[-1]
    if "perl" in command_names and any(
        token.startswith("-") and "i" in token[1:] for token in tokens
    ):
        return path_tokens[-1]
    if "sed" in command_names and any(
        token == "-i" or token.startswith("-i") for token in tokens
    ):
        return path_tokens[-1]
    if command_names & {"python", "python3", "node"} and any(
        token in {"-c", "-e", "-"} for token in tokens
    ):
        return path_tokens[-1]
    if "git" in command_names and command_names & {
        "apply", "checkout", "clean", "reset", "restore"
    }:
        return path_tokens[-1]
    return None


def _runtime_control_mutation(
    command: str,
    write_paths: list[str],
    *,
    cwd: Path,
    run_root: Path,
) -> str | None:
    controls = {
        (run_root / name).resolve(strict=False)
        for name in RUNTIME_CONTROL_FILENAMES
    }
    for value in write_paths:
        candidate = Path(os.path.expandvars(value)).expanduser()
        if not candidate.is_absolute():
            candidate = cwd / candidate
        if candidate.resolve(strict=False) in controls:
            return str(candidate.resolve(strict=False))

    tokens = _shell_tokens(command)
    command_names = {Path(token).name for token in tokens}
    mutating = bool(
        command_names
        & (
            SHELL_MUTATION_COMMANDS
            | SHELL_COPY_COMMANDS
            | PLUGIN_SHELL_MUTATION_COMMANDS
        )
    ) or (
        "sed" in command_names
        and any(token == "-i" or token.startswith("-i") for token in tokens)
    ) or (
        "perl" in command_names
        and any(token.startswith("-") and "i" in token[1:] for token in tokens)
    )
    if not mutating:
        return None
    for token in tokens:
        candidate = Path(os.path.expandvars(token)).expanduser()
        if not candidate.is_absolute():
            candidate = cwd / candidate
        if candidate.resolve(strict=False) in controls:
            return str(candidate.resolve(strict=False))
    return None


def _managed_review_write(
    paths: list[str],
    *,
    cwd: Path,
    run_root: Path,
    step: str,
) -> Path | None:
    prefixes = MANAGED_REVIEW_FILES.get(step)
    if not prefixes:
        return None
    expected_parent = (run_root / "steps" / step / "working").resolve()
    for value in paths:
        candidate = Path(os.path.expandvars(value))
        if not candidate.is_absolute():
            candidate = cwd / candidate
        try:
            resolved = candidate.resolve(strict=False)
        except OSError:
            continue
        if (
            resolved.parent == expected_parent
            and resolved.suffix.lower() == ".json"
            and any(resolved.name.startswith(prefix) for prefix in prefixes)
        ):
            return resolved
    return None


def _read_json_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, UnicodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _managed_reviewer_task_name(prefix: str, state: dict[str, Any]) -> str:
    fingerprint = str(
        state.get("preparation_sha256")
        or state.get("candidate_sha256")
        or _stable_hash(state)
    )[:10]
    value = "_".join((prefix, str(state.get("execution_number", "x")), fingerprint))
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", value)[:96]


def _managed_review_state(
    review_path: Path,
    *,
    run_root: Path,
    step: str,
) -> dict[str, Any]:
    match = MANAGED_REVIEW_NAME.fullmatch(review_path.name)
    if match is None:
        return {}
    execution_number = int(match.group(1))
    state_path = review_path.with_name(
        f"review-preparation-{execution_number}.json"
    )
    if state_path.is_symlink() or not state_path.is_file():
        return {}
    state = _read_json_object(state_path)
    claimed_hash = state.get("preparation_sha256")
    unhashed = dict(state)
    unhashed.pop("preparation_sha256", None)
    if (
        state.get("schema_version") != 1
        or state.get("artifact_type") != MANAGED_REVIEW_STATE_TYPES.get(step)
        or state.get("step_id") != step
        or state.get("execution_number") != execution_number
        or not isinstance(claimed_hash, str)
        or claimed_hash != _stable_hash(unhashed)
    ):
        return {}
    review_ref = state.get("review_ref")
    if not isinstance(review_ref, str) or not review_ref:
        return {}
    relative = Path(review_ref)
    if relative.is_absolute() or ".." in relative.parts:
        return {}
    expected_review = (run_root / relative).resolve(strict=False)
    if expected_review != review_path or run_root not in expected_review.parents:
        return {}
    return state


def _codex_session_meta(transcript_path: Path) -> dict[str, Any]:
    if transcript_path.is_symlink() or not transcript_path.is_file():
        return {}
    try:
        with transcript_path.open("r", encoding="utf-8") as handle:
            for index, line in enumerate(handle):
                if index >= 32:
                    break
                try:
                    record = json.loads(line)
                except (json.JSONDecodeError, UnicodeError):
                    continue
                if not isinstance(record, dict) or record.get("type") != "session_meta":
                    continue
                meta = record.get("payload")
                return meta if isinstance(meta, dict) else {}
    except (OSError, UnicodeError):
        return {}
    return {}


def _authorized_managed_reviewer(
    payload: dict[str, Any],
    review_path: Path,
    *,
    run_root: Path,
    step: str,
) -> bool:
    """Allow only the hash-bound Codex subagent created for this review."""

    prefix = MANAGED_REVIEW_TASK_PREFIXES.get(step)
    if prefix is None:
        return False
    state = _managed_review_state(
        review_path,
        run_root=run_root,
        step=step,
    )
    if not state:
        return False
    transcript_value = payload.get("transcript_path")
    if not isinstance(transcript_value, str) or not transcript_value:
        return False
    meta = _codex_session_meta(Path(transcript_value))
    hook_session = payload.get("session_id")
    child_thread = meta.get("id")
    if (
        not isinstance(hook_session, str)
        or not hook_session
        or meta.get("thread_source") != "subagent"
        or meta.get("parent_thread_id") != hook_session
        or not isinstance(child_thread, str)
        or not child_thread
        or child_thread == hook_session
    ):
        return False
    source = meta.get("source")
    subagent = source.get("subagent") if isinstance(source, dict) else None
    thread_spawn = (
        subagent.get("thread_spawn") if isinstance(subagent, dict) else None
    )
    agent_path = (
        thread_spawn.get("agent_path")
        if isinstance(thread_spawn, dict)
        else None
    )
    expected_name = _managed_reviewer_task_name(prefix, state)
    return agent_path in {expected_name, f"/root/{expected_name}"}


def _stable_hash(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _sealed_json_object(path: Path, hash_field: str) -> dict[str, Any] | None:
    """Read one runtime-owned, self-sealed JSON object without following links."""

    if not path.is_file() or path.is_symlink():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    claimed_hash = payload.get(hash_field)
    unsigned = dict(payload)
    unsigned.pop(hash_field, None)
    if (
        not isinstance(claimed_hash, str)
        or len(claimed_hash) != 64
        or _stable_hash(unsigned) != claimed_hash
    ):
        return None
    return payload


def _sha256_file(path: Path) -> str | None:
    if not path.is_file() or path.is_symlink():
        return None
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _latest_indexed_file(
    directory: Path,
    pattern: re.Pattern[str],
) -> tuple[int, Path] | None:
    if not directory.is_dir() or directory.is_symlink():
        return None
    indexed: list[tuple[int, Path]] = []
    try:
        entries = list(directory.iterdir())
    except OSError:
        return None
    for path in entries:
        match = pattern.fullmatch(path.name)
        if match and path.is_file() and not path.is_symlink():
            indexed.append((int(match.group(1)), path))
    return max(indexed, default=None, key=lambda value: value[0])


def _semantic_repair_locked_candidate(
    *,
    marker: dict[str, Any],
    cwd: Path,
    run_root: Path,
) -> Path | None:
    """Resolve the exact writer candidate authorized by a failed semantic gate."""

    if (
        marker.get("current_action") != "repair_step"
        or marker.get("current_step") != "verify-semantic-output"
    ):
        return None
    writer_preparation = _latest_indexed_file(
        run_root / "steps" / "write-content" / "working",
        re.compile(r"writer-preparation-([1-9][0-9]*)\.json"),
    )
    semantic_candidate = _latest_indexed_file(
        run_root / "steps" / "verify-semantic-output" / "artifacts",
        re.compile(r"candidate-([1-9][0-9]*)(?:\.[^.]+)?"),
    )
    if writer_preparation is None or semantic_candidate is None:
        return None
    writer_execution, preparation_path = writer_preparation
    preparation = _sealed_json_object(preparation_path, "preparation_sha256")
    revision_state = _sealed_json_object(
        run_root / "inputs" / "content-revision-state.json",
        "state_sha256",
    )
    if (
        preparation is None
        or revision_state is None
        or preparation.get("artifact_type") != "writer_generation_preparation"
        or preparation.get("step_id") != "write-content"
        or preparation.get("execution_number") != writer_execution
        or revision_state.get("artifact_type") != "run_content_revision_state"
    ):
        return None

    candidate_value = preparation.get("candidate")
    if not isinstance(candidate_value, str) or not candidate_value:
        return None
    candidate = Path(candidate_value).expanduser()
    if not candidate.is_absolute():
        candidate = cwd / candidate
    candidate = candidate.resolve(strict=False)
    if (
        not candidate.is_file()
        or candidate.is_symlink()
        or candidate.suffix.lower() not in CONTENT_SUFFIXES
        or cwd not in candidate.parents
        or run_root == candidate
    ):
        return None
    try:
        expected_candidate_ref = candidate.relative_to(cwd).as_posix()
    except ValueError:
        return None
    if preparation.get("candidate_ref") != expected_candidate_ref:
        return None

    writer_artifact = _latest_indexed_file(
        run_root / "steps" / "write-content" / "artifacts",
        re.compile(
            rf"candidate-({writer_execution})(?:\.[^.]+)?"
        ),
    )
    if writer_artifact is None or writer_artifact[0] != writer_execution:
        return None
    snapshot_ref = revision_state.get("current_snapshot_ref")
    if not isinstance(snapshot_ref, str) or not snapshot_ref:
        return None
    snapshot = (run_root / snapshot_ref).resolve(strict=False)
    try:
        snapshot.relative_to(run_root)
    except ValueError:
        return None
    baseline_hash = revision_state.get("document_sha256")
    if not isinstance(baseline_hash, str) or len(baseline_hash) != 64:
        return None
    bound_hashes = {
        _sha256_file(writer_artifact[1]),
        _sha256_file(semantic_candidate[1]),
        _sha256_file(snapshot),
        baseline_hash,
    }
    if None in bound_hashes or len(bound_hashes) != 1:
        return None
    return candidate


def _semantic_repair_write_allowed(
    paths: list[str],
    *,
    marker: dict[str, Any],
    cwd: Path,
    run_root: Path,
) -> bool:
    locked = _semantic_repair_locked_candidate(
        marker=marker,
        cwd=cwd,
        run_root=run_root,
    )
    if locked is None or not paths:
        return False
    for value in paths:
        candidate = Path(os.path.expandvars(value)).expanduser()
        if not candidate.is_absolute():
            candidate = cwd / candidate
        if candidate.resolve(strict=False) != locked:
            return False
    return True


def _series_repair_locked_candidate(
    *,
    marker: dict[str, Any],
    cwd: Path,
    run_root: Path,
) -> Path | None:
    """Resolve the exact writer portfolio authorized by a failed series gate."""

    if (
        marker.get("current_action") != "repair_step"
        or marker.get("current_step") != "verify-content-series"
    ):
        return None
    writer_preparation = _latest_indexed_file(
        run_root / "steps" / "write-content" / "working",
        re.compile(r"writer-preparation-([1-9][0-9]*)\.json"),
    )
    series_candidate = _latest_indexed_file(
        run_root / "steps" / "verify-content-series" / "artifacts",
        re.compile(r"candidate-([1-9][0-9]*)(?:\.[^.]+)?"),
    )
    if writer_preparation is None or series_candidate is None:
        return None
    writer_execution, preparation_path = writer_preparation
    series_execution, series_candidate_path = series_candidate
    preparation = _sealed_json_object(preparation_path, "preparation_sha256")
    revision_state = _sealed_json_object(
        run_root / "inputs" / "content-revision-state.json",
        "state_sha256",
    )
    series_report = _sealed_json_object(series_candidate_path, "report_sha256")
    evidence_manifest = _sealed_json_object(
        run_root
        / "steps"
        / "verify-content-series"
        / "artifacts"
        / f"evidence-{series_execution}"
        / "evidence-manifest.json",
        "manifest_sha256",
    )
    if (
        preparation is None
        or revision_state is None
        or series_report is None
        or evidence_manifest is None
        or preparation.get("artifact_type") != "writer_generation_preparation"
        or preparation.get("step_id") != "write-content"
        or preparation.get("execution_number") != writer_execution
        or revision_state.get("artifact_type") != "run_content_revision_state"
        or series_report.get("artifact_type") != "series_final_portfolio_report"
        or evidence_manifest.get("artifact_type") != "step_evidence_manifest"
        or evidence_manifest.get("step_id") != "verify-content-series"
        or evidence_manifest.get("execution_number") != series_execution
    ):
        return None

    candidate_value = preparation.get("candidate")
    if not isinstance(candidate_value, str) or not candidate_value:
        return None
    candidate = Path(candidate_value).expanduser()
    if not candidate.is_absolute():
        candidate = cwd / candidate
    candidate = candidate.resolve(strict=False)
    if (
        candidate.is_symlink()
        or candidate.suffix.lower() not in CONTENT_SUFFIXES
    ):
        return None
    try:
        expected_candidate_ref = candidate.relative_to(cwd).as_posix()
    except ValueError:
        return None
    if preparation.get("candidate_ref") != expected_candidate_ref:
        return None

    writer_artifact = _latest_indexed_file(
        run_root / "steps" / "write-content" / "artifacts",
        re.compile(rf"candidate-({writer_execution})(?:\.[^.]+)?"),
    )
    if writer_artifact is None or writer_artifact[0] != writer_execution:
        return None
    snapshot_ref = revision_state.get("current_snapshot_ref")
    if not isinstance(snapshot_ref, str) or not snapshot_ref:
        return None
    snapshot = (run_root / snapshot_ref).resolve(strict=False)
    try:
        snapshot.relative_to(run_root)
    except ValueError:
        return None
    upstream = evidence_manifest.get("upstream_candidate_sha256")
    if not isinstance(upstream, dict):
        return None
    baseline_hash = revision_state.get("document_sha256")
    if not isinstance(baseline_hash, str) or len(baseline_hash) != 64:
        return None
    bound_hashes = {
        _sha256_file(writer_artifact[1]),
        _sha256_file(snapshot),
        baseline_hash,
        upstream.get("write-content"),
        upstream.get("edit-content"),
        upstream.get("verify-semantic-output"),
    }
    if None in bound_hashes or len(bound_hashes) != 1:
        return None
    return candidate


def _series_repair_write_allowed(
    paths: list[str],
    *,
    marker: dict[str, Any],
    cwd: Path,
    run_root: Path,
) -> bool:
    locked = _series_repair_locked_candidate(
        marker=marker,
        cwd=cwd,
        run_root=run_root,
    )
    if locked is None or not paths:
        return False
    for value in paths:
        candidate = Path(os.path.expandvars(value)).expanduser()
        if not candidate.is_absolute():
            candidate = cwd / candidate
        if candidate.resolve(strict=False) != locked:
            return False
    return True


def _normalized_query(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = " ".join(value.split())
    return normalized if normalized else None


def _event_timestamp_ms(value: Any) -> int | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return int(parsed.timestamp() * 1000)


def _completed_web_search_event(record: Any) -> dict[str, Any] | None:
    if not isinstance(record, dict):
        return None
    item: Any = None
    turn_id: Any = None
    if record.get("type") == "event_msg":
        payload = record.get("payload")
        if not isinstance(payload, dict) or payload.get("type") != "item_completed":
            return None
        item = payload.get("item")
        turn_id = payload.get("turn_id")
    elif record.get("type") == "item.completed":
        item = record.get("item")
    if not isinstance(item, dict):
        return None
    if not (
        item.get("kind") == "web.search"
        or item.get("type") in {"web_search", "WebSearch"}
    ):
        return None
    action = item.get("action") if isinstance(item.get("action"), dict) else {}
    raw_queries = action.get("queries")
    if not isinstance(raw_queries, list):
        raw_queries = [action.get("query") or item.get("query")]
    queries = [
        query
        for query in (_normalized_query(value) for value in raw_queries)
        if query is not None
    ]
    if not queries:
        return None
    results: list[dict[str, str]] = []
    for result in item.get("results", []):
        if not isinstance(result, dict):
            continue
        url = result.get("url")
        if not isinstance(url, str) or not url.strip():
            continue
        projection = {"url": url.strip()}
        for field in ("ref_id", "title", "domain"):
            value = result.get(field)
            if isinstance(value, str) and value.strip():
                projection[field] = value.strip()
        results.append(projection)
    return {
        "event_id": str(item.get("id") or ""),
        "turn_id": str(turn_id or ""),
        "ordinal": record.get("ordinal"),
        "timestamp": record.get("timestamp"),
        "queries": queries,
        "results": results,
    }


def _collect_codex_web_search_events(
    transcript_path: Path,
    *,
    not_before_epoch_ms: int | None = None,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    seen: set[tuple[str, tuple[str, ...], Any]] = set()
    with transcript_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            try:
                record = json.loads(line)
            except (json.JSONDecodeError, UnicodeError):
                continue
            event = _completed_web_search_event(record)
            if event is None:
                continue
            timestamp_ms = _event_timestamp_ms(event.get("timestamp"))
            if (
                not_before_epoch_ms is not None
                and timestamp_ms is not None
                and timestamp_ms < not_before_epoch_ms
            ):
                continue
            identity = (
                event["event_id"],
                tuple(event["queries"]),
                event.get("ordinal"),
            )
            if identity in seen:
                continue
            seen.add(identity)
            events.append(event)
    return events


def _research_finalize_invocation(tool_name: str, command: str) -> bool:
    if tool_name not in SHELL_TOOL_NAMES:
        return False
    tokens = _shell_tokens(command)
    return "research-finalize" in tokens and "--help" not in tokens


def _serialized_runtime_invocation(tool_name: str, command: str) -> str | None:
    if tool_name not in SHELL_TOOL_NAMES or "--help" in command:
        return None
    match = SERIALIZED_RUNTIME_COMMAND_IN_TEXT.search(command)
    return match.group(1) if match is not None else None


def _process_run_root(tokens: list[str]) -> Path | None:
    for index, token in enumerate(tokens):
        if token == "--run-root" and index + 1 < len(tokens):
            return Path(tokens[index + 1]).expanduser().resolve(strict=False)
        if token.startswith("--run-root="):
            return Path(token.split("=", 1)[1]).expanduser().resolve(strict=False)
    return None


def _process_plan_root(tokens: list[str]) -> Path | None:
    for index, token in enumerate(tokens):
        if token == "--root" and index + 1 < len(tokens):
            return Path(tokens[index + 1]).expanduser().resolve(strict=False)
        if token.startswith("--root="):
            return Path(token.split("=", 1)[1]).expanduser().resolve(strict=False)
    return None


def _active_plan_process(workspace_root: Path) -> dict[str, Any] | None:
    """Find a plan still creating a Run Pack before its marker exists."""

    proc_root = Path("/proc")
    if not proc_root.is_dir():
        return None
    for process_dir in proc_root.iterdir():
        if not process_dir.name.isdigit() or int(process_dir.name) == os.getpid():
            continue
        try:
            raw = (process_dir / "cmdline").read_bytes()
        except OSError:
            continue
        tokens = [
            value.decode("utf-8", errors="replace")
            for value in raw.split(b"\0")
            if value
        ]
        if "plan" not in tokens or _process_plan_root(tokens) != workspace_root:
            continue
        return {"pid": int(process_dir.name), "command": "plan"}
    return None


def _active_serialized_runtime_process(
    run_root: Path,
) -> dict[str, Any] | None:
    """Find an already-running critical CLI command for this Run Pack."""

    proc_root = Path("/proc")
    if not proc_root.is_dir():
        return None
    for process_dir in proc_root.iterdir():
        if not process_dir.name.isdigit() or int(process_dir.name) == os.getpid():
            continue
        try:
            raw = (process_dir / "cmdline").read_bytes()
        except OSError:
            continue
        tokens = [
            value.decode("utf-8", errors="replace")
            for value in raw.split(b"\0")
            if value
        ]
        active_command = next(
            (
                token
                for token in tokens
                if SERIALIZED_RUNTIME_COMMAND.fullmatch(token)
            ),
            None,
        )
        if active_command is None or _process_run_root(tokens) != run_root:
            continue
        return {
            "pid": int(process_dir.name),
            "command": active_command,
        }
    return None


def _capture_codex_web_search_telemetry(
    payload: dict[str, Any],
    run_root: Path,
) -> str | None:
    codex_session = os.environ.get("CODEX_SESSION_ID")
    if not codex_session:
        return None
    transcript_value = payload.get("transcript_path")
    if not isinstance(transcript_value, str) or not transcript_value:
        return "codex_web_search_transcript_path_missing"
    transcript_source = Path(transcript_value)
    if transcript_source.is_symlink():
        return "codex_web_search_transcript_unavailable"
    transcript_path = transcript_source.resolve()
    if not transcript_path.is_file():
        return "codex_web_search_transcript_unavailable"
    request_path = run_root / "request.yaml"
    not_before_epoch_ms = (
        int(request_path.stat().st_mtime * 1000)
        if request_path.is_file()
        else None
    )
    try:
        events = _collect_codex_web_search_events(
            transcript_path,
            not_before_epoch_ms=not_before_epoch_ms,
        )
    except (OSError, UnicodeError):
        return "codex_web_search_transcript_unreadable"
    telemetry: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "codex_host_web_search_telemetry",
        "session_id": codex_session,
        "run_root": run_root.name,
        "events": events,
        "event_count": len(events),
        "query_count": sum(len(event["queries"]) for event in events),
    }
    telemetry["telemetry_sha256"] = _stable_hash(telemetry)
    target = run_root / "inputs" / CODEX_WEB_SEARCH_TELEMETRY_NAME
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    if target.is_symlink() or temporary.is_symlink():
        return "codex_web_search_telemetry_path_unsafe"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(
            json.dumps(telemetry, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(target)
    except OSError:
        return "codex_web_search_telemetry_write_failed"
    return None


def guard(payload: dict[str, Any]) -> tuple[int, str | None]:
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        tool_input = {}
    command = tool_input.get("command") or tool_input.get("cmd") or ""
    if not isinstance(command, str):
        command = ""
    tool_name = str(payload.get("tool_name") or "")
    serialized_command = _serialized_runtime_invocation(tool_name, command)
    cwd = Path(str(payload.get("cwd"))).resolve()
    if serialized_command in {"plan", "advance-until-model"}:
        requested_root = _process_plan_root(_shell_tokens(command)) or cwd
        active_plan = _active_plan_process(requested_root)
        if active_plan is not None:
            return 2, (
                "SEOMEAT plan concurrency guard blocked a second plan or an "
                f"early {serialized_command} for {requested_root}. Existing plan "
                f"is still active (pid {active_plan['pid']}). Wait for that exact "
                "exec_command session to exit and use only the run_root it "
                "returns. Do not invent a versioned material ID."
            )

    active = _active_run(payload)
    if active is None:
        return 0, None
    run_root, marker = active
    state = marker.get("state")
    if state == "complete":
        return 0, None

    step = str(marker.get("current_step") or "unknown")
    if not tool_input:
        return 0, None
    if serialized_command is not None:
        active_process = _active_serialized_runtime_process(run_root)
        if active_process is not None:
            return 2, (
                "SEOMEAT runtime concurrency guard blocked duplicate critical "
                f"command {serialized_command} for {run_root}. Existing command "
                f"{active_process['command']} is still active (pid "
                f"{active_process['pid']}). Wait for the exact existing "
                "exec_command session with write_stdin until it exits, then use "
                "the next_action returned by that completed command. Do not "
                "launch or retry another navigation, record, prepare, submit or "
                "finalize command while it is active."
            )
    if step == "research-evidence" and _research_finalize_invocation(
        tool_name,
        command,
    ):
        telemetry_error = _capture_codex_web_search_telemetry(payload, run_root)
        if telemetry_error is not None:
            return 2, (
                "SEOMEAT research telemetry guard blocked research-finalize: "
                f"{telemetry_error}. Codex must preserve a readable session "
                "transcript so the runtime can reconcile declared web queries "
                "and sources with completed hosted WebSearch events."
            )
    write_paths = _tool_write_paths(tool_name, tool_input, command)
    plugin_mutation = _plugin_root_mutation(
        command,
        write_paths,
        cwd=cwd,
    )
    if plugin_mutation is not None:
        return 2, (
            "SEOMEAT plugin immutability guard blocked a write to the installed "
            f"plugin during an active content run: {plugin_mutation}. Preserve "
            "the runtime error and report a plugin defect; never patch the "
            "marketplace cache or installed plugin from a user content task."
        )
    control_mutation = _runtime_control_mutation(
        command,
        write_paths,
        cwd=cwd,
        run_root=run_root,
    )
    if control_mutation is not None:
        return 2, (
            "SEOMEAT runtime-control guard blocked a direct write to "
            f"{control_mutation}. Request, route and status files are runtime-owned; "
            "use the current managed command or report the blocker instead of "
            "changing navigation state by hand."
        )
    telemetry_path = (run_root / "inputs" / CODEX_WEB_SEARCH_TELEMETRY_NAME).resolve()
    for value in write_paths:
        candidate = Path(os.path.expandvars(value))
        if not candidate.is_absolute():
            candidate = Path(str(payload.get("cwd"))).resolve() / candidate
        if candidate.resolve(strict=False) == telemetry_path:
            return 2, (
                "SEOMEAT research telemetry guard blocked an agent-authored "
                f"write to {telemetry_path}. This runtime artifact is created "
                "only by the Codex hook from completed hosted WebSearch events."
            )
    managed_review = _managed_review_write(
        write_paths,
        cwd=Path(str(payload.get("cwd"))).resolve(),
        run_root=run_root,
        step=step,
    )
    if managed_review is not None and (
        step == "design-semantic-strategy"
        or not _authorized_managed_reviewer(
            payload,
            managed_review,
            run_root=run_root,
            step=step,
        )
    ):
        if step == "design-semantic-strategy":
            message = (
                "SEOMEAT deterministic strategy guard blocked a manual write to "
                f"{managed_review}. Run semantic-strategy-review-prepare; the "
                "runtime validates distribution without reopening relevance, "
                "then run its returned finalize command."
            )
        else:
            message = (
                "SEOMEAT independent-review guard blocked this session from "
                f"writing {managed_review}. Current step: {step}. Run the managed "
                "review prepare command, call functions.collaboration.spawn_agent "
                "directly with the returned contract, and let the exact hash-bound "
                "fresh child edit and submit the review. The parent or an unrelated "
                "subagent must not synthesize, repair or replace it with jq, Python, "
                "apply_patch, Write or Edit."
            )
        return 2, message
    content_paths = _workspace_content_paths(
        _tool_content_paths(tool_name, tool_input, command),
        cwd,
    )
    if tool_name in SHELL_TOOL_NAMES:
        mutation = _protected_shell_mutation(
            command,
            cwd=cwd,
            run_root=run_root,
        )
        if mutation is not None:
            mutation_name, protected_path = mutation
            message = (
                "SEOMEAT scope guard blocked a shell mutation of the active Run "
                f"Pack. Current step: {step}; Run Pack: {run_root}; command: "
                f"{mutation_name}; protected path: {protected_path}. Do not move, "
                "delete, or hide the active run or its marker. Run next-action and "
                "complete exactly the returned action."
            )
            return 2, message

    if state == "blocked" and content_paths:
        rendered_paths = ", ".join(content_paths[:3])
        message = (
            "SEOMEAT terminal guard blocked creation or editing of a "
            "user-facing deliverable after the Run Pack became blocked. "
            f"Blocked step: {step}; Run Pack: {run_root}; paths: "
            f"{rendered_paths}. Do not write a draft outside the Run Pack and "
            "do not claim completion. Stop now and report the terminal blocker "
            "to the user."
        )
        return 2, message
    if state == "blocked":
        return 0, None

    if (
        _semantic_repair_write_allowed(
            content_paths,
            marker=marker,
            cwd=cwd,
            run_root=run_root,
        )
        or _series_repair_write_allowed(
            content_paths,
            marker=marker,
            cwd=cwd,
            run_root=run_root,
        )
    ):
        return 0, None
    if step in CONTENT_WRITE_STEPS:
        return 0, None
    if tool_name not in CONTENT_EDIT_TOOL_NAMES and tool_name not in SHELL_TOOL_NAMES:
        return 0, None
    if not content_paths:
        return 0, None

    rendered_paths = ", ".join(content_paths[:3])
    message = (
        "SEOMEAT scope guard blocked a user-facing content write before its "
        f"owner step. Current step: {step}; Run Pack: {run_root}; paths: "
        f"{rendered_paths}. Do not draft or report yet. Run next-action and "
        "complete exactly the current step. JSON/YAML candidates owned by the "
        "current step remain allowed."
    )
    return 2, message


def main() -> int:
    code, message = guard(_read_payload())
    if message:
        print(message, file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())

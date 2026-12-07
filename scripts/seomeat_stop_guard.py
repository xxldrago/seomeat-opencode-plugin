#!/usr/bin/env python3
"""Block a false Codex completion while this session owns an active Run Pack."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Any


MARKER_NAME = ".seomeat-active-run.json"
GUARD_STATE_NAME = ".seomeat-stop-guard-state.json"
UNBOUND_MARKER_MAX_AGE_SECONDS = 6 * 60 * 60
MAX_UNCHANGED_STOP_BLOCKS = 3
TEXT_HANDOFF_RECEIPT = "reports/text-handoff-receipt.json"
SERIALIZED_RUNTIME_COMMAND = re.compile(
    r"^(?:next-action|record-step|content-register|"
    r"text-handoff|telemetry-record|telemetry-report|"
    r"[a-z0-9-]+-(?:prepare|submit|finalize|merge|restore))$"
)


def _read_payload() -> dict[str, Any]:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, OSError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, UnicodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _stable_hash(value: dict[str, Any]) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _text_handoff_ready(run_root: Path, *, accepted_final: bool) -> bool:
    path = run_root / TEXT_HANDOFF_RECEIPT
    if path.is_symlink() or not path.is_file():
        return False
    receipt = _read_json(path)
    claimed = receipt.get("receipt_sha256")
    unhashed = dict(receipt)
    unhashed.pop("receipt_sha256", None)
    if claimed != _stable_hash(unhashed):
        return False
    if accepted_final and receipt.get("text_status") != "accepted_final":
        return False
    candidate_ref = receipt.get("candidate_ref")
    if not isinstance(candidate_ref, str) or not candidate_ref:
        return False
    relative = Path(candidate_ref)
    if relative.is_absolute() or ".." in relative.parts:
        return False
    candidate = (run_root / relative).resolve()
    if run_root not in candidate.parents or candidate.is_symlink() or not candidate.is_file():
        return False
    try:
        return (
            _sha256_file(candidate) == receipt.get("candidate_sha256")
            and candidate.stat().st_size == receipt.get("candidate_bytes")
        )
    except OSError:
        return False


def _run_has_recorded_text(run_root: Path) -> bool:
    for attempt_path in (run_root / "steps").glob("*/attempt-*.yaml"):
        attempt = _read_json(attempt_path)
        if not attempt:
            try:
                raw = attempt_path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            match = re.search(r"(?m)^candidate_ref:\s*['\"]?([^'\"\r\n]+)", raw)
            candidate_ref = match.group(1).strip() if match else None
        else:
            candidate_ref = attempt.get("candidate_ref")
        if not isinstance(candidate_ref, str) or not candidate_ref:
            continue
        candidate = (run_root / candidate_ref).resolve()
        if (
            run_root in candidate.parents
            and candidate.is_file()
            and candidate.suffix.casefold() in {".md", ".txt", ".html", ".htm", ".rst"}
        ):
            return True
    return False


def _unbound_marker_is_recent(marker: dict[str, Any]) -> bool:
    value = marker.get("updated_at")
    if not isinstance(value, str):
        return False
    try:
        updated = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - updated.astimezone(timezone.utc)).total_seconds()
    return 0 <= age <= UNBOUND_MARKER_MAX_AGE_SECONDS


def _active_run(payload: dict[str, Any]) -> tuple[Path, dict[str, Any]] | None:
    cwd_value = payload.get("cwd")
    if not isinstance(cwd_value, str) or not cwd_value:
        return None
    cwd = Path(cwd_value).resolve()
    marker_path = cwd / MARKER_NAME
    if marker_path.is_symlink() or not marker_path.is_file():
        return None
    marker = _read_json(marker_path)
    if marker.get("artifact_type") != "seomeat_active_run":
        return None

    marker_session = marker.get("session_id")
    hook_session = payload.get("session_id")
    if isinstance(marker_session, str) and marker_session:
        if marker_session != hook_session:
            return None
    elif not _unbound_marker_is_recent(marker):
        return None

    run_ref = marker.get("run_root")
    if not isinstance(run_ref, str) or not run_ref:
        return None
    relative = Path(run_ref)
    if relative.is_absolute() or ".." in relative.parts:
        return None
    run_root = (cwd / relative).resolve()
    if cwd not in run_root.parents:
        return None
    return run_root, marker


def _progress_fingerprint(run_root: Path, marker: dict[str, Any]) -> str:
    attempts: list[dict[str, Any]] = []
    try:
        attempt_paths = sorted((run_root / "steps").glob("*/attempt-*.yaml"))
    except OSError:
        attempt_paths = []
    for path in attempt_paths:
        try:
            stat = path.stat()
            attempts.append({
                "path": path.relative_to(run_root).as_posix(),
                "size": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
            })
        except (OSError, ValueError):
            continue
    owned_drafts: list[dict[str, Any]] = []
    draft_paths = [
        *sorted((run_root / "work").glob("**/*")),
        *sorted((run_root / "candidates").glob("**/*")),
    ]
    for path in draft_paths:
        if len(owned_drafts) >= 200 or not path.is_file() or path.is_symlink():
            continue
        try:
            stat = path.stat()
            owned_drafts.append({
                "path": path.relative_to(run_root).as_posix(),
                "size": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
            })
        except (OSError, ValueError):
            continue
    progress = {
        "run_root": str(run_root),
        "state": marker.get("state"),
        "current_action": marker.get("current_action"),
        "current_step": marker.get("current_step"),
        "attempts": attempts,
        "owned_drafts": owned_drafts,
    }
    encoded = json.dumps(
        progress,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _active_serialized_runtime_process(run_root: Path) -> dict[str, Any] | None:
    proc_root = Path("/proc")
    if not proc_root.is_dir():
        return None
    for process_dir in proc_root.iterdir():
        if not process_dir.name.isdigit() or int(process_dir.name) == os.getpid():
            continue
        try:
            tokens = [
                value.decode("utf-8", errors="replace")
                for value in (process_dir / "cmdline").read_bytes().split(b"\0")
                if value
            ]
        except OSError:
            continue
        command = next(
            (
                value
                for value in tokens
                if SERIALIZED_RUNTIME_COMMAND.fullmatch(value)
            ),
            None,
        )
        if command is None:
            continue
        for index, token in enumerate(tokens):
            if token == "--run-root" and index + 1 < len(tokens):
                candidate = Path(tokens[index + 1]).expanduser().resolve(
                    strict=False
                )
            elif token.startswith("--run-root="):
                candidate = Path(token.split("=", 1)[1]).expanduser().resolve(
                    strict=False
                )
            else:
                continue
            if candidate == run_root:
                return {"pid": int(process_dir.name), "command": command}
    return None


def _guard_state_path(payload: dict[str, Any]) -> Path | None:
    cwd_value = payload.get("cwd")
    if not isinstance(cwd_value, str) or not cwd_value:
        return None
    return Path(cwd_value).resolve() / GUARD_STATE_NAME


def _write_guard_state(
    path: Path,
    *,
    session_id: Any,
    fingerprint: str,
    unchanged_stop_blocks: int,
) -> bool:
    if path.is_symlink():
        return False
    temporary = path.with_name(f"{path.name}.tmp")
    if temporary.is_symlink():
        return False
    payload = {
        "schema_version": 1,
        "artifact_type": "seomeat_stop_guard_state",
        "session_id": session_id,
        "progress_fingerprint": fingerprint,
        "unchanged_stop_blocks": unchanged_stop_blocks,
    }
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=True, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(path)
    except OSError:
        return False
    return True


def guard(payload: dict[str, Any]) -> tuple[int, str | None]:
    active = _active_run(payload)
    if active is None:
        return 0, None
    run_root, marker = active
    state = marker.get("state")
    if state == "blocked" and (
        not _run_has_recorded_text(run_root)
        or _text_handoff_ready(run_root, accepted_final=False)
    ):
        return 0, None
    if (
        state == "complete"
        and (run_root / "reports" / "material-report.md").is_file()
        and _text_handoff_ready(run_root, accepted_final=True)
    ):
        return 0, None

    fingerprint = _progress_fingerprint(run_root, marker)
    state_path = _guard_state_path(payload)
    recursive_stop = payload.get("stop_hook_active") is True
    previous = (
        _read_json(state_path)
        if state_path is not None
        and state_path.is_file()
        and not state_path.is_symlink()
        else {}
    )
    same_session = previous.get("session_id") == payload.get("session_id")
    same_progress = (
        same_session
        and previous.get("progress_fingerprint") == fingerprint
    )
    previous_blocks = previous.get("unchanged_stop_blocks", 0)
    if not isinstance(previous_blocks, int) or previous_blocks < 0:
        previous_blocks = 0
    unchanged_stop_blocks = previous_blocks + 1 if same_progress else 1
    active_process = _active_serialized_runtime_process(run_root)
    if state_path is not None:
        stored = _write_guard_state(
            state_path,
            session_id=payload.get("session_id"),
            fingerprint=fingerprint,
            unchanged_stop_blocks=unchanged_stop_blocks,
        )
        if recursive_stop and not stored:
            # A recursive hook without a durable checkpoint must fail open so
            # a filesystem problem cannot create an unbounded continuation.
            return 0, None

    step = marker.get("current_step") or "unknown"
    message = (
        "SEOMEAT runtime is not terminal. Do not claim that a draft is completed, "
        "but never hide generated text from the user. If you answer now or the "
        "user asks to see the text, include the full latest text inline and label "
        "its exact runtime status; a file link alone is not a delivery. "
        f"Resume the Run Pack at {run_root}; current step: {step}. Execute this "
        "owner step now: create its candidate, validate it, and record the "
        "attempt with the runtime command from the existing step guide. Do not "
        "call next-action again while the run state is unchanged: that command "
        "is diagnostic and does not advance the step. Stop only after the "
        "attempt advances the run, next_action.action is done, or the runtime "
        "is terminal blocked. If this hook runs again after real progress, "
        "continue from the newly reported step. Do not repeat a progress or "
        "failure explanation and do not reread the same sealed artifact. Read "
        "the exact blocker codes from the latest attempt, modify the owned "
        "candidate now, and rerun its finalizer. This bounded continuation is "
        f"checkpoint {unchanged_stop_blocks}; investigate repeated no-progress "
        f"after checkpoint {MAX_UNCHANGED_STOP_BLOCKS}. This host safety counter "
        "is not a step execution, does "
        "not consume the step retry budget, and is never evidence that retries "
        "are exhausted. Do not report an exhausted step unless the authoritative "
        "Run Pack attempt or next-action explicitly says so."
    )
    if state == "complete" or (
        state == "blocked" and _run_has_recorded_text(run_root)
    ):
        message += (
            f" Before responding, run text-handoff --run-root {run_root} once "
            "and include its complete content field inline with the exact runtime "
            "status. The handoff receipt is required; a path alone is not enough."
        )
    if active_process is not None:
        message += (
            f" Runtime command {active_process['command']} is still active as pid "
            f"{active_process['pid']}; wait for its exact exec session instead of "
            "finishing or launching a duplicate command."
        )
    return 2, message


def main() -> int:
    code, message = guard(_read_payload())
    if message:
        print(message, file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())

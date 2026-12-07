from __future__ import annotations

import json
import os
import re
import shutil
import unicodedata
from collections.abc import Iterable
from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import fcntl as _fcntl
except ImportError:  # pragma: no cover - exercised on Windows
    _fcntl = None

try:
    import msvcrt as _msvcrt
except ImportError:  # pragma: no cover - exercised on POSIX
    _msvcrt = None

import yaml

from .language import (
    DEFAULT_RU_POLICY_ID,
    default_punctuation_usage,
    validate_language_profile,
)
from .onboarding_state import (
    checkpoint_onboarding_state,
    confirmed_profile_choice_facts,
    empty_onboarding_state,
    validate_onboarding_state,
)
from .research import (
    default_project_research_policy,
    default_research_profile,
    validate_research_profile,
)
from .style import (
    compile_style_instruction_pack,
    empty_style_policy,
    migrate_style_policy_semantics,
    style_policy_needs_semantic_migration,
    validate_style_policy,
    validate_style_source_snapshots,
    validate_style_transition,
)
from .utils import (
    atomic_write_text,
    confined_path,
    read_data,
    safe_identifier,
    sha256_file,
    stable_hash,
    write_json,
    write_yaml,
)


PROJECT_PACK_DIR = "project-pack"
RUNS_DIR = "runs"
CANONICAL_BRIEF = "PROJECT_BRIEF.md"
BRIEF_INDEX = "brief-index.yaml"
STORAGE_RECORD = "storage.yaml"
ONBOARDING_RECORD = "onboarding.yaml"
BRIEF_LOCK = ".super-uk-brief.lock"
BRIEF_STAGE = ".super-uk-brief-stage"
BRIEF_JOURNAL = ".super-uk-brief-transaction.json"
PROJECT_PACK_REPAIR_BACKUPS = ".super-uk-project-pack-repair-backups"
PROJECT_ROOT_PACK_BLOCKER = "root_points_to_project_pack_use_parent"

BUSINESS_VALUE_FIELDS = {
    "company",
    "products_and_services",
    "audiences",
    "offers",
    "proof",
    "restrictions",
    "competitors",
    "conversion_actions",
    "source_map",
    "inferences",
    "unresolved_questions",
    "editorial_intents",
}
BUSINESS_BRIEF_FIELDS = BUSINESS_VALUE_FIELDS | {"field_statuses"}
BUSINESS_GENERATION_FIELDS = (
    "company",
    "products_and_services",
    "audiences",
    "offers",
    "proof",
    "restrictions",
    "competitors",
    "conversion_actions",
    "inferences",
    "editorial_intents",
)
BUSINESS_FIELD_STATUSES = {"filled", "empty", "not_applicable"}
AUTHOR_BRIEF_FIELDS = {
    "allowed_authors",
    "first_person_policy",
    "composite_policy",
}
STORAGE_SCOPES = {
    "unverified_workspace",
    "conversation_workspace",
    "local_project_root",
    "chatgpt_project_source",
    "connected_source",
}
HOST_RECEIPT_OPERATIONS = {
    "chatgpt_project_source": "project_source_write",
    "connected_source": "connected_source_write",
}
HOST_SOURCE_PREFIXES = {
    "chatgpt_project_source": "project-source:",
    "connected_source": "connected-source:",
}

EDITORIAL_INTENT_TYPES = {
    "presentation", "structure", "voice", "format", "interaction", "other",
}
EDITORIAL_EXECUTION_POLICIES = {"adapt_flexibly", "exact_verbatim"}


def _has_substantive_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        return any(_has_substantive_value(item) for item in value.values())
    if isinstance(value, (list, tuple, set)):
        return any(_has_substantive_value(item) for item in value)
    return True


def resolve_business_field_statuses(business: dict[str, Any]) -> dict[str, str]:
    """Derive truthful field status while preserving an explicit N/A choice."""

    requested = business.get("field_statuses", {})
    if not isinstance(requested, dict):
        raise TypeError("business.field_statuses must be an object")
    unknown = sorted(set(requested) - BUSINESS_VALUE_FIELDS)
    if unknown:
        raise ValueError("unknown business field statuses: " + ",".join(unknown))
    invalid = sorted(
        field
        for field, status in requested.items()
        if status not in BUSINESS_FIELD_STATUSES
    )
    if invalid:
        raise ValueError("invalid business field statuses: " + ",".join(invalid))

    statuses: dict[str, str] = {}
    for field in sorted(BUSINESS_VALUE_FIELDS):
        value_is_filled = _has_substantive_value(business.get(field))
        if value_is_filled:
            statuses[field] = "filled"
        elif requested.get(field) == "not_applicable":
            statuses[field] = "not_applicable"
        else:
            statuses[field] = "empty"
    return statuses


def build_business_generation_context(business: dict[str, Any]) -> dict[str, Any]:
    """Return the only business projection that generation steps may consume."""

    statuses = resolve_business_field_statuses(business)
    values = {
        field: deepcopy(business[field])
        for field in BUSINESS_GENERATION_FIELDS
        if statuses[field] == "filled"
    }
    excluded = {
        field: statuses[field]
        for field in BUSINESS_GENERATION_FIELDS
        if statuses[field] != "filled"
    }
    context = {
        "schema_version": 1,
        "artifact_type": "business_generation_context",
        "profile_version": business.get("profile_version"),
        "brief_revision": business.get("brief_revision"),
        "field_statuses": {
            field: statuses[field] for field in BUSINESS_GENERATION_FIELDS
        },
        "included_fields": list(values),
        "excluded_fields": excluded,
        "values": values,
    }
    context["context_sha256"] = stable_hash(context)
    return context


def validate_editorial_intents(value: Any) -> list[str]:
    """Separate flexible editorial intent from exact/verbatim evidence demands."""

    if not isinstance(value, list):
        return ["editorial_intents_must_be_an_array"]
    blockers: list[str] = []
    seen_ids: set[str] = set()
    for position, item in enumerate(value, start=1):
        if not isinstance(item, dict):
            blockers.append(f"editorial_intent_not_object:{position}")
            continue
        intent_id = item.get("id")
        if not isinstance(intent_id, str) or not intent_id.strip():
            blockers.append(f"editorial_intent_id_invalid:{position}")
            continue
        if intent_id in seen_ids:
            blockers.append(f"editorial_intent_id_duplicate:{intent_id}")
        seen_ids.add(intent_id)
        if not isinstance(item.get("instruction"), str) or not item.get("instruction", "").strip():
            blockers.append(f"editorial_intent_instruction_invalid:{intent_id}")
        if item.get("intent_type") not in EDITORIAL_INTENT_TYPES:
            blockers.append(f"editorial_intent_type_invalid:{intent_id}")
        execution = item.get("execution_policy")
        if execution not in EDITORIAL_EXECUTION_POLICIES:
            blockers.append(f"editorial_intent_execution_policy_invalid:{intent_id}")
        expected_evidence = "verbatim_source_required" if execution == "exact_verbatim" else "verify_factual_payload_only"
        if item.get("evidence_policy") != expected_evidence:
            blockers.append(f"editorial_intent_evidence_policy_invalid:{intent_id}")
        if item.get("blocking_policy") != "facts_safety_or_impossibility_only":
            blockers.append(f"editorial_intent_blocking_policy_invalid:{intent_id}")
        if item.get("status") not in {"active", "inactive"}:
            blockers.append(f"editorial_intent_status_invalid:{intent_id}")
    return sorted(set(blockers))


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def validate_project_root(root: str | Path) -> Path:
    """Resolve a project root without ever accepting the Project Pack itself.

    ``project-pack`` is a reserved child directory.  Treating it as the root
    silently creates ``project-pack/project-pack`` plus misplaced locks and Run
    Packs, so this guard must run before any filesystem mutation.
    """

    project_root = Path(root).expanduser().resolve()
    if project_root.name.rstrip(" .").casefold() == PROJECT_PACK_DIR.casefold():
        raise ValueError(
            f"{PROJECT_ROOT_PACK_BLOCKER}:{project_root}; "
            "pass the parent project directory"
        )
    return project_root


def _sorted_relative_paths(paths: Iterable[Path], base: Path) -> list[Path]:
    """Sort paths by their canonical POSIX-relative spelling."""

    return sorted(paths, key=lambda path: path.relative_to(base).as_posix())


def _case_insensitive_path_collisions(paths: list[str]) -> list[str]:
    """Return deterministic collisions that would alias on common hosts."""

    seen: dict[str, str] = {}
    collisions: list[str] = []
    for relative in paths:
        canonical = unicodedata.normalize(
            "NFC", relative.replace("\\", "/")
        ).casefold()
        previous = seen.get(canonical)
        if previous is not None:
            collisions.append(f"{previous}|{relative}")
        else:
            seen[canonical] = relative
    return sorted(set(collisions))


def _manifest_file_paths(pack_root: Path) -> list[Path]:
    return [
        path
        for path in _sorted_relative_paths(pack_root.rglob("*"), pack_root)
        if path.is_file() and path.name != "manifest.json"
    ]


def _normalize_manifest_relative_path(value: Any) -> str:
    """Normalize a portable manifest path without weakening confinement."""

    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or "\x00" in value
    ):
        raise ValueError("manifest path must be a non-empty string")
    normalized = unicodedata.normalize("NFC", value.replace("\\", "/"))
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise ValueError("manifest path must be relative")
    parts = [part for part in normalized.split("/") if part not in {"", "."}]
    if not parts or any(part == ".." for part in parts):
        raise ValueError("manifest path escapes Project Pack")
    canonical = "/".join(parts)
    if canonical.casefold() == "manifest.json":
        raise ValueError("manifest cannot inventory itself")
    return canonical


def _canonical_inventory(
    entries: Any,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Return a path-keyed inventory, a stable list and validation errors."""

    if not isinstance(entries, list):
        return {}, [], ["project_pack_manifest_files_not_array"]
    inventory: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for position, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(f"project_pack_manifest_file_not_object:{position}")
            continue
        try:
            path = _normalize_manifest_relative_path(entry.get("path"))
        except ValueError:
            errors.append(f"project_pack_manifest_path_invalid:{position}")
            continue
        digest = entry.get("sha256")
        size = entry.get("size")
        if not isinstance(digest, str) or not re.fullmatch(r"[A-Fa-f0-9]{64}", digest):
            errors.append(f"project_pack_manifest_sha256_invalid:{path}")
            continue
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            errors.append(f"project_pack_manifest_size_invalid:{path}")
            continue
        if path in inventory:
            errors.append(f"project_pack_manifest_path_duplicate:{path}")
            continue
        inventory[path] = {"sha256": digest.casefold(), "size": size}
    canonical = [
        {"path": path, **inventory[path]}
        for path in sorted(inventory)
    ]
    return inventory, canonical, sorted(set(errors))


def _actual_inventory(
    pack_root: Path,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], list[str]]:
    files = _manifest_file_paths(pack_root)
    entries = [
        {
            "path": path.relative_to(pack_root).as_posix(),
            "sha256": sha256_file(path),
            "size": path.stat().st_size,
        }
        for path in files
    ]
    inventory, canonical, errors = _canonical_inventory(entries)
    relative_paths = [entry["path"] for entry in canonical]
    collisions = _case_insensitive_path_collisions(
        ["manifest.json", *relative_paths]
    )
    errors.extend(
        "project_pack_manifest_case_insensitive_path_collision:" + collision
        for collision in collisions
    )
    return inventory, canonical, sorted(set(errors))


def _inventory_diff(
    declared: dict[str, dict[str, Any]],
    actual: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    declared_paths = set(declared)
    actual_paths = set(actual)
    changed = [
        {
            "path": path,
            "declared": declared[path],
            "actual": actual[path],
        }
        for path in sorted(declared_paths & actual_paths)
        if declared[path] != actual[path]
    ]
    return {
        "missing_files": sorted(declared_paths - actual_paths),
        "unlisted_files": sorted(actual_paths - declared_paths),
        "changed_files": changed,
    }


def _project_identifier(name: str) -> str:
    normalized = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", normalized).strip("-").casefold()
    if not slug:
        slug = f"project-{stable_hash(name)[:10]}"
    return slug[:80]


def _atomic_write_yaml(path: Path, value: Any) -> None:
    serialized = yaml.safe_dump(value, allow_unicode=True, sort_keys=False)
    if yaml.safe_load(serialized) != value:
        raise ValueError("YAML semantic round-trip mismatch")
    atomic_write_text(path, serialized)


def _atomic_write_json(path: Path, value: Any) -> None:
    serialized = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if json.loads(serialized) != value:
        raise ValueError("JSON semantic round-trip mismatch")
    atomic_write_text(path, serialized)


def _atomic_copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    shutil.copyfile(source, temporary)
    os.replace(temporary, target)


def _acquire_project_lock(handle: Any) -> None:
    if _fcntl is not None:
        _fcntl.flock(handle.fileno(), _fcntl.LOCK_EX)
        return
    if _msvcrt is not None:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        _msvcrt.locking(handle.fileno(), _msvcrt.LK_LOCK, 1)
        return
    raise RuntimeError("project_lock_backend_unavailable")


def _release_project_lock(handle: Any) -> None:
    if _fcntl is not None:
        _fcntl.flock(handle.fileno(), _fcntl.LOCK_UN)
        return
    if _msvcrt is not None:
        handle.seek(0)
        _msvcrt.locking(handle.fileno(), _msvcrt.LK_UNLCK, 1)
        return
    raise RuntimeError("project_lock_backend_unavailable")


@contextmanager
def _project_brief_lock(project_root: Path):
    """Serialize brief revisions and recovery on POSIX and Windows."""

    project_root = validate_project_root(project_root)
    if not project_root.is_dir():
        raise FileNotFoundError(f"project_root_missing:{project_root}")
    lock_path = project_root / BRIEF_LOCK
    with lock_path.open("a+b") as handle:
        _acquire_project_lock(handle)
        try:
            yield
        finally:
            _release_project_lock(handle)


def _stage_root(project_root: Path) -> Path:
    return project_root / BRIEF_STAGE


def _discard_stage_unlocked(project_root: Path) -> None:
    stage_root = _stage_root(project_root)
    if stage_root.exists():
        shutil.rmtree(stage_root)


def _prepare_stage_unlocked(project_root: Path) -> Path:
    _discard_stage_unlocked(project_root)
    stage_root = _stage_root(project_root)
    stage_root.mkdir(parents=True)
    shutil.copytree(
        project_root / PROJECT_PACK_DIR,
        stage_root / PROJECT_PACK_DIR,
    )
    return stage_root


def _copy_staged_pack_unlocked(project_root: Path, stage_root: Path) -> None:
    staged_pack = stage_root / PROJECT_PACK_DIR
    live_pack = project_root / PROJECT_PACK_DIR
    verification = verify_project_manifest(stage_root)
    if verification["status"] != "pass":
        raise ValueError(
            "staged Project Pack manifest mismatch: "
            + ",".join(verification["blockers"])
        )
    staged_files = [
        path
        for path in _sorted_relative_paths(staged_pack.rglob("*"), staged_pack)
        if path.is_file()
    ]
    for source in staged_files:
        if source.name == "manifest.json":
            continue
        _atomic_copy(source, live_pack / source.relative_to(staged_pack))
    _atomic_copy(staged_pack / "manifest.json", live_pack / "manifest.json")
    live_verification = verify_project_manifest(project_root)
    if live_verification["status"] != "pass":
        raise ValueError(
            "committed Project Pack manifest mismatch: "
            + ",".join(live_verification["blockers"])
        )


def _recover_brief_transaction_unlocked(project_root: Path) -> None:
    """Finish an interrupted staged commit before serving project state."""

    journal_path = project_root / BRIEF_JOURNAL
    stage_root = _stage_root(project_root)
    if not journal_path.exists():
        _discard_stage_unlocked(project_root)
        return
    journal = read_data(journal_path)
    if journal.get("schema_version") != 1:
        raise ValueError("unsupported brief transaction journal")
    if journal.get("stage_ref") != BRIEF_STAGE:
        raise ValueError("brief transaction journal references an unsafe stage")
    if not stage_root.is_dir():
        raise ValueError("brief transaction stage is missing")
    staged_verification = verify_project_manifest(stage_root)
    if staged_verification["status"] != "pass":
        raise ValueError("brief transaction stage failed manifest verification")
    if staged_verification["pack_sha256"] != journal.get("next_pack_sha256"):
        raise ValueError("brief transaction stage does not match its journal")
    live_manifest_path = project_root / PROJECT_PACK_DIR / "manifest.json"
    live_manifest = read_data(live_manifest_path)
    manifest_sha_candidates = {
        journal.get("previous_manifest_sha256"),
        journal.get("next_manifest_sha256"),
    } - {None}
    if manifest_sha_candidates:
        if sha256_file(live_manifest_path) not in manifest_sha_candidates:
            raise ValueError("brief transaction journal is not bound to the live manifest")
    elif live_manifest.get("pack_sha256") not in {
        journal.get("previous_pack_sha256"),
        journal.get("next_pack_sha256"),
    }:
        raise ValueError("brief transaction journal is not bound to the live pack")
    live_project = read_data(project_root / PROJECT_PACK_DIR / "project.yaml")
    if int(live_project.get("brief_revision", -1)) not in {
        int(journal.get("previous_brief_revision", -2)),
        int(journal.get("next_brief_revision", -3)),
    }:
        raise ValueError("brief transaction revision is not bound to the live pack")
    _copy_staged_pack_unlocked(project_root, stage_root)
    journal_path.unlink()
    _discard_stage_unlocked(project_root)


def _commit_stage_unlocked(
    project_root: Path,
    stage_root: Path,
    *,
    operation: str,
    expected_revision: int | None,
    expected_manifest_sha256: str | None = None,
    expected_live_pack_sha256: str | None = None,
    allow_live_manifest_mismatch: bool = False,
) -> dict[str, Any]:
    verification = verify_project_manifest(stage_root)
    if verification["status"] != "pass":
        raise ValueError(
            "staged Project Pack manifest mismatch: "
            + ",".join(verification["blockers"])
        )
    live_manifest_path = project_root / PROJECT_PACK_DIR / "manifest.json"
    live_manifest_sha256 = sha256_file(live_manifest_path)
    if (
        expected_manifest_sha256 is not None
        and live_manifest_sha256 != expected_manifest_sha256
    ):
        raise ValueError("project pack manifest CAS conflict")
    live_verification = verify_project_manifest(project_root)
    if (
        expected_live_pack_sha256 is not None
        and live_verification.get("canonical_pack_sha256")
        != expected_live_pack_sha256
    ):
        raise ValueError("project pack inventory changed before staged commit")
    if live_verification["status"] != "pass" and not allow_live_manifest_mismatch:
        raise ValueError(
            "live Project Pack changed before staged commit: "
            + ",".join(live_verification["blockers"])
        )
    live_manifest = read_data(live_manifest_path)
    journal = {
        "schema_version": 1,
        "operation": operation,
        "stage_ref": BRIEF_STAGE,
        "expected_revision": expected_revision,
        "previous_brief_revision": int(
            read_data(project_root / PROJECT_PACK_DIR / "project.yaml").get(
                "brief_revision", 0
            )
        ),
        "next_brief_revision": int(
            read_data(stage_root / PROJECT_PACK_DIR / "project.yaml").get(
                "brief_revision", 0
            )
        ),
        "previous_pack_sha256": live_manifest.get("pack_sha256"),
        "next_pack_sha256": verification["pack_sha256"],
        "previous_manifest_sha256": live_manifest_sha256,
        "next_manifest_sha256": sha256_file(
            stage_root / PROJECT_PACK_DIR / "manifest.json"
        ),
        "prepared_at": utc_now(),
    }
    if (
        expected_revision is not None
        and journal["previous_brief_revision"] != expected_revision
    ):
        raise ValueError("staged commit expected revision does not match the live pack")
    _atomic_write_json(project_root / BRIEF_JOURNAL, journal)
    _copy_staged_pack_unlocked(project_root, stage_root)
    (project_root / BRIEF_JOURNAL).unlink()
    _discard_stage_unlocked(project_root)
    return read_data(project_root / PROJECT_PACK_DIR / "manifest.json")


def _merge_mapping(current: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    merged = dict(current)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_mapping(merged[key], value)
        else:
            merged[key] = value
    return merged


def _render_list(values: list[Any]) -> list[str]:
    if not values:
        return ["_Пока не зафиксировано._"]
    rendered: list[str] = []
    for value in values:
        if isinstance(value, dict):
            compact = yaml.safe_dump(
                value,
                allow_unicode=True,
                sort_keys=False,
                default_flow_style=True,
            ).strip()
            rendered.append(f"- {compact}")
        else:
            rendered.append(f"- {value}")
    return rendered


def _render_project_brief(
    project: dict[str, Any],
    business: dict[str, Any],
    authors: dict[str, Any],
    onboarding: dict[str, Any],
) -> str:
    snapshot = {
        "schema_version": 1,
        "artifact_type": "super_uk_project_brief",
        "project": project,
        "business": business,
        "authors": authors,
        "onboarding": onboarding,
    }
    company = business.get("company") or {}
    company_lines = _render_list(
        [{key: value} for key, value in company.items()]
    )
    facts_by_status = {
        status: [
            fact
            for fact in onboarding.get("facts", [])
            if isinstance(fact, dict) and fact.get("status") == status
        ]
        for status in ("confirmed", "inferred", "unknown")
    }
    sections = [
        (
            "Статус онбординга",
            _render_list([
                {"status": onboarding.get("status")},
                {"production_readiness": onboarding.get("production_readiness")},
                {"checkpoint_revision": onboarding.get("checkpoint_revision")},
                {"last_completed_batch": onboarding.get("last_completed_batch")},
                {"paused_reason": onboarding.get("paused_reason")},
            ]),
        ),
        ("Подтверждённые сведения", _render_list(facts_by_status["confirmed"])),
        ("Выведенные сведения", _render_list(facts_by_status["inferred"])),
        ("Неизвестные сведения", _render_list(facts_by_status["unknown"])),
        (
            "Оставшиеся группы вопросов",
            _render_list(onboarding.get("pending_question_groups", [])),
        ),
        ("Компания", company_lines),
        ("Продукты и услуги", _render_list(business.get("products_and_services", []))),
        ("Аудитории", _render_list(business.get("audiences", []))),
        ("Офферы", _render_list(business.get("offers", []))),
        ("Доказательства", _render_list(business.get("proof", []))),
        ("Ограничения", _render_list(business.get("restrictions", []))),
        ("Конкуренты", _render_list(business.get("competitors", []))),
        ("Конверсии", _render_list(business.get("conversion_actions", []))),
        ("Редакционные пожелания пользователя", _render_list(business.get("editorial_intents", []))),
        ("Авторы", _render_list(authors.get("allowed_authors", []))),
        ("Выводы, требующие подтверждения", _render_list(business.get("inferences", []))),
        ("Открытые вопросы", _render_list(business.get("unresolved_questions", []))),
        ("Источники фактов", _render_list(business.get("source_map", []))),
    ]
    lines = [
        "---",
        "artifact_type: super_uk_project_brief",
        "schema_version: 1",
        f"project_id: {project['project_id']}",
        f"brief_revision: {project['brief_revision']}",
        f"brief_status: {business.get('status', 'draft')}",
        f"project_status: {project.get('status', 'needs_context')}",
        f"onboarding_status: {onboarding.get('status', 'in_progress')}",
        f"production_readiness: {onboarding.get('production_readiness', 'needs_context')}",
        f"updated_at: {project['updated_at']}",
        "canonical: true",
        "---",
        "",
        f"# Бриф проекта: {project['name']}",
        "",
        (
            f"Каноническая ревизия: **{project['brief_revision']}**. "
            f"Статус проекта: **{project.get('status', 'needs_context')}**. "
            f"Онбординг: **{onboarding.get('status', 'in_progress')}**, "
            f"готовность: **{onboarding.get('production_readiness', 'needs_context')}**."
        ),
    ]
    for title, values in sections:
        lines.extend(["", f"## {title}", "", *values])
    lines.extend([
        "",
        "## Машиночитаемый снимок",
        "",
        "Этот блок позволяет восстановить Project Pack без истории исходного чата.",
        "",
        "```yaml",
        yaml.safe_dump(snapshot, allow_unicode=True, sort_keys=False).rstrip(),
        "```",
        "",
    ])
    return "\n".join(lines)


def _new_storage(scope: str, created_at: str) -> dict[str, Any]:
    if scope not in STORAGE_SCOPES:
        raise ValueError(f"unsupported storage scope: {scope}")
    local_shared = scope == "local_project_root"
    return {
        "schema_version": 1,
        "storage_scope": scope,
        "canonical_brief_ref": f"{PROJECT_PACK_DIR}/{CANONICAL_BRIEF}",
        "shared_source_ref": None,
        "cross_chat_ready": local_shared,
        "attested_brief_sha256": None,
        "attested_at": created_at if local_shared else None,
        "attestation_actor": "deterministic-runtime" if local_shared else None,
        "attestation_receipt": "local-project-root" if local_shared else None,
        "host_receipt_sha256": None,
        "host_verifier_id": None,
    }


def _brief_index(
    project_root: Path,
    project: dict[str, Any],
    business: dict[str, Any],
    storage: dict[str, Any],
    onboarding: dict[str, Any],
) -> dict[str, Any]:
    brief_path = project_root / PROJECT_PACK_DIR / CANONICAL_BRIEF
    brief_sha256 = sha256_file(brief_path)
    scope = storage.get("storage_scope")
    if scope == "local_project_root":
        cross_chat_ready = (
            bool(storage.get("cross_chat_ready"))
            and storage.get("attested_brief_sha256") == brief_sha256
        )
    elif scope in HOST_RECEIPT_OPERATIONS:
        # This deterministic build has no pinned host trust anchor. A task-side
        # receipt must therefore remain pending/fail-closed.
        cross_chat_ready = False
    else:
        cross_chat_ready = False
    return {
        "schema_version": 1,
        "artifact_type": "super_uk_project_brief_index",
        "project_id": project["project_id"],
        "project_name": project["name"],
        "brief_revision": project["brief_revision"],
        "brief_status": business.get("status", "draft"),
        "project_status": project.get("status", "needs_context"),
        "onboarding_status": onboarding.get("status", "in_progress"),
        "onboarding_checkpoint_revision": onboarding.get("checkpoint_revision", 0),
        "production_readiness": onboarding.get("production_readiness", "needs_context"),
        "onboarding_state_sha256": onboarding.get("state_sha256"),
        "canonical_brief_ref": storage["canonical_brief_ref"],
        "canonical_brief_sha256": brief_sha256,
        "storage_scope": storage["storage_scope"],
        "shared_source_ref": storage.get("shared_source_ref"),
        "cross_chat_ready": cross_chat_ready,
        "updated_at": project["updated_at"],
    }


def _brief_handoff(project_root: Path, index: dict[str, Any]) -> dict[str, Any]:
    result = dict(index)
    result["canonical_brief_absolute_ref"] = str(
        (project_root / PROJECT_PACK_DIR / CANONICAL_BRIEF).resolve()
    )
    return result


def _reset_external_storage_attestation(storage: dict[str, Any]) -> None:
    if storage.get("storage_scope") == "local_project_root":
        return
    storage["cross_chat_ready"] = False
    storage["attested_brief_sha256"] = None
    storage["attested_at"] = None
    storage["attestation_actor"] = None
    storage["attestation_receipt"] = None
    storage["host_receipt_sha256"] = None
    storage["host_verifier_id"] = None


def _unique_texts(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(
        item.strip()
        for item in value
        if isinstance(item, str) and item.strip()
    ))


def _onboarding_projection_envelope(
    facts: dict[str, dict[str, Any]],
    choices: dict[str, Any],
) -> dict[str, Any]:
    sources = [
        {
            "fact_id": fact_id,
            "source_ref": str(facts[fact_id].get("source_ref", "")),
            "value_sha256": stable_hash(facts[fact_id].get("value")),
        }
        for fact_id in sorted(facts)
    ]
    return {
        "schema_version": 1,
        "source_facts": sources,
        "source_facts_sha256": stable_hash(sources),
        "choices": choices,
    }


def _versioned_profile_update(
    current: dict[str, Any],
    candidate: dict[str, Any],
) -> dict[str, Any] | None:
    if candidate == current:
        return None
    version = current.get("profile_version", 1)
    candidate["profile_version"] = (
        version + 1
        if isinstance(version, int) and not isinstance(version, bool) and version >= 1
        else 1
    )
    return candidate


def _onboarding_profile_projection_plan(
    pack_root: Path,
    onboarding: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Build deterministic authoritative profile updates from confirmed facts."""

    fact_blockers = validate_onboarding_state(onboarding)
    if fact_blockers:
        return {}, [f"onboarding_projection:{value}" for value in fact_blockers]
    facts = confirmed_profile_choice_facts(onboarding)
    updates: dict[str, dict[str, Any]] = {}
    blockers: list[str] = []

    research_fact = facts.get("research_preferences")
    projection_fact = facts.get("public_projection")
    if research_fact is not None or projection_fact is not None:
        relative = "profiles/research/default.yaml"
        path = pack_root / relative
        if not path.is_file():
            blockers.append("onboarding_research_profile_missing")
        else:
            current = read_data(path)
            candidate = deepcopy(current)
            projection_facts: dict[str, dict[str, Any]] = {}
            choices: dict[str, Any] = {}
            if research_fact is not None:
                value = research_fact.get("value")
                if not isinstance(value, dict):
                    blockers.append("onboarding_research_choices_object_required")
                else:
                    projection_facts["research_preferences"] = research_fact
                    preferences = candidate.setdefault("project_preferences", {})
                    list_mappings = {
                        "preferred_source_classes": "preferred_source_classes",
                        "applies_to": "claim_types",
                        "excluded_as_evidence": "excluded_source_classes",
                        "languages": "search_languages",
                        "regions": "search_regions",
                        "preferred_domains": "preferred_domains",
                        "excluded_domains": "excluded_domains",
                        "search_languages": "search_languages",
                        "search_regions": "search_regions",
                    }
                    for source_field, target_field in list_mappings.items():
                        if source_field in value:
                            normalized = _unique_texts(value[source_field])
                            preferences[target_field] = normalized
                            choices[target_field] = normalized
                    months = value.get("max_age_months")
                    if isinstance(months, int) and not isinstance(months, bool):
                        preferences["max_age_months"] = months
                        preferences["max_age_days"] = months * 30
                        choices["max_age_months"] = months
                    days = value.get("max_age_days")
                    if isinstance(days, int) and not isinstance(days, bool):
                        preferences["max_age_days"] = days
                        choices["max_age_days"] = days
                    domain_rules = value.get("required_domains_by_claim_type")
                    if isinstance(domain_rules, dict):
                        normalized_rules = {
                            str(claim_type).strip(): _unique_texts(domains)
                            for claim_type, domains in sorted(domain_rules.items())
                        }
                        preferences["required_domains_by_claim_type"] = normalized_rules
                        choices["required_domains_by_claim_type"] = normalized_rules
                    text_mappings = {
                        "competitor_blogs_use": "competitor_blogs_use",
                        "older_fundamental_research": "older_source_policy",
                    }
                    for source_field, target_field in text_mappings.items():
                        if source_field in value:
                            normalized = str(value[source_field]).strip()
                            preferences[target_field] = normalized
                            choices[target_field] = normalized
            if projection_fact is not None:
                value = projection_fact.get("value")
                if not isinstance(value, dict):
                    blockers.append("onboarding_public_projection_object_required")
                else:
                    projection_facts["public_projection"] = projection_fact
                    projection = candidate.setdefault("public_projection", {})
                    projection["enabled"] = value.get("enabled")
                    projection["format"] = value.get("format")
                    projection["selection_status"] = "explicit_user_choice"
                    projection["scope"] = "material_claims_only"
                    if "rules" in value:
                        projection["presentation_rules"] = _unique_texts(
                            value["rules"]
                        )
                    choices["public_projection"] = {
                        "enabled": projection["enabled"],
                        "format": projection["format"],
                        "presentation_rules": list(
                            projection.get("presentation_rules", [])
                        ),
                    }
            if projection_facts and not blockers:
                candidate["status"] = "configured"
                candidate["onboarding_projection"] = (
                    _onboarding_projection_envelope(projection_facts, choices)
                )
                update = _versioned_profile_update(current, candidate)
                if update is not None:
                    research_blockers = validate_research_profile(update)
                    if research_blockers:
                        blockers.extend(
                            f"onboarding_research_projection_invalid:{value}"
                            for value in research_blockers
                        )
                    else:
                        updates[relative] = update

    language_fact = facts.get("language_and_channels")
    punctuation_fact = facts.get("punctuation_usage")
    if language_fact is not None or punctuation_fact is not None:
        project = read_data(pack_root / "project.yaml")
        language_value = (
            language_fact.get("value")
            if isinstance(language_fact, dict)
            else {}
        )
        language_code = str(
            language_value.get("language")
            if isinstance(language_value, dict)
            else ""
        ).strip() or str(project.get("primary_language", "ru"))
        language_root = language_code.casefold().split("-")[0]
        language_dir = pack_root / "profiles/language"
        candidates = [
            path
            for path in _sorted_relative_paths(
                language_dir.glob("*.yaml"), language_dir
            )
            if str(read_data(path).get("language", "")).casefold().split("-")[0]
            == language_root
        ]
        if not candidates:
            blockers.append(f"onboarding_language_profile_missing:{language_root}")
        else:
            target = next(
                (path for path in candidates if path.name == "default.yaml"),
                candidates[0],
            )
            relative = target.relative_to(pack_root).as_posix()
            current = read_data(target)
            candidate = deepcopy(current)
            projection_facts = {}
            choices = {}
            if language_fact is not None:
                value = language_fact.get("value")
                if not isinstance(value, dict):
                    blockers.append("onboarding_language_choices_object_required")
                else:
                    projection_facts["language_and_channels"] = language_fact
                    candidate["language"] = language_code
                    brand_raw = value.get("brand_spelling")
                    brands = (
                        [brand_raw.strip()]
                        if isinstance(brand_raw, str) and brand_raw.strip()
                        else _unique_texts(brand_raw)
                    )
                    terms = _unique_texts(value.get("terms_first_use_explanation"))
                    previous_choices = (
                        current.get("onboarding_projection", {}).get("choices", {})
                        if isinstance(current.get("onboarding_projection"), dict)
                        else {}
                    )
                    previous_brands = set(previous_choices.get("brand_spellings", []))
                    previous_terms = set(
                        previous_choices.get("first_use_explanation_terms", [])
                    )
                    candidate["approved_brands"] = list(dict.fromkeys([
                        *(
                            item
                            for item in current.get("approved_brands", [])
                            if item not in previous_brands
                        ),
                        *brands,
                    ]))
                    candidate["approved_foreign_terms"] = list(dict.fromkeys([
                        *(
                            item
                            for item in current.get("approved_foreign_terms", [])
                            if item not in previous_terms
                        ),
                        *terms,
                    ]))
                    candidate["first_use_explanation_terms"] = terms
                    choices["brand_spellings"] = brands
                    choices["first_use_explanation_terms"] = terms
                    for field in (
                        "avoid_unnecessary_anglicisms",
                        "preserve_official_product_names",
                    ):
                        if field in value:
                            candidate[field] = value[field]
                            choices[field] = value[field]
                    if "channels" in value:
                        channels = _unique_texts(value["channels"])
                        candidate["channels"] = channels
                        choices["channels"] = channels
            if punctuation_fact is not None:
                value = punctuation_fact.get("value")
                if not isinstance(value, dict):
                    blockers.append("onboarding_punctuation_choice_object_required")
                else:
                    projection_facts["punctuation_usage"] = punctuation_fact
                    candidate["punctuation_usage"] = deepcopy(value)
                    choices["punctuation_usage"] = deepcopy(value)
            if projection_facts and not blockers:
                candidate["onboarding_projection"] = (
                    _onboarding_projection_envelope(projection_facts, choices)
                )
                update = _versioned_profile_update(current, candidate)
                if update is not None:
                    language_blockers = validate_language_profile(update)
                    if language_blockers:
                        blockers.extend(
                            f"onboarding_language_projection_invalid:{value}"
                            for value in language_blockers
                        )
                    else:
                        updates[relative] = update
    return updates, sorted(set(blockers))


def _apply_onboarding_profile_projection(
    pack_root: Path,
    onboarding: dict[str, Any],
) -> list[str]:
    updates, blockers = _onboarding_profile_projection_plan(pack_root, onboarding)
    if blockers:
        return blockers
    for relative, profile in updates.items():
        _atomic_write_yaml(pack_root / relative, profile)
    remaining, consistency_blockers = _onboarding_profile_projection_plan(
        pack_root, onboarding
    )
    if remaining:
        consistency_blockers.extend(
            f"onboarding_profile_projection_stale:{relative}"
            for relative in sorted(remaining)
        )
    return sorted(set(consistency_blockers))


def _onboarding_profile_consistency_blockers(
    pack_root: Path,
    onboarding: dict[str, Any],
) -> list[str]:
    updates, blockers = _onboarding_profile_projection_plan(pack_root, onboarding)
    blockers.extend(
        f"onboarding_profile_projection_stale:{relative}"
        for relative in sorted(updates)
    )
    return sorted(set(blockers))


def _validate_current_pack_files(project_root: Path) -> None:
    """Validate invariants shared by runtime updates and the JSON schema."""

    pack_root = project_root / PROJECT_PACK_DIR
    project = read_data(pack_root / "project.yaml")
    business = read_data(pack_root / "business-profile.yaml")
    authors = read_data(pack_root / "authors.yaml")
    storage = read_data(pack_root / STORAGE_RECORD)
    onboarding = read_data(pack_root / ONBOARDING_RECORD)
    index = read_data(pack_root / BRIEF_INDEX)
    from .knowledge import validate_knowledge_index

    knowledge_path = pack_root / "knowledge" / "index.json"
    if not knowledge_path.is_file():
        raise ValueError("Project Pack knowledge index is missing")
    knowledge_index = read_data(knowledge_path)
    knowledge_blockers = validate_knowledge_index(knowledge_index)
    if knowledge_blockers:
        raise ValueError(
            "Project Pack knowledge index is invalid: "
            + ",".join(knowledge_blockers)
        )
    for entry in knowledge_index["entries"]:
        snapshot = confined_path(pack_root, entry["snapshot_ref"])
        if not snapshot.is_file():
            raise ValueError(
                f"Project Pack knowledge snapshot is missing: {entry['source_id']}"
            )
        if (
            sha256_file(snapshot) != entry["sha256"]
            or snapshot.stat().st_size != entry["size_bytes"]
        ):
            raise ValueError(
                f"Project Pack knowledge snapshot is stale: {entry['source_id']}"
            )
    route_path = pack_root / "profiles/routes/default.yaml"
    research_path = pack_root / "profiles/research/default.yaml"
    visual_path = pack_root / "profiles/visual/default.yaml"
    required_profile_paths = [route_path, research_path, visual_path]
    for profile_type in ("style", "humanization", "language"):
        profile_path = pack_root / "profiles" / profile_type / "default.yaml"
        required_profile_paths.append(profile_path)
    missing_profiles = [
        path.relative_to(pack_root).as_posix()
        for path in required_profile_paths
        if not path.is_file()
    ]
    if missing_profiles:
        raise ValueError(
            "Project Pack profiles are incomplete: " + ",".join(missing_profiles)
        )
    route_profile = read_data(route_path)
    research_profile = read_data(research_path)
    style_dir = pack_root / "profiles" / "style"
    style_paths = _sorted_relative_paths(style_dir.glob("*.yaml"), style_dir)
    if not style_paths:
        raise ValueError("Project Pack requires at least one Style Policy v2")
    for style_path in style_paths:
        style_profile = read_data(style_path)
        style_blockers = validate_style_policy(style_profile)
        if not style_blockers:
            style_blockers.extend(
                validate_style_source_snapshots(style_profile, pack_root)
            )
        if style_blockers:
            relative = style_path.relative_to(pack_root).as_posix()
            raise ValueError(
                f"invalid Style Policy v2 at {relative}: "
                + ",".join(style_blockers)
            )
    if project.get("schema_version") != 1 or business.get("schema_version") != 1:
        raise ValueError("unsupported Project Pack schema version")
    safe_identifier(str(project.get("project_id", "")), "project_id")
    if project.get("canonical_brief_ref") != f"{PROJECT_PACK_DIR}/{CANONICAL_BRIEF}":
        raise ValueError("project canonical brief ref is invalid")
    if int(project.get("brief_revision", -1)) != int(business.get("brief_revision", -2)):
        raise ValueError("project and business brief revisions differ")
    if business.get("status") not in {"draft", "ready", "approved"}:
        raise ValueError("business brief status is invalid")
    if business.get("field_statuses") != resolve_business_field_statuses(business):
        raise ValueError("business field statuses do not match their values")
    onboarding_blockers = validate_onboarding_state(onboarding)
    if onboarding_blockers:
        raise ValueError(
            "Project Pack onboarding state is invalid: "
            + ",".join(onboarding_blockers)
        )
    profile_consistency_blockers = _onboarding_profile_consistency_blockers(
        pack_root, onboarding
    )
    if (
        onboarding.get("production_readiness") == "ready"
        and profile_consistency_blockers
    ):
        raise ValueError(
            "onboarding choices are not projected to authoritative profiles: "
            + ",".join(profile_consistency_blockers)
        )
    expected_project_status = (
        "ready"
        if onboarding.get("production_readiness") == "ready"
        and business.get("status") in {"ready", "approved"}
        and not business.get("unresolved_questions")
        else "needs_context"
    )
    if project.get("status") != expected_project_status:
        raise ValueError("project readiness does not match onboarding and brief state")
    editorial_intent_blockers = validate_editorial_intents(business.get("editorial_intents"))
    if editorial_intent_blockers:
        raise ValueError("editorial intents are invalid: " + ",".join(editorial_intent_blockers))
    if not isinstance(authors.get("allowed_authors"), list) or not all(
        isinstance(author, str) and author.strip()
        for author in authors.get("allowed_authors", [])
    ):
        raise ValueError("allowed authors must be non-empty strings")
    if authors.get("first_person_policy") != "requires_author_confirmation":
        raise ValueError("first-person author policy is invalid")
    if authors.get("composite_policy") != "neutral_or_disclosed_composite":
        raise ValueError("composite author policy is invalid")
    expected_route_profile = {
        "schema_version": 1,
        "profile_version": route_profile.get("profile_version"),
        "active_mode": route_profile.get("active_mode"),
        "max_step_executions": 3,
        "publication": "handoff_only",
        "ab_tests": "optional_offer",
    }
    if route_profile != expected_route_profile:
        raise ValueError(
            "route profile may contain only routing preferences and protected limits"
        )
    if (
        isinstance(route_profile.get("profile_version"), bool)
        or not isinstance(route_profile.get("profile_version"), int)
        or route_profile["profile_version"] < 1
        or route_profile.get("active_mode") not in {"standard", "simple"}
    ):
        raise ValueError("route profile is invalid")
    research_blockers = validate_research_profile(research_profile)
    if research_blockers:
        raise ValueError("research profile is invalid: " + ",".join(research_blockers))
    language_dir = pack_root / "profiles/language"
    language_paths = _sorted_relative_paths(
        language_dir.glob("*.yaml"), language_dir
    )
    if not language_paths:
        raise ValueError("at least one language profile is required")
    for language_path in language_paths:
        language_blockers = validate_language_profile(read_data(language_path))
        if language_blockers:
            raise ValueError(
                f"language profile {language_path.name} is invalid: "
                + ",".join(language_blockers)
            )
    if storage.get("storage_scope") not in STORAGE_SCOPES:
        raise ValueError("storage scope is invalid")
    if storage.get("canonical_brief_ref") != f"{PROJECT_PACK_DIR}/{CANONICAL_BRIEF}":
        raise ValueError("storage canonical brief ref is invalid")
    brief_sha256 = sha256_file(pack_root / CANONICAL_BRIEF)
    expected_brief = _render_project_brief(project, business, authors, onboarding)
    if (pack_root / CANONICAL_BRIEF).read_text(encoding="utf-8") != expected_brief:
        raise ValueError("canonical brief does not match Project Pack state")
    scope = storage.get("storage_scope")
    if scope in {"unverified_workspace", "conversation_workspace"} and storage.get(
        "cross_chat_ready"
    ):
        raise ValueError("non-shared storage cannot be cross-chat ready")
    if scope == "local_project_root":
        if not storage.get("cross_chat_ready") or storage.get(
            "attested_brief_sha256"
        ) != brief_sha256:
            raise ValueError("local project storage is not bound to the current brief")
    if scope in HOST_RECEIPT_OPERATIONS and storage.get("cross_chat_ready"):
        raise ValueError(
            "host storage cannot be cross-chat ready without a pinned trust anchor"
        )
    expected_index = _brief_index(
        project_root,
        project,
        business,
        storage,
        onboarding,
    )
    if index != expected_index:
        raise ValueError("brief index does not match the canonical brief")


def _validate_host_storage_receipt(
    receipt: dict[str, Any],
    *,
    project: dict[str, Any],
    brief_sha256: str,
) -> dict[str, Any]:
    if not isinstance(receipt, dict):
        raise TypeError("host receipt must be an object")
    required = {
        "schema_version",
        "receipt_type",
        "provider",
        "operation",
        "storage_scope",
        "project_id",
        "source_id",
        "source_ref",
        "brief_sha256",
        "written_at",
        "actor",
        "receipt_id",
        "verification_status",
    }
    missing = sorted(required - set(receipt))
    if missing:
        raise ValueError("host receipt is incomplete: " + ",".join(missing))
    unknown = sorted(set(receipt) - required)
    if unknown:
        raise ValueError("host receipt has unknown fields: " + ",".join(unknown))
    if receipt.get("schema_version") != 1:
        raise ValueError("host receipt schema_version must be 1")
    if receipt.get("receipt_type") != "host_source_write_receipt":
        raise ValueError("unsupported host receipt type")
    scope = receipt.get("storage_scope")
    if scope not in HOST_RECEIPT_OPERATIONS:
        raise ValueError("host receipt storage scope is not cross-chat capable")
    if receipt.get("operation") != HOST_RECEIPT_OPERATIONS[scope]:
        raise ValueError("host receipt operation does not match storage scope")
    if receipt.get("verification_status") != "verified":
        raise ValueError("host receipt is not verified")
    if receipt.get("project_id") != project.get("project_id"):
        raise ValueError("host receipt targets a different project")
    if receipt.get("brief_sha256") != brief_sha256:
        raise ValueError("host receipt targets a stale brief revision")
    normalized: dict[str, Any] = dict(receipt)
    for field in ("provider", "source_id", "source_ref", "actor", "receipt_id"):
        value = normalized.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"host receipt {field} is required")
        normalized[field] = value.strip()
    safe_identifier(normalized["source_id"], "source_id")
    safe_identifier(normalized["receipt_id"], "receipt_id")
    prefix = HOST_SOURCE_PREFIXES[scope]
    expected_source_ref = prefix + normalized["source_id"]
    if normalized["source_ref"] != expected_source_ref:
        raise ValueError(
            "host receipt source_ref must be a bound host source identifier"
        )
    if normalized["source_ref"].startswith(("sandbox:", "file:", "/")):
        raise ValueError("local or sandbox refs cannot prove shared storage")
    try:
        written_at = datetime.fromisoformat(str(normalized["written_at"]).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError("host receipt written_at must be ISO-8601") from exc
    if written_at.tzinfo is None:
        raise ValueError("host receipt written_at must include a timezone")
    normalized["written_at"] = written_at.isoformat()
    return normalized


def _sync_brief_artifacts(project_root: Path, *, render_brief: bool = True) -> dict[str, Any]:
    pack_root = project_root / PROJECT_PACK_DIR
    project = read_data(pack_root / "project.yaml")
    business = read_data(pack_root / "business-profile.yaml")
    authors = read_data(pack_root / "authors.yaml")
    storage = read_data(pack_root / STORAGE_RECORD)
    onboarding = read_data(pack_root / ONBOARDING_RECORD)
    brief_path = pack_root / CANONICAL_BRIEF
    if render_brief:
        atomic_write_text(
            brief_path,
            _render_project_brief(project, business, authors, onboarding),
        )
        if storage.get("storage_scope") == "local_project_root":
            storage["cross_chat_ready"] = True
            storage["attested_brief_sha256"] = sha256_file(brief_path)
            storage["attested_at"] = project["updated_at"]
            _atomic_write_yaml(pack_root / STORAGE_RECORD, storage)
    index = _brief_index(
        project_root,
        project,
        business,
        storage,
        onboarding,
    )
    _atomic_write_yaml(pack_root / BRIEF_INDEX, index)
    return _brief_handoff(project_root, index)


def init_project(
    root: str | Path,
    name: str,
    language: str = "ru",
    *,
    project_id: str | None = None,
    storage_scope: str = "unverified_workspace",
) -> dict[str, Any]:
    project_root = validate_project_root(root)
    pack_root = project_root / PROJECT_PACK_DIR
    if pack_root.exists():
        raise FileExistsError(f"Project Pack already exists: {pack_root}")
    project_root.mkdir(parents=True, exist_ok=True)
    for relative in (
        "profiles/style",
        "profiles/humanization",
        "profiles/visual",
        "profiles/language",
        "profiles/routes",
        "profiles/research",
        "series",
        "changes",
        "training",
        "training/style-sources",
        "knowledge",
        "knowledge/sources",
        "brief-history",
    ):
        (pack_root / relative).mkdir(parents=True, exist_ok=True)
    (project_root / RUNS_DIR).mkdir(parents=True, exist_ok=True)

    created_at = utc_now()
    project = {
        "schema_version": 1,
        "project_id": safe_identifier(project_id, "project_id") if project_id else _project_identifier(name),
        "name": name,
        "default_mode": "standard",
        "primary_language": language,
        "created_at": created_at,
        "updated_at": created_at,
        "status": "needs_context",
        "brief_revision": 0,
        "canonical_brief_ref": f"{PROJECT_PACK_DIR}/{CANONICAL_BRIEF}",
        "allowed_content_families": ["article", "commercial", "rating"],
        "auto_publish": False,
    }
    business = {
        "schema_version": 1,
        "profile_version": 1,
        "company": {},
        "products_and_services": [],
        "audiences": [],
        "offers": [],
        "proof": [],
        "restrictions": [],
        "competitors": [],
        "conversion_actions": [],
        "source_map": [],
        "inferences": [],
        "unresolved_questions": [],
        "editorial_intents": [],
        "field_statuses": {
            field: "empty" for field in sorted(BUSINESS_VALUE_FIELDS)
        },
        "status": "draft",
        "brief_revision": 0,
        "updated_at": created_at,
    }
    authors = {
        "schema_version": 1,
        "profile_version": 1,
        "allowed_authors": [],
        "first_person_policy": "requires_author_confirmation",
        "composite_policy": "neutral_or_disclosed_composite",
    }
    language_profile = {
        "schema_version": 1,
        "profile_version": 1,
        "language": language,
        "approved_foreign_terms": [],
        "approved_brands": [],
        "unwanted_anglicisms": [],
        "calque_watchlist": [],
        "typography_policy_id": (
            DEFAULT_RU_POLICY_ID
            if str(language).lower().split("-")[0] == "ru"
            else None
        ),
        "agent_native_review_required": True,
    }
    punctuation_usage = default_punctuation_usage(language)
    if punctuation_usage is not None:
        language_profile["punctuation_usage"] = punctuation_usage
    style_profile = empty_style_policy(language)
    humanization_profile = {
        "schema_version": 1,
        "profile_version": 1,
        "status": "neutral",
        "language": language,
        "blind_first_review": True,
        "preserve": ["facts", "semantics", "structure", "citations", "genre"],
        "forbidden_inventions": [
            "clients", "tests", "studies", "personal_events", "results", "quotes"
        ],
        "watchlist": [],
        "good_examples": [],
        "bad_examples": [],
        "training_sources": [],
    }
    route_profile = {
        "schema_version": 1,
        "profile_version": 1,
        "active_mode": "standard",
        "max_step_executions": 3,
        "publication": "handoff_only",
        "ab_tests": "optional_offer",
    }
    research_profile = default_research_profile()
    visual_profile = {
        "schema_version": 1,
        "profile_version": 1,
        "status": "neutral",
        "palette": [],
        "typography": {},
        "raster": {},
        "svg": {},
        "charts": {},
        "logo_rules": {},
        "good_examples": [],
        "bad_examples": [],
    }

    write_yaml(pack_root / "project.yaml", project)
    write_yaml(pack_root / "business-profile.yaml", business)
    write_yaml(pack_root / "authors.yaml", authors)
    write_yaml(pack_root / "profiles/style/default.yaml", style_profile)
    write_yaml(pack_root / "profiles/humanization/default.yaml", humanization_profile)
    write_yaml(pack_root / "profiles/language/default.yaml", language_profile)
    write_yaml(pack_root / "profiles/routes/default.yaml", route_profile)
    write_yaml(pack_root / "profiles/research/default.yaml", research_profile)
    write_yaml(pack_root / "profiles/visual/default.yaml", visual_profile)
    write_yaml(pack_root / "series/index.yaml", {"schema_version": 1, "series": []})
    from .knowledge import empty_knowledge_index

    write_json(pack_root / "knowledge/index.json", empty_knowledge_index())
    write_yaml(pack_root / ONBOARDING_RECORD, empty_onboarding_state())
    write_yaml(pack_root / STORAGE_RECORD, _new_storage(storage_scope, created_at))
    (pack_root / "changes/change-log.jsonl").write_text("", encoding="utf-8")
    brief_index = _sync_brief_artifacts(project_root)
    manifest = refresh_project_manifest(project_root)
    return {
        "project_root": str(project_root),
        "project_pack": str(pack_root),
        "canonical_brief": brief_index,
        "manifest": manifest,
    }


def refresh_project_manifest(root: str | Path) -> dict[str, Any]:
    project_root = validate_project_root(root)
    pack_root = project_root / PROJECT_PACK_DIR
    if not (pack_root / "project.yaml").exists():
        raise FileNotFoundError("project-pack/project.yaml is missing")
    _, files, errors = _actual_inventory(pack_root)
    if errors:
        raise ValueError(";".join(errors))
    manifest = {
        "schema_version": 1,
        "generated_at": utc_now(),
        "state_model": "project-pack",
        "files": files,
        "pack_sha256": stable_hash(files),
    }
    _atomic_write_json(pack_root / "manifest.json", manifest)
    return manifest


def _project_pack_needs_migration(project_root: Path) -> bool:
    pack_root = project_root / PROJECT_PACK_DIR
    if (
        not (pack_root / STORAGE_RECORD).is_file()
        or not (pack_root / BRIEF_INDEX).is_file()
        or not (pack_root / "knowledge" / "index.json").is_file()
        or not (pack_root / ONBOARDING_RECORD).is_file()
    ):
        return True
    project = read_data(pack_root / "project.yaml")
    business = read_data(pack_root / "business-profile.yaml")
    storage = read_data(pack_root / STORAGE_RECORD)
    index = read_data(pack_root / BRIEF_INDEX)
    route_path = pack_root / "profiles/routes/default.yaml"
    research_path = pack_root / "profiles/research/default.yaml"
    language_dir = pack_root / "profiles/language"
    style_dir = pack_root / "profiles/style"
    language_paths = _sorted_relative_paths(
        language_dir.glob("*.yaml"), language_dir
    )
    style_paths = _sorted_relative_paths(style_dir.glob("*.yaml"), style_dir)
    if (
        not route_path.is_file()
        or not research_path.is_file()
        or not language_paths
        or not style_paths
    ):
        return True
    route_profile = read_data(route_path)
    if any(
        key in route_profile
        for key in (
            "research",
            "article",
            "semantic_fitness",
            "semantic_redundancy",
        )
    ):
        return True
    research_profile = read_data(research_path)
    research_preferences = research_profile.get("project_preferences")
    if (
        not isinstance(research_preferences, dict)
        or "research_policy" not in research_preferences
    ):
        return True
    for language_path in language_paths:
        profile = read_data(language_path)
        language = str(profile.get("language", "")).lower().split("-")[0]
        if "register" in profile:
            return True
        if language == "ru" and profile.get("typography_policy_id") != DEFAULT_RU_POLICY_ID:
            return True
        if language == "ru":
            punctuation_usage = profile.get("punctuation_usage")
            if punctuation_usage is None or punctuation_usage == {
                "mode": "soft",
                "selection_status": "default_recommended",
            }:
                return True
    for style_path in style_paths:
        profile = read_data(style_path)
        if (
            isinstance(profile, dict)
            and profile.get("schema_version") == 1
        ) or style_policy_needs_semantic_migration(profile):
            return True
    if "canonical_brief_absolute_ref" in index:
        return True
    if (
        storage.get("storage_scope") in HOST_RECEIPT_OPERATIONS
        and storage.get("cross_chat_ready")
        and (
            not isinstance(storage.get("attestation_receipt"), dict)
            or not storage.get("host_receipt_sha256")
            or not storage.get("host_verifier_id")
        )
    ):
        return True
    onboarding = read_data(pack_root / ONBOARDING_RECORD)
    if _onboarding_profile_consistency_blockers(pack_root, onboarding):
        return True
    return any(
        key not in project
        for key in ("project_id", "brief_revision", "canonical_brief_ref")
    ) or any(
        key not in business
        for key in (
            "inferences",
            "editorial_intents",
            "field_statuses",
            "brief_revision",
            "updated_at",
        )
    )


def _migrated_onboarding_state(
    project: dict[str, Any],
    business: dict[str, Any],
) -> dict[str, Any]:
    """Derive a conservative state for a legacy pack without inventing facts."""

    state = empty_onboarding_state()
    unresolved = list(business.get("unresolved_questions") or [])
    was_ready = (
        project.get("status") == "ready"
        and business.get("status") in {"ready", "approved"}
        and not unresolved
    )
    if was_ready:
        state["status"] = "complete"
        state["production_readiness"] = "ready"
    elif unresolved:
        facts = []
        questions = []
        for position, question in enumerate(unresolved, start=1):
            fact_id = f"legacy-unresolved-{position:03d}"
            facts.append({
                "id": fact_id,
                "status": "unknown",
                "value": None,
                "source_ref": "migration:business.unresolved_questions",
            })
            questions.append(
                question
                if isinstance(question, str)
                else yaml.safe_dump(
                    question,
                    allow_unicode=True,
                    sort_keys=False,
                    default_flow_style=True,
                ).strip()
            )
        state["facts"] = facts
        state["blocking_unknown_ids"] = [fact["id"] for fact in facts]
        state["pending_question_groups"] = [{
            "id": "legacy-unresolved",
            "questions": questions,
        }]
    state["state_sha256"] = stable_hash({
        key: value for key, value in state.items() if key != "state_sha256"
    })
    blockers = validate_onboarding_state(state)
    if blockers:
        raise ValueError(
            "cannot derive onboarding state during migration: "
            + ",".join(blockers)
        )
    return state


def _migrate_project_pack_unlocked(
    project_root: Path,
    *,
    storage_scope: str,
) -> dict[str, Any]:
    if storage_scope not in STORAGE_SCOPES:
        raise ValueError(f"unsupported storage scope: {storage_scope}")
    verification = verify_project_manifest(project_root)
    if verification["status"] != "pass":
        raise ValueError(
            "legacy Project Pack manifest mismatch: "
            + ",".join(verification["blockers"])
        )
    if not _project_pack_needs_migration(project_root):
        _validate_current_pack_files(project_root)
        return {
            "status": "current",
            "migrated": False,
            "project_pack_sha256": verification["pack_sha256"],
        }

    stage_root = _prepare_stage_unlocked(project_root)
    stage_pack = stage_root / PROJECT_PACK_DIR
    project = read_data(stage_pack / "project.yaml")
    business = read_data(stage_pack / "business-profile.yaml")
    authors = read_data(stage_pack / "authors.yaml")
    migrated_at = utc_now()
    revision = int(project.get("brief_revision", business.get("brief_revision", 0)))
    project.setdefault("project_id", _project_identifier(str(project.get("name", "project"))))
    safe_identifier(str(project["project_id"]), "project_id")
    project["brief_revision"] = revision
    project["canonical_brief_ref"] = f"{PROJECT_PACK_DIR}/{CANONICAL_BRIEF}"
    project.setdefault("updated_at", migrated_at)
    project.setdefault("created_at", project["updated_at"])

    business_defaults: dict[str, Any] = {
        "company": {},
        "products_and_services": [],
        "audiences": [],
        "offers": [],
        "proof": [],
        "restrictions": [],
        "competitors": [],
        "conversion_actions": [],
        "source_map": [],
        "inferences": [],
        "unresolved_questions": [],
        "editorial_intents": [],
        "field_statuses": {},
        "status": "draft",
    }
    for key, value in business_defaults.items():
        business.setdefault(key, value)
    business["field_statuses"] = resolve_business_field_statuses(business)
    business["brief_revision"] = revision
    business.setdefault("updated_at", project["updated_at"])
    business.setdefault("profile_version", 1)

    authors.setdefault("allowed_authors", [])
    authors.setdefault("profile_version", 1)
    authors.setdefault("first_person_policy", "requires_author_confirmation")
    authors.setdefault("composite_policy", "neutral_or_disclosed_composite")

    route_path = stage_pack / "profiles/routes/default.yaml"
    route_path.parent.mkdir(parents=True, exist_ok=True)
    route_profile = (
        read_data(route_path)
        if route_path.is_file()
        else {
            "schema_version": 1,
            "profile_version": 1,
            "active_mode": "standard",
        }
    )
    retired_overrides: dict[str, Any] = {}
    for key in ("semantic_fitness", "semantic_redundancy"):
        if key in route_profile:
            retired_overrides[key] = route_profile.pop(key)
    route_profile.pop("research", None)
    route_profile.pop("article", None)
    route_profile = {
        "schema_version": 1,
        "profile_version": max(1, int(route_profile.get("profile_version", 1))),
        "active_mode": (
            route_profile.get("active_mode")
            if route_profile.get("active_mode") in {"standard", "simple"}
            else "standard"
        ),
        "max_step_executions": 3,
        "publication": "handoff_only",
        "ab_tests": "optional_offer",
    }
    _atomic_write_yaml(route_path, route_profile)

    research_path = stage_pack / "profiles/research/default.yaml"
    research_path.parent.mkdir(parents=True, exist_ok=True)
    if not research_path.is_file():
        _atomic_write_yaml(research_path, default_research_profile())
    else:
        research_profile = read_data(research_path)
        research_preferences = research_profile.setdefault(
            "project_preferences", {}
        )
        if "research_policy" not in research_preferences:
            research_preferences["research_policy"] = (
                default_project_research_policy()
            )
            version = research_profile.get("profile_version", 1)
            research_profile["profile_version"] = (
                version + 1
                if isinstance(version, int)
                and not isinstance(version, bool)
                and version >= 1
                else 1
            )
            _atomic_write_yaml(research_path, research_profile)

    language_dir = stage_pack / "profiles/language"
    language_dir.mkdir(parents=True, exist_ok=True)
    language_paths = _sorted_relative_paths(
        language_dir.glob("*.yaml"), language_dir
    )
    if not language_paths:
        language_paths = [language_dir / "default.yaml"]
        _atomic_write_yaml(language_paths[0], {
            "schema_version": 1,
            "profile_version": 1,
            "language": project.get("primary_language", "ru"),
            "approved_foreign_terms": [],
            "approved_brands": [],
            "unwanted_anglicisms": [],
            "calque_watchlist": [],
            "agent_native_review_required": True,
        })
    for language_path in language_paths:
        language_profile = read_data(language_path)
        language_profile.pop("register", None)
        language = str(language_profile.get("language", "ru")).lower().split("-")[0]
        if language == "ru":
            language_profile["typography_policy_id"] = DEFAULT_RU_POLICY_ID
            punctuation_usage = language_profile.get("punctuation_usage")
            if punctuation_usage is None or punctuation_usage == {
                "mode": "soft",
                "selection_status": "default_recommended",
            }:
                language_profile["punctuation_usage"] = (
                    default_punctuation_usage(language)
                )
        _atomic_write_yaml(language_path, language_profile)

    style_dir = stage_pack / "profiles/style"
    style_dir.mkdir(parents=True, exist_ok=True)
    style_paths = _sorted_relative_paths(style_dir.glob("*.yaml"), style_dir)
    if not style_paths:
        style_paths = [style_dir / "default.yaml"]
        _atomic_write_yaml(
            style_paths[0],
            empty_style_policy(str(project.get("primary_language", "ru"))),
        )
    for style_path in style_paths:
        legacy_style = read_data(style_path)
        if (
            isinstance(legacy_style, dict)
            and legacy_style.get("schema_version") == 2
            and style_policy_needs_semantic_migration(legacy_style)
        ):
            migrated_style, lineage = migrate_style_policy_semantics(
                legacy_style,
                migrated_at=migrated_at,
                source_profile_ref=style_path.relative_to(stage_pack).as_posix(),
            )
            _atomic_write_yaml(style_path, migrated_style)
            if lineage is not None:
                safe_stem = re.sub(
                    r"[^A-Za-z0-9._-]+", "-", style_path.stem
                ).strip("-.") or "style"
                audit_path = (
                    stage_pack
                    / "changes"
                    / (
                        f"migration-{migrated_at.replace(':', '').replace('+', '-')}"
                        f"-style-v2-semantic-{safe_stem}.yaml"
                    )
                )
                audit_path.parent.mkdir(parents=True, exist_ok=True)
                _atomic_write_yaml(audit_path, lineage)
            continue
        if not isinstance(legacy_style, dict) or legacy_style.get("schema_version") != 1:
            continue
        legacy_version = legacy_style.get("profile_version", 1)
        next_version = (
            legacy_version + 1
            if isinstance(legacy_version, int)
            and not isinstance(legacy_version, bool)
            and legacy_version >= 1
            else 1
        )
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "-", style_path.stem).strip("-.")
        safe_stem = safe_stem or "style"
        audit_path = (
            stage_pack
            / "changes"
            / (
                f"migration-{migrated_at.replace(':', '').replace('+', '-')}"
                f"-retired-style-v1-{safe_stem}.yaml"
            )
        )
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        source_snapshot_path = audit_path.with_name(
            audit_path.stem + "-source.yaml"
        )
        _atomic_copy(style_path, source_snapshot_path)
        _atomic_write_yaml(audit_path, {
            "schema_version": 1,
            "artifact_type": "retired_style_policy_v1",
            "active": False,
            "reason": (
                "legacy free-form style profiles cannot be activated as "
                "evidence-bound Style Policy v2"
            ),
            "retired_at": migrated_at,
            "source_profile_ref": style_path.relative_to(stage_pack).as_posix(),
            "source_profile_sha256": stable_hash(legacy_style),
            "legacy_source_snapshot_ref": (
                source_snapshot_path.relative_to(stage_pack).as_posix()
            ),
            "legacy_source_snapshot_sha256": sha256_file(source_snapshot_path),
            "legacy_profile": legacy_style,
        })
        _atomic_write_yaml(
            style_path,
            empty_style_policy(
                str(legacy_style.get("language", project.get("primary_language", "ru"))),
                profile_version=next_version,
                status="inactive",
            ),
        )

    if retired_overrides:
        audit_path = (
            stage_pack
            / "changes"
            / f"migration-{migrated_at.replace(':', '').replace('+', '-')}-retired-semantic-overrides.yaml"
        )
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_yaml(audit_path, {
            "schema_version": 1,
            "artifact_type": "retired_project_semantic_overrides",
            "active": False,
            "reason": "semantic policies are global and cannot be project-configured",
            "retired_at": migrated_at,
            "values": retired_overrides,
        })

    knowledge_dir = stage_pack / "knowledge"
    (knowledge_dir / "sources").mkdir(parents=True, exist_ok=True)
    knowledge_index_path = knowledge_dir / "index.json"
    if not knowledge_index_path.is_file():
        from .knowledge import empty_knowledge_index

        _atomic_write_json(knowledge_index_path, empty_knowledge_index())

    onboarding_path = stage_pack / ONBOARDING_RECORD
    onboarding = (
        read_data(onboarding_path)
        if onboarding_path.is_file()
        else _migrated_onboarding_state(project, business)
    )
    projection_blockers = _apply_onboarding_profile_projection(
        stage_pack, onboarding
    )
    if projection_blockers:
        raise ValueError(
            "cannot project onboarding choices during migration: "
            + ",".join(projection_blockers)
        )
    project["status"] = (
        "ready"
        if onboarding.get("production_readiness") == "ready"
        and business.get("status") in {"ready", "approved"}
        and not business.get("unresolved_questions")
        else "needs_context"
    )

    (stage_pack / "brief-history").mkdir(parents=True, exist_ok=True)
    _atomic_write_yaml(stage_pack / "project.yaml", project)
    _atomic_write_yaml(stage_pack / "business-profile.yaml", business)
    _atomic_write_yaml(stage_pack / "authors.yaml", authors)
    _atomic_write_yaml(onboarding_path, onboarding)
    if not (stage_pack / STORAGE_RECORD).exists():
        _atomic_write_yaml(
            stage_pack / STORAGE_RECORD,
            _new_storage(storage_scope, migrated_at),
        )
    else:
        storage = read_data(stage_pack / STORAGE_RECORD)
        if storage.get("storage_scope") != "local_project_root":
            _reset_external_storage_attestation(storage)
        _atomic_write_yaml(stage_pack / STORAGE_RECORD, storage)
    _sync_brief_artifacts(stage_root)
    refresh_project_manifest(stage_root)
    _validate_current_pack_files(stage_root)
    manifest = _commit_stage_unlocked(
        project_root,
        stage_root,
        operation="migrate_project_pack",
        expected_revision=revision,
    )
    return {
        "status": "migrated",
        "migrated": True,
        "project_id": project["project_id"],
        "brief_revision": revision,
        "project_pack_sha256": manifest["pack_sha256"],
        "canonical_brief": _brief_handoff(
            project_root,
            read_data(project_root / PROJECT_PACK_DIR / BRIEF_INDEX),
        ),
    }


def migrate_project_pack(
    root: str | Path,
    *,
    storage_scope: str = "unverified_workspace",
) -> dict[str, Any]:
    """Upgrade a manifest-valid legacy pack without relying on chat history."""

    project_root = validate_project_root(root)
    with _project_brief_lock(project_root):
        _recover_brief_transaction_unlocked(project_root)
        return _migrate_project_pack_unlocked(
            project_root,
            storage_scope=storage_scope,
        )


def _load_project_pack_unlocked(project_root: Path) -> dict[str, Any]:
    pack_root = project_root / PROJECT_PACK_DIR
    required = {
        "project": pack_root / "project.yaml",
        "business": pack_root / "business-profile.yaml",
        "authors": pack_root / "authors.yaml",
        "onboarding": pack_root / ONBOARDING_RECORD,
        "storage": pack_root / STORAGE_RECORD,
        "brief_index": pack_root / BRIEF_INDEX,
        "route_profile": pack_root / "profiles/routes/default.yaml",
        "research_profile": pack_root / "profiles/research/default.yaml",
        "visual_profile": pack_root / "profiles/visual/default.yaml",
        "knowledge_index": pack_root / "knowledge/index.json",
    }
    missing = [name for name, path in required.items() if not path.exists()]
    if missing:
        raise FileNotFoundError(f"Project Pack is incomplete: {missing}")
    result = {name: read_data(path) for name, path in required.items()}
    language_dir = pack_root / "profiles/language"
    result["language_profiles"] = {
        path.stem: read_data(path)
        for path in _sorted_relative_paths(language_dir.glob("*.yaml"), language_dir)
    }
    for profile_type in ("style", "humanization"):
        profile_dir = pack_root / "profiles" / profile_type
        result[f"{profile_type}_profiles"] = {
            path.stem: read_data(path)
            for path in _sorted_relative_paths(profile_dir.glob("*.yaml"), profile_dir)
        }
    verification = verify_project_manifest(project_root)
    if verification["status"] != "pass":
        raise ValueError(
            "Project Pack manifest mismatch: " + ",".join(verification["blockers"])
        )
    _validate_current_pack_files(project_root)
    persisted_manifest = read_data(pack_root / "manifest.json")
    result["manifest"] = {
        **persisted_manifest,
        "files": verification["canonical_files"],
        "pack_sha256": verification["canonical_pack_sha256"],
    }
    result["manifest_verification"] = verification
    result["brief_index"] = _brief_handoff(project_root, result["brief_index"])
    return result


def load_project_pack(
    root: str | Path,
    *,
    read_only: bool = False,
) -> dict[str, Any]:
    """Load a Project Pack, optionally without locks, recovery or migration."""

    project_root = validate_project_root(root)
    if read_only:
        return _load_project_pack_unlocked(project_root)
    with _project_brief_lock(project_root):
        _recover_brief_transaction_unlocked(project_root)
        if _project_pack_needs_migration(project_root):
            _migrate_project_pack_unlocked(
                project_root,
                storage_scope="unverified_workspace",
            )
        return _load_project_pack_unlocked(project_root)


def save_project_brief(
    root: str | Path,
    update: dict[str, Any],
    *,
    expected_revision: int,
    source_ref: str,
) -> dict[str, Any]:
    """Persist one intake checkpoint and rebuild the canonical brief artifact."""

    if not isinstance(update, dict):
        raise TypeError("brief update must be an object")
    allowed_top_level = {
        "schema_version",
        "business",
        "authors",
        "onboarding",
        "brief_status",
    }
    unknown_top_level = sorted(set(update) - allowed_top_level)
    if unknown_top_level:
        raise ValueError("unknown brief update fields: " + ",".join(unknown_top_level))
    if update.get("schema_version", 1) != 1:
        raise ValueError("brief update schema_version must be 1")
    source_ref = source_ref.strip()
    if not source_ref:
        raise ValueError("source_ref is required for every brief checkpoint")

    business_patch = update.get("business", {})
    authors_patch = update.get("authors", {})
    onboarding_patch = update.get("onboarding", {})
    if not isinstance(business_patch, dict) or not isinstance(authors_patch, dict):
        raise TypeError("business and authors updates must be objects")
    if not isinstance(onboarding_patch, dict):
        raise TypeError("onboarding update must be an object")
    unknown_business = sorted(set(business_patch) - BUSINESS_BRIEF_FIELDS)
    unknown_authors = sorted(set(authors_patch) - AUTHOR_BRIEF_FIELDS)
    if unknown_business:
        raise ValueError("unknown business brief fields: " + ",".join(unknown_business))
    if unknown_authors:
        raise ValueError("unknown author brief fields: " + ",".join(unknown_authors))
    if (
        not business_patch
        and not authors_patch
        and not onboarding_patch
        and "brief_status" not in update
    ):
        raise ValueError("brief update has no substantive fields")
    for key, value in business_patch.items():
        expected_type = dict if key in {"company", "field_statuses"} else list
        if not isinstance(value, expected_type):
            type_label = "object" if expected_type is dict else "array"
            raise TypeError(f"business.{key} must be an {type_label}")
    if "editorial_intents" in business_patch:
        editorial_blockers = validate_editorial_intents(business_patch["editorial_intents"])
        if editorial_blockers:
            raise ValueError("invalid editorial intents: " + ",".join(editorial_blockers))
    if "allowed_authors" in authors_patch and not isinstance(
        authors_patch["allowed_authors"], list
    ):
        raise TypeError("authors.allowed_authors must be an array")
    if "allowed_authors" in authors_patch and not all(
        isinstance(author, str) and author.strip()
        for author in authors_patch["allowed_authors"]
    ):
        raise TypeError("every allowed author must be a non-empty string")
    required_author_policies = {
        "first_person_policy": "requires_author_confirmation",
        "composite_policy": "neutral_or_disclosed_composite",
    }
    for key, required_value in required_author_policies.items():
        if key in authors_patch and authors_patch[key] != required_value:
            raise ValueError(f"authors.{key} cannot weaken the protected policy")

    project_root = validate_project_root(root)
    with _project_brief_lock(project_root):
        _recover_brief_transaction_unlocked(project_root)
        if _project_pack_needs_migration(project_root):
            _migrate_project_pack_unlocked(
                project_root,
                storage_scope="unverified_workspace",
            )
        verification = verify_project_manifest(project_root)
        if verification["status"] != "pass":
            raise ValueError(
                "Project Pack manifest mismatch: "
                + ",".join(verification["blockers"])
            )
        live_pack = project_root / PROJECT_PACK_DIR
        project = read_data(live_pack / "project.yaml")
        business = read_data(live_pack / "business-profile.yaml")
        authors = read_data(live_pack / "authors.yaml")
        onboarding = read_data(live_pack / ONBOARDING_RECORD)
        if business.get("status") == "approved":
            raise ValueError(
                "approved business brief requires the consented project-correction workflow"
            )
        current_revision = int(project.get("brief_revision", 0))
        if expected_revision != current_revision:
            raise ValueError(
                f"brief revision conflict: expected {expected_revision}, current {current_revision}"
            )
        requested_status = update.get("brief_status")
        if requested_status is not None and requested_status not in {
            "draft",
            "ready",
            "approved",
        }:
            raise ValueError("brief_status must be draft, ready or approved")

        stage_root = _prepare_stage_unlocked(project_root)
        pack_root = stage_root / PROJECT_PACK_DIR
        storage = read_data(pack_root / STORAGE_RECORD)
        next_revision = current_revision + 1
        recorded_at = utc_now()
        history_path = pack_root / "brief-history" / f"revision-{current_revision:04d}.yaml"
        if history_path.exists():
            raise FileExistsError(f"brief history checkpoint already exists: {history_path}")
        history = {
            "schema_version": 1,
            "artifact_type": "super_uk_project_brief_history",
            "archived_revision": current_revision,
            "archived_at": recorded_at,
            "project": project,
            "business": business,
            "authors": authors,
            "onboarding": onboarding,
        }
        _atomic_write_yaml(history_path, history)

        next_business = dict(business)
        for key, value in business_patch.items():
            if key == "company":
                next_business[key] = _merge_mapping(next_business.get(key, {}), value)
            else:
                next_business[key] = value
        source_map = list(next_business.get("source_map", []))
        source_map.append({
            "kind": "conversation_checkpoint",
            "source_ref": source_ref,
            "brief_revision": next_revision,
            "captured_at": recorded_at,
        })
        next_business["source_map"] = source_map
        next_business["field_statuses"] = resolve_business_field_statuses(next_business)
        next_onboarding = (
            checkpoint_onboarding_state(
                onboarding,
                onboarding_patch,
                expected_revision=int(onboarding.get("checkpoint_revision", 0)),
            )
            if onboarding_patch
            else onboarding
        )
        projection_blockers = _apply_onboarding_profile_projection(
            pack_root, next_onboarding
        )
        if projection_blockers:
            raise ValueError(
                "onboarding choices cannot be projected to authoritative profiles: "
                + ",".join(projection_blockers)
            )
        next_status = requested_status or business.get("status", "draft")
        onboarding_ready = (
            next_onboarding.get("production_readiness") == "ready"
            and not next_business.get("unresolved_questions")
        )
        if requested_status in {"ready", "approved"} and not onboarding_ready:
            raise ValueError(
                "brief cannot be marked ready while onboarding needs context"
            )
        if requested_status is None and onboarding_patch:
            if onboarding_ready and next_status == "draft":
                next_status = "ready"
            elif not onboarding_ready and next_status == "ready":
                next_status = "draft"
        next_business["status"] = next_status
        next_business["brief_revision"] = next_revision
        next_business["updated_at"] = recorded_at
        next_business["profile_version"] = int(next_business.get("profile_version", 1)) + 1

        next_authors = _merge_mapping(authors, authors_patch)
        if authors_patch:
            next_authors["profile_version"] = int(authors.get("profile_version", 1)) + 1

        project["brief_revision"] = next_revision
        project["updated_at"] = recorded_at
        project["status"] = (
            "ready"
            if onboarding_ready
            and next_status in {"ready", "approved"}
            and not next_business.get("unresolved_questions")
            else "needs_context"
        )
        _reset_external_storage_attestation(storage)
        _atomic_write_yaml(pack_root / "project.yaml", project)
        _atomic_write_yaml(pack_root / "business-profile.yaml", next_business)
        _atomic_write_yaml(pack_root / "authors.yaml", next_authors)
        _atomic_write_yaml(pack_root / ONBOARDING_RECORD, next_onboarding)
        _atomic_write_yaml(pack_root / STORAGE_RECORD, storage)
        _sync_brief_artifacts(stage_root)
        refresh_project_manifest(stage_root)
        _validate_current_pack_files(stage_root)
        manifest = _commit_stage_unlocked(
            project_root,
            stage_root,
            operation="save_project_brief",
            expected_revision=current_revision,
        )
        brief_index = _brief_handoff(
            project_root,
            read_data(live_pack / BRIEF_INDEX),
        )
        return {
            "status": "saved",
            "project_id": project["project_id"],
            "brief_revision": next_revision,
            "brief_status": next_status,
            "project_status": project["status"],
            "onboarding": next_onboarding,
            "canonical_brief": brief_index,
            "project_pack_sha256": manifest["pack_sha256"],
            "history_ref": str(
                (live_pack / "brief-history" / f"revision-{current_revision:04d}.yaml").resolve()
            ),
        }


def project_onboarding_status(root: str | Path) -> dict[str, Any]:
    """Return the persisted onboarding checkpoint and honest readiness."""

    pack = load_project_pack(root, read_only=True)
    return {
        "status": "ok",
        "project_id": pack["project"]["project_id"],
        "brief_revision": pack["project"]["brief_revision"],
        "brief_status": pack["business"]["status"],
        "project_status": pack["project"]["status"],
        "onboarding": pack["onboarding"],
        "canonical_brief": pack["brief_index"],
        "project_pack_sha256": pack["manifest"]["pack_sha256"],
    }


def checkpoint_project_onboarding(
    root: str | Path,
    update: dict[str, Any],
    *,
    expected_revision: int,
    source_ref: str,
) -> dict[str, Any]:
    """Checkpoint onboarding through the atomic Project Pack brief commit."""

    result = save_project_brief(
        root,
        {"schema_version": 1, "onboarding": update},
        expected_revision=expected_revision,
        source_ref=source_ref,
    )
    result["status"] = "onboarding_checkpoint_saved"
    return result


def attest_project_brief_storage(
    root: str | Path,
    *,
    host_receipt: dict[str, Any],
) -> dict[str, Any]:
    """Reject task-side host attestations until a pinned verifier is shipped."""

    del root, host_receipt
    raise PermissionError(
        "this build has no pinned host trust anchor; task-side receipts cannot "
        "set cross_chat_ready"
    )


def apply_project_profile_checkpoint(
    root: str | Path,
    *,
    target_file: str,
    previous_profile: dict[str, Any],
    next_profile: dict[str, Any],
    source_ref: str,
    change_artifacts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Commit a consented profile change with its canonical brief revision."""

    source_ref = str(source_ref).strip()
    if not source_ref:
        raise ValueError("source_ref is required for a profile checkpoint")
    project_root = validate_project_root(root)
    with _project_brief_lock(project_root):
        _recover_brief_transaction_unlocked(project_root)
        if _project_pack_needs_migration(project_root):
            _migrate_project_pack_unlocked(
                project_root,
                storage_scope="unverified_workspace",
            )
        verification = verify_project_manifest(project_root)
        if verification["status"] != "pass":
            raise ValueError(
                "Project Pack manifest mismatch: "
                + ",".join(verification["blockers"])
            )
        live_pack = project_root / PROJECT_PACK_DIR
        live_target = confined_path(live_pack, target_file)
        if stable_hash(read_data(live_target)) != stable_hash(previous_profile):
            raise ValueError("profile changed before the checkpoint commit")
        target_parts = Path(target_file).parts
        is_style_profile = (
            len(target_parts) == 3
            and target_parts[:2] == ("profiles", "style")
            and Path(target_file).suffix == ".yaml"
        )
        if is_style_profile:
            transition_blockers = validate_style_transition(
                previous_profile,
                next_profile,
            )
            if transition_blockers:
                raise ValueError(
                    "invalid Style Policy v2 transition: "
                    + ",".join(transition_blockers)
                )

        project = read_data(live_pack / "project.yaml")
        business = read_data(live_pack / "business-profile.yaml")
        authors = read_data(live_pack / "authors.yaml")
        onboarding = read_data(live_pack / ONBOARDING_RECORD)
        current_revision = int(project.get("brief_revision", 0))
        next_revision = current_revision + 1
        recorded_at = utc_now()
        stage_root = _prepare_stage_unlocked(project_root)
        pack_root = stage_root / PROJECT_PACK_DIR
        stage_target = confined_path(pack_root, target_file)
        _atomic_write_yaml(stage_target, next_profile)
        for relative, value in (change_artifacts or {}).items():
            artifact = confined_path(pack_root, relative)
            if artifact.suffix == ".json":
                _atomic_write_json(artifact, value)
            elif artifact.suffix.casefold() in {
                ".md",
                ".txt",
                ".html",
                ".htm",
                ".rst",
            }:
                if not isinstance(value, str):
                    raise TypeError(
                        f"text change artifact must be a string: {relative}"
                    )
                atomic_write_text(artifact, value)
            else:
                _atomic_write_yaml(artifact, value)

        archived_business = (
            previous_profile if target_file == "business-profile.yaml" else business
        )
        archived_authors = previous_profile if target_file == "authors.yaml" else authors
        history_path = pack_root / "brief-history" / f"revision-{current_revision:04d}.yaml"
        if history_path.exists():
            raise FileExistsError(f"brief history checkpoint already exists: {history_path}")
        _atomic_write_yaml(history_path, {
            "schema_version": 1,
            "artifact_type": "super_uk_project_brief_history",
            "archived_revision": current_revision,
            "archived_at": recorded_at,
            "project": project,
            "business": archived_business,
            "authors": archived_authors,
            "onboarding": onboarding,
        })

        next_business = (
            dict(next_profile) if target_file == "business-profile.yaml" else dict(business)
        )
        next_authors = (
            dict(next_profile) if target_file == "authors.yaml" else dict(authors)
        )
        source_map = list(next_business.get("source_map", []))
        source_map.append({
            "kind": "project_correction_checkpoint",
            "source_ref": source_ref,
            "brief_revision": next_revision,
            "captured_at": recorded_at,
        })
        next_business["source_map"] = source_map
        next_business["field_statuses"] = resolve_business_field_statuses(next_business)
        next_business["brief_revision"] = next_revision
        next_business["updated_at"] = recorded_at
        project["brief_revision"] = next_revision
        project["updated_at"] = recorded_at
        project["status"] = (
            "ready"
            if onboarding.get("production_readiness") == "ready"
            and next_business.get("status") in {"ready", "approved"}
            and not next_business.get("unresolved_questions")
            else "needs_context"
        )
        storage = read_data(pack_root / STORAGE_RECORD)
        _reset_external_storage_attestation(storage)
        _atomic_write_yaml(pack_root / "project.yaml", project)
        _atomic_write_yaml(pack_root / "business-profile.yaml", next_business)
        _atomic_write_yaml(pack_root / "authors.yaml", next_authors)
        _atomic_write_yaml(pack_root / STORAGE_RECORD, storage)
        _sync_brief_artifacts(stage_root)
        refresh_project_manifest(stage_root)
        _validate_current_pack_files(stage_root)
        manifest = _commit_stage_unlocked(
            project_root,
            stage_root,
            operation="apply_project_profile_checkpoint",
            expected_revision=current_revision,
        )
        return {
            "status": "saved",
            "brief_revision": next_revision,
            "project_pack_sha256": manifest["pack_sha256"],
            "canonical_brief": _brief_handoff(
                project_root,
                read_data(live_pack / BRIEF_INDEX),
            ),
        }


def create_run_pack(
    root: str | Path,
    material_id: str,
    request: dict[str, Any],
    route_plan: dict[str, Any],
) -> dict[str, Any]:
    safe_identifier(material_id, "material_id")
    from .context import (
        build_run_context_binding,
        build_standalone_context_capsule,
        load_standalone_defaults,
    )
    from .execution_identity import empty_execution_identity_ledger
    from .knowledge import (
        knowledge_query_from_request,
        knowledge_scopes_from_request,
        retrieve_knowledge_context,
        validate_knowledge_retrieval_context,
    )
    from .routing import build_route_plan
    from .research import resolve_material_research_profile

    project_root = validate_project_root(root)
    canonical_route = build_route_plan(request, project_root=project_root)
    if route_plan != canonical_route:
        raise ValueError("route plan does not match the canonical request route")
    context_resolution = route_plan.get("context_resolution", {})
    if context_resolution.get("route_status") != "ready":
        reason = context_resolution.get("resolution_reason", "context_not_ready")
        blockers = context_resolution.get("blockers", [])
        suffix = f": {','.join(blockers)}" if blockers else ""
        raise ValueError(f"context route is not ready: {reason}{suffix}")
    resolved_scope = context_resolution.get("resolved_scope")
    if resolved_scope not in {"project", "standalone"}:
        raise ValueError("context route did not resolve to project or standalone")

    project_manifest: dict[str, Any] | None = None
    project_style_profile: dict[str, Any] | None = None
    project_style_path: Path | None = None
    project_style_sha256: str | None = None
    compiled_style: dict[str, Any] | None = None
    project_editorial_intents: list[dict[str, Any]] | None = None
    project_business_context: dict[str, Any] | None = None
    project_knowledge_context: dict[str, Any] | None = None
    project_knowledge_index_path: Path | None = None
    project_knowledge_index_file_sha256: str | None = None
    if resolved_scope == "project":
        loaded_pack = load_project_pack(project_root)
        project_verification = verify_project_manifest(project_root)
        if project_verification["status"] != "pass":
            raise ValueError(
                "Project Pack manifest mismatch: "
                + ",".join(project_verification["blockers"])
            )
        project_manifest = read_data(
            project_root / PROJECT_PACK_DIR / "manifest.json"
        )
        project_business_context = build_business_generation_context(
            loaded_pack["business"]
        )
        resolve_material_research_profile(
            loaded_pack["research_profile"],
            request,
        )
        project_style_profile = loaded_pack["style_profiles"].get("default")
        project_editorial_intents = list(loaded_pack.get("business", {}).get("editorial_intents", []))
        editorial_blockers = validate_editorial_intents(project_editorial_intents)
        if editorial_blockers:
            raise ValueError("Project Pack editorial intents are invalid: " + ",".join(editorial_blockers))
        request_editorial_intents = request.get("editorial_intents", [])
        request_editorial_blockers = validate_editorial_intents(request_editorial_intents)
        if request_editorial_blockers:
            raise ValueError("Material editorial intents are invalid: " + ",".join(request_editorial_blockers))
        resolved_editorial_intents = {item["id"]: item for item in project_editorial_intents}
        resolved_editorial_intents.update({item["id"]: item for item in request_editorial_intents})
        project_editorial_intents = list(resolved_editorial_intents.values())
        if not isinstance(project_style_profile, dict):
            raise ValueError("Project Pack default Style Policy v2 is missing")
        style_blockers = validate_style_policy(project_style_profile)
        if style_blockers:
            raise ValueError(
                "Project Pack default Style Policy v2 is invalid: "
                + ",".join(style_blockers)
            )
        project_style_path = (
            project_root
            / PROJECT_PACK_DIR
            / "profiles"
            / "style"
            / "default.yaml"
        )
        style_inventory = next(
            (
                item
                for item in project_manifest.get("files", [])
                if item.get("path") == "profiles/style/default.yaml"
            ),
            None,
        )
        if not isinstance(style_inventory, dict):
            raise ValueError("Project Pack manifest has no default Style Policy v2")
        project_style_sha256 = sha256_file(project_style_path)
        if style_inventory.get("sha256") != project_style_sha256:
            raise ValueError("Project Pack Style Policy v2 manifest hash mismatch")
        # Compile before creating runs/<material_id>. A conflicting or otherwise
        # unusable policy must fail without leaving a partial Run Pack behind.
        compiled_style = compile_style_instruction_pack(
            project_style_profile,
            request,
            source_profile_ref="inputs/style-policy.yaml",
            source_profile_file_sha256=project_style_sha256,
        )
        project_knowledge_index_path = (
            project_root / PROJECT_PACK_DIR / "knowledge" / "index.json"
        )
        knowledge_inventory = next(
            (
                item
                for item in project_manifest.get("files", [])
                if item.get("path") == "knowledge/index.json"
            ),
            None,
        )
        if not isinstance(knowledge_inventory, dict):
            raise ValueError("Project Pack manifest has no knowledge index")
        project_knowledge_index_file_sha256 = sha256_file(
            project_knowledge_index_path
        )
        if (
            knowledge_inventory.get("sha256")
            != project_knowledge_index_file_sha256
        ):
            raise ValueError("Project Pack knowledge index manifest hash mismatch")
        project_knowledge_context = retrieve_knowledge_context(
            project_root,
            knowledge_query_from_request(request),
            allowed_scopes=knowledge_scopes_from_request(request),
        )
        knowledge_context_blockers = validate_knowledge_retrieval_context(
            project_knowledge_context
        )
        if knowledge_context_blockers:
            raise ValueError(
                "Project Pack knowledge retrieval context is invalid: "
                + ",".join(knowledge_context_blockers)
            )
    else:
        standalone_defaults = load_standalone_defaults()
        resolve_material_research_profile(
            standalone_defaults.get("research", {}),
            request,
        )
    _preflight_run_source_inputs(request)
    run_root = project_root / RUNS_DIR / material_id
    if run_root.exists():
        raise FileExistsError(f"run already exists: {material_id}")
    for relative in ("inputs", "steps", "artifacts", "reports", "visuals", "checks"):
        (run_root / relative).mkdir(parents=True, exist_ok=True)
    execution_identity_ledger = empty_execution_identity_ledger(material_id)
    write_json(
        run_root / "inputs" / "execution-identities.json",
        execution_identity_ledger,
    )
    write_yaml(run_root / "request.yaml", request)
    write_yaml(run_root / "route-card.yaml", route_plan)
    source_manifest = _snapshot_run_source_inputs(run_root, request)
    write_json(run_root / "inputs" / "source-input-manifest.json", source_manifest)
    write_json(
        run_root / "inputs" / "context-resolution.json",
        context_resolution,
    )
    route_resolution = {
        "schema_version": 2,
        "resolved_tz_parser_steps": route_plan.get("resolved_tz_parser_steps", []),
        "supplied_seo_tz_policy": route_plan.get("supplied_seo_tz_policy"),
        "seomeat_tz_fast_route": route_plan.get("seomeat_tz_fast_route"),
        "operation_resolution": route_plan.get("operation_resolution"),
        "custom_route": route_plan.get("custom_route"),
        "resolved_visual_formats": route_plan.get("resolved_visual_formats", []),
        "requested_context_scope": context_resolution.get("requested_scope"),
        "resolved_context_scope": resolved_scope,
        "context_resolution_sha256": context_resolution.get("resolution_sha256"),
        "series_redundancy": route_plan.get("series_redundancy"),
    }
    route_resolution["resolution_sha256"] = stable_hash(route_resolution)
    write_json(run_root / "inputs" / "route-resolution.json", route_resolution)
    bound_at = utc_now()
    project_binding: dict[str, Any] | None = None
    if resolved_scope == "project":
        assert project_manifest is not None
        assert project_style_profile is not None
        assert project_style_path is not None
        assert project_style_sha256 is not None
        assert compiled_style is not None
        assert project_editorial_intents is not None
        assert project_business_context is not None
        assert project_knowledge_context is not None
        assert project_knowledge_index_path is not None
        assert project_knowledge_index_file_sha256 is not None
        context_snapshot = run_root / "inputs" / "project-pack-manifest.json"
        write_json(context_snapshot, project_manifest)
        business_context_snapshot = (
            run_root / "inputs" / "business-generation-context.json"
        )
        write_json(business_context_snapshot, project_business_context)
        style_snapshot = run_root / "inputs" / "style-policy.yaml"
        shutil.copy2(project_style_path, style_snapshot)
        if sha256_file(style_snapshot) != project_style_sha256:
            raise RuntimeError("Style Policy v2 snapshot hash mismatch")
        style_instructions = run_root / "inputs" / "style-instructions.json"
        write_json(style_instructions, compiled_style)
        editorial_intents_snapshot = run_root / "inputs" / "editorial-intents.yaml"
        write_yaml(editorial_intents_snapshot, {
            "schema_version": 1,
            "artifact_type": "resolved_editorial_intents",
            "execution_default": "adapt_flexibly",
            "blocking_policy": "facts_safety_or_impossibility_only",
            "intents": [item for item in project_editorial_intents if item.get("status") == "active"],
        })
        knowledge_index_snapshot = run_root / "inputs" / "knowledge-index.json"
        shutil.copy2(project_knowledge_index_path, knowledge_index_snapshot)
        if (
            sha256_file(knowledge_index_snapshot)
            != project_knowledge_index_file_sha256
        ):
            raise RuntimeError("Project Pack knowledge index snapshot hash mismatch")
        knowledge_context_snapshot = (
            run_root / "inputs" / "knowledge-retrieval-context.json"
        )
        write_json(knowledge_context_snapshot, project_knowledge_context)
        project_binding = {
            "schema_version": 1,
            "bound_at": bound_at,
            "project_pack_sha256": project_manifest["pack_sha256"],
            "manifest_snapshot_ref": "inputs/project-pack-manifest.json",
            "manifest_snapshot_sha256": sha256_file(context_snapshot),
            "business_generation_context_ref": (
                "inputs/business-generation-context.json"
            ),
            "business_generation_context_sha256": sha256_file(
                business_context_snapshot
            ),
            "business_generation_content_sha256": project_business_context[
                "context_sha256"
            ],
            "style_policy_snapshot_ref": "inputs/style-policy.yaml",
            "style_policy_snapshot_sha256": project_style_sha256,
            "style_instruction_pack_ref": "inputs/style-instructions.json",
            "style_instruction_pack_sha256": sha256_file(style_instructions),
            "compiled_style_sha256": compiled_style["compiled_sha256"],
            "editorial_intents_snapshot_ref": "inputs/editorial-intents.yaml",
            "editorial_intents_snapshot_sha256": sha256_file(editorial_intents_snapshot),
            "knowledge_index_snapshot_ref": "inputs/knowledge-index.json",
            "knowledge_index_snapshot_sha256": sha256_file(
                knowledge_index_snapshot
            ),
            "knowledge_retrieval_context_ref": (
                "inputs/knowledge-retrieval-context.json"
            ),
            "knowledge_retrieval_context_sha256": sha256_file(
                knowledge_context_snapshot
            ),
            "knowledge_index_sha256": project_knowledge_context[
                "index_sha256"
            ],
            "knowledge_context_sha256": project_knowledge_context[
                "context_sha256"
            ],
        }
        project_binding["binding_sha256"] = stable_hash(project_binding)
        write_json(
            run_root / "inputs" / "project-pack-binding.json", project_binding
        )
        context_snapshot_ref = "inputs/project-pack-manifest.json"
    else:
        capsule = build_standalone_context_capsule(
            request,
            context_resolution,
            source_manifest,
        )
        context_snapshot = run_root / "inputs" / "standalone-context.yaml"
        write_yaml(context_snapshot, capsule)
        context_snapshot_ref = "inputs/standalone-context.yaml"

    context_binding = build_run_context_binding(
        context_resolution,
        source_manifest,
        context_snapshot_ref=context_snapshot_ref,
        context_snapshot_sha256=sha256_file(context_snapshot),
        bound_at=bound_at,
        project_pack_binding_sha256=(
            project_binding.get("binding_sha256") if project_binding else None
        ),
        business_generation_context_ref=(
            project_binding.get("business_generation_context_ref")
            if project_binding
            else None
        ),
        business_generation_context_sha256=(
            project_binding.get("business_generation_context_sha256")
            if project_binding
            else None
        ),
        business_generation_content_sha256=(
            project_binding.get("business_generation_content_sha256")
            if project_binding
            else None
        ),
        style_policy_snapshot_ref=(
            project_binding.get("style_policy_snapshot_ref")
            if project_binding
            else None
        ),
        style_policy_snapshot_sha256=(
            project_binding.get("style_policy_snapshot_sha256")
            if project_binding
            else None
        ),
        style_instruction_pack_ref=(
            project_binding.get("style_instruction_pack_ref")
            if project_binding
            else None
        ),
        style_instruction_pack_sha256=(
            project_binding.get("style_instruction_pack_sha256")
            if project_binding
            else None
        ),
        compiled_style_sha256=(
            project_binding.get("compiled_style_sha256")
            if project_binding
            else None
        ),
        knowledge_retrieval_context_ref=(
            project_binding.get("knowledge_retrieval_context_ref")
            if project_binding
            else None
        ),
        knowledge_retrieval_context_sha256=(
            project_binding.get("knowledge_retrieval_context_sha256")
            if project_binding
            else None
        ),
        knowledge_index_sha256=(
            project_binding.get("knowledge_index_sha256")
            if project_binding
            else None
        ),
        knowledge_context_sha256=(
            project_binding.get("knowledge_context_sha256")
            if project_binding
            else None
        ),
    )
    write_json(run_root / "inputs" / "context-binding.json", context_binding)
    active_steps = [
        step["id"]
        for step in route_plan["steps"]
        if step.get("status") not in {"not_applicable", "deferred"}
    ]
    status = {
        "schema_version": 2,
        "material_id": material_id,
        "created_at": utc_now(),
        "mode": route_plan["mode"],
        "family": route_plan["family"],
        "operation": route_plan["operation"],
        "optimization_mode": route_plan.get("optimization_mode"),
        "requested_context_scope": context_resolution.get("requested_scope"),
        "resolved_context_scope": resolved_scope,
        "context_binding_sha256": context_binding["binding_sha256"],
        "execution_identity_ledger_sha256": execution_identity_ledger[
            "ledger_sha256"
        ],
        "project_pack_sha256": (
            project_manifest["pack_sha256"] if project_manifest else None
        ),
        "style_policy_snapshot_sha256": (
            project_binding.get("style_policy_snapshot_sha256")
            if project_binding
            else None
        ),
        "style_instruction_pack_sha256": (
            project_binding.get("style_instruction_pack_sha256")
            if project_binding
            else None
        ),
        "compiled_style_sha256": (
            project_binding.get("compiled_style_sha256")
            if project_binding
            else None
        ),
        "business_generation_context_sha256": (
            project_binding.get("business_generation_context_sha256")
            if project_binding
            else None
        ),
        "business_generation_content_sha256": (
            project_binding.get("business_generation_content_sha256")
            if project_binding
            else None
        ),
        "editorial_intents_snapshot_sha256": (
            project_binding.get("editorial_intents_snapshot_sha256") if project_binding else None
        ),
        "knowledge_retrieval_context_sha256": (
            project_binding.get("knowledge_retrieval_context_sha256")
            if project_binding
            else None
        ),
        "knowledge_index_sha256": (
            project_binding.get("knowledge_index_sha256")
            if project_binding
            else None
        ),
        "knowledge_context_sha256": (
            project_binding.get("knowledge_context_sha256")
            if project_binding
            else None
        ),
        "series_redundancy": route_plan.get("series_redundancy"),
        "request_sha256": stable_hash(request),
        "route_plan_sha256": route_plan.get("plan_sha256", stable_hash(route_plan)),
        "route_resolution_sha256": route_resolution["resolution_sha256"],
        "source_input_manifest_sha256": source_manifest["manifest_sha256"],
        "status": "planned",
        "context_resolution_sha256": context_resolution["resolution_sha256"],
        "current_step": active_steps[0] if active_steps else None,
        "blocked_steps": [],
    }
    write_yaml(run_root / "status.yaml", status)
    return {"run_root": str(run_root), "status": status}


def _snapshot_run_source_inputs(run_root: Path, request: dict[str, Any]) -> dict[str, Any]:
    """Copy material source bytes into the Run Pack before production starts.

    The snapshot is not by itself durable storage. It is the exact byte set
    that the final recovery manifest and persistence receipt must cover.
    """

    raw_values: list[tuple[str, str]] = []
    for field in (
        "source_tz",
        "source_files",
        "attachments",
        "context_files",
        "style_files",
    ):
        raw = request.get(field)
        if raw is None:
            continue
        values = raw if isinstance(raw, list) else [raw]
        for value in values:
            if not isinstance(value, (str, Path)):
                raise TypeError(f"request.{field} values must be paths or references")
            raw_values.append((field, str(value)))

    for current_field in ("current_content", "current_content_snapshot_ref"):
        current_content = request.get(current_field)
        if isinstance(current_content, (str, Path)):
            try:
                current_content_is_file = Path(current_content).is_file()
            except OSError:
                current_content_is_file = False
            if current_content_is_file:
                raw_values.append((current_field, str(current_content)))

    deduplicated_values: list[tuple[str, str]] = []
    seen_source_refs: set[tuple[str, str]] = set()
    for field, raw_ref in raw_values:
        source = Path(raw_ref).expanduser()
        try:
            source_key = (
                "file",
                str(source.resolve()),
            ) if source.is_file() else ("reference", raw_ref.strip())
        except OSError:
            source_key = ("reference", raw_ref.strip())
        if source_key in seen_source_refs:
            continue
        seen_source_refs.add(source_key)
        deduplicated_values.append((field, raw_ref))
    raw_values = deduplicated_values

    snapshot_root = run_root / "inputs" / "source-files"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, Any]] = []
    used_names: set[str] = set()
    for index, (field, raw_ref) in enumerate(raw_values, start=1):
        source = Path(raw_ref).expanduser()
        try:
            source_is_file = source.is_file()
        except OSError:
            source_is_file = False
        if not source_is_file:
            entries.append({
                "field": field,
                "source_ref": raw_ref,
                "snapshot_status": "unresolved_external_reference",
                "snapshot_ref": None,
                "byte_size": None,
                "sha256": None,
            })
            continue
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", source.name).strip("-._")
        safe_name = safe_name or f"source-{index:03d}.bin"
        candidate_name = f"source-{index:03d}-{safe_name}"
        while candidate_name in used_names:
            candidate_name = f"source-{index:03d}-{stable_hash(raw_ref)[:8]}-{safe_name}"
        used_names.add(candidate_name)
        target = snapshot_root / candidate_name
        shutil.copy2(source, target)
        source_hash = sha256_file(source)
        if sha256_file(target) != source_hash:
            raise RuntimeError(f"source input snapshot hash mismatch: {raw_ref}")
        entries.append({
            "field": field,
            "source_ref": raw_ref,
            "snapshot_status": "snapshotted",
            "snapshot_ref": target.relative_to(run_root).as_posix(),
            "byte_size": target.stat().st_size,
            "sha256": source_hash,
        })

    payload = {
        "schema_version": 1,
        "artifact_type": "source_input_manifest",
        "created_at": utc_now(),
        "entries": entries,
        "unresolved_count": sum(
            entry["snapshot_status"] != "snapshotted" for entry in entries
        ),
    }
    payload["manifest_sha256"] = stable_hash(payload)
    return payload


def _preflight_run_source_inputs(request: dict[str, Any]) -> None:
    """Reject missing local inputs before a Run Pack directory is created."""

    for field in (
        "source_tz",
        "source_files",
        "attachments",
        "context_files",
        "style_files",
        "current_content_snapshot_ref",
    ):
        raw = request.get(field)
        if raw is None:
            continue
        values = raw if isinstance(raw, list) else [raw]
        for value in values:
            if not isinstance(value, (str, Path)):
                raise TypeError(
                    f"request.{field} values must be paths or references"
                )
            reference = str(value).strip()
            if reference.startswith(("http://", "https://")) and field != "source_tz":
                continue
            try:
                exists = Path(reference).expanduser().is_file()
            except OSError:
                exists = False
            if not exists:
                raise ValueError(f"source_input_preflight_missing:{field}:{reference}")

    current = request.get("current_content")
    if not isinstance(current, (str, Path)):
        return
    reference = str(current).strip()
    if not reference or reference.startswith(("http://", "https://")) or "\n" in reference:
        return
    path = Path(reference).expanduser()
    looks_like_path = bool(path.suffix) or "/" in reference or "\\" in reference
    if looks_like_path and not path.is_file():
        raise ValueError(f"source_input_preflight_missing:current_content:{reference}")


def append_change_log(root: str | Path, record: dict[str, Any]) -> dict[str, Any]:
    payload = dict(record)
    payload.setdefault("recorded_at", utc_now())
    project_root = validate_project_root(root)
    with _project_brief_lock(project_root):
        _recover_brief_transaction_unlocked(project_root)
        if _project_pack_needs_migration(project_root):
            _migrate_project_pack_unlocked(
                project_root,
                storage_scope="unverified_workspace",
            )
        verification = verify_project_manifest(project_root)
        if verification["status"] != "pass":
            raise ValueError(
                "Project Pack manifest mismatch: "
                + ",".join(verification["blockers"])
            )
        project = read_data(project_root / PROJECT_PACK_DIR / "project.yaml")
        stage_root = _prepare_stage_unlocked(project_root)
        target = stage_root / PROJECT_PACK_DIR / "changes/change-log.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)
        current = target.read_text(encoding="utf-8") if target.exists() else ""
        atomic_write_text(
            target,
            current + json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n",
        )
        refresh_project_manifest(stage_root)
        _validate_current_pack_files(stage_root)
        return _commit_stage_unlocked(
            project_root,
            stage_root,
            operation="append_change_log",
            expected_revision=int(project.get("brief_revision", 0)),
        )


def verify_project_manifest(root: str | Path) -> dict[str, Any]:
    """Reconcile the persisted Project Pack manifest without rewriting it."""

    project_root = validate_project_root(root)
    pack_root = project_root / PROJECT_PACK_DIR
    manifest_path = pack_root / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("project-pack/manifest.json is missing")
    manifest = read_data(manifest_path)
    if not isinstance(manifest, dict):
        raise ValueError("project-pack/manifest.json must contain an object")
    actual_inventory, actual_files, actual_errors = _actual_inventory(pack_root)
    blockers: list[str] = []
    warnings: list[str] = []
    if manifest.get("schema_version") != 1:
        blockers.append("project_pack_manifest_schema_version_invalid")
    if manifest.get("state_model") != "project-pack":
        blockers.append("project_pack_manifest_state_model_invalid")
    blockers.extend(actual_errors)
    declared_inventory, canonical_declared_files, declared_errors = (
        _canonical_inventory(manifest.get("files"))
    )
    blockers.extend(declared_errors)
    declared_paths = [entry["path"] for entry in canonical_declared_files]
    collisions = _case_insensitive_path_collisions(
        ["manifest.json", *declared_paths]
    )
    blockers.extend(
        "project_pack_manifest_case_insensitive_path_collision:" + collision
        for collision in collisions
    )
    diff = _inventory_diff(declared_inventory, actual_inventory)
    inventory_matches = (
        not declared_errors
        and not actual_errors
        and declared_inventory == actual_inventory
    )
    if not inventory_matches:
        blockers.append("project_pack_file_inventory_mismatch")
    actual_pack_sha256 = stable_hash(actual_files)
    declared_pack_sha256 = manifest.get("pack_sha256")
    raw_declared_files = manifest.get("files")
    inventory_needs_normalization = (
        inventory_matches and raw_declared_files != actual_files
    )
    aggregate_mismatch = (
        inventory_matches and declared_pack_sha256 != actual_pack_sha256
    )
    if inventory_needs_normalization:
        warnings.append("project_pack_legacy_inventory_normalization_required")
    if aggregate_mismatch:
        warnings.append("project_pack_legacy_aggregate_hash_mismatch")
    if not isinstance(declared_pack_sha256, str) or not re.fullmatch(
        r"[a-f0-9]{64}", declared_pack_sha256
    ):
        if not inventory_matches:
            blockers.append("project_pack_manifest_pack_sha256_invalid")
        elif "project_pack_legacy_aggregate_hash_mismatch" not in warnings:
            warnings.append("project_pack_legacy_aggregate_hash_mismatch")
    blockers = sorted(set(blockers))
    warnings = sorted(set(warnings))
    return {
        "status": "pass" if not blockers else "blocked",
        "blockers": blockers,
        "warnings": warnings,
        "manifest_ref": str(manifest_path),
        "manifest_sha256": sha256_file(manifest_path),
        "pack_sha256": actual_pack_sha256,
        "canonical_pack_sha256": actual_pack_sha256,
        "declared_pack_sha256": declared_pack_sha256,
        "canonical_files": actual_files,
        "inventory_diff": diff,
        "inventory_matches": inventory_matches,
        "needs_reseal": inventory_needs_normalization or aggregate_mismatch,
        "file_count": len(actual_files),
    }


def _deep_project_pack_blockers(project_root: Path) -> list[str]:
    """Collect independent profile and cross-file failures without mutation."""

    pack_root = project_root / PROJECT_PACK_DIR
    blockers: list[str] = []
    onboarding: dict[str, Any] | None = None
    onboarding_path = pack_root / ONBOARDING_RECORD
    if onboarding_path.is_file():
        try:
            onboarding = read_data(onboarding_path)
            blockers.extend(
                f"onboarding:{value}"
                for value in validate_onboarding_state(onboarding)
            )
        except Exception as exc:
            blockers.append(f"onboarding_unreadable:{type(exc).__name__}")
    else:
        blockers.append("onboarding_missing")

    research_path = pack_root / "profiles/research/default.yaml"
    if research_path.is_file():
        try:
            blockers.extend(
                f"research:{value}"
                for value in validate_research_profile(read_data(research_path))
            )
        except Exception as exc:
            blockers.append(f"research_unreadable:{type(exc).__name__}")
    else:
        blockers.append("research_profile_missing")

    language_dir = pack_root / "profiles/language"
    language_paths = (
        _sorted_relative_paths(language_dir.glob("*.yaml"), language_dir)
        if language_dir.is_dir()
        else []
    )
    if not language_paths:
        blockers.append("language_profiles_missing")
    for path in language_paths:
        try:
            blockers.extend(
                f"language:{path.name}:{value}"
                for value in validate_language_profile(read_data(path))
            )
        except Exception as exc:
            blockers.append(
                f"language_unreadable:{path.name}:{type(exc).__name__}"
            )

    style_dir = pack_root / "profiles/style"
    style_paths = (
        _sorted_relative_paths(style_dir.glob("*.yaml"), style_dir)
        if style_dir.is_dir()
        else []
    )
    if not style_paths:
        blockers.append("style_profiles_missing")
    for path in style_paths:
        try:
            profile = read_data(path)
            blockers.extend(
                f"style:{path.name}:{value}"
                for value in validate_style_policy(profile)
            )
            if not validate_style_policy(profile):
                blockers.extend(
                    f"style:{path.name}:{value}"
                    for value in validate_style_source_snapshots(profile, pack_root)
                )
        except Exception as exc:
            blockers.append(f"style_unreadable:{path.name}:{type(exc).__name__}")

    if isinstance(onboarding, dict):
        blockers.extend(
            f"profile_consistency:{value}"
            for value in _onboarding_profile_consistency_blockers(
                pack_root, onboarding
            )
        )
    try:
        _validate_current_pack_files(project_root)
    except Exception as exc:
        blockers.append(f"cross_file:{type(exc).__name__}:{exc}")
    return sorted(set(blockers))


def diagnose_project_pack(root: str | Path) -> dict[str, Any]:
    """Deeply diagnose a Project Pack without locks, recovery or writes."""

    project_root = validate_project_root(root)
    manifest_blockers: list[str] = []
    verification: dict[str, Any] | None = None
    try:
        verification = verify_project_manifest(project_root)
        manifest_blockers = list(verification.get("blockers", []))
    except Exception as exc:
        manifest_blockers = [
            f"project_pack_manifest_unreadable:{type(exc).__name__}"
        ]
    deep_blockers = _deep_project_pack_blockers(project_root)
    warnings = (
        list(verification.get("warnings", []))
        if verification is not None
        else []
    )
    repairable_manifest = (
        verification is not None
        and set(manifest_blockers) <= {"project_pack_file_inventory_mismatch"}
        and not deep_blockers
    )
    if not manifest_blockers and not warnings and not deep_blockers:
        status = "healthy"
    elif (not manifest_blockers or repairable_manifest) and not deep_blockers:
        status = "repairable"
    else:
        status = "blocked"
    result: dict[str, Any] = {
        "schema_version": 1,
        "artifact_type": "project_pack_diagnosis",
        "status": status,
        "project_root": str(project_root),
        "manifest_verification": verification,
        "manifest_blockers": manifest_blockers,
        "deep_blockers": deep_blockers,
        "warnings": warnings,
        "repair": {
            "reseal_available": status == "repairable",
            "content_change_confirmation_required": bool(manifest_blockers),
            "requires_expected_manifest_sha256": True,
        },
    }
    result["diagnosis_sha256"] = stable_hash(result)
    return result


def _project_pack_repair_backup(
    project_root: Path,
    *,
    manifest_sha256: str,
) -> tuple[str, Path]:
    backup_id = (
        utc_now().replace(":", "").replace("+", "-")
        + "-"
        + manifest_sha256[:16]
    )
    backup_root = project_root / PROJECT_PACK_REPAIR_BACKUPS / backup_id
    suffix = 1
    while backup_root.exists():
        backup_root = (
            project_root
            / PROJECT_PACK_REPAIR_BACKUPS
            / f"{backup_id}-{suffix}"
        )
        suffix += 1
    backup_root.mkdir(parents=True)
    manifest_path = project_root / PROJECT_PACK_DIR / "manifest.json"
    _atomic_copy(manifest_path, backup_root / "manifest.json")
    _atomic_write_json(backup_root / "receipt.json", {
        "schema_version": 1,
        "artifact_type": "project_pack_repair_backup",
        "backup_id": backup_root.name,
        "created_at": utc_now(),
        "source_manifest_ref": f"{PROJECT_PACK_DIR}/manifest.json",
        "source_manifest_sha256": manifest_sha256,
        "backup_manifest_sha256": sha256_file(backup_root / "manifest.json"),
    })
    return backup_root.name, backup_root


def repair_project_pack(
    root: str | Path,
    *,
    expected_manifest_sha256: str,
    dry_run: bool = True,
    allow_inventory_changes: bool = False,
) -> dict[str, Any]:
    """Stage and atomically reseal a validated pack behind manifest SHA CAS."""

    if not isinstance(dry_run, bool) or not isinstance(allow_inventory_changes, bool):
        raise TypeError("dry_run and allow_inventory_changes must be booleans")
    if not isinstance(expected_manifest_sha256, str) or not re.fullmatch(
        r"[a-f0-9]{64}", expected_manifest_sha256
    ):
        raise ValueError("expected_manifest_sha256 must be a SHA-256 digest")
    project_root = validate_project_root(root)

    def inspect() -> tuple[dict[str, Any], dict[str, Any]]:
        manifest_path = project_root / PROJECT_PACK_DIR / "manifest.json"
        actual_manifest_sha256 = sha256_file(manifest_path)
        if actual_manifest_sha256 != expected_manifest_sha256:
            raise ValueError("project pack manifest CAS conflict")
        diagnosis = diagnose_project_pack(project_root)
        verification = diagnosis.get("manifest_verification")
        if not isinstance(verification, dict):
            raise ValueError("Project Pack manifest cannot be repaired safely")
        manifest_blockers = set(diagnosis.get("manifest_blockers", []))
        unsupported = manifest_blockers - {"project_pack_file_inventory_mismatch"}
        if unsupported:
            raise ValueError(
                "Project Pack has non-resealable manifest blockers: "
                + ",".join(sorted(unsupported))
            )
        if manifest_blockers and not allow_inventory_changes:
            raise ValueError(
                "inventory bytes differ; set allow_inventory_changes=True "
                "only after reviewing diagnosis.inventory_diff"
            )
        if diagnosis.get("deep_blockers"):
            raise ValueError(
                "Project Pack deep validation failed: "
                + ",".join(diagnosis["deep_blockers"])
            )
        return diagnosis, verification

    if dry_run:
        diagnosis, verification = inspect()
        proposed_manifest = {
            "schema_version": 1,
            "generated_at": utc_now(),
            "state_model": "project-pack",
            "files": verification["canonical_files"],
            "pack_sha256": verification["canonical_pack_sha256"],
        }
        return {
            "schema_version": 1,
            "artifact_type": "project_pack_repair_receipt",
            "status": "dry_run",
            "applied": False,
            "expected_manifest_sha256": expected_manifest_sha256,
            "diagnosis_sha256": diagnosis["diagnosis_sha256"],
            "warnings": verification.get("warnings", []),
            "inventory_diff": verification.get("inventory_diff", {}),
            "proposed_manifest": proposed_manifest,
            "proposed_pack_sha256": proposed_manifest["pack_sha256"],
        }

    with _project_brief_lock(project_root):
        _recover_brief_transaction_unlocked(project_root)
        diagnosis, verification = inspect()
        stage_root = _prepare_stage_unlocked(project_root)
        refresh_project_manifest(stage_root)
        _validate_current_pack_files(stage_root)
        backup_id: str | None = None
        backup_root: Path | None = None
        try:
            backup_id, backup_root = _project_pack_repair_backup(
                project_root,
                manifest_sha256=expected_manifest_sha256,
            )
            manifest = _commit_stage_unlocked(
                project_root,
                stage_root,
                operation="repair_project_pack",
                expected_revision=None,
                expected_manifest_sha256=expected_manifest_sha256,
                expected_live_pack_sha256=verification["canonical_pack_sha256"],
                allow_live_manifest_mismatch=True,
            )
            final_verification = verify_project_manifest(project_root)
            if (
                final_verification["status"] != "pass"
                or final_verification["warnings"]
            ):
                raise RuntimeError(
                    "repaired Project Pack did not reach canonical state"
                )
        except Exception:
            if backup_root is not None and (backup_root / "manifest.json").is_file():
                _atomic_copy(
                    backup_root / "manifest.json",
                    project_root / PROJECT_PACK_DIR / "manifest.json",
                )
            (project_root / BRIEF_JOURNAL).unlink(missing_ok=True)
            _discard_stage_unlocked(project_root)
            raise
        return {
            "schema_version": 1,
            "artifact_type": "project_pack_repair_receipt",
            "status": "repaired",
            "applied": True,
            "previous_manifest_sha256": expected_manifest_sha256,
            "manifest_sha256": final_verification["manifest_sha256"],
            "previous_pack_sha256": verification.get("declared_pack_sha256"),
            "pack_sha256": manifest["pack_sha256"],
            "diagnosis_sha256": diagnosis["diagnosis_sha256"],
            "backup_id": backup_id,
            "backup_ref": str(backup_root) if backup_root is not None else None,
        }


def reseal_project_pack(
    root: str | Path,
    *,
    expected_manifest_sha256: str,
    dry_run: bool = True,
    allow_inventory_changes: bool = False,
) -> dict[str, Any]:
    """Named public alias for the governed Project Pack repair operation."""

    return repair_project_pack(
        root,
        expected_manifest_sha256=expected_manifest_sha256,
        dry_run=dry_run,
        allow_inventory_changes=allow_inventory_changes,
    )

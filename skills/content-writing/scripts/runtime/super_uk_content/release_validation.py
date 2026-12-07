from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

import yaml


FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
SUPPORTED_BUNDLE_SCHEMA = "super-uk-personal-skill-bundle/1.2"
SUPPORTED_PAYLOAD_ALGORITHM = (
    "sha256-path-null-content-null/full-skill-excluding-bundle/v2"
)
SUPPORTED_TREE_ALGORITHM = "sha256-path-null-content-null/tree-relative/v1"

_IGNORED_DIRS = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".rsync-tmp",
    ".ruff_cache",
    "__pycache__",
}
_IGNORED_FILES = {".DS_Store"}


def _is_ignored(relative_path: Path, *, exclude_bundle: bool) -> bool:
    if any(part in _IGNORED_DIRS for part in relative_path.parts):
        return True
    if relative_path.name in _IGNORED_FILES or relative_path.suffix in {".pyc", ".pyo"}:
        return True
    return exclude_bundle and relative_path == Path("BUNDLE.json")


def hash_tree(root: str | Path, *, exclude_bundle: bool = False) -> str:
    """Hash a deterministic path/content stream rooted at ``root``.

    Paths use POSIX separators and are relative to ``root``. BUNDLE.json is
    excluded only for the full-skill payload because it stores that payload's
    digest. Generated interpreter/test caches are ignored.
    """

    tree_root = Path(root).resolve()
    if not tree_root.is_dir():
        raise FileNotFoundError(tree_root)
    digest = hashlib.sha256()
    files: list[Path] = []
    for path in tree_root.rglob("*"):
        relative = path.relative_to(tree_root)
        if _is_ignored(relative, exclude_bundle=exclude_bundle):
            continue
        if path.is_symlink():
            raise ValueError(f"symlink_not_allowed:{relative.as_posix()}")
        if path.is_file():
            files.append(path)
    for path in sorted(files, key=lambda value: value.relative_to(tree_root).as_posix()):
        relative = path.relative_to(tree_root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def full_skill_payload_sha256(skill_root: str | Path) -> str:
    return hash_tree(skill_root, exclude_bundle=True)


def file_sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_release_manifest(system_root: str | Path) -> dict[str, Any]:
    path = Path(system_root) / "registry" / "release-manifest.yaml"
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("release manifest must be an object")
    return payload


def _manifest_blockers(manifest: dict[str, Any]) -> list[str]:
    blockers: list[str] = []
    if manifest.get("schema_version") != "super-uk-release-manifest/1.0":
        blockers.append("release_manifest_schema_invalid")
    version = manifest.get("system_version")
    if not isinstance(version, str) or not version.strip():
        blockers.append("release_manifest_system_version_missing")

    contract = manifest.get("bundle_contract")
    if not isinstance(contract, dict):
        blockers.append("release_manifest_bundle_contract_missing")
        contract = {}
    if contract.get("schema_version") != SUPPORTED_BUNDLE_SCHEMA:
        blockers.append("release_manifest_bundle_schema_unsupported")
    if contract.get("payload_algorithm") != SUPPORTED_PAYLOAD_ALGORITHM:
        blockers.append("release_manifest_payload_algorithm_unsupported")
    if contract.get("tree_algorithm") != SUPPORTED_TREE_ALGORITHM:
        blockers.append("release_manifest_tree_algorithm_unsupported")
    component_hashes = contract.get("required_component_hashes")
    if not isinstance(component_hashes, list) or any(
        not isinstance(value, str) for value in component_hashes
    ) or set(component_hashes) != {
        "skill_instruction_sha256",
        "openai_metadata_sha256",
    }:
        blockers.append("release_manifest_component_hashes_invalid")

    role_rules = manifest.get("role_rules")
    if not isinstance(role_rules, dict) or not role_rules:
        blockers.append("release_manifest_role_rules_missing")
        role_rules = {}
    else:
        for role, rule in role_rules.items():
            if not isinstance(role, str) or not role:
                blockers.append("release_manifest_role_name_invalid")
            if not isinstance(rule, dict):
                blockers.append(f"release_manifest_role_rule_invalid:{role}")
                continue
            if not isinstance(rule.get("required_embedded_trees"), bool):
                blockers.append(
                    f"release_manifest_role_embedded_tree_policy_missing:{role}"
                )

    required = manifest.get("required_skills")
    if not isinstance(required, list) or not required:
        blockers.append("release_manifest_required_skills_missing")
        required = []
    names: list[str] = []
    for index, row in enumerate(required):
        if not isinstance(row, dict):
            blockers.append(f"release_manifest_skill_invalid:{index}")
            continue
        name = row.get("name")
        role = row.get("role")
        if not isinstance(name, str) or not name:
            blockers.append(f"release_manifest_skill_name_invalid:{index}")
        else:
            names.append(name)
        if role not in role_rules:
            blockers.append(f"release_manifest_skill_role_invalid:{name}:{role}")
    duplicates = sorted(name for name, count in Counter(names).items() if count > 1)
    if duplicates:
        blockers.append("release_manifest_skill_names_duplicate:" + ",".join(duplicates))

    anchor = manifest.get("release_anchor_skill")
    if anchor not in names:
        blockers.append("release_manifest_anchor_not_required")

    dependencies = manifest.get("role_dependencies", [])
    if not isinstance(dependencies, list):
        blockers.append("release_manifest_role_dependencies_invalid")
        dependencies = []
    for index, dependency in enumerate(dependencies):
        if not isinstance(dependency, dict):
            blockers.append(f"release_manifest_role_dependency_invalid:{index}")
            continue
        role = dependency.get("role")
        requires = dependency.get("requires")
        if role not in role_rules:
            blockers.append(f"release_manifest_dependency_role_unknown:{role}")
        if not isinstance(requires, list) or not requires:
            blockers.append(f"release_manifest_dependency_targets_missing:{role}")
            continue
        unknown = sorted(set(requires) - set(names))
        if unknown:
            blockers.append(
                f"release_manifest_dependency_targets_unknown:{role}:"
                + ",".join(unknown)
            )
    return blockers


def _read_frontmatter(path: Path) -> tuple[dict[str, Any] | None, list[str]]:
    blockers: list[str] = []
    try:
        text = path.read_text(encoding="utf-8")
    except Exception as exc:
        return None, [f"skill_read_error:{type(exc).__name__}:{exc}"]
    match = FRONTMATTER_RE.match(text)
    if not match:
        return None, ["skill_frontmatter_missing"]
    try:
        frontmatter = yaml.safe_load(match.group(1))
    except Exception as exc:
        return None, [f"skill_frontmatter_invalid:{type(exc).__name__}:{exc}"]
    if not isinstance(frontmatter, dict):
        return None, ["skill_frontmatter_not_object"]
    if set(frontmatter) != {"name", "description"}:
        blockers.append("skill_frontmatter_fields_invalid")
    if not isinstance(frontmatter.get("description"), str) or not frontmatter["description"].strip():
        blockers.append("skill_description_missing")
    if not text[match.end() :].strip():
        blockers.append("skill_instructions_missing")
    return frontmatter, blockers


def _read_openai_metadata(path: Path, skill_name: str) -> tuple[dict[str, Any] | None, list[str]]:
    blockers: list[str] = []
    if not path.is_file():
        return None, ["openai_metadata_missing"]
    try:
        metadata = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return None, [f"openai_metadata_invalid:{type(exc).__name__}:{exc}"]
    if not isinstance(metadata, dict):
        return None, ["openai_metadata_not_object"]
    interface = metadata.get("interface")
    if not isinstance(interface, dict):
        blockers.append("openai_interface_missing")
        interface = {}
    for field in ("display_name", "short_description", "default_prompt"):
        if not isinstance(interface.get(field), str) or not interface[field].strip():
            blockers.append(f"openai_interface_field_missing:{field}")
    if f"${skill_name}" not in str(interface.get("default_prompt", "")):
        blockers.append("openai_default_prompt_skill_missing")
    policy = metadata.get("policy")
    if not isinstance(policy, dict) or not isinstance(
        policy.get("allow_implicit_invocation"), bool
    ):
        blockers.append("openai_implicit_policy_missing")
    return metadata, blockers


def _load_bundle(path: Path) -> tuple[dict[str, Any] | None, list[str]]:
    if not path.is_file():
        return None, ["bundle_missing"]
    try:
        bundle = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return None, [f"bundle_invalid:{type(exc).__name__}:{exc}"]
    if not isinstance(bundle, dict):
        return None, ["bundle_not_object"]
    return bundle, []


def _index_installed_skills(installation_root: Path) -> tuple[dict[str, list[Path]], list[str]]:
    index: dict[str, list[Path]] = {}
    blockers: list[str] = []
    if not installation_root.is_dir():
        return index, ["installation_root_missing"]
    for directory in sorted(installation_root.iterdir()):
        skill_path = directory / "SKILL.md"
        if not directory.is_dir() or not skill_path.is_file():
            continue
        frontmatter, frontmatter_blockers = _read_frontmatter(skill_path)
        if frontmatter is None:
            blockers.extend(
                f"installed_skill_unreadable:{directory.name}:{value}"
                for value in frontmatter_blockers
            )
            continue
        name = frontmatter.get("name")
        if isinstance(name, str) and name:
            index.setdefault(name, []).append(directory)
    return index, blockers


def _validate_required_skill(
    skill_root: Path,
    requirement: dict[str, Any],
    manifest: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    name = str(requirement["name"])
    role = str(requirement["role"])
    blockers: list[str] = []

    frontmatter, frontmatter_blockers = _read_frontmatter(skill_root / "SKILL.md")
    blockers.extend(frontmatter_blockers)
    if frontmatter is not None and frontmatter.get("name") != name:
        blockers.append("skill_name_mismatch")

    metadata, metadata_blockers = _read_openai_metadata(
        skill_root / "agents" / "openai.yaml", name
    )
    blockers.extend(metadata_blockers)

    bundle, bundle_blockers = _load_bundle(skill_root / "BUNDLE.json")
    blockers.extend(bundle_blockers)
    contract = manifest.get("bundle_contract")
    if not isinstance(contract, dict):
        contract = {}
    version = manifest.get("system_version")
    role_rules = manifest.get("role_rules")
    if not isinstance(role_rules, dict):
        role_rules = {}
    role_rule = role_rules.get(role)
    if not isinstance(role_rule, dict):
        role_rule = {}
    if bundle is not None:
        if bundle.get("schema_version") != contract["schema_version"]:
            blockers.append("bundle_schema_mismatch")
        if bundle.get("system_version") != version:
            blockers.append("system_version_mismatch")
        if bundle.get("bundle_payload_algorithm") != contract["payload_algorithm"]:
            blockers.append("bundle_payload_algorithm_mismatch")
        if bundle.get("tree_hash_algorithm") != contract["tree_algorithm"]:
            blockers.append("tree_hash_algorithm_mismatch")
        if bundle.get("skill_name") != name:
            blockers.append("bundle_skill_name_mismatch")
        if bundle.get("release_role") != role:
            blockers.append("bundle_release_role_mismatch")
        if not SHA256_RE.fullmatch(str(bundle.get("system_tree_sha256", ""))):
            blockers.append("bundle_system_tree_hash_invalid")
        if not SHA256_RE.fullmatch(str(bundle.get("runtime_tree_sha256", ""))):
            blockers.append("bundle_runtime_tree_hash_invalid")
        if not SHA256_RE.fullmatch(str(bundle.get("bundle_payload_sha256", ""))):
            blockers.append("bundle_payload_hash_invalid")
        else:
            try:
                calculated_payload = full_skill_payload_sha256(skill_root)
            except Exception as exc:
                blockers.append(f"bundle_payload_hash_error:{type(exc).__name__}:{exc}")
            else:
                if calculated_payload != bundle.get("bundle_payload_sha256"):
                    blockers.append("bundle_payload_hash_mismatch")
        instruction_path = skill_root / "SKILL.md"
        if not SHA256_RE.fullmatch(
            str(bundle.get("skill_instruction_sha256", ""))
        ):
            blockers.append("skill_instruction_hash_invalid")
        elif instruction_path.is_file() and file_sha256(instruction_path) != bundle.get(
            "skill_instruction_sha256"
        ):
            blockers.append("skill_instruction_hash_mismatch")
        metadata_path = skill_root / "agents" / "openai.yaml"
        if not SHA256_RE.fullmatch(
            str(bundle.get("openai_metadata_sha256", ""))
        ):
            blockers.append("openai_metadata_hash_invalid")
        elif metadata_path.is_file() and file_sha256(metadata_path) != bundle.get(
            "openai_metadata_sha256"
        ):
            blockers.append("openai_metadata_hash_mismatch")

        if metadata is not None:
            policy = metadata.get("policy")
            allow_implicit = (
                policy.get("allow_implicit_invocation")
                if isinstance(policy, dict)
                else None
            )
            if isinstance(allow_implicit, bool) and bundle.get("implicit_invocation") != allow_implicit:
                blockers.append("implicit_invocation_policy_mismatch")

        if role_rule.get("required_embedded_trees") is True:
            system_tree = skill_root / "references" / "system"
            runtime_tree = skill_root / "scripts" / "runtime"
            if not system_tree.is_dir():
                blockers.append("embedded_system_tree_missing")
            else:
                try:
                    if hash_tree(system_tree) != bundle.get("system_tree_sha256"):
                        blockers.append("embedded_system_tree_hash_mismatch")
                except Exception as exc:
                    blockers.append(
                        f"embedded_system_tree_hash_error:{type(exc).__name__}:{exc}"
                    )
            if not runtime_tree.is_dir():
                blockers.append("embedded_runtime_tree_missing")
            else:
                try:
                    if hash_tree(runtime_tree) != bundle.get("runtime_tree_sha256"):
                        blockers.append("embedded_runtime_tree_hash_mismatch")
                except Exception as exc:
                    blockers.append(
                        f"embedded_runtime_tree_hash_error:{type(exc).__name__}:{exc}"
                    )

    return (
        {
            "name": name,
            "role": role,
            "path": str(skill_root),
            "status": "pass" if not blockers else "fail",
            "blockers": sorted(set(blockers)),
        },
        bundle,
    )


def _prefix_skill_blockers(skill_name: str, blockers: Iterable[str]) -> list[str]:
    return [f"skill:{skill_name}:{value}" for value in blockers]


def validate_installation(
    installation_root: str | Path,
    system_root: str | Path,
) -> dict[str, Any]:
    """Validate the active multi-skill release declared by its release manifest."""

    install_root = Path(installation_root).resolve()
    core_root = Path(system_root).resolve()
    blockers: list[str] = []
    try:
        manifest = load_release_manifest(core_root)
    except Exception as exc:
        return {
            "status": "fail",
            "installation_root": str(install_root),
            "system_root": str(core_root),
            "required_skill_count": 0,
            "installed_required_skill_count": 0,
            "skills": [],
            "blockers": [f"release_manifest_invalid:{type(exc).__name__}:{exc}"],
        }

    blockers.extend(_manifest_blockers(manifest))
    required = manifest.get("required_skills")
    if not isinstance(required, list):
        required = []

    index, index_blockers = _index_installed_skills(install_root)
    blockers.extend(index_blockers)
    skill_results: list[dict[str, Any]] = []
    bundles: dict[str, dict[str, Any]] = {}
    for requirement in required:
        if not isinstance(requirement, dict):
            continue
        name = requirement.get("name")
        role = requirement.get("role")
        if not isinstance(name, str) or not name or not isinstance(role, str):
            continue
        paths = index.get(name, [])
        if not paths:
            blockers.append(f"required_skill_missing:{name}")
            skill_results.append(
                {
                    "name": name,
                    "role": role,
                    "path": None,
                    "status": "fail",
                    "blockers": ["required_skill_missing"],
                }
            )
            continue
        if len(paths) > 1:
            blockers.append(f"required_skill_duplicate:{name}")
            skill_results.append(
                {
                    "name": name,
                    "role": role,
                    "path": None,
                    "status": "fail",
                    "blockers": ["required_skill_duplicate"],
                }
            )
            continue
        result, bundle = _validate_required_skill(paths[0], requirement, manifest)
        skill_results.append(result)
        blockers.extend(_prefix_skill_blockers(name, result["blockers"]))
        if bundle is not None:
            bundles[name] = bundle

    versions = sorted(
        {
            str(bundle.get("system_version"))
            for bundle in bundles.values()
            if bundle.get("system_version") is not None
        }
    )
    if len(versions) > 1:
        blockers.append("mixed_system_versions:" + ",".join(versions))

    anchor_name = manifest.get("release_anchor_skill")
    anchor_bundle = bundles.get(str(anchor_name))
    if anchor_bundle is None:
        blockers.append("release_anchor_bundle_unavailable")
        anchor_system_hash = None
        anchor_runtime_hash = None
    else:
        anchor_system_hash = anchor_bundle.get("system_tree_sha256")
        anchor_runtime_hash = anchor_bundle.get("runtime_tree_sha256")
        for name, bundle in bundles.items():
            if bundle.get("system_tree_sha256") != anchor_system_hash:
                blockers.append(f"release_system_tree_hash_mismatch:{name}")
            if bundle.get("runtime_tree_sha256") != anchor_runtime_hash:
                blockers.append(f"release_runtime_tree_hash_mismatch:{name}")

    required_names = {
        row.get("name")
        for row in required
        if isinstance(row, dict) and isinstance(row.get("name"), str)
    }
    role_members: dict[str, list[str]] = {}
    for row in required:
        if isinstance(row, dict) and isinstance(row.get("name"), str):
            role_members.setdefault(str(row.get("role")), []).append(row["name"])
    skill_status_by_name = {
        str(result.get("name")): result.get("status") for result in skill_results
    }
    for dependency in manifest.get("role_dependencies", []):
        if not isinstance(dependency, dict):
            continue
        for depender in role_members.get(str(dependency.get("role")), []):
            for target in dependency.get("requires", []):
                if target not in required_names:
                    continue
                if target not in index or len(index[target]) != 1:
                    blockers.append(f"role_dependency_missing:{depender}:{target}")
                elif skill_status_by_name.get(target) != "pass":
                    blockers.append(f"role_dependency_invalid:{depender}:{target}")

    role_counts = Counter(
        row.get("role") for row in required if isinstance(row, dict) and row.get("role")
    )
    installed_required = sum(
        1 for result in skill_results if result.get("path") is not None
    )
    return {
        "status": "pass" if not blockers else "fail",
        "system_version": manifest.get("system_version"),
        "installation_root": str(install_root),
        "system_root": str(core_root),
        "required_skill_count": len(required),
        "installed_required_skill_count": installed_required,
        "required_role_counts": dict(sorted(role_counts.items())),
        "release_anchor_skill": anchor_name,
        "system_tree_sha256": anchor_system_hash,
        "runtime_tree_sha256": anchor_runtime_hash,
        "skills": skill_results,
        "blockers": sorted(set(blockers)),
    }


def discover_installation_root(system_root: str | Path) -> Path | None:
    """Find a personal-skills root for an embedded ``references/system`` tree."""

    core_root = Path(system_root).resolve()
    if core_root.name != "system" or core_root.parent.name != "references":
        return None
    skill_root = core_root.parent.parent
    if not (skill_root / "SKILL.md").is_file():
        return None
    installation_root = skill_root.parent
    if not installation_root.is_dir():
        return None
    return installation_root

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.contracts import load_skill_contracts  # noqa: E402
from super_uk_content.modes import load_modes  # noqa: E402
from super_uk_content.utils import (  # noqa: E402
    _read_static_data_cached,
    read_data,
    write_yaml,
)


def _mode_registry(marker: str) -> dict:
    return {
        "schema_version": 1,
        "default_mode": "standard",
        "modes": {
            "standard": {"marker": marker},
            "simple": {"marker": "simple"},
        },
    }


def _contract_registry(title: str) -> dict:
    return {
        "schema_version": 1,
        "skills": [
            {
                "id": "sample-step",
                "title": title,
                "group": "test",
                "inputs": [],
                "outputs": [],
                "acceptance": ["valid"],
                "verifier": {
                    "type": "deterministic",
                    "checks": ["valid"],
                },
                "critical": False,
                "max_executions": 3,
            }
        ],
    }


class StaticRegistryCacheV15Test(unittest.TestCase):
    def setUp(self) -> None:
        _read_static_data_cached.cache_clear()

    def tearDown(self) -> None:
        _read_static_data_cached.cache_clear()

    def test_modes_reuse_absolute_path_cache_and_file_change_invalidates(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "registry"
            root.mkdir()
            modes_path = root / "modes.yaml"
            write_yaml(modes_path, _mode_registry("first"))

            first = load_modes(root)
            after_first = _read_static_data_cached.cache_info()

            alias_parent = Path(directory) / "alias-parent"
            alias_parent.mkdir()
            aliased_root = alias_parent / ".." / "registry"
            second = load_modes(aliased_root)
            after_second = _read_static_data_cached.cache_info()

            self.assertEqual("first", first["modes"]["standard"]["marker"])
            self.assertEqual(first, second)
            self.assertEqual(after_first.misses, after_second.misses)
            self.assertEqual(after_first.hits + 1, after_second.hits)

            # A caller receives an isolated value, not the shared cached object.
            second["modes"]["standard"]["marker"] = "caller-mutation"
            self.assertEqual(
                "first",
                load_modes(root)["modes"]["standard"]["marker"],
            )

            write_yaml(modes_path, _mode_registry("second-release-longer"))
            before_changed_read = _read_static_data_cached.cache_info()
            changed = load_modes(root)
            after_changed_read = _read_static_data_cached.cache_info()

            self.assertEqual(
                "second-release-longer",
                changed["modes"]["standard"]["marker"],
            )
            self.assertEqual(
                before_changed_read.misses + 1,
                after_changed_read.misses,
            )

    def test_contract_loader_reuses_parse_and_invalidates_updated_registry(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "registry"
            root.mkdir()
            contracts_path = root / "skill-contracts.yaml"
            write_yaml(contracts_path, _contract_registry("First title"))

            first = load_skill_contracts(root)
            after_first = _read_static_data_cached.cache_info()
            second = load_skill_contracts(root)
            after_second = _read_static_data_cached.cache_info()

            self.assertEqual("First title", first["sample-step"]["title"])
            self.assertEqual(after_first.misses, after_second.misses)
            self.assertEqual(after_first.hits + 1, after_second.hits)

            first["sample-step"]["title"] = "caller-mutation"
            self.assertEqual(
                "First title",
                load_skill_contracts(root)["sample-step"]["title"],
            )

            write_yaml(contracts_path, _contract_registry("Updated title"))
            before_changed_read = _read_static_data_cached.cache_info()
            updated = load_skill_contracts(root)
            after_changed_read = _read_static_data_cached.cache_info()

            self.assertEqual("Updated title", updated["sample-step"]["title"])
            self.assertEqual(
                before_changed_read.misses + 1,
                after_changed_read.misses,
            )

    def test_live_project_profile_reads_do_not_enter_static_cache(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            profile = (
                Path(directory)
                / "project-pack"
                / "profiles"
                / "style"
                / "default.yaml"
            )
            write_yaml(profile, {"profile_version": 1, "voice": "first"})
            before = _read_static_data_cached.cache_info()

            self.assertEqual("first", read_data(profile)["voice"])
            write_yaml(profile, {"profile_version": 2, "voice": "updated"})
            self.assertEqual("updated", read_data(profile)["voice"])

            self.assertEqual(before, _read_static_data_cached.cache_info())


if __name__ == "__main__":
    unittest.main()

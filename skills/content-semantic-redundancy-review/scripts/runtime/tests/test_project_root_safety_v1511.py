from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import sys
import tempfile
import unittest


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))
SKILL_ROOT = Path(__file__).resolve().parents[3]
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT", str(SKILL_ROOT / "references" / "system")
)

from super_uk_content.cli import main as cli_main  # noqa: E402
from super_uk_content.project_pack import (  # noqa: E402
    BRIEF_LOCK,
    PROJECT_ROOT_PACK_BLOCKER,
    init_project,
    refresh_project_manifest,
    verify_project_manifest,
)
from super_uk_content.utils import read_data, write_json  # noqa: E402


def _tree_snapshot(root: Path) -> list[tuple[str, str, bytes | None]]:
    if not root.exists():
        return []
    rows: list[tuple[str, str, bytes | None]] = []
    for path in sorted(
        root.rglob("*"), key=lambda item: item.relative_to(root).as_posix()
    ):
        relative = path.relative_to(root).as_posix()
        rows.append(
            ("file", relative, path.read_bytes())
            if path.is_file()
            else ("dir", relative, None)
        )
    return rows


class ProjectRootSafetyV1511Tests(unittest.TestCase):
    def test_project_pack_child_is_rejected_before_any_filesystem_change(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory) / "client"
            wrong_root = parent / "Project-Pack"
            wrong_root.mkdir(parents=True)
            marker = wrong_root / "project.yaml"
            marker.write_text("marker: true\n", encoding="utf-8")
            before = _tree_snapshot(parent)

            with self.assertRaisesRegex(ValueError, PROJECT_ROOT_PACK_BLOCKER):
                init_project(wrong_root, "Wrong nested project")

            self.assertEqual(before, _tree_snapshot(parent))
            self.assertFalse((wrong_root / "project-pack").exists())
            self.assertFalse((wrong_root / "runs").exists())
            self.assertFalse((wrong_root / BRIEF_LOCK).exists())

    def test_cli_rejects_pack_child_without_nested_pack_lock_or_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "client"
            init_project(root, "Valid project")
            wrong_root = root / "project-pack"
            output = wrong_root / "unexpected-status.json"
            before = _tree_snapshot(root)

            with self.assertRaisesRegex(ValueError, PROJECT_ROOT_PACK_BLOCKER):
                cli_main([
                    "project-status",
                    "--root",
                    str(wrong_root),
                    "--output",
                    str(output),
                ])

            self.assertEqual(before, _tree_snapshot(root))
            self.assertFalse(output.exists())
            self.assertFalse((wrong_root / BRIEF_LOCK).exists())
            self.assertFalse((wrong_root / "project-pack").exists())

    def test_read_only_status_commands_never_create_lock_or_mutate_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "client"
            init_project(root, "Read-only status")
            manifest_path = root / "project-pack" / "manifest.json"
            manifest_before = manifest_path.read_bytes()
            lock_path = root / BRIEF_LOCK
            self.assertFalse(lock_path.exists())

            for command in ("project-status", "onboarding-status"):
                with self.subTest(command=command):
                    stdout = StringIO()
                    with redirect_stdout(stdout):
                        cli_main([command, "--root", str(root)])
                    self.assertTrue(stdout.getvalue().strip())
                    self.assertFalse(lock_path.exists())
                    self.assertEqual(manifest_before, manifest_path.read_bytes())

            self.assertEqual("pass", verify_project_manifest(root)["status"])
            self.assertFalse(lock_path.exists())
            self.assertEqual(manifest_before, manifest_path.read_bytes())

    def test_status_for_missing_root_is_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing-client"
            with self.assertRaises(FileNotFoundError):
                cli_main(["project-status", "--root", str(missing)])
            self.assertFalse(missing.exists())

    def test_manifest_uses_posix_relative_sorting(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "client"
            init_project(root, "Canonical manifest")
            changes = root / "project-pack" / "changes"
            (changes / "zeta.txt").write_text("z", encoding="utf-8")
            (changes / "Alpha.txt").write_text("a", encoding="utf-8")

            manifest = refresh_project_manifest(root)
            paths = [entry["path"] for entry in manifest["files"]]

            self.assertEqual(sorted(paths), paths)
            self.assertTrue(all("\\" not in path for path in paths))
            self.assertEqual("pass", verify_project_manifest(root)["status"])

    def test_declared_manifest_rejects_case_insensitive_path_collision(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "client"
            init_project(root, "Collision manifest")
            manifest_path = root / "project-pack" / "manifest.json"
            manifest = read_data(manifest_path)
            original = dict(manifest["files"][0])
            alias = dict(original)
            alias["path"] = original["path"].swapcase()
            self.assertNotEqual(original["path"], alias["path"])
            manifest["files"].append(alias)
            write_json(manifest_path, manifest)

            result = verify_project_manifest(root)

            self.assertEqual("blocked", result["status"])
            self.assertTrue(any(
                blocker.startswith(
                    "project_pack_manifest_case_insensitive_path_collision:"
                )
                for blocker in result["blockers"]
            ))

    def test_refresh_rejects_real_case_collision_on_case_sensitive_hosts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "client"
            init_project(root, "Filesystem collision")
            changes = root / "project-pack" / "changes"
            (changes / "Case.txt").write_text("upper", encoding="utf-8")
            (changes / "case.txt").write_text("lower", encoding="utf-8")
            names = {path.name for path in changes.glob("*ase.txt")}
            if names != {"Case.txt", "case.txt"}:
                self.skipTest("host filesystem is case-insensitive")

            with self.assertRaisesRegex(
                ValueError,
                "project_pack_manifest_case_insensitive_path_collision",
            ):
                refresh_project_manifest(root)


if __name__ == "__main__":
    unittest.main()

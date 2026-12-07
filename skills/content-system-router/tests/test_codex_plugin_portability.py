from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1]
CLI = SKILL_ROOT / "scripts" / "super_uk_content_cli.py"
VENDOR = SKILL_ROOT / "scripts" / "runtime" / "vendor"
RUNTIME = SKILL_ROOT / "scripts" / "runtime"

sys.path.insert(0, str(RUNTIME))
from super_uk_content import project_pack  # noqa: E402


def clean_environment() -> dict[str, str]:
    environment = dict(os.environ)
    environment["PYTHONPATH"] = ""
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return environment


class CodexPluginPortabilityTests(unittest.TestCase):
    def test_cli_runs_without_site_packages(self) -> None:
        result = subprocess.run(
            [sys.executable, "-S", str(CLI), "--help"],
            check=False,
            capture_output=True,
            text=True,
            env=clean_environment(),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("context-resolve", result.stdout)

    def test_vendored_xlsx_backend_works_without_site_packages(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            workbook = Path(temp_dir) / "task-report-portable.xlsx"
            creator = """
import sys
sys.path.insert(0, sys.argv[1])
from openpyxl import Workbook
book = Workbook()
sheet = book.active
sheet.title = "Конкуренты"
sheet.append(["URL", "Title"])
sheet.append(["https://example.com", "Example"])
phrases = book.create_sheet("Рекомендованные фразы")
phrases.append(["Фраза", "Рекомендация"])
phrases.append(["выбор CRM", 1])
book.save(sys.argv[2])
"""
            created = subprocess.run(
                [sys.executable, "-S", "-c", creator, str(VENDOR), str(workbook)],
                check=False,
                capture_output=True,
                text=True,
                env=clean_environment(),
            )
            self.assertEqual(created.returncode, 0, created.stderr)

            detected = subprocess.run(
                [
                    sys.executable,
                    "-S",
                    str(CLI),
                    "detect-tz",
                    "--xlsx",
                    str(workbook),
                ],
                check=False,
                capture_output=True,
                text=True,
                env=clean_environment(),
            )
            self.assertEqual(detected.returncode, 0, detected.stderr)
            payload = json.loads(detected.stdout)
            self.assertEqual(payload["format"], "task_report_extended")

    def test_windows_style_project_lock_backend(self) -> None:
        calls: list[tuple[int, int]] = []

        class FakeMsvcrt:
            LK_LOCK = 1
            LK_UNLCK = 2

            @staticmethod
            def locking(_fd: int, mode: int, count: int) -> None:
                calls.append((mode, count))

        original_fcntl = project_pack._fcntl
        original_msvcrt = project_pack._msvcrt
        project_pack._fcntl = None
        project_pack._msvcrt = FakeMsvcrt()
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                with project_pack._project_brief_lock(Path(temp_dir)):
                    pass
        finally:
            project_pack._fcntl = original_fcntl
            project_pack._msvcrt = original_msvcrt

        self.assertEqual(
            calls,
            [(FakeMsvcrt.LK_LOCK, 1), (FakeMsvcrt.LK_UNLCK, 1)],
        )


if __name__ == "__main__":
    unittest.main()

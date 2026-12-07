from __future__ import annotations

import sys
import tempfile
import unittest
import os
from pathlib import Path


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))
SKILL_ROOT = Path(__file__).resolve().parents[3]
os.environ.setdefault("SUPER_UK_SYSTEM_ROOT", str(SKILL_ROOT / "references" / "system"))

from super_uk_content.cli import main as cli_main  # noqa: E402
from super_uk_content.project_pack import (  # noqa: E402
    init_project,
    load_project_pack,
    refresh_project_manifest,
    verify_project_manifest,
)
from super_uk_content.utils import read_data, write_json  # noqa: E402


class ProjectPackOnboardingV15Tests(unittest.TestCase):
    def _checkpoint(
        self,
        root: Path,
        scratch: Path,
        name: str,
        update: dict,
        expected_revision: int,
    ) -> dict:
        update_path = scratch / f"{name}-update.json"
        output_path = scratch / f"{name}-result.json"
        write_json(update_path, update)
        cli_main([
            "onboarding-checkpoint",
            "--root",
            str(root),
            "--update",
            str(update_path),
            "--expected-revision",
            str(expected_revision),
            "--source-ref",
            f"conversation:{name}",
            "--output",
            str(output_path),
        ])
        return read_data(output_path)

    def test_pause_resume_complete_is_atomic_and_honestly_ready(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            scratch = Path(directory)
            root = scratch / "project"
            initialized = init_project(root, "Onboarding demo")
            initial_files = {
                entry["path"] for entry in initialized["manifest"]["files"]
            }
            self.assertIn("onboarding.yaml", initial_files)

            paused = self._checkpoint(
                root,
                scratch,
                "pause",
                {
                    "status": "paused",
                    "paused_reason": "Пользователь переключился на другую задачу",
                    "last_completed_batch": "business-basics",
                    "facts": [
                        {
                            "id": "geo",
                            "status": "confirmed",
                            "value": "Москва",
                            "source_ref": "conversation:pause",
                        },
                        {
                            "id": "tone",
                            "status": "inferred",
                            "value": "деловой",
                            "source_ref": "approved-import:brief",
                        },
                        {
                            "id": "price",
                            "status": "unknown",
                            "value": None,
                            "source_ref": "gap:price",
                        },
                    ],
                    "blocking_unknown_ids": ["price"],
                    "pending_question_groups": [
                        {"id": "offer", "questions": ["Какая цена?"]}
                    ],
                },
                expected_revision=0,
            )
            self.assertEqual("paused", paused["onboarding"]["status"])
            self.assertEqual("needs_context", paused["project_status"])
            self.assertEqual("pass", verify_project_manifest(root)["status"])
            paused_pack = load_project_pack(root)
            self.assertEqual("draft", paused_pack["business"]["status"])
            self.assertEqual(
                "in_progress",
                read_data(
                    root / "project-pack" / "brief-history" / "revision-0000.yaml"
                )["onboarding"]["status"],
            )

            resumed = self._checkpoint(
                root,
                scratch,
                "resume",
                {
                    "status": "in_progress",
                    "facts": [
                        *paused["onboarding"]["facts"][:2],
                        {
                            "id": "price",
                            "status": "confirmed",
                            "value": "от 50 000 ₽",
                            "source_ref": "conversation:resume",
                        },
                        {
                            "id": "legal-details",
                            "status": "unknown",
                            "value": None,
                            "source_ref": "gap:non-blocking-legal-details",
                        },
                    ],
                    "blocking_unknown_ids": [],
                    "pending_question_groups": [],
                    "last_completed_batch": "offer",
                },
                expected_revision=1,
            )
            self.assertEqual("in_progress", resumed["onboarding"]["status"])
            self.assertEqual(
                "needs_context", resumed["onboarding"]["production_readiness"]
            )

            completed = self._checkpoint(
                root,
                scratch,
                "complete",
                {"status": "complete", "last_completed_batch": "final-review"},
                expected_revision=2,
            )
            self.assertEqual("ready", completed["onboarding"]["production_readiness"])
            self.assertEqual("ready", completed["brief_status"])
            self.assertEqual("ready", completed["project_status"])

            status_path = scratch / "onboarding-status.json"
            cli_main([
                "onboarding-status",
                "--root",
                str(root),
                "--output",
                str(status_path),
            ])
            status = read_data(status_path)
            final_pack = load_project_pack(root)
            self.assertEqual("ready", status["project_status"])
            self.assertEqual(3, status["brief_revision"])
            self.assertEqual(3, status["onboarding"]["checkpoint_revision"])
            self.assertEqual([], status["onboarding"]["pending_question_groups"])
            self.assertEqual(
                {"confirmed", "inferred", "unknown"},
                {fact["status"] for fact in status["onboarding"]["facts"]},
            )
            self.assertEqual(
                status["onboarding"]["state_sha256"],
                final_pack["brief_index"]["onboarding_state_sha256"],
            )
            self.assertEqual("pass", verify_project_manifest(root)["status"])
            human_brief = (
                root / "project-pack" / "PROJECT_BRIEF.md"
            ).read_text(encoding="utf-8")
            self.assertIn("## Подтверждённые сведения", human_brief)
            self.assertIn("## Выведенные сведения", human_brief)
            self.assertIn("## Неизвестные сведения", human_brief)
            self.assertIn("production_readiness: ready", human_brief)

            before_conflict = status["project_pack_sha256"]
            with self.assertRaisesRegex(ValueError, "brief revision conflict"):
                self._checkpoint(
                    root,
                    scratch,
                    "stale",
                    {"status": "paused", "paused_reason": "stale"},
                    expected_revision=2,
                )
            self.assertEqual(
                before_conflict,
                load_project_pack(root)["manifest"]["pack_sha256"],
            )

    def test_load_migrates_legacy_pack_with_missing_onboarding_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            init_project(root, "Legacy demo")
            (root / "project-pack" / "onboarding.yaml").unlink()
            refresh_project_manifest(root)

            migrated = load_project_pack(root)

            self.assertEqual("in_progress", migrated["onboarding"]["status"])
            self.assertEqual(
                "needs_context", migrated["onboarding"]["production_readiness"]
            )
            self.assertIn(
                "onboarding.yaml",
                {entry["path"] for entry in migrated["manifest"]["files"]},
            )
            self.assertEqual("pass", migrated["manifest_verification"]["status"])


if __name__ == "__main__":
    unittest.main()

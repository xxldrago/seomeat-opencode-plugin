from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SKILL_ROOT = Path(__file__).resolve().parents[3]
os.environ.setdefault("SUPER_UK_SYSTEM_ROOT", str(SKILL_ROOT / "references" / "system"))

from super_uk_content.report_contract import _runtime_timing  # noqa: E402
from super_uk_content.run_pack import next_action  # noqa: E402
from super_uk_content.utils import write_yaml  # noqa: E402


class RunNavigationV1511Test(unittest.TestCase):
    def _run(self, root: Path, *, status: str = "in_progress", current: str | None = "write-content", blocked: list[str] | None = None) -> None:
        write_yaml(root / "route-card.yaml", {
            "steps": [
                {
                    "id": "write-content",
                    "status": "pending",
                    "verifier_type": "hybrid",
                    "dedicated_subagent_required": False,
                },
                {
                    "id": "final-quality-check",
                    "status": "pending",
                    "verifier_type": "hybrid",
                    "dedicated_subagent_required": True,
                },
            ]
        })
        write_yaml(root / "status.yaml", {
            "status": status,
            "current_step": current,
            "blocked_steps": blocked or [],
        })

    def test_navigator_returns_exactly_one_step_and_owner(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._run(root)
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                result = next_action(root)

        self.assertEqual("execute_step", result["action"])
        self.assertEqual("write-content", result["next_step"])
        self.assertEqual("content-writing", result["owner_skill"])
        self.assertEqual(["write-content"], result["can_continue_steps"])
        self.assertFalse(result["terminal"])
        self.assertEqual("Написание материала", result["step_guide"]["title"])
        owner_instruction = Path(
            result["step_guide"]["owner_instruction_path"]
        )
        self.assertTrue(owner_instruction.is_file())
        self.assertEqual("content-writing", owner_instruction.parent.name)
        self.assertTrue(Path(result["step_guide"]["schema_root"]).is_dir())
        self.assertIn(
            "writer-prepare",
            result["step_guide"]["recording"]["recommended_command"],
        )
        self.assertTrue(
            result["step_guide"]["recording"]["managed_by_runtime"]
        )
        self.assertIsNone(
            result["step_guide"]["recording"]["checker_template"]
        )
        self.assertTrue(
            result["step_guide"]["reference_policy"][
                "current_contract_is_embedded"
            ]
        )
        self.assertFalse(
            result["step_guide"]["reference_policy"]["read_whole_registry_files"]
        )
        self.assertIn(
            "*.items.jsonl",
            result["step_guide"]["source_safety"]["forbidden_model_reads"],
        )
        self.assertTrue(
            result["step_guide"]["scope_guard"][
                "downstream_outputs_forbidden_until_passed"
            ]
        )
        self.assertEqual(
            result["step_guide"]["outputs"],
            result["step_guide"]["scope_guard"]["allowed_candidate_outputs"],
        )
        self.assertFalse(result["completion_guard"]["may_claim_ready"])

    def test_navigator_rejects_invented_run_root(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "runs" / "invented-material"

            with self.assertRaises(ValueError) as raised:
                next_action(missing)

        self.assertEqual(
            f"run_root_missing:{missing.resolve()}",
            str(raised.exception),
        )

    def test_navigator_stops_after_terminal_pass(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._run(root, status="passed", current=None)
            (root / "reports").mkdir()
            (root / "reports" / "material-report.md").write_text(
                "# Material report\n",
                encoding="utf-8",
            )
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                result = next_action(root)

        self.assertEqual("done", result["action"])
        self.assertTrue(result["terminal"])
        self.assertEqual([], result["can_continue_steps"])
        self.assertTrue(result["completion_guard"]["may_claim_ready"])

    def test_terminal_pass_without_material_report_requires_repair(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._run(root, status="passed", current=None)
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                result = next_action(root)

        self.assertEqual("repair_integrity", result["action"])
        self.assertFalse(result["terminal"])
        self.assertEqual(
            ["material_report_markdown_missing"],
            result["blocking_now"],
        )

    def test_blocked_step_is_a_handoff_not_an_automatic_replay(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._run(
                root,
                status="blocked",
                current="final-quality-check",
                blocked=["write-content"],
            )
            step_root = root / "steps" / "write-content"
            step_root.mkdir(parents=True)
            write_yaml(step_root / "attempt-1.yaml", {
                "decision": {
                    "status": "blocked",
                    "blocker_codes": ["missing_required_source"],
                }
            })
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                result = next_action(root)

        self.assertEqual("blocked", result["action"])
        self.assertTrue(result["terminal"])
        self.assertEqual(["missing_required_source"], result["blocking_now"])
        self.assertEqual([], result["can_continue_steps"])

    def test_report_timing_uses_recorded_runtime_values_only(self) -> None:
        timing = _runtime_timing(
            {"created_at": "2026-08-27T19:00:00+00:00"},
            [{
                "_attempts": [
                    {"recorded_at": "2026-08-27T19:05:00+00:00"},
                    {"recorded_at": "2026-08-27T19:17:30+00:00"},
                ]
            }],
        )
        self.assertEqual("observed", timing["status"])
        self.assertEqual(1050, timing["observed_elapsed_seconds"])
        self.assertIsNone(timing["estimate"])


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SKILL_ROOT = Path(__file__).resolve().parents[3]
SYSTEM_ROOT = SKILL_ROOT / "references" / "system"
os.environ.setdefault("SUPER_UK_SYSTEM_ROOT", str(SYSTEM_ROOT))

from super_uk_content.content_impact import (  # noqa: E402
    classify_content_impact,
    content_hashes,
    validate_content_impact_report,
)
from super_uk_content.run_pack import (  # noqa: E402
    _post_writer_revision_invalidations,
    _repair_legacy_content_revision_invalidation,
    _runtime_content_revision_invalidations,
    register_content_revision,
)
from super_uk_content.utils import read_data, write_yaml  # noqa: E402


class ContentImpactV15Test(unittest.TestCase):
    def test_writer_revision_preserves_new_writer_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            steps = [
                "write-content",
                "edit-content",
                "verify-semantic-output",
                "plan-content-visuals",
                "final-quality-check",
            ]
            write_yaml(root / "route-card.yaml", {
                "steps": [{"id": step, "status": "pending"} for step in steps]
            })
            write_yaml(root / "status.yaml", {
                "status": "passed",
                "blocked_steps": [],
                "current_step": None,
            })
            before = root / "before.md"
            before.write_text("# Text\n\nOld wording.\n", encoding="utf-8")
            register_content_revision(root, before)
            for step in steps:
                write_yaml(root / "steps" / step / "status.yaml", {
                    "status": "passed",
                    "execution_count": 1,
                    "may_retry": False,
                    "blocker_codes": [],
                })

            after = root / "after.md"
            after.write_text("# Text\n\nAccepted new wording.\n", encoding="utf-8")
            invalidated = _post_writer_revision_invalidations(steps)
            revision = register_content_revision(
                root,
                after,
                invalidated_steps_override=invalidated,
            )
            write_yaml(root / "steps/write-content/attempt-0001.yaml", {
                "step_id": "write-content",
                "candidate_sha256": revision["document_sha256"],
                "decision": {"status": "passed"},
            })

            self.assertEqual(steps[1:], invalidated)
            self.assertEqual(steps[1:], revision["invalidated_steps"])
            self.assertTrue((root / "steps" / "write-content").is_dir())
            self.assertFalse((root / "steps" / "edit-content").exists())
            self.assertEqual(
                "edit-content",
                read_data(root / "status.yaml")["current_step"],
            )
            self.assertIsNone(
                _repair_legacy_content_revision_invalidation(root)
            )
            self.assertTrue((root / "steps" / "write-content").is_dir())

    def test_runtime_invalidation_preserves_unaffected_noncontiguous_steps(self) -> None:
        active_steps = [
            "fact-check-claims",
            "write-content",
            "edit-content",
            "verify-semantic-output",
            "plan-content-visuals",
            "verify-content-visuals",
            "verify-content-series",
            "final-quality-check",
        ]
        prose = classify_content_impact("Срок 10 дней.", "Срок 20 дней.")
        visual = classify_content_impact(
            "Текст.",
            "Текст.\n\n![Схема](visuals/one.svg)",
        )

        self.assertEqual(
            [
                "write-content",
                "edit-content",
                "verify-semantic-output",
                "plan-content-visuals",
                "verify-content-series",
                "final-quality-check",
            ],
            _runtime_content_revision_invalidations(prose, active_steps),
        )
        self.assertEqual(
            ["verify-content-visuals", "final-quality-check"],
            _runtime_content_revision_invalidations(visual, active_steps),
        )

    def test_next_navigation_can_repair_h89_under_invalidation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "inputs").mkdir()
            (root / "steps").mkdir()
            (root / "reports").mkdir()
            steps = [
                "write-content",
                "edit-content",
                "plan-content-visuals",
                "verify-content-series",
                "final-quality-check",
                "build-material-report",
                "reflect-on-run",
            ]
            write_yaml(root / "route-card.yaml", {
                "steps": [{"id": step, "status": "pending"} for step in steps]
            })
            write_yaml(root / "status.yaml", {
                "status": "passed", "blocked_steps": [], "current_step": None
            })
            for step in steps:
                step_root = root / "steps" / step
                step_root.mkdir()
                write_yaml(step_root / "status.yaml", {
                    "status": "passed",
                    "execution_count": 1,
                    "may_retry": False,
                    "blocker_codes": [],
                })
            before = root / "before.md"
            before.write_text("# Текст\n\nСрок 10 дней.\n", encoding="utf-8")
            register_content_revision(root, before)
            after = root / "after.md"
            after.write_text("# Текст\n\nСрок 20 дней.\n", encoding="utf-8")
            legacy_invalidated = [step for step in steps if step != "plan-content-visuals"]
            with patch(
                "super_uk_content.run_pack._runtime_content_revision_invalidations",
                return_value=legacy_invalidated,
            ):
                register_content_revision(root, after)

            self.assertTrue((root / "steps/plan-content-visuals").is_dir())
            repair = _repair_legacy_content_revision_invalidation(root)

            self.assertEqual("repaired", repair["status"])
            self.assertEqual(
                ["plan-content-visuals"],
                repair["newly_invalidated_steps"],
            )
            self.assertFalse((root / "steps/plan-content-visuals").exists())
            self.assertTrue(
                (
                    root
                    / "steps/_invalidated/content-revision-0002/plan-content-visuals"
                ).is_dir()
            )
            state = read_data(root / "inputs/content-revision-state.json")
            self.assertEqual(steps, state["invalidated_steps"])
            status = read_data(root / "status.yaml")
            self.assertEqual("write-content", status["current_step"])

    def test_stale_svg_reference_invalidates_visual_document_and_final_only(self) -> None:
        before = (
            "# Отчёт\n\n"
            "Продажи выросли после обновления каталога.\n"
        )
        after = before + (
            "\n![Динамика продаж][sales-chart]\n"
            "[sales-chart]: assets/sales-chart.svg\n"
        )

        report = classify_content_impact(before, after)

        self.assertEqual("visual_only", report["impact_class"])
        self.assertNotEqual(
            report["before"]["document_sha256"],
            report["after"]["document_sha256"],
        )
        self.assertEqual(
            report["before"]["prose_sha256"],
            report["after"]["prose_sha256"],
        )
        self.assertEqual(
            ["prose_qa", "language_qa", "fact_qa", "semantic_qa"],
            report["evidence"]["preserved"],
        )
        self.assertEqual(
            ["visual_qa", "document_qa", "final_acceptance"],
            report["evidence"]["invalidated"],
        )
        self.assertEqual(
            ["verify-content-visuals", "final-quality-check", "build-material-report", "reflect-on-run"],
            report["steps"]["invalidated"],
        )
        self.assertEqual("pass", validate_content_impact_report(report)["status"])

    def test_html_visual_tags_change_document_not_prose(self) -> None:
        before = (
            "Вводный текст.\n"
            "<figure class=\"chart old\"><picture>"
            "<source srcset=\"old.svg\"><img src=\"old.svg\" alt=\"График\">"
            "</picture><figcaption>Динамика продаж</figcaption></figure>\n"
            "Заключение.\n"
        )
        after = before.replace("chart old", "chart new").replace(
            "old.svg", "new.svg"
        )

        report = classify_content_impact(before, after)
        self.assertEqual("visual_only", report["impact_class"])
        self.assertEqual(
            report["before"]["prose_sha256"],
            report["after"]["prose_sha256"],
        )

        changed_caption = after.replace("Динамика продаж", "Динамика прибыли")
        caption_report = classify_content_impact(after, changed_caption)
        self.assertEqual("prose", caption_report["impact_class"])

    def test_prose_change_invalidates_text_fact_semantic_and_final(self) -> None:
        before = "# Итог\n\nВыручка выросла на 10 процентов.\n"
        after = "# Итог\n\nВыручка выросла на 20 процентов.\n"

        report = classify_content_impact(before, after)

        self.assertEqual("prose", report["impact_class"])
        self.assertNotEqual(
            report["before"]["prose_sha256"],
            report["after"]["prose_sha256"],
        )
        self.assertEqual(["visual_qa"], report["evidence"]["preserved"])
        self.assertEqual(
            [
                "prose_qa",
                "language_qa",
                "fact_qa",
                "semantic_qa",
                "document_qa",
                "final_acceptance",
            ],
            report["evidence"]["invalidated"],
        )
        self.assertIn("fact-check-claims", report["steps"]["preserved"])
        self.assertNotIn("fact-check-claims", report["steps"]["invalidated"])
        self.assertIn("verify-semantic-output", report["steps"]["invalidated"])
        self.assertIn("final-quality-check", report["steps"]["invalidated"])

    def test_safe_typography_change_preserves_expensive_text_checks(self) -> None:
        before = (
            "# Итог\n\n"
            "- Первый пункт\n"
            "- Автор назвал это «рабочим решением» — без оговорок.\n"
        )
        after = (
            "# Итог\n\n"
            "* Первый пункт\n"
            "* Автор назвал это \"рабочим решением\" – без оговорок.\n"
        )

        report = classify_content_impact(before, after)

        self.assertEqual("surface_only", report["impact_class"])
        self.assertEqual(
            report["before"]["surface_sha256"],
            report["after"]["surface_sha256"],
        )
        self.assertIn("verify-semantic-output", report["steps"]["preserved"])
        self.assertIn("fact-check-claims", report["steps"]["preserved"])
        self.assertIn("final-quality-check", report["steps"]["invalidated"])
        self.assertIn("verify-content-visuals", report["steps"]["invalidated"])
        self.assertEqual("pass", validate_content_impact_report(report)["status"])

    def test_meaning_bearing_punctuation_and_numbers_remain_prose_changes(self) -> None:
        colon = classify_content_impact(
            "Главный вывод, решение работает.",
            "Главный вывод: решение работает.",
        )
        number = classify_content_impact(
            "Срок составляет 10 дней.",
            "Срок составляет 20 дней.",
        )

        self.assertEqual("prose", colon["impact_class"])
        self.assertEqual("prose", number["impact_class"])
        self.assertNotEqual(
            colon["before"]["surface_sha256"],
            colon["after"]["surface_sha256"],
        )

    def test_exact_document_bytes_and_closed_report_are_tamper_evident(self) -> None:
        lf = content_hashes("Строка\n")
        crlf = content_hashes(b"\xd0\xa1\xd1\x82\xd1\x80\xd0\xbe\xd0\xba\xd0\xb0\r\n")
        self.assertNotEqual(lf["document_sha256"], crlf["document_sha256"])
        self.assertEqual(lf["prose_sha256"], crlf["prose_sha256"])

        report = classify_content_impact("Текст", "Текст\n\n![Схема](a.svg)")
        tampered = deepcopy(report)
        tampered["steps"]["invalidated"] = []
        validation = validate_content_impact_report(tampered)
        self.assertEqual("fail", validation["status"])
        self.assertIn("content_impact_step_policy_invalid", validation["blockers"])
        self.assertIn("content_impact_report_hash_mismatch", validation["blockers"])

        schema = json.loads(
            (SYSTEM_ROOT / "schemas" / "content-impact-report.schema.json")
            .read_text(encoding="utf-8")
        )
        self.assertFalse(schema["additionalProperties"])
        self.assertFalse(schema["$defs"]["contentState"]["additionalProperties"])
        self.assertFalse(schema["$defs"]["evidenceImpact"]["additionalProperties"])
        self.assertFalse(schema["$defs"]["stepImpact"]["additionalProperties"])

    def test_run_revision_archives_only_visual_and_final_checks_for_svg_link(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "inputs").mkdir()
            (root / "steps").mkdir()
            (root / "reports").mkdir()
            steps = [
                "write-content",
                "edit-content",
                "fact-check-claims",
                "verify-semantic-output",
                "verify-content-visuals",
                "final-quality-check",
                "build-material-report",
                "reflect-on-run",
            ]
            write_yaml(root / "route-card.yaml", {
                "steps": [{"id": step, "status": "pending"} for step in steps]
            })
            write_yaml(root / "status.yaml", {
                "status": "in_progress", "blocked_steps": [], "current_step": None
            })
            for step in steps:
                step_root = root / "steps" / step
                step_root.mkdir()
                write_yaml(step_root / "status.yaml", {
                    "status": "passed",
                    "execution_count": 1,
                    "may_retry": False,
                    "blocker_codes": [],
                })
            before = root / "article.md"
            before.write_text("# Текст\n\nСмысл не меняется.\n", encoding="utf-8")
            baseline = register_content_revision(root, before)
            self.assertEqual("baseline_registered", baseline["status"])
            after = root / "article-with-svg.md"
            after.write_text(
                "# Текст\n\nСмысл не меняется.\n\n![Схема](visuals/one.svg)\n",
                encoding="utf-8",
            )
            changed = register_content_revision(root, after)
            self.assertEqual("visual_only", changed["last_impact_class"])
            self.assertTrue((root / "steps/verify-semantic-output").is_dir())
            self.assertFalse((root / "steps/verify-content-visuals").exists())
            self.assertFalse((root / "steps/final-quality-check").exists())
            state = read_data(root / "inputs/content-revision-state.json")
            self.assertEqual(2, state["revision"])
            self.assertNotIn("verify-semantic-output", state["invalidated_steps"])
            self.assertIn("verify-content-visuals", state["invalidated_steps"])


if __name__ == "__main__":
    unittest.main()

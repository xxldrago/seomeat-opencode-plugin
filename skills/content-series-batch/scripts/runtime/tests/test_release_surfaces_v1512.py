from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from openpyxl import Workbook


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = Path(__file__).resolve().parents[3]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.cli import build_parser, main  # noqa: E402
from super_uk_content.project_pack import init_project  # noqa: E402
from super_uk_content.seo_tz import write_seomeat_tz_bundle  # noqa: E402
from super_uk_content.utils import read_data, sha256_file, write_json  # noqa: E402


class ReleaseSurfaceTests(unittest.TestCase):
    def _task_report(self, path: Path) -> None:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Конкуренты"
        sheet.append(["url", "title", "avg_position", "strength", "is_user_page"])
        sheet.append(["https://Example.test/page/?utm_source=x", "Page", 1, 10, 0])
        sheet.append(["https://owner.test/", "Owner", 2, 9, 1])
        sheet = workbook.create_sheet("Блиц оценка")
        sheet.append(["url", "symbols", "strength", "is_user_page"])
        sheet.append(["https://example.test/page", 3000, 10, 0])
        sheet = workbook.create_sheet("Зональный анализ")
        sheet.append(["words", "recommendation", "importance", "delta"])
        sheet.append(["service", "TXT:+1", 80, 1])
        sheet = workbook.create_sheet("Средние объемы")
        sheet.append(["zone", "competitors_lens", "our_lens", "delta_lens"])
        sheet.append(["TXT", 3000, 2500, 500])
        sheet = workbook.create_sheet("Рекомендованные фразы")
        sheet.append(["phrase", "final_score"])
        sheet.append(["service comparison", 0.9])
        workbook.save(path)

    def test_project_diagnose_and_dry_run_repair_are_public_cli_surfaces(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "General project")
            diagnosis_path = root / "diagnosis.json"
            main([
                "project-diagnose",
                "--root", str(root),
                "--output", str(diagnosis_path),
            ])
            diagnosis = read_data(diagnosis_path)
            self.assertEqual("project_pack_diagnosis", diagnosis["artifact_type"])

            manifest_path = root / "project-pack/manifest.json"
            repair_path = root / "repair.json"
            main([
                "project-repair",
                "--root", str(root),
                "--expected-manifest-sha256", sha256_file(manifest_path),
                "--output", str(repair_path),
            ])
            repair = read_data(repair_path)
            self.assertEqual("dry_run", repair["status"])
            self.assertFalse(repair["applied"])

    def test_tz_projection_commands_write_bounded_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workbook = root / "task-report.xlsx"
            contract = root / "contract.json"
            self._task_report(workbook)
            write_seomeat_tz_bundle([workbook], contract)
            urls = root / "urls.json"
            topic = root / "topic.json"
            with redirect_stdout(io.StringIO()):
                main(["tz-url-project", "--intake", str(contract), "--output", str(urls)])
                main(["tz-topic-bootstrap", "--intake", str(contract), "--output", str(topic)])
            url_payload = read_data(urls)
            self.assertEqual(1, url_payload["url_count"])
            self.assertEqual("https://example.test/page", url_payload["urls"][0]["url"])
            self.assertFalse(url_payload["raw_payload_included"])
            self.assertFalse(read_data(topic)["authoritative_brief"])

    def test_html_render_cli_writes_physical_delivery_and_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            content = root / "content.md"
            html = root / "delivery.html"
            manifest = root / "delivery.json"
            content.write_text(
                "# Title\n\nA [source](https://example.com).\n\n- One\n- Two\n",
                encoding="utf-8",
            )
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                main([
                    "html-render",
                    "--content", str(content),
                    "--html-output", str(html),
                    "--manifest-output", str(manifest),
                    "--page-function", "informational_article",
                ])
            receipt = json.loads(stdout.getvalue())
            self.assertEqual("written", receipt["status"])
            self.assertEqual("pass", receipt["validation_status"])
            self.assertTrue(html.read_text(encoding="utf-8").startswith("<!doctype html>"))
            self.assertEqual("delivery_html_manifest", read_data(manifest)["artifact_type"])

    def test_semantic_fitness_complete_parser_exposes_single_completion_surface(self) -> None:
        args = build_parser().parse_args([
            "semantic-fitness-complete",
            "--intake", "contract.json",
            "--producer-run-id", "producer-1",
            "--task-context", "request.json",
            "--run-root", "run",
            "--primary-selection", "primary.json",
            "--output", "review.json",
        ])
        self.assertEqual("semantic-fitness-complete", args.command)
        self.assertIsNone(args.independent_review)

    def test_training_cli_completes_governed_project_only_learning(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "project"
            init_project(root, "General training project")
            manifest = root / "project-pack/manifest.json"

            reference = base / "reference.md"
            reference.write_text(
                "Start with the useful answer and keep the opening specific.",
                encoding="utf-8",
            )
            reference_receipt = base / "reference-receipt.json"
            main([
                "training-reference-import",
                "--root", str(root),
                "--scope", "humanization",
                "--source", str(reference),
                "--expected-manifest-sha256", sha256_file(manifest),
                "--output", str(reference_receipt),
            ])

            new_value = base / "new-value.json"
            behavior = base / "behavior.json"
            feedback = base / "feedback.txt"
            write_json(new_value, ["generic framing before the useful answer"])
            write_json(behavior, {
                "summary": "Lead with the useful answer before general framing."
            })
            feedback.write_text(
                "The useful answer should appear before generic framing.",
                encoding="utf-8",
            )
            intake_result = base / "learning-result.json"
            main([
                "project-learning-prepare",
                "--root", str(root),
                "--target-file", "profiles/humanization/default.yaml",
                "--field", "watchlist",
                "--new-value", str(new_value),
                "--behavior-preview", str(behavior),
                "--feedback-kind", "user_feedback",
                "--feedback-file", str(feedback),
                "--producer-id", "producer:training-cli",
                "--expected-manifest-sha256", sha256_file(manifest),
                "--training-reference", str(reference_receipt),
                "--output", str(intake_result),
            ])
            prepared = read_data(intake_result)
            self.assertFalse(prepared["activation_performed"])

            review = base / "training-review.json"
            main([
                "training-review-record",
                "--bindings", str(intake_result),
                "--reviewer-id", "reviewer:independent-cli",
                "--reviewed-at", "2026-08-29T12:00:00+00:00",
                "--verdict", "pass",
                "--finding", "The proposal stays inside the approved field.",
                "--output", str(review),
            ])
            proposal = base / "proposal.json"
            write_json(proposal, prepared["proposal"])
            applied = base / "applied.json"
            main([
                "change-apply",
                "--root", str(root),
                "--proposal", str(proposal),
                "--consent", "yes",
                "--rerun", "none",
                "--actor", "user",
                "--consent-at", "2026-08-29T12:05:00+00:00",
                "--consent-receipt", "explicit-user-consent",
                "--learning-intake-ref", prepared["intake_ref"],
                "--training-review", str(review),
                "--output", str(applied),
            ])
            result = read_data(applied)
            self.assertEqual("applied", result["status"])
            self.assertEqual(
                read_data(review)["receipt_sha256"],
                result["training_review_receipt_sha256"],
            )
            profile = read_data(
                root / "project-pack/profiles/humanization/default.yaml"
            )
            self.assertEqual("trained", profile["status"])
            self.assertEqual(2, len(profile["training_sources"]))


if __name__ == "__main__":
    unittest.main()

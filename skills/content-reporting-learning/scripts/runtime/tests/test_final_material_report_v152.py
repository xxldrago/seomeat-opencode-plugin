from __future__ import annotations

import json
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch


TEST_ROOT = Path(__file__).resolve().parent
RUNTIME_ROOT = TEST_ROOT.parent
SKILL_ROOT = Path(__file__).resolve().parents[3]
for import_root in (TEST_ROOT, RUNTIME_ROOT):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.completion_report import build_tz_completion_report
from super_uk_content.cli import main as cli_main
from super_uk_content.reports import build_material_report
from super_uk_content.semantic_design import (
    build_final_semantic_reconciliation,
    build_writer_ready_semantic_pack,
)
from super_uk_content.utils import (
    sha256_bytes,
    sha256_file,
    stable_hash,
    write_json,
    write_yaml,
)
from test_semantic_handoff_v2 import KEEP_ID, LEMMA_ID, _design, _intake
from test_tz_completion_report_v152 import _coverage


class FinalMaterialReportV152Tests(unittest.TestCase):
    @staticmethod
    def _passed_finalize_receipt(text_sha: str) -> dict:
        receipt = {
            "schema_version": 1,
            "artifact_type": "run_pack_finalize_receipt",
            "acceptance_scope": "run_pack_finalize",
            "status": "pass",
            "delivery_target": "review_ready",
            "accepted_content_sha256": text_sha,
            "blockers": [],
        }
        receipt["receipt_sha256"] = stable_hash(receipt)
        return receipt

    def _run_root(self, base: Path) -> tuple[Path, str]:
        root = base / "material-report-v152"
        text = (
            "## Проверка\n\n"
            "Видимость бренда измеряют регулярно. "
            "Мониторинг упоминаний бренда помогает видеть динамику."
        )
        text_sha = sha256_bytes(text.encode("utf-8"))
        intake = _intake()
        design = _design(intake)
        pack = build_writer_ready_semantic_pack(intake, design)
        coverage = _coverage()
        reconciliation = build_final_semantic_reconciliation(
            intake,
            design,
            pack,
            coverage,
            text_sha,
        )
        completion = build_tz_completion_report(
            text,
            writer_ready_semantic_pack=pack,
            final_semantic_reconciliation=reconciliation,
            normalized_intake=intake,
            semantic_design=design,
            semantic_coverage_report=coverage,
        )
        evidence_root = root / "evidence"
        completion_path = evidence_root / "tz-completion-report.json"
        dependency_paths = {
            "writer_pack_ref": evidence_root / "writer-ready-semantic-pack.json",
            "reconciliation_ref": evidence_root / "final-semantic-reconciliation.json",
            "intake_ref": evidence_root / "normalized-semantic-intake.json",
            "design_ref": evidence_root / "semantic-design.json",
            "coverage_report_ref": evidence_root / "semantic-coverage-report.json",
        }
        write_json(completion_path, completion)
        for path, payload in zip(
            dependency_paths.values(),
            (pack, reconciliation, intake, design, coverage),
        ):
            write_json(path, payload)
        evidence = {
            "schema_version": 1,
            "artifact_type": "step_evidence_manifest",
            "accepted_content_sha256": text_sha,
            "semantic_completion": {
                "report_ref": completion_path.relative_to(root).as_posix(),
                "mode": completion["mode"],
                "status": completion["status"],
                "report_sha256": completion["report_sha256"],
                "final_content_sha256": completion["final_content_sha256"],
                "summary": completion["summary"],
                **{
                    field: path.relative_to(root).as_posix()
                    for field, path in dependency_paths.items()
                },
            },
        }
        evidence_path = root / "evidence" / "evidence-manifest.json"
        write_json(evidence_path, evidence)

        steps = [
            {
                "id": "write-content",
                "critical": True,
                "status": "pending",
                "verifier_type": "deterministic",
            },
            {
                "id": "final-quality-check",
                "critical": True,
                "status": "pending",
                "verifier_type": "hybrid",
            },
            {
                "id": "build-material-report",
                "critical": True,
                "status": "pending",
                "verifier_type": "deterministic",
            },
            {
                "id": "reflect-on-run",
                "critical": False,
                "status": "pending",
                "verifier_type": "deterministic",
            },
        ]
        write_yaml(root / "route-card.yaml", {
            "schema_version": 2,
            "family": "article",
            "mode": "standard",
            "delivery_target": "review_ready",
            "requested_context_scope": "standalone",
            "resolved_context_scope": "standalone",
            "steps": steps,
        })
        write_yaml(root / "status.yaml", {
            "schema_version": 2,
            "material_id": root.name,
            "status": "passed",
        })
        context = {
            "schema_version": 1,
            "artifact_type": "run_context_binding",
            "resolved_scope": "standalone",
            "context_snapshot_ref": "inputs/standalone-context.yaml",
        }
        context["binding_sha256"] = stable_hash(context)
        write_json(root / "inputs" / "context-binding.json", context)
        write_yaml(root / "steps" / "write-content" / "attempt-1.yaml", {
            "schema_version": 1,
            "step_id": "write-content",
            "execution_number": 1,
            "candidate_sha256": text_sha,
            "decision": {"status": "passed", "blocker_codes": []},
            "checker": {
                "writer_policy_consumption_attestation": {
                    "status": "pass",
                    "writer_policy_bundle_sha256": "a" * 64,
                }
            },
        })
        final_attempt = {
            "schema_version": 1,
            "step_id": "final-quality-check",
            "execution_number": 1,
            "candidate_sha256": text_sha,
            "evidence_manifest_ref": evidence_path.relative_to(root).as_posix(),
            "terminal_reason": "final_quality_passed",
            "decision": {"status": "passed", "blocker_codes": []},
            "checker": {"checker_run_id": "final-checker"},
        }
        final_attempt["attempt_sha256"] = stable_hash(final_attempt)
        write_yaml(
            root / "steps" / "final-quality-check" / "attempt-1.yaml",
            final_attempt,
        )
        return root, text_sha

    def test_automatic_report_writes_hash_bound_json_and_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root, text_sha = self._run_root(Path(temporary))
            with patch(
                "super_uk_content.reports.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ), patch(
                "super_uk_content.reports.run_pack_finalize_receipt",
                return_value=self._passed_finalize_receipt(text_sha),
            ):
                report = build_material_report(root)

            json_path = root / "reports" / "material-report.json"
            markdown_path = root / "reports" / "material-report.md"
            self.assertTrue(json_path.is_file())
            self.assertTrue(markdown_path.is_file())
            self.assertEqual(text_sha, report["accepted_content_sha256"])
            self.assertEqual("pass", report["status"])
            self.assertTrue(report["handoff_ready"])
            self.assertEqual(
                sha256_file(markdown_path),
                report["human_report_sha256"],
            )
            self.assertEqual(
                stable_hash({
                    key: value
                    for key, value in report.items()
                    if key != "report_sha256"
                }),
                report["report_sha256"],
            )

    def test_report_contains_compact_summary_and_full_audit_reference(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root, text_sha = self._run_root(Path(temporary))
            with patch(
                "super_uk_content.reports.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ), patch(
                "super_uk_content.reports.run_pack_finalize_receipt",
                return_value=self._passed_finalize_receipt(text_sha),
            ):
                report = build_material_report(root)

            self.assertEqual(
                "attested",
                report["context_confirmation"][
                    "writer_requirements_before_generation"
                ],
            )
            self.assertEqual(2, report["check_summary"]["passed_count"])
            self.assertFalse(report["tz_completion"]["items_inlined"])
            self.assertEqual(2, report["tz_completion"]["item_count"])
            self.assertEqual(
                "evidence/tz-completion-report.json",
                report["tz_completion"]["items_ref"],
            )
            markdown = (root / "reports" / "material-report.md").read_text(
                encoding="utf-8"
            )
            self.assertIn("## Контекст и требования до написания", markdown)
            self.assertIn("## Шаги и проверки", markdown)
            self.assertIn("## Закрытие ТЗ", markdown)
            self.assertIn("Полный построчный аудит ТЗ", markdown)
            self.assertIn("Объём:", markdown)
            self.assertNotIn(f"| {LEMMA_ID} |", markdown)
            self.assertNotIn(f"| {KEEP_ID} |", markdown)

    def test_unfinished_run_can_never_be_reported_as_ready(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root, _ = self._run_root(Path(temporary))
            (root / "steps" / "final-quality-check" / "attempt-1.yaml").unlink()
            write_yaml(root / "status.yaml", {
                "schema_version": 2,
                "material_id": root.name,
                "status": "in_progress",
                "created_at": "2026-08-27T19:00:00+00:00",
            })
            with patch(
                "super_uk_content.reports.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                report = build_material_report(root)

            self.assertNotEqual("pass", report["status"])
            self.assertFalse(report["handoff_ready"])
            self.assertFalse(report["review_ready"])
            self.assertEqual("draft_ready", report["achieved_readiness"])
            self.assertEqual("not_run", report["tz_completion"]["status"])

    def test_cli_writes_json_and_markdown_with_bounded_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            text_path = root / "final.md"
            text_path.write_bytes("Первая строка.\r\nВторая строка.".encode("utf-8"))
            json_path = root / "completion.json"
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                cli_main([
                    "tz-completion-report",
                    "--text",
                    str(text_path),
                    "--output",
                    str(json_path),
                ])

            markdown_path = root / "completion.md"
            receipt = json.loads(stdout.getvalue())
            report = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertTrue(markdown_path.is_file())
            self.assertEqual("written", receipt["status"])
            self.assertEqual(str(markdown_path.resolve()), receipt["markdown_path"])
            self.assertEqual("no_tz", report["mode"])
            self.assertEqual(sha256_file(text_path), report["final_content_sha256"])
            self.assertLess(len(stdout.getvalue()), 1000)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest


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
from super_uk_content.run_evidence import snapshot_and_validate_step_evidence
from super_uk_content.semantic_design import (
    build_final_semantic_reconciliation,
    build_writer_ready_semantic_pack,
)
from super_uk_content.utils import sha256_bytes, write_json
from test_semantic_handoff_v2 import _design, _intake
from test_tz_completion_report_v152 import _coverage


class MandatorySemanticCompletionV156Tests(unittest.TestCase):
    def test_final_quality_cannot_pass_without_completion_report(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "run"
            candidate = root / "final.md"
            content = "## Материал\n\nГотовый текст."
            candidate.parent.mkdir(parents=True, exist_ok=True)
            candidate.write_text(content, encoding="utf-8")
            content_sha = sha256_bytes(content.encode("utf-8"))
            manifest = {
                "schema_version": 1,
                "artifact_type": "step_evidence_manifest",
                "accepted_content_ref": "final.md",
                "accepted_content_sha256": content_sha,
                "redundancy_reports": {},
            }

            result = snapshot_and_validate_step_evidence(
                root,
                "final-quality-check",
                1,
                manifest,
                candidate_sha256=content_sha,
                active_steps=["final-quality-check"],
                candidate_path=candidate,
                final_checker_run_id="checker-1",
            )

            self.assertIn(
                "semantic_completion_evidence_missing",
                result["blockers"],
            )
            self.assertTrue(result["blockers"])

    def test_tz_completion_requires_full_source_design_and_coverage_chain(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "run"
            candidate = root / "final.md"
            content = (
                "## Материал\n\nВидимость бренда измеряют регулярно. "
                "Мониторинг упоминаний бренда помогает видеть динамику."
            )
            candidate.parent.mkdir(parents=True, exist_ok=True)
            candidate.write_text(content, encoding="utf-8")
            content_sha = sha256_bytes(content.encode("utf-8"))
            intake = _intake()
            design = _design(intake)
            pack = build_writer_ready_semantic_pack(intake, design)
            coverage = _coverage()
            reconciliation = build_final_semantic_reconciliation(
                intake,
                design,
                pack,
                coverage,
                content_sha,
            )
            report = build_tz_completion_report(
                content,
                writer_ready_semantic_pack=pack,
                final_semantic_reconciliation=reconciliation,
                normalized_intake=intake,
                semantic_design=design,
                semantic_coverage_report=coverage,
            )
            report_path = root / "inputs" / "tz-completion-report.json"
            write_json(report_path, report)
            manifest = {
                "schema_version": 1,
                "artifact_type": "step_evidence_manifest",
                "accepted_content_ref": "final.md",
                "accepted_content_sha256": content_sha,
                "redundancy_reports": {},
                "semantic_completion": {
                    "report_ref": report_path.relative_to(root).as_posix(),
                },
            }

            result = snapshot_and_validate_step_evidence(
                root,
                "final-quality-check",
                1,
                manifest,
                candidate_sha256=content_sha,
                active_steps=["final-quality-check"],
                candidate_path=candidate,
                final_checker_run_id="checker-1",
            )

            for field in (
                "writer_pack_ref",
                "reconciliation_ref",
                "intake_ref",
                "design_ref",
                "coverage_report_ref",
            ):
                self.assertIn(
                    f"semantic_completion_dependency_missing:{field}",
                    result["blockers"],
                )


if __name__ == "__main__":
    unittest.main()

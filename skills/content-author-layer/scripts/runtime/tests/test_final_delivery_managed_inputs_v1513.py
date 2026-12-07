from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


SKILL_ROOT = Path(__file__).resolve().parents[3]
TEST_ROOT = Path(__file__).resolve().parent
if str(TEST_ROOT) not in sys.path:
    sys.path.insert(0, str(TEST_ROOT))
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.run_pack import (
    _agent_step_guide,
    _final_review_evidence_inputs,
)
from super_uk_content.utils import (
    read_data,
    sha256_file,
    stable_hash,
    write_json,
    write_yaml,
)


def _write_passed_attempt(
    root: Path,
    step_id: str,
    candidate: Path,
    *,
    checker: dict | None = None,
) -> None:
    attempt = {
        "schema_version": 1,
        "step_id": step_id,
        "execution_number": 1,
        "producer_run_id": f"{step_id}-producer",
        "candidate_ref": candidate.relative_to(root).as_posix(),
        "candidate_sha256": sha256_file(candidate),
        "decision": {
            "status": "passed",
            "execution_count": 1,
            "may_retry": False,
            "blocker_codes": [],
        },
    }
    if checker is not None:
        attempt["checker"] = checker
    attempt["attempt_sha256"] = stable_hash(attempt)
    write_yaml(root / "steps" / step_id / "attempt-1.yaml", attempt)


class FinalDeliveryManagedInputsTests(unittest.TestCase):
    def _run_with_delivery_evidence(self, workspace: Path) -> tuple[Path, Path]:
        root = (workspace / "runs" / "managed-delivery").resolve()
        candidate = root / "artifacts" / "accepted.md"
        candidate.parent.mkdir(parents=True, exist_ok=True)
        candidate.write_text("# Accepted\n\nExact content.", encoding="utf-8")

        structure_report = root / "reports" / "structure.json"
        write_json(structure_report, {"status": "pass"})
        semantic_report = root / "reports" / "semantic-completion.json"
        semantic_payload = {
            "schema_version": 1,
            "mode": "no_tz",
            "status": "pass",
            "final_content_sha256": sha256_file(candidate),
            "report_sha256": "a" * 64,
        }
        write_json(semantic_report, semantic_payload)
        _write_passed_attempt(
            root,
            "verify-semantic-output",
            candidate,
            checker={
                "tz_completion_report": {
                    "ref": semantic_report.relative_to(root).as_posix(),
                    "file_sha256": sha256_file(semantic_report),
                    "report_sha256": semantic_payload["report_sha256"],
                    "status": "pass",
                }
            },
        )
        writer_policy = root / "artifacts" / "writer-policy.json"
        business_context = root / "artifacts" / "business-context.json"
        write_json(writer_policy, {
            "application": {"required_editorial_instruction_ids": []},
            "editorial_instructions": [],
        })
        write_json(business_context, {"facts": {}})
        _write_passed_attempt(root, "compile-writer-policy-bundle", writer_policy)
        _write_passed_attempt(root, "apply-standalone-context", business_context)

        asset_dir = root / "artifacts" / "visuals"
        asset_dir.mkdir(parents=True, exist_ok=True)
        visual_manifest = root / "artifacts" / "visual-manifest.json"
        visual_qa = root / "artifacts" / "visual-qa.json"
        write_json(visual_manifest, {"schema_version": 1, "assets": []})
        write_json(visual_qa, {"schema_version": 1, "status": "pass"})
        _write_passed_attempt(
            root,
            "verify-content-visuals",
            visual_qa,
            checker={
                "visual_manifest_ref": visual_manifest.relative_to(root).as_posix(),
                "visual_qa_report_ref": visual_qa.relative_to(root).as_posix(),
                "visual_base_dir_ref": asset_dir.relative_to(root).as_posix(),
            },
        )

        delivery_html = root / "artifacts" / "delivery.html"
        delivery_manifest = root / "artifacts" / "delivery-html-manifest.json"
        delivery_html.write_text("<!doctype html><html></html>", encoding="utf-8")
        write_json(delivery_manifest, {"schema_version": 1})
        _write_passed_attempt(
            root,
            "render-delivery-html",
            delivery_manifest,
            checker={
                "delivery_html_ref": delivery_html.relative_to(root).as_posix(),
                "delivery_html_manifest_ref": (
                    delivery_manifest.relative_to(root).as_posix()
                ),
            },
        )
        write_yaml(root / "route-card.yaml", {
            "delivery_target": "review_ready",
            "steps": [
                {"id": "verify-content-visuals", "status": "pending"},
                {"id": "render-delivery-html", "status": "pending"},
                {"id": "final-quality-check", "status": "pending"},
            ],
        })
        return root, candidate

    def test_final_review_collects_passed_visual_and_html_receipts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, candidate = self._run_with_delivery_evidence(Path(tmp))
            structure_report = root / "reports" / "structure.json"
            with patch(
                "super_uk_content.run_pack._latest_blueprint_redundancy_report_path",
                return_value=structure_report,
            ):
                inputs = _final_review_evidence_inputs(root, candidate)

            self.assertEqual(
                str((root / "artifacts" / "visual-manifest.json").resolve()),
                inputs["visual_manifest"],
            )
            self.assertEqual(
                str((root / "artifacts" / "visual-qa.json").resolve()),
                inputs["visual_qa_report"],
            )
            self.assertEqual(
                str((root / "artifacts" / "visuals").resolve()),
                inputs["visual_base_dir"],
            )
            self.assertEqual(
                str((root / "artifacts" / "delivery.html").resolve()),
                inputs["delivery_html"],
            )
            self.assertEqual(
                str(
                    (root / "artifacts" / "delivery-html-manifest.json").resolve()
                ),
                inputs["delivery_html_manifest"],
            )

    def test_final_review_rejects_incomplete_visual_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, candidate = self._run_with_delivery_evidence(Path(tmp))
            attempt_path = root / "steps" / "verify-content-visuals" / "attempt-1.yaml"
            attempt = read_data(attempt_path)
            attempt["checker"].pop("visual_base_dir_ref")
            attempt["attempt_sha256"] = stable_hash({
                key: value
                for key, value in attempt.items()
                if key != "attempt_sha256"
            })
            write_yaml(attempt_path, attempt)

            with patch(
                "super_uk_content.run_pack._latest_blueprint_redundancy_report_path",
                return_value=root / "reports" / "structure.json",
            ), self.assertRaisesRegex(
                ValueError,
                "final_review_visual_evidence_binding_missing:visual_base_dir_ref",
            ):
                _final_review_evidence_inputs(root, candidate)

    def test_step_guides_require_delivery_receipt_bindings(self) -> None:
        base = {
            "title": "Step",
            "owner_skill": "content-visuals",
            "critical": True,
            "max_executions": 3,
            "inputs": [],
            "outputs": [],
            "acceptance": [],
            "verifier": {"type": "hybrid", "checks": []},
        }
        visual = _agent_step_guide(
            {**base, "id": "verify-content-visuals"},
            {"execution_policy": "run"},
        )
        html = _agent_step_guide(
            {
                **base,
                "id": "render-delivery-html",
                "owner_skill": "content-writing",
            },
            {"execution_policy": "run"},
        )

        visual_checker = visual["recording"]["checker_template"]
        self.assertIn("visual_manifest_ref", visual_checker)
        self.assertIn("visual_qa_report_ref", visual_checker)
        self.assertIn("visual_base_dir_ref", visual_checker)
        self.assertIn("visual-check", visual["recording_rule"])
        html_checker = html["recording"]["checker_template"]
        self.assertIn("delivery_html_ref", html_checker)
        self.assertIn("delivery_html_manifest_ref", html_checker)
        self.assertIn("html-render", html["recording_rule"])


if __name__ == "__main__":
    unittest.main()

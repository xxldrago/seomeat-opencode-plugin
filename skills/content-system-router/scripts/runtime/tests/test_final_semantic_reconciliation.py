from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import yaml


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

from super_uk_content import seo_tz
from super_uk_content.semantic_design import (
    build_final_semantic_reconciliation,
    build_writer_ready_semantic_pack,
    validate_final_semantic_reconciliation,
    validate_writer_ready_semantic_pack,
)
from super_uk_content.utils import stable_hash
from test_semantic_handoff_v2 import (
    DIRECTIVE_ID,
    KEEP_ID,
    LEMMA_ID,
    REJECT_ID,
    _design,
    _intake,
)


FINAL_CONTENT_SHA256 = "a" * 64
FINAL_REVIEWER_RUN_ID = "independent-final-semantic-reviewer"


def _coverage_report(
    *,
    phrase_verdict: str | None = "COVERED",
    lemma_covered: bool = True,
) -> dict:
    phrase = {
        "item_id": KEEP_ID,
        "status": "morphology_match",
        "covered": True,
        "method": "morphology_and_word_order_diagnostic",
        "diagnostic_match": True,
        "deterministic_role": "diagnostic",
    }
    if phrase_verdict is not None:
        phrase.update({
            "semantic_review_verdict": phrase_verdict,
            "semantic_review_independent": True,
            "semantic_reviewer_run_id": FINAL_REVIEWER_RUN_ID,
        })
    return {
        "artifact_type": "semantic_coverage_report",
        "rows": [
            phrase,
            {
                "item_id": LEMMA_ID,
                "status": "covered" if lemma_covered else "missing",
                "covered": lemma_covered,
                "method": "normalized_zonal_lemma_gate",
                "deterministic_role": "hard_gate",
            },
        ],
    }


def _all_keys(value) -> set[str]:
    if isinstance(value, dict):
        keys = {str(key).lower() for key in value}
        for nested in value.values():
            keys.update(_all_keys(nested))
        return keys
    if isinstance(value, list):
        keys: set[str] = set()
        for nested in value:
            keys.update(_all_keys(nested))
        return keys
    return set()


def _reseal_report(report: dict) -> None:
    report["model_review_projection"].pop("projection_sha256", None)
    report["model_review_projection"]["projection_sha256"] = stable_hash(
        report["model_review_projection"]
    )
    report.pop("reconciliation_sha256", None)
    report["reconciliation_sha256"] = stable_hash(report)


class FinalSemanticReconciliationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.intake = _intake()
        self.design = _design(self.intake)
        self.writer_pack = build_writer_ready_semantic_pack(
            self.intake,
            self.design,
        )

    def _build(self, coverage_report: dict) -> dict:
        return build_final_semantic_reconciliation(
            self.intake,
            self.design,
            self.writer_pack,
            coverage_report,
            FINAL_CONTENT_SHA256,
        )

    def _validate(self, report: dict, coverage_report: dict) -> dict:
        return validate_final_semantic_reconciliation(
            report,
            intake=self.intake,
            design=self.design,
            writer_pack=self.writer_pack,
            coverage_report=coverage_report,
            final_content_sha256=FINAL_CONTENT_SHA256,
        )

    def test_every_source_item_is_closed_once_without_raw_payload(self) -> None:
        coverage_report = _coverage_report()
        report = self._build(coverage_report)
        inventory_ids = [
            item["item_id"] for item in self.intake["full_input_inventory"]
        ]
        row_ids = [row["item_id"] for row in report["rows"]]

        self.assertEqual(len(inventory_ids), report["source_item_count"])
        self.assertEqual(len(inventory_ids), report["closed_item_count"])
        self.assertEqual(set(inventory_ids), set(row_ids))
        self.assertEqual(len(row_ids), len(set(row_ids)))
        self.assertEqual("rejected", self._row(report, REJECT_ID)["final_status"])
        self.assertEqual("covered", self._row(report, DIRECTIVE_ID)["final_status"])
        self.assertEqual([], report["model_review_projection"]["items"])
        self.assertEqual("pass", report["status"])
        self.assertFalse(
            _all_keys(report)
            & {
                "raw",
                "raw_value",
                "raw_values",
                "raw_record",
                "raw_payload",
                "payload",
                "source_row_inventory",
                "full_input_inventory",
                "term_disposition_seed",
            }
        )
        validation = self._validate(report, coverage_report)
        self.assertEqual("pass", validation["status"], validation["blockers"])

    def test_morphology_is_diagnostic_and_unreviewed_keep_is_only_exception(self) -> None:
        coverage_report = _coverage_report(phrase_verdict=None)
        report = self._build(coverage_report)

        phrase_row = self._row(report, KEEP_ID)
        self.assertTrue(phrase_row["deterministic_coverage"]["diagnostic_match"])
        self.assertEqual("diagnostic", phrase_row["deterministic_coverage"]["role"])
        self.assertEqual("unresolved_semantic_review", phrase_row["final_status"])
        self.assertEqual([KEEP_ID], report["unresolved_exceptions"])
        self.assertEqual(
            [KEEP_ID],
            [row["item_id"] for row in report["model_review_projection"]["items"]],
        )
        self.assertNotIn(REJECT_ID, json.dumps(report["model_review_projection"]))
        self.assertEqual("fail", report["status"])
        validation = self._validate(report, coverage_report)
        self.assertEqual("pass", validation["status"], validation["blockers"])

    def test_strategy_excluded_keep_is_planning_only_without_final_review(self) -> None:
        writer_pack = build_writer_ready_semantic_pack(
            self.intake,
            self.design,
            strategy_exclusions={
                "schema_version": 1,
                "artifact_type": "writer_ready_strategy_exclusions",
                "semantic_design_sha256": self.writer_pack[
                    "semantic_design_sha256"
                ],
                "items": [{
                    "item_id": KEEP_ID,
                    "category": "out_of_scope",
                    "reason": "The checker removed this phrase from writer scope.",
                }],
            },
        )
        coverage_report = _coverage_report(phrase_verdict=None)
        report = build_final_semantic_reconciliation(
            self.intake,
            self.design,
            writer_pack,
            coverage_report,
            FINAL_CONTENT_SHA256,
        )

        phrase_row = self._row(report, KEEP_ID)
        self.assertEqual("planning_only", phrase_row["final_status"])
        self.assertEqual("writer_strategy_excluded", phrase_row["reason"])
        self.assertIsNone(phrase_row["semantic_review"])
        self.assertEqual(
            {
                "category": "out_of_scope",
                "origin": "checker_repair",
                "reason": "The checker removed this phrase from writer scope.",
            },
            phrase_row["strategy_exclusion"],
        )
        validation = validate_final_semantic_reconciliation(
            report,
            intake=self.intake,
            design=self.design,
            writer_pack=writer_pack,
            coverage_report=coverage_report,
            final_content_sha256=FINAL_CONTENT_SHA256,
        )
        self.assertEqual("pass", validation["status"], validation["blockers"])

        tampered = copy.deepcopy(report)
        self._row(tampered, KEEP_ID).pop("strategy_exclusion")
        _reseal_report(tampered)
        tampered_validation = validate_final_semantic_reconciliation(tampered)
        self.assertIn(
            f"final_semantic_reconciliation_strategy_exclusion_invalid:{KEEP_ID}",
            tampered_validation["blockers"],
        )
        self.assertIn(
            f"final_semantic_reconciliation_phrase_review_missing:{KEEP_ID}",
            tampered_validation["blockers"],
        )

    def test_independent_missing_verdict_and_zonal_gate_block_deterministically(self) -> None:
        phrase_missing = _coverage_report(phrase_verdict="MISSING")
        phrase_report = self._build(phrase_missing)
        self.assertEqual("missing", self._row(phrase_report, KEEP_ID)["final_status"])
        self.assertEqual([], phrase_report["unresolved_exceptions"])
        self.assertEqual([], phrase_report["model_review_projection"]["items"])
        self.assertEqual(
            "pass",
            self._validate(phrase_report, phrase_missing)["status"],
        )

        zonal_missing = _coverage_report(lemma_covered=False)
        zonal_report = self._build(zonal_missing)
        self.assertEqual("missing", self._row(zonal_report, LEMMA_ID)["final_status"])
        self.assertEqual(
            "missing", self._row(zonal_report, DIRECTIVE_ID)["final_status"]
        )
        self.assertEqual([], zonal_report["blockers"])
        self.assertEqual(
            "pass",
            self._validate(zonal_report, zonal_missing)["status"],
        )

    def test_projection_metadata_and_all_report_bindings_are_tamper_evident(self) -> None:
        coverage_report = _coverage_report(phrase_verdict=None)
        base = self._build(coverage_report)
        mutations = {
            "schema_version": (2, "projection_schema_version_mismatch"),
            "artifact_type": ("wrong_projection", "projection_artifact_type_mismatch"),
            "source_intake_sha256": (
                "b" * 64,
                "projection_binding_mismatch:source_intake_sha256",
            ),
            "writer_ready_semantic_pack_sha256": (
                "c" * 64,
                "projection_binding_mismatch:writer_ready_semantic_pack_sha256",
            ),
            "coverage_report_sha256": (
                "d" * 64,
                "projection_binding_mismatch:coverage_report_sha256",
            ),
            "final_content_sha256": (
                "e" * 64,
                "projection_binding_mismatch:final_content_sha256",
            ),
        }
        for field, (value, blocker_suffix) in mutations.items():
            with self.subTest(field=field):
                tampered = copy.deepcopy(base)
                tampered["model_review_projection"][field] = value
                _reseal_report(tampered)
                validation = self._validate(tampered, coverage_report)
                self.assertEqual("fail", validation["status"])
                self.assertTrue(
                    any(blocker.endswith(blocker_suffix) for blocker in validation["blockers"]),
                    validation["blockers"],
                )

    def test_self_resealed_writer_pack_cannot_drop_or_rewrite_source_requirement(self) -> None:
        coverage_report = _coverage_report()
        tampered = copy.deepcopy(self.writer_pack)
        for field in ("phrases", "items"):
            row = next(
                item for item in tampered[field] if item["item_id"] == KEEP_ID
            )
            row["text"] = "подменённое требование"
        tampered.pop("export_sha256")
        tampered["export_sha256"] = stable_hash(tampered)

        internal_validation = validate_writer_ready_semantic_pack(tampered)
        self.assertEqual(
            "fail",
            internal_validation["status"],
            internal_validation["blockers"],
        )
        self.assertIn(
            "writer_ready_semantic_pack_strategy_projection_active_mismatch",
            internal_validation["blockers"],
        )
        canonical_validation = validate_writer_ready_semantic_pack(
            tampered,
            intake=self.intake,
            design=self.design,
        )
        self.assertIn(
            "writer_ready_semantic_pack_canonical_rebuild_mismatch",
            canonical_validation["blockers"],
        )
        with self.assertRaisesRegex(
            ValueError,
            "writer_ready_semantic_pack_canonical_rebuild_mismatch",
        ):
            build_final_semantic_reconciliation(
                self.intake,
                self.design,
                tampered,
                coverage_report,
                FINAL_CONTENT_SHA256,
            )

    def test_hydrated_v2_source_row_id_reaches_writer_pack_and_reconciliation(self) -> None:
        legacy = _intake()
        legacy.update({
            "seomeat_format": seo_tz.TASK_REPORT,
            "source_manifest": {
                "path": "fixture.xlsx",
                "sha256": "f" * 64,
                "size": 123,
            },
            "format_detection_evidence": ["fixture"],
            "preferred_source": True,
            "weighted_volume_profile": {
                "status": "blocked",
                "reason": "no_valid_blitz_symbol_rows",
                "top3_status": "insufficient",
                "top3_reason": "no_valid_blitz_symbol_rows",
                "top3_sample_count": 0,
                "top3_symbols": [],
                "top3_shape": "insufficient",
                "position_resolution_issues": [],
            },
            "ignored_sheets": [],
            "advisory_sheets": [],
        })
        legacy.pop("contract_sha256", None)
        legacy["contract_sha256"] = stable_hash(legacy)

        with tempfile.TemporaryDirectory() as temporary:
            manifest_path = Path(temporary) / "seo-tz-contract.json"
            seo_tz.migrate_v1_tz_contract(legacy, manifest_path)
            intake = seo_tz.load_seomeat_tz_bundle(manifest_path)
            design = _design(intake)
            writer_pack = build_writer_ready_semantic_pack(intake, design)
            coverage_report = _coverage_report()
            report = build_final_semantic_reconciliation(
                intake,
                design,
                writer_pack,
                coverage_report,
                FINAL_CONTENT_SHA256,
            )

        expected_by_id = {
            item["item_id"]: item["source_row_id"]
            for item in intake["full_input_inventory"]
        }
        for requirement in writer_pack["items"]:
            self.assertEqual(
                expected_by_id[requirement["item_id"]],
                requirement["source"]["source_row_id"],
            )
        for row in report["rows"]:
            self.assertEqual(expected_by_id[row["item_id"]], row["source_row_id"])
        validation = validate_final_semantic_reconciliation(
            report,
            intake=intake,
            design=design,
            writer_pack=writer_pack,
            coverage_report=coverage_report,
            final_content_sha256=FINAL_CONTENT_SHA256,
        )
        self.assertEqual("pass", validation["status"], validation["blockers"])

    def test_contract_and_schema_wiring_use_compact_v2_artifacts(self) -> None:
        registry_path = (
            SKILL_ROOT / "references" / "system" / "registry" / "skill-contracts.yaml"
        )
        contracts = {
            row["id"]: row
            for row in yaml.safe_load(registry_path.read_text(encoding="utf-8"))["skills"]
        }
        verify = contracts["verify-semantic-output"]
        self.assertNotIn("source_tz", verify["inputs"])
        self.assertNotIn("seo_tz_contract", verify["inputs"])
        self.assertIn("final_semantic_reconciliation", verify["outputs"])
        self.assertIn("model_review_projection", verify["outputs"])
        for contract_id in (
            "parse-seomeat-task-report",
            "parse-seomeat-general-report",
            "normalize-seo-tz-contract",
        ):
            outputs = contracts[contract_id]["outputs"]
            self.assertIn("seo_tz_manifest", outputs)
            self.assertIn("source_rows_ledger", outputs)
            self.assertIn("semantic_items_ledger", outputs)
            self.assertIn("reconciliation_report", outputs)

        schema = json.loads(
            (
                SKILL_ROOT
                / "references"
                / "system"
                / "schemas"
                / "final-semantic-reconciliation.schema.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual("https://json-schema.org/draft/2020-12/schema", schema["$schema"])

    @staticmethod
    def _row(report: dict, item_id: str) -> dict:
        return next(row for row in report["rows"] if row["item_id"] == item_id)


if __name__ == "__main__":
    unittest.main()

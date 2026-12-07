from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest


TEST_ROOT = Path(__file__).resolve().parent
RUNTIME_ROOT = TEST_ROOT.parent
SKILL_ROOT = Path(__file__).resolve().parents[3]
for import_root in (TEST_ROOT, RUNTIME_ROOT):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))
os.environ.setdefault("SUPER_UK_SYSTEM_ROOT", str(SKILL_ROOT / "references" / "system"))

from super_uk_content.completion_report import build_tz_completion_report
from super_uk_content.semantic_design import (
    build_final_semantic_reconciliation,
    build_writer_ready_semantic_pack,
    validate_semantic_design,
    validate_final_semantic_reconciliation,
    validate_writer_ready_semantic_pack,
)
from super_uk_content.semantic_optimization import (
    build_phrase_first_lemma_selection,
    trimmed_literal_tokens,
)
from super_uk_content.utils import sha256_bytes, stable_hash
from test_semantic_handoff_v2 import DIRECTIVE_ID, KEEP_ID, LEMMA_ID, _design, _intake


def _seal(payload: dict, field: str) -> None:
    payload.pop(field, None)
    payload[field] = stable_hash(payload)


def _replace_fixture_text(value):
    if isinstance(value, dict):
        return {key: _replace_fixture_text(nested) for key, nested in value.items()}
    if isinstance(value, list):
        return [_replace_fixture_text(nested) for nested in value]
    if value == "видимость бренда":
        return "упоминаний бренда"
    return value


class PhraseFirstLemmaIntersectionV157Tests(unittest.TestCase):
    def test_trim_is_literal_contiguous_and_does_not_stem(self) -> None:
        self.assertEqual(("видимость", "бренда"), trimmed_literal_tokens("  Видимость—БРЕНДА! "))
        selection = build_phrase_first_lemma_selection(
            [{"item_id": "l1", "item_type": "zonal_lemma", "text": "видимость бренда", "importance": 80}],
            [{"item_id": "p1", "item_type": "recommended_phrase", "text": "Как улучшить ВИДИМОСТЬ, БРЕНДА сегодня"}],
            [{"item_id": "d1", "parent_item_id": "l1", "zone": "TXT"}],
        )
        self.assertEqual(["l1"], [row["lemma_item_id"] for row in selection["intersections"]])

        no_stemming = build_phrase_first_lemma_selection(
            [{"item_id": "l2", "item_type": "zonal_lemma", "text": "бренд", "importance": 80}],
            [{"item_id": "p2", "item_type": "recommended_phrase", "text": "видимость бренда"}],
            [{"item_id": "d2", "parent_item_id": "l2", "zone": "H"}],
        )
        self.assertEqual([], no_stemming["intersections"])
        self.assertEqual(["l2"], [row["item_id"] for row in no_stemming["residual_lemmas"]])

    def test_only_txt_h_above_40_reach_writer_after_phrase_pass(self) -> None:
        lemmas = [
            {"item_id": "covered", "item_type": "zonal_lemma", "text": "видимость бренда", "importance": 90},
            {"item_id": "residual", "item_type": "zonal_lemma", "text": "частота мониторинга", "importance": 41},
            {"item_id": "boundary", "item_type": "zonal_lemma", "text": "ровно сорок", "importance": 40},
            {"item_id": "ui", "item_type": "zonal_lemma", "text": "интерфейс", "importance": 100},
        ]
        directives = [
            {"item_id": "dc", "parent_item_id": "covered", "zone": "TXT"},
            {"item_id": "dr", "parent_item_id": "residual", "zone": "H"},
            {"item_id": "db", "parent_item_id": "boundary", "zone": "TXT"},
            {"item_id": "du", "parent_item_id": "ui", "zone": "UI"},
        ]
        result = build_phrase_first_lemma_selection(
            lemmas,
            [{"item_id": "approved", "item_type": "thematic_phrase", "text": "Как улучшить ВИДИМОСТЬ, БРЕНДА сегодня"}],
            directives,
        )
        self.assertEqual(["covered"], [row["lemma_item_id"] for row in result["intersections"]])
        self.assertEqual(["residual"], [row["item_id"] for row in result["residual_lemmas"]])
        self.assertEqual(["dr"], [row["item_id"] for row in result["residual_zone_directives"]])
        self.assertEqual(2, result["planning_only_lemma_count"])

    def test_pack_reconciliation_and_report_close_lemma_through_approved_phrase(self) -> None:
        intake = _intake()
        for row in intake["full_input_inventory"]:
            if row["item_id"] == LEMMA_ID:
                row["text"] = "упоминаний бренда"
                row["importance"] = 90.0
                row["zone"] = "TXT"
            elif row["item_id"] == DIRECTIVE_ID:
                row["zone"] = "TXT"
        _seal(intake, "contract_sha256")
        design = _replace_fixture_text(_design(intake))
        design["aspect_map"][1]["source_item_ids"] = [KEEP_ID]
        _seal(design, "design_sha256")
        pack = build_writer_ready_semantic_pack(intake, design)

        self.assertEqual([], pack["zonal_lemmas"])
        self.assertEqual([], pack["zone_directives"])
        self.assertEqual(1, pack["lemma_selection_summary"]["covered_by_approved_phrase_count"])
        self.assertEqual("pass", validate_writer_ready_semantic_pack(pack)["status"])

        text = "## Метод\n\nМониторинг упоминаний бренда описан подробно."
        content_hash = sha256_bytes(text.encode("utf-8"))
        coverage = {
            "artifact_type": "semantic_coverage_report",
            "rows": [{
                "item_id": KEEP_ID,
                "status": "morphology_match",
                "covered": True,
                "method": "morphology_and_word_order_diagnostic",
                "diagnostic_match": True,
                "deterministic_role": "diagnostic",
                "semantic_review_verdict": "COVERED",
                "semantic_review_independent": True,
                "semantic_reviewer_run_id": "phrase-first-reviewer",
            }],
        }
        reconciliation = build_final_semantic_reconciliation(
            intake, design, pack, coverage, content_hash
        )
        lemma_row = next(row for row in reconciliation["rows"] if row["item_id"] == LEMMA_ID)
        self.assertEqual("covered_by_phrase", lemma_row["final_status"])
        self.assertEqual([KEEP_ID], lemma_row["closed_by_phrase_item_ids"])
        self.assertEqual(
            "pass",
            validate_final_semantic_reconciliation(
                reconciliation,
                intake=intake,
                design=design,
                writer_pack=pack,
                coverage_report=coverage,
                final_content_sha256=content_hash,
            )["status"],
        )

        report = build_tz_completion_report(
            text,
            writer_ready_semantic_pack=pack,
            final_semantic_reconciliation=reconciliation,
            normalized_intake=intake,
            semantic_design=design,
            semantic_coverage_report=coverage,
        )
        self.assertEqual(1, report["summary"]["lemma_covered_by_phrase_count"])
        mapping = report["lemma_phrase_coverage"][0]
        self.assertEqual("упоминаний бренда", mapping["lemma_text"])
        self.assertEqual([KEEP_ID], mapping["phrase_item_ids"])
        self.assertTrue(mapping["phrase_closures"][0]["locations"])

    def test_architecture_ignored_residual_lemma_stays_planning_only(self) -> None:
        intake = _intake()

        selected_design = _design(intake)
        _seal(selected_design, "design_sha256")
        selected_validation = validate_semantic_design(intake, selected_design)
        self.assertEqual(
            "pass",
            selected_validation["status"],
            selected_validation["blockers"],
        )
        self.assertNotIn(
            DIRECTIVE_ID,
            {row["item_id"] for row in selected_design["ownership_map"]},
        )

        design = _design(intake)
        for owner in design["ownership_map"]:
            if owner["item_id"] == LEMMA_ID:
                owner["disposition"] = "ignored"
                owner["reason"] = "Зональное требование не нужно тексту."
                owner["target_blocks"] = []
        design["coverage_contract"] = [
            row
            for row in design["coverage_contract"]
            if row["item_id"] != LEMMA_ID
        ]
        _seal(design, "design_sha256")
        design_validation = validate_semantic_design(intake, design)
        self.assertEqual(
            "pass",
            design_validation["status"],
            design_validation["blockers"],
        )

        pack = build_writer_ready_semantic_pack(intake, design)
        self.assertEqual([], pack["zonal_lemmas"])
        self.assertEqual([], pack["zone_directives"])
        self.assertEqual(1, pack["lemma_selection_summary"]["planning_only_lemma_count"])
        self.assertEqual("pass", validate_writer_ready_semantic_pack(pack)["status"])

        text = "## Метод\n\nМониторинг упоминаний бренда описан подробно."
        content_hash = sha256_bytes(text.encode("utf-8"))
        coverage = {
            "artifact_type": "semantic_coverage_report",
            "rows": [{
                "item_id": KEEP_ID,
                "status": "not_evaluated",
                "covered": False,
                "method": "none",
                "diagnostic_match": False,
                "deterministic_role": "diagnostic",
                "semantic_review_verdict": "COVERED",
                "semantic_review_independent": True,
                "semantic_reviewer_run_id": "architecture-reviewer",
            }],
        }
        reconciliation = build_final_semantic_reconciliation(
            intake,
            design,
            pack,
            coverage,
            content_hash,
        )
        lemma_row = next(
            row for row in reconciliation["rows"] if row["item_id"] == LEMMA_ID
        )
        directive_row = next(
            row for row in reconciliation["rows"] if row["item_id"] == DIRECTIVE_ID
        )
        self.assertEqual("planning_only", lemma_row["final_status"])
        self.assertEqual(
            "zonal_lemma_not_selected_by_semantic_design",
            lemma_row["reason"],
        )
        self.assertEqual("planning_only", directive_row["final_status"])
        self.assertEqual("ignored", directive_row["disposition"])
        self.assertEqual("pass", reconciliation["status"])

        report = build_tz_completion_report(
            text,
            writer_ready_semantic_pack=pack,
            final_semantic_reconciliation=reconciliation,
            normalized_intake=intake,
            semantic_design=design,
            semantic_coverage_report=coverage,
        )
        self.assertEqual("pass", report["status"])
        self.assertEqual(1, report["summary"]["selected_item_count"])


if __name__ == "__main__":
    unittest.main()

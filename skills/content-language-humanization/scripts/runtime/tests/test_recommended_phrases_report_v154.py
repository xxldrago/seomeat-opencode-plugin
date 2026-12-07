from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

from openpyxl import Workbook


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from super_uk_content import seo_tz
from super_uk_content.routing import _format_parser_stage
from super_uk_content.semantic_design import build_semantic_fitness_candidate


HEADERS = [
    "phrase",
    "final_score",
    "phrase_freq_competitors_median",
    "phrase_freq_our",
    "phrase_freq_partial_competitors_median",
    "phrase_freq_partial_our",
    "doc_df_top",
    "doc_df_all",
    "df_gap",
]


class RecommendedPhrasesReportTests(unittest.TestCase):
    @staticmethod
    def _write_report(path: Path) -> None:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Рекомендованные фразы"
        sheet.append(HEADERS)
        sheet.append(["сайта в ai", 10, 2, 10, 15, 66, 2, 4, -51])
        sheet.append(["geo и aeo", 40, 3, 12, 2, 14, 3, 5, -12])
        sheet.append(["geo продвижению", 80, 9, 0, 13, 0, 9, 9, 13])
        workbook.save(path)
        workbook.close()

    @staticmethod
    def _write_general_report(path: Path) -> None:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "General report"
        sheet.append(["ID задачи", "Поисковые запросы", "T", "H"])
        sheet.append([
            "00000000-0000-0000-0000-000000000001",
            "geo продвижение",
            "geo +1",
            "продвижение +1",
        ])
        workbook.save(path)
        workbook.close()

    @staticmethod
    def _ledger(root: Path, manifest: dict, name: str) -> list[dict]:
        descriptor = manifest["ledgers"][name]
        return [
            json.loads(line)
            for line in (root / descriptor["path"]).read_text(encoding="utf-8").splitlines()
        ]

    def test_detects_semantic_only_export_by_structure(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "semantic-export.xlsx"
            self._write_report(path)

            detection = seo_tz.detect_seomeat_format(path)

            self.assertEqual(
                seo_tz.RECOMMENDED_PHRASES_REPORT,
                detection["format"],
            )
            self.assertIn("recommended_phrase_table_signals:1", detection["evidence"])
            self.assertEqual(
                "parse-seomeat-recommended-phrases-report",
                _format_parser_stage(detection["format"]),
            )

    def test_imports_only_phrases_without_inventing_missing_tz_sections(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "recommended-phrases-report.xlsx"
            manifest_path = root / "contract.json"
            self._write_report(path)

            manifest = seo_tz.write_seomeat_tz_bundle([path], manifest_path)
            items = self._ledger(root, manifest, "semantic_items")
            rows = self._ledger(root, manifest, "source_rows")

            self.assertEqual(seo_tz.RECOMMENDED_PHRASES_REPORT, manifest["seomeat_format"])
            self.assertEqual([], manifest["blockers"])
            self.assertEqual({"recommended_phrase": 3}, manifest["inventory_counts"])
            self.assertEqual(3, len(items))
            self.assertEqual(
                ["low", "medium", "important"],
                [item["priority"] for item in items],
            )
            self.assertTrue(all(
                item["item_type"] == "recommended_phrase"
                and item["planned_action"] == "natural_semantic_coverage"
                and item["raw_delta"] is None
                for item in items
            ))
            self.assertFalse(any(
                item["item_type"] in {
                    "zonal_lemma", "zone_directive", "zone_volume_guidance",
                    "competitor_evidence", "analyzed_competitor_volume",
                }
                for item in items
            ))
            self.assertEqual(9, len(rows[1]["cells"]))

    def test_phrases_enter_the_standard_semantic_fitness_stage(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "recommended-phrases-report.xlsx"
            self._write_report(path)
            intake = seo_tz.import_seomeat_tz([path])

            candidate = build_semantic_fitness_candidate(
                intake,
                "semantic-producer-recommended-phrases-v154",
                {
                    "family": "article",
                    "operation": "create",
                    "topic": "GEO-продвижение",
                    "primary_intent": "Объяснить GEO-продвижение",
                    "reader_job": "Выбрать подход к продвижению",
                    "audience": "маркетологи",
                    "target_url": "",
                },
            )

            projection_items = candidate["model_review_projection"]["items"]
            self.assertEqual(3, len(projection_items))
            self.assertTrue(all(
                item["item_type"] == "recommended_phrase"
                for item in projection_items
            ))

    def test_semantic_only_export_can_supplement_compact_general_report(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            general = root / "general-report.xlsx"
            phrases = root / "recommended-phrases-report.xlsx"
            manifest_path = root / "contract.json"
            self._write_general_report(general)
            self._write_report(phrases)

            manifest = seo_tz.write_seomeat_tz_bundle(
                [general, phrases], manifest_path
            )

            self.assertEqual(seo_tz.GENERAL_REPORT, manifest["seomeat_format"])
            self.assertEqual(1, len(manifest["supplementary_sources"]))
            self.assertEqual(
                seo_tz.RECOMMENDED_PHRASES_REPORT,
                manifest["supplementary_sources"][0]["seomeat_format"],
            )
            self.assertEqual([], seo_tz.verify_tz_bundle(manifest_path))


if __name__ == "__main__":
    unittest.main()

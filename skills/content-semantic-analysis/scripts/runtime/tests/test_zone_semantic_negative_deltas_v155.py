from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
VENDOR_ROOT = RUNTIME_ROOT / "vendor"
for dependency_root in (RUNTIME_ROOT, VENDOR_ROOT):
    if str(dependency_root) not in sys.path:
        sys.path.insert(0, str(dependency_root))

from openpyxl import Workbook


from super_uk_content import seo_tz
from super_uk_content.morphology import check_semantic_coverage
from super_uk_content.routing import _format_parser_stage
from super_uk_content.semantic_design import _writer_requirement


HEADERS = [
    "words", "importance", "our_coverage", "competitors_coverage",
    "delta", "recommendation",
]


class ZoneSemanticNegativeDeltaTests(unittest.TestCase):
    @staticmethod
    def _write_report(path: Path) -> None:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Зональный анализ"
        sheet.append(HEADERS)
        sheet.append([
            "страница", 58.53,
            "T: 0 H1: 0 H: 0 TXT: 23 A: 0 MEDIA: 0 UI: 1",
            "T: 0 H1: 0 H: 0 TXT: 8 A: 0 MEDIA: 0 UI: 4",
            -12, "TXT:-15, UI:+3",
        ])
        sheet.append([
            "chatgpt", 52.17,
            "T: 0 H1: 0 H: 2 TXT: 11 A: 0 MEDIA: 0 UI: 3",
            "T: 0 H1: 0 H: 0 TXT: 2 A: 2 MEDIA: 1 UI: 2",
            -10, "A:+2, H:-2, TXT:-9, UI:-1",
        ])
        workbook.save(path)
        workbook.close()

    @staticmethod
    def _write_general_report(path: Path) -> None:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "General"
        sheet.append(["A", "H"])
        sheet.append(["excess -2", "needed +1"])
        workbook.save(path)
        workbook.close()

    @staticmethod
    def _items(root: Path, manifest: dict) -> list[dict]:
        descriptor = manifest["ledgers"]["semantic_items"]
        return [
            json.loads(line)
            for line in (root / descriptor["path"]).read_text(encoding="utf-8").splitlines()
        ]

    def test_detects_and_routes_zone_semantic_export(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "semantic-zones.xlsx"
            self._write_report(path)
            detection = seo_tz.detect_seomeat_format(path)

            self.assertEqual(seo_tz.ZONE_SEMANTIC_REPORT, detection["format"])
            self.assertIn("zone_semantic_table_signals:1", detection["evidence"])
            self.assertEqual(
                "parse-seomeat-zone-semantic-report",
                _format_parser_stage(detection["format"]),
            )

    def test_preserves_mixed_signs_as_zone_specific_actions(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "zone-semantic-report.xlsx"
            self._write_report(path)
            manifest = seo_tz.write_seomeat_tz_bundle([path], root / "contract.json")
            items = seo_tz.import_seomeat_tz([path])["full_input_inventory"]

            self.assertEqual([], manifest["blockers"])
            self.assertEqual(
                {"zonal_lemma": 2, "zone_directive": 6},
                manifest["inventory_counts"],
            )
            parents = [item for item in items if item["item_type"] == "zonal_lemma"]
            parent_by_delta = {item["raw_delta"]: item["source_row_id"] for item in parents}
            by_key = {
                (item["source_row_id"], item.get("zone")): item
                for item in items if item["item_type"] == "zone_directive"
            }
            page_parent = parent_by_delta[-12]
            chatgpt_parent = parent_by_delta[-10]
            self.assertEqual("reduce_or_remove", by_key[(page_parent, "TXT")]["planned_action"])
            self.assertEqual(-15, by_key[(page_parent, "TXT")]["zone_delta"])
            self.assertEqual("implement_or_improve", by_key[(page_parent, "UI")]["planned_action"])
            self.assertEqual(3, by_key[(page_parent, "UI")]["zone_delta"])
            self.assertEqual("implement_or_improve", by_key[(chatgpt_parent, "A")]["planned_action"])
            for zone in ("H", "TXT", "UI"):
                self.assertEqual("reduce_or_remove", by_key[(chatgpt_parent, zone)]["planned_action"])

            self.assertEqual([-12, -10], [item["raw_delta"] for item in parents])
            self.assertTrue(all(item["planned_action"] == "analyze_and_map" for item in parents))

    def test_writer_gets_reduction_before_writing_and_coverage_does_not_demand_addition(self) -> None:
        item = {
            "item_id": "directive-1", "text": "страница",
            "item_type": "zone_directive", "planned_action": "reduce_or_remove",
            "zone": "TXT", "raw_delta": -15,
        }
        owner = {"aspect_id": "aspect-1", "disposition": "implement", "target_blocks": ["body"]}
        writer_row = _writer_requirement(item, owner, None)
        self.assertEqual("reduce_or_remove", writer_row["planned_action"])

        report = check_semantic_coverage(
            "Эта страница объясняет подход.",
            [{
                "item_id": "lemma-1", "text": "страница",
                "item_type": "zonal_lemma", "planned_action": "reduce_or_remove",
            }],
        )
        self.assertEqual([], report["blockers"])
        self.assertEqual("reduction_required", report["rows"][0]["status"])
        self.assertEqual("reduction_guidance", report["rows"][0]["deterministic_role"])

    def test_compact_general_handler_uses_the_same_signed_semantics(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "general-report.xlsx"
            self._write_general_report(path)
            intake = seo_tz.import_seomeat_tz([path])
            items = intake["full_input_inventory"]
            negative = next(item for item in items if item.get("raw_delta") == -2)
            positive = next(item for item in items if item.get("raw_delta") == 1)
            self.assertEqual("reduce_or_remove", negative["planned_action"])
            self.assertEqual("implement_or_improve", positive["planned_action"])


if __name__ == "__main__":
    unittest.main()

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


class GeneralReportTaskNumberTests(unittest.TestCase):
    @staticmethod
    def _write_report(path: Path, task_header: str, task_values: list[object]) -> None:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "General report"
        sheet.append(["ID задачи", task_header, "Поисковые запросы", "T", "H"])
        for index, task_value in enumerate(task_values, start=1):
            sheet.append([
                f"00000000-0000-0000-0000-{index:012d}",
                task_value,
                f"запрос {index}",
                "терм +1",
                "заголовок +1",
            ])
        workbook.save(path)
        workbook.close()

    @staticmethod
    def _items(root: Path, manifest: dict) -> list[dict]:
        item_path = root / manifest["ledgers"]["semantic_items"]["path"]
        return [
            json.loads(line)
            for line in item_path.read_text(encoding="utf-8").splitlines()
        ]

    def test_numeric_number_tz_is_a_task_identity_without_blockers(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workbook_path = root / "general-report.xlsx"
            manifest_path = root / "contract.json"
            self._write_report(workbook_path, "Номер ТЗ", [7, 11, 13])

            manifest = seo_tz.write_seomeat_tz_bundle(
                [workbook_path], manifest_path
            )
            items = self._items(root, manifest)
            number_items = [
                item
                for item in items
                if item["source_column_id"] == "B"
            ]

            self.assertEqual([], manifest["blockers"])
            self.assertEqual(["7", "11", "13"], [item["text"] for item in number_items])
            self.assertTrue(all(
                item["item_type"] == "task_identity"
                and item["planned_action"] == "use_as_context"
                for item in number_items
            ))

    def test_common_task_number_header_variants_are_supported(self) -> None:
        for header in (
            "№ ТЗ",
            "ТЗ №",
            "Номер технического задания",
            "TZ number",
            "Brief ID",
        ):
            with self.subTest(header=header), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                workbook_path = root / "general-report.xlsx"
                manifest_path = root / "contract.json"
                self._write_report(workbook_path, header, ["007"])

                manifest = seo_tz.write_seomeat_tz_bundle(
                    [workbook_path], manifest_path
                )
                number_item = next(
                    item
                    for item in self._items(root, manifest)
                    if item["source_column_id"] == "B"
                )

                self.assertEqual([], manifest["blockers"])
                self.assertEqual("task_identity", number_item["item_type"])
                self.assertEqual("007", number_item["text"])

    def test_numeric_identity_normalization_preserves_identifier_semantics(self) -> None:
        self.assertEqual("7", seo_tz._task_identity_text(7.0))
        self.assertEqual("7.25", seo_tz._task_identity_text(7.25))
        self.assertEqual("007", seo_tz._task_identity_text(" 007 "))

    def test_unrelated_number_column_stays_unclassified(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workbook_path = root / "general-report.xlsx"
            manifest_path = root / "contract.json"
            self._write_report(workbook_path, "Номер договора", [7])

            manifest = seo_tz.write_seomeat_tz_bundle(
                [workbook_path], manifest_path
            )

            self.assertIn(
                "unclassified_cell:General report:row2:B",
                manifest["blockers"],
            )

    def test_legacy_v1_parser_uses_the_same_task_number_mapping(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workbook_path = root / "general-report.xlsx"
            self._write_report(workbook_path, "Номер ТЗ", [7])

            contract = seo_tz._parse_general_report_v1(workbook_path)
            number_item = next(
                item
                for item in contract["full_input_inventory"]
                if item["source_column"] == "B"
            )

            self.assertEqual([], contract["blockers"])
            self.assertEqual("task_identity", number_item["item_type"])
            self.assertEqual("context", number_item["priority"])
            self.assertEqual("7", number_item["text"])


if __name__ == "__main__":
    unittest.main()

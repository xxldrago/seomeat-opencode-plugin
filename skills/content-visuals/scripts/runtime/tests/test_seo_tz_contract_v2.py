from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from openpyxl import Workbook


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from super_uk_content import seo_tz


class SeoTzContractV2Tests(unittest.TestCase):
    def test_localized_numeric_cells_preserve_thousands_sign_and_decimal(self) -> None:
        for value, expected in [("1 866", 1866), ("1\u00a0866", 1866), ("-1\u202f866,5", -1866.5),
                                ("1,866", 1.866), ("0", 0)]:
            with self.subTest(value=value):
                blockers = []
                self.assertEqual(seo_tz._number(value, "delta", blockers), expected)
                self.assertEqual(blockers, [])
        for value in ["1 866 words", "1,2,3", "NaN", True]:
            blockers = []
            self.assertIsNone(seo_tz._number(value, "delta", blockers))
            self.assertTrue(blockers)

    def _task_report(self, path: Path) -> None:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Конкуренты"
        sheet.append(["url", "title", "avg_position", "strength", "is_user_page"])
        for index in range(143):
            sheet.append([
                f"https://example.test/page-{index}",
                f"Page {index}",
                (index % 20) + 1,
                (index % 10) + 1,
                0,
            ])

        sheet = workbook.create_sheet("Блиц оценка")
        sheet.append(["url", "symbols", "strength", "is_user_page"])
        for index in range(143):
            sheet.append([
                f"https://example.test/page-{index}",
                3000 + index,
                (index % 10) + 1,
                0,
            ])

        sheet = workbook.create_sheet("Зональный анализ")
        sheet.append(["words", "recommendation", "importance", "delta"])
        for index in range(143):
            sheet.append([f"терм {index}", "TXT:+1,5", 80, 1.5])

        sheet = workbook.create_sheet("Средние объемы")
        sheet.append(["zone", "competitors_lens", "our_lens", "delta_lens"])
        for index in range(143):
            sheet.append([f"TXT-{index}", 5000 + index, 4500 + index, 500])

        sheet = workbook.create_sheet("Рекомендованные фразы")
        sheet.append(["phrase", "final_score", "doc_df"])
        for index in range(143):
            sheet.append([f"важная фраза {index}", 0.8, 5])

        sheet = workbook.create_sheet("Аспектные кластеры")
        sheet.append(["aspect"])
        for index in range(143):
            sheet.append([f"aspect-{index}"])

        sheet = workbook.create_sheet("Сравнение оптимизации")
        sheet.append(["url", "entity_type", "importance"])
        for index in range(142):
            sheet.append([f"https://comparison.test/{index}", "page", 10])

        workbook.save(path)

    def _general_with_problem_headers(self, path: Path) -> None:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Данные"
        sheet.append(["A", "A", None, "H", "Тем. фразы"])
        sheet.append(["терм +1", "второй терм -2", "скрытая ячейка", "заголовок +1", "фраза +1"])
        workbook.save(path)

    def test_large_import_is_lossless_compact_and_verifiable(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workbook_path = root / "task-report-1000.xlsx"
            manifest_path = root / "seo-tz-contract.json"
            self._task_report(workbook_path)

            with mock.patch.object(
                seo_tz, "_read_workbook", wraps=seo_tz._read_workbook
            ) as read_workbook:
                manifest = seo_tz.write_seomeat_tz_bundle(
                    [workbook_path], manifest_path
                )
                self.assertEqual(read_workbook.call_count, 1)

            self.assertEqual(manifest["schema_version"], 2)
            self.assertEqual(manifest["reconciliation"]["non_header_source_rows"], 1000)
            self.assertEqual(manifest["reconciliation"]["normalized_items"], 1143)
            self.assertFalse(manifest["inventory_is_truncated"])
            for forbidden in (
                "source_row_inventory",
                "full_input_inventory",
                "term_disposition_seed",
            ):
                self.assertNotIn(forbidden, manifest)

            self.assertLess(manifest_path.stat().st_size, 64 * 1024)
            ledger_bytes = sum(
                descriptor["size"] for descriptor in manifest["ledgers"].values()
            )
            bytes_per_atom = ledger_bytes / manifest["reconciliation"]["normalized_items"]
            self.assertLess(bytes_per_atom, 1000)

            item_path = root / manifest["ledgers"]["semantic_items"]["path"]
            item_records = [
                json.loads(line)
                for line in item_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(len(item_records), 1143)
            self.assertTrue(all(item.get("source_row_id") for item in item_records))
            self.assertTrue(all("raw_value" not in item for item in item_records))
            self.assertTrue(all("raw_record" not in item for item in item_records))

            directives = [
                item for item in item_records if item["item_type"] == "zone_directive"
            ]
            self.assertEqual(len(directives), 143)
            self.assertTrue(all(item["raw_delta"] == 1.5 for item in directives))

            self.assertEqual(
                seo_tz.verify_tz_bundle(manifest_path, [workbook_path]), []
            )
            hydrated = seo_tz.load_seomeat_tz_bundle(manifest_path)
            self.assertEqual(len(hydrated["source_row_inventory"]), 1007)
            self.assertEqual(len(hydrated["full_input_inventory"]), 1143)

    def test_duplicate_and_blank_headers_have_stable_column_identity(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workbook_path = root / "general-report-headers.xlsx"
            manifest_path = root / "contract.json"
            self._general_with_problem_headers(workbook_path)
            manifest = seo_tz.write_seomeat_tz_bundle(
                [workbook_path], manifest_path
            )
            columns = manifest["source_manifest"]["sheets"][0]["columns"]
            self.assertEqual(
                [column["semantic_key"] for column in columns],
                ["a", "a#2", "__blank_c", "h", "тем. фразы"],
            )
            self.assertEqual(
                manifest["source_manifest"]["sheets"][0]["header_issues"],
                [
                    {"column_id": "B", "issue": "duplicate_header"},
                    {"column_id": "C", "issue": "blank_header_with_data"},
                ],
            )
            item_path = root / manifest["ledgers"]["semantic_items"]["path"]
            items = [
                json.loads(line)
                for line in item_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(
                {item["source_column_id"] for item in items},
                {"A", "B", "C", "D", "E"},
            )
            self.assertTrue(
                any(item["item_type"] == "unclassified_cell" for item in items)
            )

    def test_strict_closed_shape_rejects_unknown_or_invalid_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workbook_path = root / "task-report.xlsx"
            manifest_path = root / "contract.json"
            self._task_report(workbook_path)
            manifest = seo_tz.write_seomeat_tz_bundle(
                [workbook_path], manifest_path
            )
            malformed = copy.deepcopy(manifest)
            malformed["full_input_inventory"] = []
            malformed["ledgers"]["source_rows"]["surprise"] = True
            blockers = seo_tz.validate_tz_contract(malformed)
            self.assertTrue(
                any("unexpected:full_input_inventory" in blocker for blocker in blockers)
            )
            self.assertTrue(
                any("unexpected:surprise" in blocker for blocker in blockers)
            )

    def test_validator_imports_with_python_s_without_jsonschema_or_openpyxl(self) -> None:
        code = (
            "import sys;"
            f"sys.path.insert(0, {str(RUNTIME_ROOT)!r});"
            "from super_uk_content.seo_tz import validate_tz_contract;"
            "assert validate_tz_contract({})"
        )
        completed = subprocess.run(
            [sys.executable, "-S", "-c", code],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)


if __name__ == "__main__":
    unittest.main()

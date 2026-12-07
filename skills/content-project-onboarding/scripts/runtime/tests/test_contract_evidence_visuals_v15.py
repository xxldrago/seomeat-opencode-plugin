from __future__ import annotations

from contextlib import redirect_stdout
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from openpyxl import Workbook


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = Path(__file__).resolve().parents[3]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from super_uk_content.cli import main  # noqa: E402
from super_uk_content.evidence import (  # noqa: E402
    ALLOWED_CLAIM_STATUSES,
    verify_evidence_pack,
)
from super_uk_content.semantic_design import (  # noqa: E402
    build_resolved_semantic_fitness_review,
    build_semantic_fitness_candidate,
    build_semantic_query_projection,
    validate_normalized_intake,
    validate_semantic_fitness_model_review,
    validate_semantic_fitness_review,
)
from super_uk_content import seo_tz  # noqa: E402
from super_uk_content.utils import sha256_file, stable_hash  # noqa: E402
from super_uk_content.visuals import validate_visual_manifest  # noqa: E402


class ContractV2HydrationTests(unittest.TestCase):
    @staticmethod
    def _general_report(path: Path) -> None:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Данные"
        sheet.append(["A", "H", "Тем. фразы"])
        sheet.append([
            "видимость бренда +1",
            "Мониторинг видимости бренда +1",
            "мониторинг упоминаний +1",
        ])
        workbook.save(path)

    def _hydrated_bundle(self, root: Path) -> tuple[Path, dict]:
        workbook_path = root / "general-report.xlsx"
        manifest_path = root / "contract.json"
        self._general_report(workbook_path)
        seo_tz.write_seomeat_tz_bundle([workbook_path], manifest_path)
        return manifest_path, seo_tz.load_seomeat_tz_bundle(manifest_path)

    def test_incomplete_hydrated_item_fails_before_projection(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            _, hydrated = self._hydrated_bundle(Path(temporary))
            item_id = hydrated["full_input_inventory"][0]["item_id"]
            hydrated["full_input_inventory"][0] = {"item_id": item_id}

            validation = validate_normalized_intake(hydrated)
            self.assertEqual("fail", validation["status"])
            self.assertTrue(any(
                "hydrated.full_input_inventory[0]:missing:item_type" in blocker
                for blocker in validation["blockers"]
            ), validation["blockers"])
            with self.assertRaisesRegex(
                ValueError, "semantic_query_projection_blocked"
            ):
                build_semantic_query_projection(
                    hydrated,
                    {"family": "article", "topic": "видимость бренда"},
                )

    def test_all_hydrated_arrays_are_closed_and_bound(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            _, pristine = self._hydrated_bundle(Path(temporary))
            mutations = []

            bad_row = copy.deepcopy(pristine)
            bad_row["source_row_inventory"][0] = {
                "source_row_id": bad_row["source_row_inventory"][0]["source_row_id"]
            }
            mutations.append((bad_row, "source_row_inventory[0]:missing:atom_ids"))

            bad_item = copy.deepcopy(pristine)
            bad_item["full_input_inventory"][0]["surprise"] = True
            mutations.append((bad_item, "full_input_inventory[0]:unexpected:surprise"))

            bad_disposition = copy.deepcopy(pristine)
            bad_disposition["term_disposition_seed"][0] = {
                "item_id": bad_disposition["term_disposition_seed"][0]["item_id"]
            }
            mutations.append((
                bad_disposition,
                "term_disposition_seed[0]:missing:final_status",
            ))

            for mutated, expected in mutations:
                with self.subTest(expected=expected):
                    validation = validate_normalized_intake(mutated)
                    self.assertEqual("fail", validation["status"])
                    self.assertTrue(any(
                        expected in blocker for blocker in validation["blockers"]
                    ), validation["blockers"])

    def test_import_parses_each_workbook_once_and_post_write_verifies_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workbook_path = root / "general-report.xlsx"
            manifest_path = root / "contract.json"
            self._general_report(workbook_path)

            with mock.patch.object(
                seo_tz, "_read_workbook", wraps=seo_tz._read_workbook
            ) as read_workbook, mock.patch.object(
                seo_tz, "verify_tz_bundle", wraps=seo_tz.verify_tz_bundle
            ) as verify_bundle:
                seo_tz.write_seomeat_tz_bundle(
                    [workbook_path], manifest_path
                )

            self.assertEqual(1, read_workbook.call_count)
            verify_bundle.assert_called_once()
            self.assertEqual(manifest_path.resolve(), verify_bundle.call_args.args[0].resolve())
            self.assertEqual(1, len(verify_bundle.call_args.args))

    def test_import_receipt_declares_post_write_single_snapshot_verification(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workbook_path = root / "general-report.xlsx"
            manifest_path = root / "contract.json"
            self._general_report(workbook_path)
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                main([
                    "import-tz",
                    "--xlsx", str(workbook_path),
                    "--output", str(manifest_path),
                ])
            receipt = json.loads(stdout.getvalue())
            self.assertEqual("pass", receipt["post_write_verification"])
            self.assertIs(True, receipt["source_snapshot_reused"])


class EvidenceContractTests(unittest.TestCase):
    def test_unknown_status_is_rejected_even_for_nonmaterial_claim(self) -> None:
        result = verify_evidence_pack({
            "sources": [],
            "claims": [{
                "id": "claim-1",
                "text": "Редакционная рекомендация",
                "material": False,
                "source_ids": [],
                "status": "editorial_recommendation",
            }],
        })
        self.assertEqual("fail", result["status"])
        self.assertIn(
            "claim_status_invalid:claim-1:editorial_recommendation",
            result["blockers"],
        )

    def test_editorial_guidance_is_a_separate_nonclaim_record(self) -> None:
        result = verify_evidence_pack({
            "sources": [],
            "claims": [],
            "editorial_guidance": [{
                "record_type": "editorial_guidance",
                "id": "guidance-1",
                "text": "Начать материал с понятного читателю контекста.",
                "applies_to": "introduction",
            }],
        })
        self.assertEqual("pass", result["status"])
        self.assertEqual(0, result["claim_count"])
        self.assertEqual(1, result["editorial_guidance_count"])
        self.assertEqual(0, result["verified_claim_count"])

    def test_schema_and_runtime_expose_the_same_claim_statuses(self) -> None:
        schema = json.loads((
            SKILL_ROOT
            / "references" / "system" / "schemas" / "evidence-pack.schema.json"
        ).read_text(encoding="utf-8"))
        schema_statuses = set(
            schema["properties"]["claims"]["items"]["properties"]["status"]["enum"]
        )
        self.assertEqual(set(ALLOWED_CLAIM_STATUSES), schema_statuses)
        guidance_schema = schema["properties"]["editorial_guidance"]["items"]
        self.assertEqual(
            "editorial_guidance",
            guidance_schema["properties"]["record_type"]["const"],
        )
        self.assertFalse(guidance_schema["additionalProperties"])


class VisualReportBindingTests(unittest.TestCase):
    def test_report_contains_actual_asset_identity_and_changes_with_svg(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            asset = root / "visual.svg"
            asset.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 40">'
                '<text x="5" y="20" font-size="14">One</text></svg>',
                encoding="utf-8",
            )
            manifest = {"assets": [{
                "id": "visual-1",
                "path": "visual.svg",
                "format": "svg",
                "sha256": sha256_file(asset),
                "alt_text": "Тестовая схема",
                "content_anchor": "intro",
            }]}
            first = validate_visual_manifest(manifest, root)
            self.assertEqual("pass", first["status"])
            self.assertEqual(sha256_file(asset), first["assets"][0]["sha256"])
            self.assertEqual(asset.stat().st_size, first["assets"][0]["size"])
            self.assertEqual("svg", first["assets"][0]["format"])
            self.assertEqual(
                [0.0, 0.0, 100.0, 40.0],
                first["assets"][0]["measured_constraints"]["viewbox"],
            )
            self.assertEqual(
                14.0,
                first["assets"][0]["measured_constraints"]["minimum_font_size_px"],
            )
            self.assertEqual(
                "pass",
                first["assets"][0]["mobile_readability"]["deterministic_status"],
            )

            asset.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 40">'
                '<text x="5" y="20" font-size="14">Two</text></svg>',
                encoding="utf-8",
            )
            manifest["assets"][0]["sha256"] = sha256_file(asset)
            second = validate_visual_manifest(manifest, root)
            self.assertEqual("pass", second["status"])
            self.assertNotEqual(first["assets"][0]["sha256"], second["assets"][0]["sha256"])
            self.assertNotEqual(first["report_sha256"], second["report_sha256"])


class SemanticFitnessSpecificityTests(unittest.TestCase):
    @staticmethod
    def _intake(texts: list[str]) -> dict:
        item_ids = [f"tz-{index:024x}" for index in range(1, len(texts) + 1)]
        intake = {
            "schema_version": 1,
            "artifact_type": "normalized_semantic_intake",
            "source_row_inventory": [{
                "classification": "data",
                "atom_ids": item_ids,
            }],
            "full_input_inventory": [
                {
                    "item_id": item_id,
                    "item_type": "recommended_phrase",
                    "text": text,
                    "source_sheet": "Данные",
                    "source_row": index + 2,
                    "source_column": "A",
                    "source_line": 1,
                    "source_order": index + 1,
                }
                for index, (item_id, text) in enumerate(zip(item_ids, texts))
            ],
            "term_disposition_seed": [
                {"item_id": item_id} for item_id in item_ids
            ],
            "reconciliation": {
                "non_header_source_rows": 1,
                "raw_atoms": len(item_ids),
                "normalized_items": len(item_ids),
                "disposition_rows": len(item_ids),
                "unaccounted_rows": [],
            },
            "inventory_is_truncated": False,
            "blockers": [],
        }
        intake["contract_sha256"] = stable_hash(intake)
        return intake

    @staticmethod
    def _context() -> dict:
        return {
            "family": "article",
            "operation": "create",
            "topic": "Мониторинг бренда",
            "primary_intent": "Объяснить мониторинг",
            "reader_job": "Понять подход",
        }

    def _review(self, intake: dict, concept: str, note: str) -> dict:
        candidate = build_semantic_fitness_candidate(
            intake, "producer-1", self._context()
        )
        projection = candidate["model_review_projection"]
        primary = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_review",
            "model_review_projection_sha256": projection["projection_sha256"],
            "reviewer_run_id": "producer-1",
            "reviewer_identity": "semantic-step-owner",
            "independent": False,
            "items": [{
                "item_id": row["item_id"],
                "text": row["text"],
                "item_type": row["item_type"],
                "verdict": "KEEP",
                "reason_codes": ["topic_relevant"],
                "semantic_concept": concept,
                "reviewer_note": note,
            } for row in projection["items"]],
            "summary": {
                "total": len(projection["items"]),
                "KEEP": len(projection["items"]),
                "REVIEW": 0,
                "REJECT": 0,
            },
        }
        primary["model_review_sha256"] = stable_hash(primary)
        return candidate, primary

    def test_review_note_wording_is_non_gating_for_distinct_ideas(self) -> None:
        intake = self._intake(["мониторинг бренда", "поиск упоминаний"])
        candidate, primary = self._review(
            intake,
            "Релевантная идея",
            "Соответствует теме материала.",
        )
        validation = validate_semantic_fitness_model_review(candidate, primary)
        self.assertEqual("pass", validation["status"])
        self.assertEqual([], validation["blockers"])

    def test_equivalent_source_duplicates_may_share_rationale(self) -> None:
        intake = self._intake(["мониторинг бренда", "бренда мониторинг"])
        candidate, primary = self._review(
            intake,
            "Мониторинг бренда",
            "Обе строки про мониторинг бренда выражают одну идею.",
        )
        validation = validate_semantic_fitness_review(
            intake,
            "producer-1",
            build_resolved_semantic_fitness_review(candidate, primary),
            self._context(),
        )
        self.assertEqual("pass", validation["status"], validation["blockers"])


if __name__ == "__main__":
    unittest.main()

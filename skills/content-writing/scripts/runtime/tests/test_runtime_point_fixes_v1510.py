from __future__ import annotations

from contextlib import redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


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

from openpyxl import Workbook

import super_uk_content.cli as cli
from super_uk_content.cli import _bound_semantic_fitness_context, main as cli_main
from super_uk_content.routing import build_route_plan
from super_uk_content.semantic_design import (
    build_semantic_query_projection,
    validate_semantic_stage_projection,
)
from super_uk_content.seo_tz import (
    NORMALIZED_CONTRACT_V2,
    detect_seomeat_format,
    write_seomeat_tz_bundle,
)
from super_uk_content.utils import stable_hash, write_json
from test_semantic_handoff_v2 import _item


def _seal_intake(inventory: list[dict]) -> dict:
    rows = [
        {
            "sheet": "Semantic",
            "row": index + 1,
            "classification": "data",
            "raw_values": [item["text"]],
            "atom_ids": [item["item_id"]],
            "atom_count": 1,
        }
        for index, item in enumerate(inventory)
    ]
    payload = {
        "schema_version": 1,
        "artifact_type": "normalized_semantic_intake",
        "source_row_inventory": rows,
        "full_input_inventory": inventory,
        "term_disposition_seed": [
            {"item_id": row["item_id"]} for row in inventory
        ],
        "inventory_is_truncated": False,
        "reconciliation": {
            "non_header_source_rows": len(rows),
            "raw_atoms": len(inventory),
            "normalized_items": len(inventory),
            "disposition_rows": len(inventory),
            "unaccounted_rows": [],
        },
        "blockers": [],
    }
    payload["contract_sha256"] = stable_hash(payload)
    return payload


class CliPointFixesV1510Tests(unittest.TestCase):
    def test_cli_reconfigures_cp1251_stream_to_utf8(self) -> None:
        stdout_bytes = BytesIO()
        stderr_bytes = BytesIO()
        stdout = TextIOWrapper(stdout_bytes, encoding="cp1251", write_through=True)
        stderr = TextIOWrapper(stderr_bytes, encoding="cp1251", write_through=True)
        try:
            with mock.patch.object(cli.sys, "stdout", stdout), mock.patch.object(
                cli.sys, "stderr", stderr
            ):
                cli._configure_utf8_stdio()
                cli._emit({"transition": "черновик → финал"})
                stdout.flush()
            rendered = stdout_bytes.getvalue().decode("utf-8")
            self.assertIn("черновик → финал", rendered)
        finally:
            stdout.detach()
            stderr.detach()

    def test_project_status_is_compact_unless_verbose_is_explicit(self) -> None:
        marker = "TRAINING-PAYLOAD-" + ("x" * 20000)
        pack = {
            "project": {
                "project_id": "demo",
                "name": "Demo",
                "status": "ready",
                "brief_revision": 3,
                "primary_language": "ru",
            },
            "business": {"status": "ready"},
            "onboarding": {
                "status": "complete",
                "production_readiness": "ready",
                "blocking_unknown_ids": [],
                "pending_question_groups": [],
            },
            "storage": {"cross_chat_ready": True},
            "manifest": {"pack_sha256": "a" * 64, "files": [{"path": "x"}]},
            "manifest_verification": {
                "status": "pass",
                "manifest_sha256": "b" * 64,
                "blockers": [],
            },
            "style_profiles": {"default": {"training": marker}},
        }
        with mock.patch.object(cli, "load_project_pack", return_value=pack):
            stdout = StringIO()
            with redirect_stdout(stdout):
                cli_main(["project-status", "--root", "unused"])
            compact = stdout.getvalue()
            self.assertLess(len(compact), 2500)
            self.assertNotIn(marker, compact)
            self.assertEqual("project_status", json.loads(compact)["artifact_type"])

            with tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "project-status.json"
                stdout = StringIO()
                with redirect_stdout(stdout):
                    cli_main([
                        "project-status",
                        "--root",
                        "unused",
                        "--verbose",
                        "--output",
                        str(output),
                    ])
                self.assertEqual("", stdout.getvalue())
                self.assertIn(marker, output.read_text(encoding="utf-8"))

    def test_semantic_fitness_missing_context_attempt_is_actionable(self) -> None:
        for context_step in (
            "apply-business-context",
            "apply-standalone-context",
        ):
            with self.subTest(context_step=context_step), tempfile.TemporaryDirectory() as directory:
                run_root = Path(directory) / "material"
                run_root.mkdir()
                write_json(run_root / "request.yaml", {
                    "family": "article",
                    "operation": "create",
                    "topic": "Тема",
                })
                write_json(run_root / "route-card.yaml", {
                    "steps": [{"id": context_step, "status": "pending"}],
                })
                task_context = run_root / "task-context.json"
                write_json(task_context, {"topic": "Тема"})
                with self.assertRaises(ValueError) as raised:
                    _bound_semantic_fitness_context(
                        str(task_context),
                        str(run_root),
                    )
                message = str(raised.exception)
                self.assertIn(
                    "semantic_fitness_material_context_attempt_missing",
                    message,
                )
                self.assertIn(f"expected_step={context_step}", message)
                self.assertIn("next_command=python -m super_uk_content resume", message)

    def test_unrelated_context_blocker_does_not_get_false_attempt_advice(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_root = Path(directory) / "material"
            run_root.mkdir()
            task_context = run_root / "task-context.json"
            write_json(task_context, {"topic": "Тема"})
            with self.assertRaises(ValueError) as raised:
                _bound_semantic_fitness_context(str(task_context), str(run_root))
            message = str(raised.exception)
            self.assertIn("semantic_fitness_task_context_request_missing", message)
            self.assertNotIn("record_a_passed_attempt", message)
            self.assertNotIn("expected_step=", message)


class SourceTzContractV1510Tests(unittest.TestCase):
    def _contract(self, root: Path) -> Path:
        source = root / "recommended-phrases-report-demo.xlsx"
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Рекомендованные фразы"
        sheet.append(["Фраза", "final_score"])
        sheet.append(["мониторинг бренда", 90])
        workbook.save(source)
        manifest_path = root / "seo-tz-contract.json"
        write_seomeat_tz_bundle([source], manifest_path)
        return manifest_path

    def _request(self, source_tz: Path, tz_format: str) -> dict:
        return {
            "family": "article",
            "operation": "create",
            "topic": "Мониторинг бренда",
            "context_scope": "standalone",
            "source_tz": str(source_tz),
            "tz_format": tz_format,
        }

    def test_verified_contract_v2_routes_without_excel_parser(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            manifest_path = self._contract(Path(directory))
            detection = detect_seomeat_format(manifest_path)
            self.assertEqual(NORMALIZED_CONTRACT_V2, detection["format"])
            self.assertEqual(["Рекомендованные фразы"], detection["sheet_names"])
            plan = build_route_plan(
                self._request(
                    manifest_path,
                    "recommended_phrases_semantic_only",
                )
            )
            self.assertEqual("normalized_contract_v2", plan["resolved_tz_input_kind"])
            self.assertEqual([], plan["resolved_tz_parser_steps"])
            steps = {row["id"]: row for row in plan["steps"]}
            self.assertEqual(
                "verify_normalized_contract_v2",
                steps["detect-seo-tz-format"]["execution_policy"],
            )
            self.assertEqual(
                "reuse_verified_contract_v2",
                steps["normalize-seo-tz-contract"]["execution_policy"],
            )

    def test_invalid_contract_json_never_reaches_openpyxl(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            invalid = Path(directory) / "seo-tz-contract.json"
            write_json(invalid, {"schema_version": 2, "artifact_type": "wrong"})
            with mock.patch(
                "super_uk_content.seo_tz._read_workbook"
            ) as workbook_reader:
                with self.assertRaisesRegex(
                    ValueError,
                    "source_tz_contract_v2_invalid|source_tz_json_must_be_normalized_contract_v2",
                ):
                    build_route_plan(
                        self._request(invalid, "normalized_contract_v2")
                    )
            workbook_reader.assert_not_called()

    def test_declared_format_must_match_contract_sources(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            manifest_path = self._contract(Path(directory))
            with self.assertRaisesRegex(ValueError, "does not match"):
                build_route_plan(
                    self._request(manifest_path, "general_report_compact")
                )


class CompactQueryProjectionV1510Tests(unittest.TestCase):
    def test_query_projection_rows_match_canonical_json_schema_shape(self) -> None:
        first_lemma_id = "tz-000000000000000000000101"
        second_lemma_id = "tz-000000000000000000000102"
        inventory = [
            _item(
                "tz-000000000000000000000100",
                "recommended_phrase",
                "тематическая фраза",
                1,
                importance=80.0,
                semantic_concept="тема",
            ),
            _item(
                first_lemma_id,
                "zonal_lemma",
                "Общая лемма",
                2,
                importance=90.0,
            ),
            _item(
                second_lemma_id,
                "zonal_lemma",
                " общая   лемма ",
                3,
                importance=95.0,
            ),
            _item(
                "tz-000000000000000000000103",
                "zone_directive",
                "Общая лемма",
                4,
                zone="H",
                parent_item_id=first_lemma_id,
                raw_delta=5.0,
            ),
            _item(
                "tz-000000000000000000000104",
                "zone_directive",
                "Общая лемма",
                5,
                zone="TXT",
                parent_item_id=second_lemma_id,
                raw_delta=-3.0,
            ),
        ]
        intake = _seal_intake(inventory)
        projection = build_semantic_query_projection(intake, {"topic": "Тема"})
        schema_path = (
            SKILL_ROOT
            / "references"
            / "system"
            / "schemas"
            / "semantic-query-projection.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))

        self.assertLessEqual(set(schema["required"]), set(projection))
        self.assertLessEqual(set(projection), set(schema["properties"]))
        query_item_schema = schema["$defs"]["querySemanticItem"]
        self.assertEqual(
            {"$ref": "#/$defs/querySemanticItem"},
            schema["properties"]["semantic_items"]["items"],
        )
        required_item_fields = set(query_item_schema["required"])
        allowed_item_fields = set(query_item_schema["properties"])
        allowed_item_types = set(
            query_item_schema["properties"]["item_type"]["enum"]
        )
        for row in projection["semantic_items"]:
            self.assertLessEqual(required_item_fields, set(row), row)
            self.assertLessEqual(set(row), allowed_item_fields, row)
            self.assertIn(row["item_type"], allowed_item_types)

        lemma = next(
            row for row in projection["semantic_items"]
            if row["item_type"] == "zonal_lemma"
        )
        self.assertEqual(2, lemma["aggregated_lemma_count"])
        self.assertEqual({"H", "TXT"}, {
            target["zone"] for target in lemma["zone_targets"]
        })
        zonal_rule = query_item_schema["allOf"][0]["then"]
        self.assertLessEqual(set(zonal_rule["required"]), set(lemma))
        self.assertGreater(
            lemma["importance"],
            zonal_rule["properties"]["importance"]["exclusiveMinimum"],
        )
        zone_target_schema = schema["$defs"]["zoneTarget"]
        required_target_fields = set(zone_target_schema["required"])
        allowed_target_fields = set(zone_target_schema["properties"])
        for target in lemma["zone_targets"]:
            self.assertLessEqual(required_target_fields, set(target), target)
            self.assertLessEqual(set(target), allowed_target_fields, target)

        for field, definition_name in (
            ("context_items", "contextItem"),
            ("blocking_dispositions", "autoDisposition"),
            ("summarized_dispositions", "summarizedDisposition"),
        ):
            definition = schema["$defs"][definition_name]
            required_fields = set(definition["required"])
            allowed_fields = set(definition["properties"])
            for row in projection[field]:
                self.assertLessEqual(required_fields, set(row), row)
                self.assertLessEqual(set(row), allowed_fields, row)
        for field, definition_name in (
            ("task_intent", "taskIntent"),
            ("projection_policy", "projectionPolicy"),
            ("reconciliation", "reconciliation"),
        ):
            row = projection[field]
            definition = schema["$defs"][definition_name]
            self.assertLessEqual(set(definition.get("required", [])), set(row), row)
            self.assertLessEqual(set(row), set(definition["properties"]), row)

        try:
            import jsonschema
        except ModuleNotFoundError:
            jsonschema = None
        if jsonschema is not None:
            jsonschema.Draft202012Validator(schema).validate(projection)

    def test_realistic_zonal_inventory_stays_under_256_kib(self) -> None:
        inventory: list[dict] = []
        order = 1
        for index in range(300):
            inventory.append(_item(
                f"tz-{order:024x}",
                "recommended_phrase",
                f"тематическая фраза {index}",
                order,
                importance=80.0,
            ))
            order += 1
        lemma_ids: list[str] = []
        for index in range(600):
            lemma_id = f"tz-{order:024x}"
            lemma_ids.append(lemma_id)
            inventory.append(_item(
                lemma_id,
                "zonal_lemma",
                f"лемма {index}",
                order,
                importance=80.0 if index < 266 else 40.0,
            ))
            order += 1
        directive_index = 0
        for lemma_index, lemma_id in enumerate(lemma_ids):
            for zone in ("H", "TXT"):
                inventory.append(_item(
                    f"tz-{order:024x}",
                    "zone_directive",
                    f"лемма {lemma_index}",
                    order,
                    zone=zone,
                    parent_item_id=lemma_id,
                    raw_delta=1.0,
                ))
                order += 1
                directive_index += 1
        for lemma_index in range(306):
            inventory.append(_item(
                f"tz-{order:024x}",
                "zone_directive",
                f"лемма {lemma_index}",
                order,
                zone="A",
                parent_item_id=lemma_ids[lemma_index],
                raw_delta=1.0,
            ))
            order += 1
            directive_index += 1
        self.assertEqual(1506, directive_index)

        intake = _seal_intake(inventory)
        projection = build_semantic_query_projection(
            intake,
            {"topic": "Мониторинг бренда", "family": "article"},
        )
        validation = validate_semantic_stage_projection(
            projection,
            expected_artifact_type="semantic_query_projection",
            source_intake=intake,
        )
        self.assertEqual("pass", validation["status"], validation["blockers"])
        self.assertEqual(2, projection["schema_version"])
        self.assertEqual(566, len(projection["semantic_items"]))
        self.assertFalse(any(
            row["item_type"] == "zone_directive"
            for row in projection["semantic_items"]
        ))
        selected_lemmas = [
            row for row in projection["semantic_items"]
            if row["item_type"] == "zonal_lemma"
        ]
        self.assertTrue(selected_lemmas)
        self.assertTrue(all(row["importance"] > 40 for row in selected_lemmas))
        self.assertTrue(all(row["zone_targets"] for row in selected_lemmas))
        rendered = json.dumps(
            projection,
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8")
        self.assertLess(len(rendered), 256 * 1024)
        self.assertEqual(
            len(inventory),
            projection["reconciliation"]["reconciled_item_count"],
        )

    def test_query_validator_rebuilds_policy_rows_and_summary_hashes(self) -> None:
        inventory = [
            _item("tz-000000000000000000000001", "recommended_phrase", "фраза", 1),
            _item(
                "tz-000000000000000000000002",
                "zonal_lemma",
                "лемма",
                2,
                importance=90.0,
            ),
            _item(
                "tz-000000000000000000000003",
                "zone_directive",
                "лемма",
                3,
                zone="TXT",
                parent_item_id="tz-000000000000000000000002",
                raw_delta=2.0,
            ),
        ]
        intake = _seal_intake(inventory)
        projection = build_semantic_query_projection(intake, {"topic": "Тема"})
        mutations = []
        missing_policy = json.loads(json.dumps(projection))
        missing_policy.pop("projection_policy")
        mutations.append(missing_policy)
        wrong_type = json.loads(json.dumps(projection))
        wrong_type["semantic_items"][0]["item_type"] = "zone_directive"
        mutations.append(wrong_type)
        fake_summary = json.loads(json.dumps(projection))
        fake_summary["summarized_dispositions"][0]["item_ids_sha256"] = "0" * 64
        mutations.append(fake_summary)
        for mutated in mutations:
            mutated["projection_sha256"] = stable_hash({
                key: value for key, value in mutated.items()
                if key != "projection_sha256"
            })
            result = validate_semantic_stage_projection(
                mutated,
                expected_artifact_type="semantic_query_projection",
                source_intake=intake,
            )
            self.assertEqual("fail", result["status"], mutated)
            self.assertIn(
                "semantic_query_projection_deterministic_rebuild_mismatch",
                result["blockers"],
            )

    def test_duplicate_lemmas_merge_all_signed_zone_targets(self) -> None:
        first_id = "tz-000000000000000000000010"
        second_id = "tz-000000000000000000000011"
        inventory = [
            _item(first_id, "zonal_lemma", "Общая лемма", 1, importance=90.0),
            _item(second_id, "zonal_lemma", " общая   лемма ", 2, importance=95.0),
            _item(
                "tz-000000000000000000000012",
                "zone_directive",
                "Общая лемма",
                3,
                zone="H",
                parent_item_id=first_id,
                raw_delta=5.0,
            ),
            _item(
                "tz-000000000000000000000013",
                "zone_directive",
                "Общая лемма",
                4,
                zone="TXT",
                parent_item_id=second_id,
                raw_delta=-3.0,
            ),
            _item(
                "tz-000000000000000000000014",
                "zone_directive",
                "Общая лемма",
                5,
                zone="TXT",
                parent_item_id=second_id,
                raw_delta=2.0,
            ),
        ]
        intake = _seal_intake(inventory)
        projection = build_semantic_query_projection(intake, {"topic": "Тема"})
        lemmas = [
            row for row in projection["semantic_items"]
            if row["item_type"] == "zonal_lemma"
        ]
        self.assertEqual(1, len(lemmas))
        self.assertEqual(95.0, lemmas[0]["importance"])
        self.assertEqual(2, lemmas[0]["aggregated_lemma_count"])
        targets = {row["zone"]: row for row in lemmas[0]["zone_targets"]}
        self.assertEqual(5.0, targets["H"]["positive_delta"])
        self.assertEqual(2.0, targets["TXT"]["positive_delta"])
        self.assertEqual(-3.0, targets["TXT"]["negative_delta"])
        self.assertEqual("pass", validate_semantic_stage_projection(
            projection,
            expected_artifact_type="semantic_query_projection",
            source_intake=intake,
        )["status"])


if __name__ == "__main__":
    unittest.main()

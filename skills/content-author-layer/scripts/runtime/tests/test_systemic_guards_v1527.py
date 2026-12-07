from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch


RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from super_uk_content.html_delivery import build_html_delivery  # noqa: E402
from super_uk_content.project_pack import create_run_pack  # noqa: E402
from super_uk_content.routing import build_route_plan  # noqa: E402
from super_uk_content.run_pack import (  # noqa: E402
    _adopt_post_failure_writer_repair,
    _normalize_task_business_contract_candidate,
    _term_lock_transition_for_candidate,
    finalize_current_step,
    prepare_writer_step,
    restore_canonical_run_route,
)
from super_uk_content.seo_tz import _general_item_v2  # noqa: E402
from super_uk_content.utils import (  # noqa: E402
    read_data,
    runtime_cli_entrypoint,
    sha256_file,
    stable_hash,
    write_json,
    write_yaml,
)
from super_uk_content.workflow_runtime import (  # noqa: E402
    build_content_block_manifest,
    build_incremental_recheck_plan,
    build_update_editable_seed,
    build_term_lock_manifest,
    evaluate_prose_shape,
    evaluate_update_preservation,
    host_telemetry_report,
    record_host_telemetry,
    validate_term_lock_transition,
)


def _article(prefix: str = "") -> str:
    return "\n\n".join([
        "# Практическое руководство",
        f"{prefix}Введение объясняет исходную задачу и границы материала.",
        "## Первый этап",
        "Команда сохраняет действующую схему и проверяет исходные данные.",
        "## Второй этап",
        "Специалист добавляет новый блок без замены уже принятого объяснения.",
        "## Проверка",
        "Редактор сверяет факты, термины и последовательность действий.",
        "## Ограничения",
        "Метод не обещает результат и не подменяет измерения предположениями.",
        "## Итог",
        "Финальный раздел остаётся последним смысловым якорем страницы.",
    ]) + "\n"


class SystemicGuardsV1527Test(unittest.TestCase):
    def test_route_recovery_restores_only_status_trusted_canonical_plan(self) -> None:
        request = {
            "family": "article",
            "operation": "create",
            "mode": "simple",
            "context_scope": "standalone",
            "content_shape": "short",
            "topic": "Проверка маршрута",
            "language": "ru",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            route = build_route_plan(request, project_root=root)
            run_root = Path(
                create_run_pack(root, "route-recovery", request, route)["run_root"]
            )
            damaged = read_data(run_root / "route-card.yaml")
            damaged["delivery_target"] = "release_ready"
            write_yaml(run_root / "route-card.yaml", damaged)

            receipt = restore_canonical_run_route(run_root)
            restored = read_data(run_root / "route-card.yaml")

        self.assertEqual("pass", receipt["status"])
        self.assertEqual(route, restored)
        self.assertTrue(receipt["trusted_status_hash_matched"])

    def test_unchanged_term_lock_uses_hash_identity_without_rescan(self) -> None:
        text = "# CRM\n\nКомпания работает в системах CRM.\n"
        manifest = build_term_lock_manifest(text, [{
            "item_id": "term-1",
            "item_type": "recommended_phrase",
            "text": "системах crm",
            "planned_action": "implement_or_improve",
        }])

        transition = validate_term_lock_transition(manifest, text)

        self.assertEqual("pass", transition["status"])
        self.assertTrue(transition["identity_check_performed"])
        self.assertFalse(transition["full_deterministic_rescan_performed"])
        self.assertEqual("none", transition["model_review_scope"])
        self.assertNotIn(
            "redundancy_pairs", transition["incremental_recheck"]
        )
        self.assertEqual(
            0, transition["incremental_recheck"]["redundancy_pair_count"]
        )

    def test_term_lock_scan_is_reused_for_same_manifest_and_candidate(self) -> None:
        text = "# CRM\n\nКомпания работает в системах CRM.\n"
        manifest = build_term_lock_manifest(text, [{
            "item_id": "term-1",
            "item_type": "recommended_phrase",
            "text": "системах crm",
            "planned_action": "implement_or_improve",
        }])
        changed = text.replace("Компания", "Наша компания")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first_path = root / "checks" / "semantic-term-lock" / "writer-1.json"
            second_path = root / "checks" / "semantic-term-lock" / "edit-1.json"
            first = _term_lock_transition_for_candidate(
                root, manifest, changed, first_path
            )
            with patch(
                "super_uk_content.run_pack.validate_term_lock_transition",
                side_effect=AssertionError("duplicate morphology scan"),
            ):
                second = _term_lock_transition_for_candidate(
                    root, manifest, changed, second_path
                )

        self.assertFalse(first["deterministic_rescan_reused"])
        self.assertTrue(second["deterministic_rescan_reused"])
        self.assertEqual(first["candidate_content_sha256"], second[
            "candidate_content_sha256"
        ])

    def test_writer_prepare_adopts_repair_made_after_failed_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "runs" / "material"
            candidate = Path(directory) / "candidate.md"
            candidate.write_text("Исправленный текст", encoding="utf-8")
            preparation = {
                "candidate_sha256_before": sha256_file(candidate),
            }
            attempt = {
                "candidate_sha256": "a" * 64,
                "attempt_sha256": "b" * 64,
                "decision": {"status": "repair_required"},
            }
            with patch(
                "super_uk_content.run_pack.load_attempts",
                return_value=[attempt],
            ):
                adopted, changed = _adopt_post_failure_writer_repair(
                    root, candidate, preparation
                )

        self.assertTrue(changed)
        self.assertTrue(adopted["registered_post_failure_repair"])
        self.assertEqual("a" * 64, adopted["candidate_sha256_before"])

    def test_runtime_cli_resolves_staged_claude_layout(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plugin = Path(directory) / "plugin"
            anchor = plugin / "core" / "runtime" / "super_uk_content" / "module.py"
            cli = plugin / "scripts" / "super_uk_content_cli.py"
            anchor.parent.mkdir(parents=True)
            cli.parent.mkdir(parents=True)
            anchor.write_text("", encoding="utf-8")
            cli.write_text("", encoding="utf-8")

            resolved = runtime_cli_entrypoint(anchor)

        self.assertEqual(cli.resolve(), resolved)

    def test_html_snapshot_becomes_editable_markdown_seed(self) -> None:
        source = (
            "<main><h1>Главная</h1><p>Первый принятый абзац страницы.</p>"
            "<h2>Услуги</h2><ul><li>Аудит продукта</li>"
            "<li>Внедрение решений</li></ul></main>"
        )

        seed = build_update_editable_seed(source)

        self.assertIn("# Главная", seed)
        self.assertIn("## Услуги", seed)
        self.assertIn("- Аудит продукта", seed)
        self.assertNotIn("<main>", seed)

    def test_update_seed_collapses_exact_responsive_duplicates(self) -> None:
        source = (
            "<main><h1>Главная</h1><h2>Услуги</h2>"
            "<p>Исходный полезный блок страницы.</p>"
            "<div class='mobile'><h2>Услуги</h2>"
            "<p>Исходный полезный блок страницы.</p></div></main>"
        )

        seed = build_update_editable_seed(source)
        report = evaluate_update_preservation(source, seed)

        self.assertEqual(1, seed.count("## Услуги"))
        self.assertEqual(1, seed.count("Исходный полезный блок страницы."))
        self.assertEqual("pass", report["status"], report["blockers"])
        self.assertEqual(
            2,
            report["metrics"]["baseline_exact_duplicate_block_count"],
        )

    def test_update_seed_excludes_only_pre_h1_navigation_lists(self) -> None:
        source = (
            "<nav><ul><li>Услуги</li><li>Контакты</li></ul></nav>"
            "<p>Важная строка перед заголовком.</p><h1>Главная</h1>"
            "<p>Основной абзац.</p><ul><li>Полезный пункт</li></ul>"
        )

        seed = build_update_editable_seed(source)

        self.assertNotIn("- Услуги", seed)
        self.assertNotIn("- Контакты", seed)
        self.assertIn("Важная строка перед заголовком.", seed)
        self.assertIn("- Полезный пункт", seed)

    def test_update_preservation_allows_local_edits_and_additions(self) -> None:
        baseline = _article()
        candidate = _article("Короткое уточнение. ").replace(
            "## Проверка",
            "## Новый полезный блок\n\nНовый материал дополняет страницу.\n\n## Проверка",
        )

        report = evaluate_update_preservation(baseline, candidate)

        self.assertEqual("pass", report["status"], report["blockers"])
        self.assertGreaterEqual(
            report["metrics"]["preserved_character_ratio"],
            0.58,
        )

    def test_update_preservation_rejects_rewrite_and_footer_append(self) -> None:
        baseline = _article()
        rewrite = (
            "# Новый текст\n\nОдин полностью новый абзац заменяет всю страницу. "
            "Он не сохраняет исходные разделы и их последовательность.\n"
        )
        appended = baseline + "\n\n".join(
            f"Новая хвостовая вставка номер {index} с отдельным объяснением."
            for index in range(1, 10)
        )

        rewrite_report = evaluate_update_preservation(baseline, rewrite)
        appended_report = evaluate_update_preservation(baseline, appended)

        self.assertEqual("fail", rewrite_report["status"])
        self.assertIn(
            "update_preserved_block_ratio_below_minimum",
            rewrite_report["blockers"],
        )
        self.assertIn(
            "update_tail_anchor_displaced_by_appended_repair",
            appended_report["blockers"],
        )

    def test_prose_shape_rejects_egregious_single_paragraph(self) -> None:
        text = " ".join(
            "Это длинное предложение сохраняет один и тот же формат изложения."
            for _ in range(30)
        )

        report = evaluate_prose_shape(text)

        self.assertEqual("fail", report["status"])
        self.assertIn("prose_shape_long_single_paragraph", report["blockers"])

    def test_html_keeps_spaced_numbered_items_in_one_list(self) -> None:
        markdown = (
            "# Рейтинг\n\n"
            "1. Первый сервис\n\n"
            "2. Второй сервис\n\n"
            "### 1. Отдельный раздел рейтинга\n\n"
            "Текст раздела.\n"
        )

        result = build_html_delivery(
            markdown,
            language="ru",
            page_function="comparison_rating",
        )

        self.assertEqual("pass", result["validation"]["status"])
        self.assertEqual(1, result["html"].count("<ol>"))
        self.assertIn("<h3>1. Отдельный раздел рейтинга</h3>", result["html"])

    def test_general_report_symbol_delta_keeps_semantic_zone(self) -> None:
        items: list[dict] = []
        row = {
            "sheet_name": "General report",
            "row_number": 2,
            "source_id": "source-1",
            "source_row_id": "row-1",
            "atom_ids": [],
        }

        item = _general_item_v2(
            items,
            row,
            source_sha="a" * 64,
            column_id="P",
            line_number=1,
            raw=250.0,
            item_type="symbol_delta",
            source_order=1,
            blockers=[],
            semantic_zone="TXT",
        )

        self.assertEqual("TXT", item["text"])
        self.assertEqual("TXT", item["attributes"]["zone"])
        self.assertEqual("characters", item["attributes"]["metric"])

    def test_local_h2_insertion_keeps_incremental_model_scope(self) -> None:
        before = (
            "# Страница\n\n## Один\n\nПервый блок.\n\n"
            "## Два\n\nВторой блок.\n\n## Три\n\nТретий блок.\n"
        )
        after = before.replace(
            "## Три",
            "## Новый блок\n\nЛокальное дополнение.\n\n## Три",
        )

        result = build_incremental_recheck_plan(
            build_content_block_manifest(before),
            build_content_block_manifest(after),
            before_text=before,
            after_text=after,
        )

        self.assertEqual("local", result["structure_change_scope"])
        self.assertEqual("changed_blocks_only", result["model_review_scope"])
        self.assertEqual(1, len(result["added_block_ids"]))

    def test_generic_finalizer_rejects_runtime_owned_parser_step(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_yaml(root / "status.yaml", {
                "current_step": "parse-seomeat-general-report",
            })
            write_yaml(root / "route-card.yaml", {
                "resolved_tz_parser_steps": ["parse-seomeat-general-report"],
            })
            with self.assertRaisesRegex(
                PermissionError,
                "step_finalize_runtime_owned_step_use_advance_until_model",
            ):
                finalize_current_step(root, root / "wrong.json")

    def test_business_contract_hashes_are_runtime_owned(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            context = {
                "schema_version": 1,
                "artifact_type": "business_generation_context",
                "included_fields": ["company"],
                "values": {"company": {"name": "ZROK"}},
            }
            context["context_sha256"] = stable_hash(context)
            write_json(root / "inputs" / "business-context.json", context)
            write_json(root / "inputs" / "project-pack-binding.json", {
                "business_generation_context_ref": "inputs/business-context.json",
            })
            candidate = root / "candidate.json"
            write_json(candidate, {
                "schema_version": 1,
                "artifact_type": "task_business_contract",
                "source_fields": ["company"],
                "facts": {"company": {"name": "ZROK"}},
            })

            managed = _normalize_task_business_contract_candidate(root, candidate)
            result = read_data(managed)

        self.assertEqual(context["context_sha256"], result[
            "business_generation_context_sha256"
        ])
        claimed = result.pop("contract_sha256")
        self.assertEqual(claimed, stable_hash(result))

    def test_update_writer_is_seeded_before_model_edit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            root = workspace / "runs" / "update"
            source = root / "inputs" / "current.html"
            write_yaml(root / "status.yaml", {"current_step": "write-content"})
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text(
                "<h1>Страница</h1><p>Исходный абзац остается.</p>"
                "<h2>Раздел</h2><p>Принятый факт сохраняется.</p>",
                encoding="utf-8",
            )
            candidate = workspace / "optimized.md"
            with patch(
                "super_uk_content.run_pack._writer_required_inputs",
                return_value=(
                    {"current_content_snapshot": str(source)},
                    {"current_content_snapshot": "a" * 64},
                ),
            ), patch(
                "super_uk_content.run_pack._issue_automatic_execution_identity",
                return_value={"execution_id": "producer-1", "token": "token-1"},
            ), patch(
                "super_uk_content.run_pack._explicit_word_count_constraints",
                return_value=None,
            ):
                result = prepare_writer_step(root, candidate)

            seeded = candidate.read_text(encoding="utf-8")

        self.assertTrue(result["update_editable_seeded"])
        self.assertIn("# Страница", seeded)
        self.assertIn("Исходный абзац остается.", seeded)

    def test_host_telemetry_report_keeps_every_step(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_yaml(root / "status.yaml", {"material_id": "telemetry"})
            started = datetime.now(timezone.utc)
            for index, step_id in enumerate(("write-content", "final-quality-check")):
                record_host_telemetry(root, {
                    "event_type": "model_call",
                    "step_id": step_id,
                    "call_id": f"call-{index}",
                    "started_at": (started + timedelta(seconds=index)).isoformat(),
                    "finished_at": (
                        started + timedelta(seconds=index + 1)
                    ).isoformat(),
                    "tokens": {"input": 10, "cache_read": 2, "output": 3},
                })

            report = host_telemetry_report(root)

        self.assertEqual(
            ["write-content", "final-quality-check"],
            [row["step_id"] for row in report["steps"]],
        )


if __name__ == "__main__":
    unittest.main()

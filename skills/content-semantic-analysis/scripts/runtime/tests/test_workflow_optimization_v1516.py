from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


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

from super_uk_content.routing import build_route_plan  # noqa: E402
from super_uk_content.project_pack import create_run_pack  # noqa: E402
from super_uk_content.paths import system_root  # noqa: E402
from super_uk_content.run_pack import (  # noqa: E402
    _complete_automatic_change_impact_step,
    _captured_content_payload,
    _build_writer_semantic_projection,
    _deterministic_supplied_tz_query_draft,
    _promote_accepted_content_term_lock,
    _repair_stale_automatic_terminal_report,
    _validate_semantic_term_lock_candidate,
    _validate_writer_punctuation_repair,
    _writer_required_inputs,
    bootstrap_standalone_run,
    direct_step_action,
    finalize_semantic_strategy_step,
    next_action,
    prepare_semantic_strategy_review,
    submit_semantic_strategy_review,
    verify_run_integrity,
)
from super_uk_content.cli import _observe_runtime_command  # noqa: E402
from super_uk_content.reports import build_text_handoff  # noqa: E402
from super_uk_content.semantic_redundancy import (  # noqa: E402
    prepare_redundancy_task,
)
from super_uk_content.semantic_design import (  # noqa: E402
    _semantic_architecture_draft_aspects,
)
from super_uk_content.utils import (  # noqa: E402
    read_data,
    sha256_bytes,
    sha256_file,
    stable_hash,
    write_json,
    write_yaml,
)
from super_uk_content.workflow_runtime import (  # noqa: E402
    build_content_block_manifest,
    build_incremental_recheck_plan,
    build_term_lock_manifest,
    host_telemetry_report,
    promote_term_lock_manifest,
    record_host_telemetry,
    validate_term_lock_manifest,
    validate_term_lock_transition,
)
from test_semantic_handoff_v2 import KEEP_ID  # noqa: E402
from test_semantic_managed_finalizers_v1515 import (  # noqa: E402
    _managed_strategy_run,
)


class WorkflowOptimizationV1516Test(unittest.TestCase):
    def test_codex_skill_layout_resolves_system_without_environment(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                (SKILL_ROOT / "references" / "system").resolve(),
                system_root(),
            )

    def test_change_impact_is_runtime_owned_and_preserves_existing_page(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            capture = root / "capture.json"
            full_text = " ".join(["Полный абзац исходной страницы."] * 60)
            encoded = full_text.encode("utf-8")
            write_json(capture, {
                "artifact_type": "immutable_source_snapshot",
                "source_url": "https://example.test/page",
                "capture_complete": True,
                "current_content_text": full_text,
                "source_content_bytes": len(encoded),
                "source_content_sha256": sha256_bytes(encoded),
            })
            write_yaml(root / "request.yaml", {
                "topic": "Дооптимизировать страницу по приложенному ТЗ",
            })
            write_yaml(root / "route-card.yaml", {
                "optimization_mode": "optimize_existing",
                "steps": [
                    {"id": "capture-current-content", "status": "pending"},
                    {"id": "change-impact-analysis", "status": "pending"},
                    {"id": "normalize-seo-tz-contract", "status": "pending"},
                    {"id": "write-content", "status": "pending"},
                    {"id": "verify-semantic-output", "status": "pending"},
                ],
            })
            with patch(
                "super_uk_content.run_pack._latest_passed_candidate_info",
                return_value=({
                    "candidate_ref": "steps/capture/artifact.json",
                    "candidate_sha256": "a" * 64,
                }, capture),
            ), patch(
                "super_uk_content.run_pack._complete_automatic_file_step",
                return_value={"decision": {"status": "passed"}},
            ):
                result = _complete_automatic_change_impact_step(root)

            self.assertEqual("passed", result["decision"]["status"])
            impact = read_data(root / "work" / "change-impact-analysis.json")
            self.assertEqual(
                [
                    "normalize-seo-tz-contract",
                    "write-content",
                    "verify-semantic-output",
                ],
                impact["affected_steps"],
            )
            preservation = impact["preservation_contract"]
            self.assertTrue(
                preservation["edit_existing_content_instead_of_replacing_it"]
            )
            self.assertTrue(
                preservation["signed_recommendations_are_baseline_deltas"]
            )
            self.assertEqual(
                "changed_blocks_only",
                preservation["model_recheck_scope_after_local_edits"],
            )

    def test_architecture_deduplicates_model_id_lists(self) -> None:
        aspects = _semantic_architecture_draft_aspects({
            "aspects": [{
                "aspect_id": "a1",
                "name": "Выбор школы",
                "reader_job": "Сравнить варианты",
                "main_claim": "Критерии помогают выбрать школу",
                "new_information": "Практический набор критериев",
                "research_question": "Какие критерии важны?",
                "query_ids": ["q-1", "q-1"],
                "source_item_ids": ["i-1", "i-1", "i-2"],
            }],
        })

        self.assertEqual(["q-1"], aspects[0]["query_ids"])
        self.assertEqual(["i-1", "i-2"], aspects[0]["source_item_ids"])

    def test_project_bootstrap_stops_at_model_owned_business_context(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_yaml(root / "status.yaml", {
                "resolved_context_scope": "project",
                "current_step": "apply-business-context",
                "status": "planned",
            })
            expected = {"action": "execute_step", "next_step": "apply-business-context"}
            with patch(
                "super_uk_content.run_pack.next_action",
                return_value=expected,
            ):
                result = bootstrap_standalone_run(root)

            self.assertEqual("not_applicable", result["status"])
            self.assertEqual([], result["completed_steps"])
            self.assertEqual(expected, result["next_action"])
            self.assertFalse(
                (root / "work" / "runtime-task-business-contract.json").exists()
            )

    def test_external_json_capture_requires_complete_full_content(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            candidate = root / "capture.json"
            write_json(candidate, {
                "artifact_type": "immutable_source_snapshot",
                "source_url": "https://example.test/page",
                "content_text": "Краткое описание страницы.",
                "capture_limitation": "Download timed out; summary only.",
            })
            with self.assertRaisesRegex(
                ValueError,
                "completeness_attestation_required",
            ):
                _captured_content_payload(candidate)

            full_text = " ".join(
                ["Полный текст опубликованной страницы с исходными абзацами."]
                * 30
            )
            encoded = full_text.encode("utf-8")
            write_json(candidate, {
                "artifact_type": "immutable_source_snapshot",
                "source_url": "https://example.test/page",
                "capture_complete": True,
                "current_content_text": full_text,
                "source_content_bytes": len(encoded),
                "source_content_sha256": sha256_bytes(encoded),
            })
            text, suffix = _captured_content_payload(candidate)
            self.assertEqual(full_text, text)
            self.assertEqual(".txt", suffix)

            summary = " ".join(["Снимок зафиксирован и страница содержит разделы."] * 40)
            encoded_summary = summary.encode("utf-8")
            write_json(candidate, {
                "artifact_type": "immutable_source_snapshot",
                "source_url": "https://example.test/page",
                "capture_complete": True,
                "current_content_text": summary,
                "source_content_bytes": len(encoded_summary),
                "source_content_sha256": sha256_bytes(encoded_summary),
            })
            with self.assertRaisesRegex(ValueError, "summary_instead_of_source"):
                _captured_content_payload(candidate)

    def test_mechanical_punctuation_removal_is_not_a_valid_repair(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            previous = root / "steps" / "write-content" / "candidate-1.md"
            candidate = root / "candidate.md"
            previous.parent.mkdir(parents=True)
            previous.write_text(
                "Зато можно построить систему: установить доступ, проверить "
                "источники и связать визиты с действиями.",
                encoding="utf-8",
            )
            candidate.write_text(
                "Зато можно построить систему. установить доступ, проверить "
                "источники и связать визиты с действиями.",
                encoding="utf-8",
            )
            repair = {
                "previous_candidate": str(previous),
                "previous_candidate_sha256": sha256_file(previous),
                "previous_restricted_construction_count": 5,
            }
            language_profile = {
                "language": "ru",
                "punctuation_usage": {
                    "mode": "strict",
                    "selection_status": "default_recommended",
                },
            }
            with patch(
                "super_uk_content.run_pack._resolved_content_policies",
                return_value=(language_profile, {}, []),
            ):
                with self.assertRaisesRegex(
                    ValueError,
                    "writer_punctuation_repair_not_syntactic",
                ):
                    _validate_writer_punctuation_repair(root, candidate, repair)

    def test_supplied_tz_is_closed_and_optimization_is_inferred(self) -> None:
        request = {
            "family": "article",
            "operation": "create",
            "topic": "Аудит опубликованной статьи",
            "context_scope": "standalone",
            "source_tz": "user-seomeat-tz.txt",
            "tz_format": "recommended-phrases-report",
            "current_content": "published.md",
            "target_url": "https://example.test/published",
        }

        plan = build_route_plan(request)
        steps = {row["id"]: row for row in plan["steps"]}

        self.assertEqual("update", plan["operation"])
        self.assertEqual("optimize_existing", plan["optimization_mode"])
        self.assertTrue(
            plan["operation_resolution"][
                "inferred_from_complete_optimization_signal"
            ]
        )
        policy = plan["supplied_seo_tz_policy"]
        self.assertEqual("authoritative_closed", policy["seo_scope"])
        self.assertFalse(policy["semantic_expansion_allowed"])
        self.assertFalse(policy["keyword_demand_revalidation_allowed"])
        self.assertEqual("not_applicable", steps["generate-seo-task"]["status"])
        self.assertEqual("not_applicable", steps["validate-keyword-demand"]["status"])
        self.assertEqual(
            "runtime_bound_tz_context_queries_no_semantic_expansion",
            steps["build-semantic-query-set"]["execution_policy"],
        )
        self.assertEqual(
            "runtime_finalize_from_accepted_architecture",
            steps["design-semantic-strategy"]["execution_policy"],
        )
        self.assertEqual(
            "not_applicable",
            steps["research-semantic-competitors"]["status"],
        )
        self.assertIn("edit-content", steps)
        self.assertEqual("full", plan["route_profile"])

    def test_unknown_request_fields_fail_before_route_creation(self) -> None:
        with self.assertRaisesRegex(
            ValueError,
            "material_request_unknown_fields:.*material_type->use family.*"
            "project_pack->use context_scope plus the approved project root.*"
            "tz_path->use source_tz",
        ):
            build_route_plan({
                "family": "article",
                "operation": "create",
                "topic": "Проверка строгого запроса",
                "material_type": "article",
                "project_pack": "project-pack",
                "tz_path": "task-report.xlsx",
            })

    def test_blocked_step_can_rebuild_stale_automatic_terminal_reports(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_step = "verify-semantic-output"
            write_yaml(root / "route-card.yaml", {
                "steps": [
                    {"id": source_step, "status": "pending"},
                    {"id": "build-material-report", "status": "pending"},
                    {"id": "reflect-on-run", "status": "pending"},
                ],
            })
            attempt = {
                "step_id": source_step,
                "execution_number": 3,
                "decision": {
                    "status": "blocked",
                    "execution_count": 3,
                    "may_retry": False,
                    "blocker_codes": ["semantic_repair_budget_exhausted"],
                },
                "automatic_followups": [
                    "build-material-report",
                    "reflect-on-run",
                ],
                "terminal_reason": f"step_blocked:{source_step}",
            }
            attempt["attempt_sha256"] = stable_hash(attempt)
            write_yaml(
                root / "steps" / source_step / "attempt-3.yaml",
                attempt,
            )
            for automatic_step in ("build-material-report", "reflect-on-run"):
                write_yaml(root / "steps" / automatic_step / "status.yaml", {
                    "status": "passed",
                    "execution_count": 1,
                    "may_retry": False,
                    "blocker_codes": [],
                    "automatic_terminal_followup": True,
                    "terminal_reason": f"step_blocked:{source_step}",
                    "terminal_source_step": source_step,
                    "terminal_source_attempt_sha256": attempt["attempt_sha256"],
                })

            rebuilt = {"status": "rebuilt"}
            with patch(
                "super_uk_content.run_pack._rebuild_automatic_terminal_followups",
                return_value=rebuilt,
            ) as rebuild:
                result = _repair_stale_automatic_terminal_report(root, {
                    "blockers": [
                        "automatic_terminal_report_content_mismatch",
                        "automatic_terminal_report_integrity_invalid",
                    ],
                })

            self.assertEqual(rebuilt, result)
            rebuild.assert_called_once_with(root, attempt)

    def test_source_tz_is_not_a_compact_route_signal(self) -> None:
        standard = build_route_plan({
            "family": "article",
            "operation": "create",
            "topic": "Полная статья с готовым ТЗ",
            "context_scope": "standalone",
            "source_tz": "task-report.xlsx",
            "tz_format": "task-report",
        })
        simple = build_route_plan({
            "family": "article",
            "operation": "create",
            "topic": "Короткий ответ с готовым ТЗ",
            "context_scope": "standalone",
            "source_tz": "task-report.xlsx",
            "tz_format": "task-report",
            "mode": "simple",
        })

        self.assertEqual("full", standard["route_profile"])
        self.assertIn("edit-content", {
            row["id"] for row in standard["steps"] if row["status"] == "pending"
        })
        self.assertEqual("compact", simple["route_profile"])
        self.assertNotIn("edit-content", {
            row["id"] for row in simple["steps"] if row["status"] == "pending"
        })

    def test_custom_route_is_preserved_and_required_gates_are_enforced(self) -> None:
        steps = [
            "classify-and-route",
            "apply-standalone-context",
            "build-content-blueprint",
            "write-content",
            "final-quality-check",
            "build-material-report",
        ]
        request = {
            "family": "article",
            "operation": "create",
            "topic": "Авторский маршрут",
            "context_scope": "standalone",
            "short_format": True,
            "custom_route": {"route_id": "author-flow", "steps": steps},
        }

        plan = build_route_plan(request)

        self.assertEqual("custom", plan["route_kind"])
        self.assertEqual(steps, [row["id"] for row in plan["steps"]])
        self.assertEqual("full", plan["route_profile"])
        invalid = {
            **request,
            "custom_route": {
                "route_id": "broken-flow",
                "steps": steps[:-1],
            },
        }
        with self.assertRaisesRegex(ValueError, "required final gates"):
            build_route_plan(invalid)

    def test_three_seomeat_formats_resolve_to_closed_fast_profiles(self) -> None:
        cases = {
            "task-report": "task_report_authoritative",
            "general-report": "general_report_authoritative",
            "recommended-phrases-report": "recommended_phrases_authoritative",
        }
        for tz_format, expected_profile in cases.items():
            with self.subTest(tz_format=tz_format):
                plan = build_route_plan({
                    "family": "article",
                    "operation": "create",
                    "topic": "Проверка формата",
                    "context_scope": "standalone",
                    "source_tz": f"unresolved-{tz_format}.source",
                    "tz_format": tz_format,
                })
                fast = plan["seomeat_tz_fast_route"]
                self.assertTrue(fast["active"])
                self.assertEqual([expected_profile], fast["profiles"])
                self.assertIn("keyword_demand_revalidation", fast["skipped_work"])
                self.assertIn("content_structure", fast["retained_competitor_work"])

    def test_inferred_update_is_persisted_as_a_valid_run(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tz = root / "recommended-phrases-report.xlsx"
            content = root / "published.md"
            tz.write_text("поиск коммерческих страниц", encoding="utf-8")
            content.write_text(
                "Коммерческие страницы удобно находить через поиск.",
                encoding="utf-8",
            )
            request = {
                "family": "article",
                "operation": "create",
                "topic": "Дооптимизация",
                "context_scope": "standalone",
                "source_tz": str(tz),
                "tz_format": "recommended-phrases-report",
                "current_content": str(content),
                "target_url": "https://example.test/published",
            }
            with patch(
                "super_uk_content.routing._parser_stages",
                return_value=["parse-seomeat-recommended-phrases-report"],
            ):
                plan = build_route_plan(request, project_root=root)
                created = create_run_pack(
                    root,
                    "optimization-run",
                    request,
                    plan,
                )
                integrity = verify_run_integrity(Path(created["run_root"]))
            run_root = Path(created["run_root"])

            self.assertEqual("create", read_data(run_root / "request.yaml")["operation"])
            self.assertEqual("update", read_data(run_root / "route-card.yaml")["operation"])
            self.assertEqual(
                "optimize_existing",
                read_data(run_root / "status.yaml")["optimization_mode"],
            )
            source_fields = {
                row["field"]
                for row in read_data(
                    run_root / "inputs" / "source-input-manifest.json"
                )["entries"]
            }
            self.assertIn("current_content", source_fields)
            self.assertEqual("pass", integrity["status"], integrity["blockers"])

    def test_direct_step_does_not_advance_or_complete_route(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_yaml(root / "route-card.yaml", {
                "steps": [{"id": "write-content", "status": "pending"}],
                "supplied_seo_tz_policy": {"active": False},
            })
            write_yaml(root / "status.yaml", {
                "status": "in_progress",
                "current_step": "write-content",
            })
            before = read_data(root / "status.yaml")

            result = direct_step_action(root, "build-content-blueprint")

            self.assertFalse(result["in_active_route"])
            self.assertFalse(result["eligible"])
            self.assertEqual("preview_only", result["completion_scope"])
            self.assertEqual("preview_only", result["execution_mode"])
            self.assertFalse(result["route_status_mutated"])
            self.assertFalse(result["may_claim_material_complete"])
            self.assertEqual(before, read_data(root / "status.yaml"))

            architecture = direct_step_action(
                root,
                "analyze-semantic-architecture",
            )
            command = architecture["step_guide"]["recording"][
                "recommended_command"
            ]
            self.assertEqual(
                "semantic-architecture-run-prepare --run-root RUN_ROOT",
                command,
            )

            current = direct_step_action(root, "write-content")
            self.assertTrue(current["eligible"])
            self.assertEqual("current_route_step", current["execution_mode"])

    def test_all_twenty_h2_units_go_to_one_subagent_as_190_pairs(self) -> None:
        blocks = [
            {
                "block_id": f"b-{index:02d}",
                "heading": f"Раздел {index}",
                "reader_job": f"Задача {index}",
                "main_claim": f"Тезис {index}",
                "new_information": f"Факт {index}",
            }
            for index in range(1, 21)
        ]

        task = prepare_redundancy_task(
            phase="blueprint",
            producer_run_id="producer-1",
            raw_units={"blocks": blocks},
        )

        self.assertEqual(20, len(task["units"]))
        self.assertEqual(190, task["pair_inventory_count"])
        self.assertEqual(190, len(task["required_pairs"]))
        self.assertEqual("exhaustive", task["shortlist_policy"]["mode"])
        requirements = task["reviewer_requirements"]
        self.assertTrue(requirements["single_subagent_for_all_pairs"])
        self.assertTrue(requirements["pair_level_dispatch_forbidden"])
        self.assertTrue(requirements["units_embedded_once"])

    def test_term_locks_prevent_trading_an_old_term_for_a_new_one(self) -> None:
        requirements = [
            {
                "item_id": "old",
                "item_type": "recommended_phrase",
                "text": "поиск коммерческих страниц",
                "planned_action": "implement_or_improve",
            },
            {
                "item_id": "new",
                "item_type": "recommended_phrase",
                "text": "аудит контента",
                "planned_action": "implement_or_improve",
            },
        ]
        baseline = "Коммерческие страницы удобно находить через поиск."
        manifest = build_term_lock_manifest(baseline, requirements)

        self.assertEqual(["old"], [row["item_id"] for row in manifest["locks"]])
        changed = "Теперь здесь подробно описан аудит полезного контента."
        transition = validate_term_lock_transition(manifest, changed)

        self.assertEqual("fail", transition["status"])
        self.assertEqual(["old"], transition["lost_item_ids"])
        self.assertTrue(transition["full_deterministic_rescan_performed"])

    def test_editor_acceptance_expands_lock_and_next_edit_cannot_trade_terms(
        self,
    ) -> None:
        requirements = [
            {
                "item_id": "old",
                "item_type": "recommended_phrase",
                "text": "поиск коммерческих страниц",
                "planned_action": "implement_or_improve",
            },
            {
                "item_id": "new",
                "item_type": "recommended_phrase",
                "text": "аудит контента",
                "planned_action": "implement_or_improve",
            },
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_yaml(root / "request.yaml", {"language": "ru"})
            write_yaml(root / "route-card.yaml", {
                "steps": [
                    {"id": "write-content", "status": "pending"},
                    {"id": "edit-content", "status": "pending"},
                    {"id": "verify-semantic-output", "status": "pending"},
                ],
            })
            semantic_path = root / "semantic.json"
            write_json(semantic_path, {
                "artifact_type": "writer_ready_semantic_pack",
                "phrases": requirements,
                "zonal_lemmas": [],
                "coverage": [],
            })
            baseline = "Коммерческие страницы удобно находить через поиск."
            initial = build_term_lock_manifest(
                baseline,
                requirements,
                promoted_after_step_id="optimization-baseline",
            )
            lock_path = root / "inputs" / "semantic-term-lock.json"
            write_json(lock_path, initial)
            accepted = root / "accepted.md"
            accepted.write_text(
                baseline + " Здесь также выполнен аудит контента.",
                encoding="utf-8",
            )

            with patch(
                "super_uk_content.run_pack._latest_passed_candidate_info",
                return_value=({"decision": {"status": "passed"}}, semantic_path),
            ):
                receipt = _promote_accepted_content_term_lock(
                    root,
                    "edit-content",
                    accepted,
                )

            self.assertIsNotNone(receipt)
            promoted = validate_term_lock_manifest(read_data(lock_path))
            self.assertEqual(2, promoted["lock_revision"])
            self.assertEqual(
                initial["baseline_content_sha256"],
                promoted["origin_content_sha256"],
            )
            self.assertEqual(
                sha256_bytes(accepted.read_bytes()),
                promoted["baseline_content_sha256"],
            )
            self.assertEqual(
                ["new", "old"],
                sorted(row["item_id"] for row in promoted["locks"]),
            )
            self.assertEqual(["new"], receipt["added_item_ids"])

            traded = root / "traded.md"
            traded.write_text(
                "Теперь подробно описан только аудит контента.",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(
                ValueError,
                "edit-content_semantic_term_lock_violation:old",
            ):
                _validate_semantic_term_lock_candidate(
                    root,
                    "edit-content",
                    traded,
                    2,
                )
            failed = read_data(
                root
                / "checks"
                / "semantic-term-lock"
                / "edit-content-2.json"
            )
            self.assertEqual("fail", failed["status"])

    def test_writer_without_editor_waits_for_semantic_acceptance_to_promote_lock(self) -> None:
        requirement = {
            "item_id": "term-1",
            "item_type": "recommended_phrase",
            "text": "аудит контента",
            "planned_action": "implement_or_improve",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_yaml(root / "request.yaml", {"language": "ru"})
            write_yaml(root / "route-card.yaml", {
                "steps": [
                    {"id": "write-content", "status": "pending"},
                    {"id": "verify-semantic-output", "status": "pending"},
                ],
            })
            semantic_path = root / "semantic.json"
            write_json(semantic_path, {
                "artifact_type": "writer_ready_semantic_pack",
                "phrases": [requirement],
                "zonal_lemmas": [],
                "coverage": [],
            })
            candidate = root / "candidate.md"
            candidate.write_text("Выполнен аудит контента.", encoding="utf-8")
            with patch(
                "super_uk_content.run_pack._latest_passed_candidate_info",
                return_value=({"decision": {"status": "passed"}}, semantic_path),
            ):
                skipped = _promote_accepted_content_term_lock(
                    root,
                    "write-content",
                    candidate,
                )
                receipt = _promote_accepted_content_term_lock(
                    root,
                    "verify-semantic-output",
                    candidate,
                )
            self.assertIsNone(skipped)
            self.assertEqual(
                "verify-semantic-output", receipt["promoted_after_step_id"]
            )
            self.assertEqual(1, receipt["lock_count"])

            (root / "inputs" / "semantic-term-lock.json").unlink()
            write_yaml(root / "route-card.yaml", {
                "steps": [
                    {"id": "write-content", "status": "pending"},
                    {"id": "edit-content", "status": "pending"},
                ],
            })
            with patch(
                "super_uk_content.run_pack._latest_passed_candidate_info",
                return_value=({"decision": {"status": "passed"}}, semantic_path),
            ):
                skipped = _promote_accepted_content_term_lock(
                    root,
                    "write-content",
                    candidate,
                )
            self.assertIsNone(skipped)
            self.assertFalse(
                (root / "inputs" / "semantic-term-lock.json").exists()
            )

    def test_writer_inputs_bind_current_content_and_term_lock(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / "inputs"
            source = inputs / "source-files" / "published.md"
            source.parent.mkdir(parents=True)
            source.write_text(
                "Коммерческие страницы удобно находить через поиск.",
                encoding="utf-8",
            )
            write_yaml(root / "route-card.yaml", {
                "optimization_mode": "optimize_existing",
                "steps": [],
            })
            write_yaml(root / "request.yaml", {"language": "ru"})
            manifest = {
                "entries": [{
                    "field": "current_content",
                    "snapshot_status": "snapshotted",
                    "snapshot_ref": source.relative_to(root).as_posix(),
                }],
            }
            write_json(inputs / "source-input-manifest.json", manifest)
            artifacts = root / "artifacts"
            artifacts.mkdir()
            paths = {
                "content_blueprint": artifacts / "blueprint.json",
                "task_business_context": artifacts / "context.json",
                "research_evidence": artifacts / "research.json",
                "writer_policy_bundle": artifacts / "policy.json",
                "semantic_strategy": artifacts / "semantic.json",
            }
            for name, path in paths.items():
                payload = {"name": name}
                if name == "writer_policy_bundle":
                    payload["bundle_sha256"] = "b" * 64
                if name == "semantic_strategy":
                    payload.update({
                        "artifact_type": "writer_ready_semantic_pack",
                        "zonal_lemmas": [],
                        "phrases": [
                            {
                                "item_id": "old",
                                "item_type": "recommended_phrase",
                                "text": "поиск коммерческих страниц",
                                "planned_action": "implement_or_improve",
                            },
                            {
                                "item_id": "new",
                                "item_type": "recommended_phrase",
                                "text": "аудит контента",
                                "planned_action": "implement_or_improve",
                            },
                        ],
                        "coverage": [],
                    })
                write_json(path, payload)

            def latest(_root: Path, step_ids: tuple[str, ...]):
                mapping = {
                    ("build-content-blueprint",): "content_blueprint",
                    ("apply-business-context", "apply-standalone-context"):
                        "task_business_context",
                    ("research-evidence",): "research_evidence",
                    ("compile-writer-policy-bundle",): "writer_policy_bundle",
                    ("design-semantic-strategy",): "semantic_strategy",
                }
                name = mapping.get(step_ids)
                if name is None:
                    return None
                path = paths[name]
                return ({"candidate_sha256": stable_hash({"name": name})}, path)

            with patch(
                "super_uk_content.run_pack._latest_passed_candidate_info",
                side_effect=latest,
            ), patch(
                "super_uk_content.run_pack._semantic_strategy_runtime_binding",
                return_value=("s" * 64, set(), []),
            ), patch(
                "super_uk_content.run_pack.validate_writer_policy_bundle",
                return_value={"status": "pass", "blockers": []},
            ):
                input_paths, input_hashes = _writer_required_inputs(root)

            self.assertEqual(
                str(source.resolve()),
                input_paths["current_content_snapshot"],
            )
            self.assertIn("semantic_term_lock", input_paths)
            lock = read_data(input_paths["semantic_term_lock"])
            self.assertEqual(["old"], [row["item_id"] for row in lock["locks"]])
            self.assertEqual(lock["manifest_sha256"], input_hashes["semantic_term_lock"])
            projection = read_data(input_paths["semantic_strategy"])
            self.assertEqual(
                "writer_semantic_projection",
                projection["artifact_type"],
            )
            self.assertEqual("s" * 64, input_hashes["semantic_strategy_full"])

            accepted = (
                source.read_text(encoding="utf-8")
                + " Здесь также выполнен аудит контента."
            )
            rolling = promote_term_lock_manifest(
                accepted,
                read_data(paths["semantic_strategy"])["phrases"],
                lock,
                promoted_after_step_id="edit-content",
            )
            write_json(inputs / "semantic-term-lock.json", rolling)
            with patch(
                "super_uk_content.run_pack._latest_passed_candidate_info",
                side_effect=latest,
            ), patch(
                "super_uk_content.run_pack._semantic_strategy_runtime_binding",
                return_value=("s" * 64, set(), []),
            ), patch(
                "super_uk_content.run_pack.validate_writer_policy_bundle",
                return_value={"status": "pass", "blockers": []},
            ):
                rolling_paths, rolling_hashes = _writer_required_inputs(root)

            self.assertEqual(
                rolling["manifest_sha256"],
                rolling_hashes["semantic_term_lock"],
            )
            self.assertEqual(
                str(inputs / "semantic-term-lock.json"),
                rolling_paths["semantic_term_lock"],
            )

    def test_writer_semantic_projection_omits_full_exclusion_inventory(self) -> None:
        pack = {
            "task_context": {"topic": "Тест"},
            "phrases": [{
                "item_id": "keep-1",
                "text": "полезная фраза",
                "item_type": "recommended_phrase",
                "source": {"sheet": "Длинное имя", "row": 9},
                "target_blocks": ["h2-1"],
                "copywriting_scope": "required",
                "natural_use_rule": "Use this concept naturally.",
            }],
            "zonal_lemmas": [{
                "item_id": "lemma-1",
                "text": "пример",
                "item_type": "zonal_lemma",
                "source": {"sheet": "Длинное имя", "row": 10},
            }],
            "zone_directives": [{
                "item_id": "zone-1",
                "parent_item_id": "lemma-1",
                "text": "пример",
                "zone": "H",
                "delta": 2,
            }],
            "strategy_exclusions": [{
                "item_id": "reject-1",
                "text": "секретный мусор из полного реестра",
                "reason": "irrelevant",
            }],
            "reviewed_item_count": 3,
            "keep_item_count": 2,
            "rejected_item_count": 1,
            "queries": [{
                "query_id": "q-1",
                "text": "полезная фраза",
                "intent": "объяснить",
                "source_item_ids": ["keep-1", "lemma-1"],
            }],
            "aspects": [{
                "aspect_id": "a-1",
                "name": "Полезный раздел",
                "reader_job": "Понять тему",
                "main_claim": "Есть практическая польза",
                "source_item_ids": ["keep-1", "lemma-1"],
            }],
        }

        projection = _build_writer_semantic_projection(pack, "f" * 64)

        serialized = str(projection)
        self.assertNotIn("секретный мусор", serialized)
        self.assertNotIn("strategy_exclusions", projection)
        self.assertNotIn("source_item_ids", projection["queries"][0])
        self.assertNotIn("source_item_ids", projection["aspects"][0])
        self.assertEqual(2, projection["queries"][0]["source_item_count"])
        self.assertEqual(
            "natural-rule-01",
            projection["requirement_defaults"]["phrases"]["natural_use_rule_ref"],
        )
        self.assertEqual(
            "Use this concept naturally.",
            projection["natural_use_rules"][0]["instruction"],
        )
        self.assertEqual(
            [{
                "item_id": "zone-1",
                "text": "пример",
                "zone": "H",
                "delta": 2,
            }],
            projection["zonal_lemmas"][0]["zone_requirements"],
        )
        self.assertEqual(
            stable_hash(["reject-1"]),
            projection["source_inventory_summary"][
                "excluded_item_ids_sha256"
            ],
        )

    def test_local_edit_rechecks_one_block_and_its_pairs_only(self) -> None:
        before = (
            "# Материал\n\n## Один\n\nПервый факт.\n\n"
            "## Два\n\nВторой факт.\n\n## Три\n\nТретий факт.\n"
        )
        after = before.replace("Второй факт.", "Второй уточненный факт.")

        plan = build_incremental_recheck_plan(
            build_content_block_manifest(before),
            build_content_block_manifest(after),
            before_text=before,
            after_text=after,
        )

        self.assertEqual("changed_blocks_only", plan["model_review_scope"])
        self.assertEqual(["h2-002"], plan["semantic_review_block_ids"])
        self.assertEqual(2, len(plan["redundancy_pairs"]))
        self.assertTrue(plan["unchanged_hash_bound_reviews_reused"])
        self.assertTrue(plan["full_deterministic_semantic_rescan_required"])

    def test_host_telemetry_preserves_real_and_unavailable_usage(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_yaml(root / "status.yaml", {"status": "in_progress"})
            base = {
                "event_type": "model_call",
                "step_id": "write-content",
                "started_at": "2026-09-02T10:00:00+00:00",
                "finished_at": "2026-09-02T10:00:02+00:00",
            }
            record_host_telemetry(root, {**base, "call_id": "call-1"})
            record_host_telemetry(root, {
                **base,
                "call_id": "call-2",
                "event_type": "subagent",
                "tokens": {"input": 120, "cache_read": 40, "output": 30},
                "subagent_ids": ["reviewer-1"],
                "retry_number": 1,
                "retry_reason": "protocol_repair",
            })

            report = host_telemetry_report(root)

            self.assertEqual("observed", report["status"])
            self.assertEqual(2, report["summary"]["event_count"])
            self.assertEqual(120, report["summary"]["tokens"]["input"])
            self.assertEqual(1, report["summary"]["retry_count"])
            self.assertEqual([10, 15], report["performance_target"]["target_range_minutes"])
            writing = next(
                row
                for row in report["stages"]
                if row["stage_id"] == "writing_and_editing"
            )
            self.assertEqual(300, writing["budget_seconds"])
            self.assertFalse(writing["over_budget"])

    def test_supplied_tz_query_draft_is_bounded_and_keeps_exact_inventory(self) -> None:
        item_ids = [f"item-{index:03d}" for index in range(25)]
        projection = {
            "task_intent": {
                "topic": "Выбор онлайн-школы",
                "primary_intent": "Сравнить школы",
                "reader_job": "Выбрать подходящий вариант",
            },
            "semantic_items": [
                {
                    "item_id": item_id,
                    "text": f"фраза {index}",
                }
                for index, item_id in enumerate(item_ids)
            ],
        }

        draft = _deterministic_supplied_tz_query_draft(projection)

        self.assertLessEqual(len(draft["query_set"]), 8)
        self.assertFalse(draft["seo_inventory_expansion"])
        bound_ids = [
            item_id
            for row in draft["query_set"]
            for item_id in row["source_item_ids"]
        ]
        self.assertEqual(item_ids, bound_ids)
        self.assertEqual(len(item_ids), len(set(bound_ids)))

    def test_runtime_command_checkpoint_survives_and_records_unavailable_usage(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_yaml(root / "status.yaml", {
                "status": "in_progress",
                "current_step": "write-content",
            })

            with _observe_runtime_command(root, ["writer-prepare", "--run-root", str(root)]):
                pass

            checkpoint = read_data(
                root / "inputs" / "runtime-command-checkpoint.json"
            )
            self.assertIsNone(checkpoint["current"])
            self.assertEqual("completed", checkpoint["history"][-1]["status"])
            telemetry = host_telemetry_report(root)
            self.assertEqual(1, telemetry["summary"]["event_count"])
            self.assertIsNone(telemetry["summary"]["tokens"]["input"])

    def test_text_handoff_emits_full_accepted_text_and_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            candidate = root / "artifacts" / "accepted-content.md"
            candidate.parent.mkdir(parents=True)
            candidate.write_text("# Финальный текст\n\nПолный материал.", encoding="utf-8")
            evidence = root / "steps" / "final-quality-check" / "evidence.json"
            evidence.parent.mkdir(parents=True)
            write_json(evidence, {
                "accepted_content_ref": candidate.relative_to(root).as_posix(),
                "accepted_content_sha256": sha256_file(candidate),
            })
            write_yaml(
                evidence.parent / "attempt-1.yaml",
                {
                    "candidate_ref": candidate.relative_to(root).as_posix(),
                    "candidate_sha256": sha256_file(candidate),
                    "evidence_manifest_ref": evidence.relative_to(root).as_posix(),
                    "decision": {"status": "passed"},
                    "recorded_at": "2026-09-03T10:00:00+00:00",
                },
            )
            write_yaml(root / "status.yaml", {"status": "passed"})

            handoff = build_text_handoff(root)
            first_receipt = read_data(
                root / "reports" / "text-handoff-receipt.json"
            )
            repeated = build_text_handoff(root)
            second_receipt = read_data(
                root / "reports" / "text-handoff-receipt.json"
            )

            self.assertEqual("accepted_final", handoff["text_status"])
            self.assertEqual(candidate.read_text(encoding="utf-8"), handoff["content"])
            self.assertEqual(handoff, repeated)
            self.assertEqual(first_receipt, second_receipt)
            self.assertEqual(
                sha256_file(candidate), first_receipt["candidate_sha256"]
            )

    def test_text_handoff_prefers_hash_bound_accepted_html(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            html = root / "artifacts" / "delivery.html"
            html.parent.mkdir(parents=True)
            html.write_text("<main><h1>Готовая страница</h1></main>", encoding="utf-8")
            write_json(root / "reports" / "material-report.json", {
                "status": "pass",
                "finalize_receipt": {
                    "accepted_html": {
                        "html_ref": html.relative_to(root).as_posix(),
                        "html_sha256": sha256_file(html),
                    },
                },
            })
            write_yaml(root / "status.yaml", {"status": "passed"})

            handoff = build_text_handoff(root)

            self.assertEqual("accepted_final", handoff["text_status"])
            self.assertEqual(html.read_text(encoding="utf-8"), handoff["content"])
            self.assertEqual(html.relative_to(root).as_posix(), handoff["candidate_ref"])

    def test_strategy_distribution_is_validated_without_second_relevance_review(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root, candidate = _managed_strategy_run(workspace)
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                navigation = next_action(run_root)
            sequence = navigation["step_guide"]["recording"]["command_sequence"]
            self.assertEqual(3, len(sequence))
            self.assertTrue(sequence[0].startswith("semantic-writer-ready "))
            self.assertTrue(
                sequence[1].startswith("semantic-strategy-review-prepare ")
            )
            self.assertTrue(sequence[2].startswith("semantic-strategy-finalize "))
            self.assertFalse(
                navigation["step_guide"]["recording"]["fresh_subagent_required"]
            )
            prepared = prepare_semantic_strategy_review(run_root, candidate)
            self.assertEqual(
                "deterministic_distribution_validation",
                prepared["strategy_review_mode"],
            )
            self.assertNotIn("spawn_agent_call", prepared)
            submission = read_data(Path(prepared["review_submission"]))
            self.assertEqual("pass", submission["semantic_status"])
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ), patch(
                "super_uk_content.run_pack._writer_ready_semantic_pack_runtime_attestation",
                return_value={"status": "pass", "blockers": []},
            ), patch(
                "super_uk_content.run_pack.next_action",
                return_value={"action": "execute_step", "terminal": False},
            ):
                finalized = finalize_semantic_strategy_step(run_root, candidate)

            self.assertEqual("passed", finalized["attempt"]["decision"]["status"])
            self.assertFalse(finalized["semantic_fitness_reopened"])
            self.assertFalse(finalized["strategy_second_review_required"])
            self.assertFalse(
                finalized["attempt"]["checker"]["fresh_subagent_review_attested"]
            )
            self.assertEqual(
                "deterministic_distribution_validation",
                finalized["attempt"]["checker"]["strategy_review_mode"],
            )


if __name__ == "__main__":
    unittest.main()

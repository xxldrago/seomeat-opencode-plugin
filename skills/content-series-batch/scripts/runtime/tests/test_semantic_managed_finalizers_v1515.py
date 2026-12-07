from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


SKILL_ROOT = Path(__file__).resolve().parents[3]
TEST_ROOT = Path(__file__).resolve().parent
if str(TEST_ROOT) not in sys.path:
    sys.path.insert(0, str(TEST_ROOT))
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.execution_identity import empty_execution_identity_ledger
from super_uk_content.cli import _normalized_intake
from super_uk_content.run_pack import (
    _final_review_semantic_intake_dependency,
    _materialize_semantic_output_intake,
    _semantic_fitness_independent_result,
    _host_web_search_runtime_attestation,
    _latest_semantic_fitness_source,
    _managed_reviewer_task_name,
    _normalized_generated_seo_task_intake,
    _tz_completion_runtime_blockers,
    _unchanged_research_recheck,
    _unchanged_failed_semantic_strategy_repair,
    _writer_strategy_review_shape_blockers,
    _writer_ready_semantic_pack_runtime_attestation,
    advance_until_model,
    finalize_semantic_query_step,
    finalize_semantic_fitness_step,
    finalize_semantic_output_step,
    finalize_semantic_strategy_step,
    merge_semantic_fitness_review_chunks,
    merge_semantic_output_review_chunks,
    prepare_semantic_fitness_step,
    prepare_semantic_output_step,
    prepare_semantic_query_step,
    prepare_semantic_strategy_review,
    record_step_attempt,
    submit_semantic_strategy_review,
    verify_run_integrity,
)
from super_uk_content.seo_tz import (
    TASK_REPORT,
    load_seomeat_tz_bundle,
    migrate_v1_tz_contract,
)
from super_uk_content.semantic_design import (
    WRITER_STRATEGY_REVIEW_LEGACY_POLICY_V3,
    build_bound_semantic_query_set,
    build_semantic_architecture_projection,
    build_semantic_design_from_draft,
    build_semantic_fitness_candidate,
    build_semantic_fitness_model_review_from_draft,
    build_writer_ready_semantic_pack,
    build_writer_strategy_review_projection,
    build_writer_strategy_exclusions_from_review,
    normalize_writer_strategy_review_draft,
    semantic_fitness_model_projection,
    validate_bound_semantic_query_set,
    validate_semantic_design,
    validate_semantic_fitness_model_review,
    validate_normalized_intake,
    validate_writer_strategy_review,
    validate_writer_ready_semantic_pack,
    writer_pack_coverage_requirements,
)
from super_uk_content.utils import (
    read_data,
    sha256_file,
    stable_hash,
    write_json,
    write_yaml,
)
from test_semantic_handoff_v2 import KEEP_ID, _design, _intake


def _seal(payload: dict, field: str) -> dict:
    payload[field] = stable_hash(payload)
    return payload


def _contract_v2_bundle(root: Path) -> tuple[Path, dict]:
    legacy = _intake()
    legacy.update({
        "seomeat_format": TASK_REPORT,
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
    manifest = root / "normalized-intake.json"
    migrate_v1_tz_contract(legacy, manifest)
    return manifest, load_seomeat_tz_bundle(manifest, hydrate=True)


def _managed_fitness_run(workspace: Path, *, item_count: int = 1) -> Path:
    run_root = workspace / "runs" / "managed-fitness"
    source = (
        run_root
        / "steps"
        / "generate-seo-task"
        / "artifacts"
        / "candidate-1.json"
    )
    intake = {
        "schema_version": 1,
        "artifact_type": "normalized_semantic_intake",
        "full_input_inventory": [
            {
                "item_id": f"phrase-{index}",
                "text": (
                    "видимость сайта"
                    if index == 1
                    else f"метрика видимости {index}"
                ),
                "item_type": "recommended_phrase",
                "source_sheet": "phrases",
                "source_row": index + 1,
                "source_column": "A",
                "source_line": index,
                "source_order": index,
            }
            for index in range(1, item_count + 1)
        ],
    }
    _seal(intake, "contract_sha256")
    write_json(source, intake)
    source_attempt = {
        "schema_version": 1,
        "step_id": "generate-seo-task",
        "execution_number": 1,
        "producer_run_id": "source-producer",
        "candidate_ref": source.relative_to(run_root).as_posix(),
        "candidate_sha256": sha256_file(source),
        "decision": {
            "status": "passed",
            "execution_count": 1,
            "may_retry": False,
            "blocker_codes": [],
        },
    }
    source_attempt["attempt_sha256"] = stable_hash(source_attempt)
    write_yaml(
        run_root / "steps" / "generate-seo-task" / "attempt-1.yaml",
        source_attempt,
    )
    write_yaml(
        run_root / "steps" / "generate-seo-task" / "status.yaml",
        source_attempt["decision"],
    )
    write_json(
        run_root / "inputs" / "execution-identities.json",
        empty_execution_identity_ledger(run_root.name),
    )
    write_yaml(run_root / "request.yaml", {
        "family": "article",
        "operation": "create",
        "topic": "Видимость сайта",
        "primary_intent": "измерить AI-видимость",
        "reader_job": "разобраться в метриках",
        "content_shape": "short",
        "editorial_instructions": (
            "Исключить рейтинги генераторов и интерфейсный шум."
        ),
        "delivery_shape": "markdown",
        "language": "ru",
    })
    write_yaml(run_root / "route-card.yaml", {"steps": [
        {"id": "generate-seo-task", "status": "pending"},
        {"id": "review-semantic-fitness", "status": "pending"},
    ]})
    write_yaml(run_root / "status.yaml", {
        "status": "in_progress",
        "blocked_steps": [],
        "current_step": "review-semantic-fitness",
    })
    return run_root


def _managed_no_tz_query_run(workspace: Path) -> tuple[Path, Path, Path]:
    run_root = workspace / "runs" / "no-tz-query"
    write_yaml(run_root / "request.yaml", {
        "family": "article",
        "operation": "series",
        "topic": "AI-краулеры и AI-переходы",
        "content_shape": "three_connected_articles",
        "language": "ru",
        "editorial_instructions": "Развести три самостоятельных reader jobs.",
    })
    write_json(
        run_root / "inputs" / "execution-identities.json",
        empty_execution_identity_ledger(run_root.name),
    )
    write_yaml(run_root / "route-card.yaml", {"steps": [
        {"id": "build-semantic-query-set", "status": "pending"},
        {"id": "select-semantic-competitors", "status": "pending"},
        {"id": "research-semantic-competitors", "status": "pending"},
        {"id": "validate-keyword-demand", "status": "pending"},
        {"id": "generate-seo-task", "status": "pending"},
    ]})
    write_yaml(run_root / "status.yaml", {
        "material_id": "no-tz-query",
        "status": "in_progress",
        "blocked_steps": [],
        "current_step": "build-semantic-query-set",
    })
    declaration = workspace / "semantic-query-projection.json"
    write_json(declaration, {
        "schema_version": 2,
        "artifact_type": "semantic_query_projection",
        "material_id": "no-tz-query",
        "topic": "AI-краулеры и AI-переходы",
        "semantic_requirements": [],
        "source_item_count": 0,
        "source_item_ids_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "intake_status": "no_seo_tz_supplied",
    })
    draft = workspace / "query-draft.json"
    write_json(draft, {"queries": [
        {
            "query_id": "q1",
            "query": "чем AI-краулер отличается от AI-перехода",
            "intent": "различить сигналы",
        },
        {
            "query_id": "q2",
            "query": "CDN WAF доступ AI-краулера",
            "intent": "проверить доступность",
        },
    ]})
    return run_root, declaration, draft


def _write_passed_attempt(
    run_root: Path,
    step_id: str,
    candidate: Path,
) -> None:
    attempt = {
        "schema_version": 1,
        "step_id": step_id,
        "execution_number": 1,
        "producer_run_id": f"{step_id}-producer",
        "candidate_ref": candidate.relative_to(run_root).as_posix(),
        "candidate_sha256": sha256_file(candidate),
        "decision": {
            "status": "passed",
            "execution_count": 1,
            "may_retry": False,
            "blocker_codes": [],
        },
    }
    attempt["attempt_sha256"] = stable_hash(attempt)
    write_yaml(run_root / "steps" / step_id / "attempt-1.yaml", attempt)
    write_yaml(run_root / "steps" / step_id / "status.yaml", attempt["decision"])


def _managed_output_run(
    workspace: Path,
    *,
    content_text: str | None = None,
) -> tuple[Path, Path]:
    run_root = workspace / "runs" / "managed-output"
    intake = _intake()
    design = _design(intake)
    writer_pack = build_writer_ready_semantic_pack(intake, design)
    artifacts = {
        "generate-seo-task": (
            run_root / "steps" / "generate-seo-task" / "artifacts" / "candidate-1.json",
            intake,
        ),
        "analyze-semantic-architecture": (
            run_root
            / "steps"
            / "analyze-semantic-architecture"
            / "artifacts"
            / "candidate-1.json",
            design,
        ),
        "design-semantic-strategy": (
            run_root
            / "steps"
            / "design-semantic-strategy"
            / "artifacts"
            / "candidate-1.json",
            writer_pack,
        ),
    }
    for step_id, (path, payload) in artifacts.items():
        write_json(path, payload)
        _write_passed_attempt(run_root, step_id, path)
    content = workspace / "article.md"
    content.parent.mkdir(parents=True, exist_ok=True)
    content.write_text(
        content_text
        or (
            "# Мониторинг бренда\n\n"
            "Отслеживание бренда в ответах AI помогает измерять видимость бренда.\n"
        ),
        encoding="utf-8",
    )
    writer_snapshot = (
        run_root / "steps" / "write-content" / "artifacts" / "candidate-1.md"
    )
    writer_snapshot.parent.mkdir(parents=True, exist_ok=True)
    writer_snapshot.write_bytes(content.read_bytes())
    _write_passed_attempt(run_root, "write-content", writer_snapshot)
    write_json(
        run_root / "inputs" / "execution-identities.json",
        empty_execution_identity_ledger(run_root.name),
    )
    write_yaml(run_root / "request.yaml", {"family": "article", "operation": "create"})
    write_yaml(run_root / "route-card.yaml", {"steps": [
        {"id": "generate-seo-task", "status": "pending"},
        {"id": "normalize-seo-tz-contract", "status": "pending"},
        {"id": "analyze-semantic-architecture", "status": "pending"},
        {"id": "design-semantic-strategy", "status": "pending"},
        {"id": "write-content", "status": "pending"},
        {"id": "verify-semantic-output", "status": "pending"},
    ]})
    write_yaml(run_root / "status.yaml", {
        "status": "in_progress",
        "blocked_steps": [],
        "current_step": "verify-semantic-output",
    })
    return run_root, content


def _managed_strategy_run(workspace: Path) -> tuple[Path, Path]:
    run_root = workspace / "runs" / "managed-strategy"
    intake = _intake()
    design = _design(intake)
    source = (
        run_root
        / "steps"
        / "generate-seo-task"
        / "artifacts"
        / "candidate-1.json"
    )
    architecture = (
        run_root
        / "steps"
        / "analyze-semantic-architecture"
        / "artifacts"
        / "candidate-1.json"
    )
    write_json(source, intake)
    write_json(architecture, design)
    _write_passed_attempt(run_root, "generate-seo-task", source)
    _write_passed_attempt(run_root, "analyze-semantic-architecture", architecture)
    candidate = workspace / "writer-ready.json"
    write_json(candidate, build_writer_ready_semantic_pack(intake, design))
    write_json(
        run_root / "inputs" / "execution-identities.json",
        empty_execution_identity_ledger(run_root.name),
    )
    write_yaml(run_root / "request.yaml", {
        "family": "article",
        "operation": "create",
        "topic": "Видимость сайта",
        "editorial_instructions": (
            "Исключить рейтинги генераторов и интерфейсный шум."
        ),
    })
    write_yaml(run_root / "route-card.yaml", {"steps": [
        {"id": "generate-seo-task", "status": "pending"},
        {"id": "analyze-semantic-architecture", "status": "pending"},
        {"id": "design-semantic-strategy", "status": "pending"},
    ]})
    write_yaml(run_root / "status.yaml", {
        "status": "in_progress",
        "blocked_steps": [],
        "current_step": "design-semantic-strategy",
    })
    return run_root, candidate


class SemanticManagedFinalizersV1515Test(unittest.TestCase):
    def test_advance_until_model_completes_runtime_owned_normalization(self) -> None:
        deterministic = {
            "action": "execute_step",
            "terminal": False,
            "next_step": "normalize-seo-tz-contract",
            "verifier_type": "deterministic",
        }
        model_step = {
            "action": "execute_step",
            "terminal": False,
            "next_step": "review-semantic-fitness",
            "verifier_type": "hybrid",
        }
        attempt = {
            "attempt_sha256": "a" * 64,
            "decision": {"status": "passed"},
        }
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "super_uk_content.run_pack.next_action",
                side_effect=[deterministic, model_step],
            ), patch(
                "super_uk_content.run_pack._complete_automatic_tz_normalization_step",
                return_value=attempt,
            ) as complete:
                result = advance_until_model(Path(directory))

        complete.assert_called_once()
        self.assertEqual("model_or_host_tool_required", result["stop_reason"])
        self.assertEqual(model_step, result["next_action"])
        self.assertEqual(
            "normalize-seo-tz-contract",
            result["runtime_auto_completed"][0]["step_id"],
        )

    def test_generated_seo_task_is_projected_to_normalized_semantic_intake(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root, _, _ = _managed_no_tz_query_run(workspace)
            candidate = (
                run_root
                / "steps"
                / "generate-seo-task"
                / "artifacts"
                / "candidate-1.json"
            )
            write_json(candidate, {
                "artifact_type": "generated_seo_task",
                "version": 1,
                "requirements": [
                    {
                        "id": "a1",
                        "topic": "AI-краулер и AI-переход",
                        "intent": "informational",
                        "volume_guidance": "700-1000 words",
                        "constraints": ["separate user agent and referrer signals"],
                    },
                    {
                        "id": "a2",
                        "topic": "robots.txt, CDN и WAF",
                        "intent": "informational",
                        "constraints": ["do not invent product features"],
                    },
                ],
                "blockers": [],
            })
            _write_passed_attempt(run_root, "generate-seo-task", candidate)
            status = read_data(run_root / "status.yaml")
            status["current_step"] = "review-semantic-fitness"
            write_yaml(run_root / "status.yaml", status)

            intake, binding, blockers = _latest_semantic_fitness_source(
                run_root,
                ["generate-seo-task", "review-semantic-fitness"],
            )

            self.assertEqual([], blockers)
            self.assertEqual("generated_seo_task_projection", binding["source_mode"])
            self.assertEqual("pass", validate_normalized_intake(intake)["status"])
            self.assertEqual(2, len(intake["full_input_inventory"]))
            self.assertIn(
                "separate user agent and referrer signals",
                intake["full_input_inventory"][0]["text"],
            )
            self.assertEqual(
                intake["contract_sha256"],
                binding["generated_intake_contract_sha256"],
            )
            self.assertEqual(intake, _normalized_intake(str(candidate)))
            review = {
                "schema_version": 1,
                "artifact_type": "semantic_fitness_review",
                "source_intake_sha256": intake["contract_sha256"],
                "independent_review_status": "not_required",
                "items": [
                    {
                        "item_id": item["item_id"],
                        "verdict": "KEEP",
                        "semantic_concept": item["text"],
                    }
                    for item in intake["full_input_inventory"]
                ],
            }
            _seal(review, "review_sha256")
            bootstrap_queries = {
                "source_mode": "request_bootstrap",
                "queries": [
                    {
                        "query_id": "q1",
                        "query": "AI-краулер и AI-переход",
                        "intent": "различить сигналы",
                        "source_item_ids": [],
                    },
                    {
                        "query_id": "q2",
                        "query": "robots.txt CDN WAF",
                        "intent": "проверить доступ",
                        "source_item_ids": [],
                    },
                ],
            }
            architecture = build_semantic_architecture_projection(
                intake,
                review,
                bootstrap_queries,
            )
            self.assertEqual(
                "request_bootstrap_post_fitness_binding",
                architecture["projection_policy"]["query_source_mode"],
            )
            self.assertEqual(
                {
                    item["item_id"]
                    for item in intake["full_input_inventory"]
                },
                {
                    item_id
                    for row in architecture["query_set"]
                    for item_id in row["source_item_ids"]
                },
            )
            prepared = prepare_semantic_fitness_step(run_root)
            self.assertEqual(2, prepared["primary_item_count"])

    def test_generated_seo_task_projection_rejects_malformed_requirements(self) -> None:
        with self.assertRaisesRegex(
            ValueError,
            "generated_seo_task_requirement_identity_required",
        ):
            _normalized_generated_seo_task_intake(
                {
                    "artifact_type": "generated_seo_task",
                    "version": 1,
                    "requirements": [{"id": "a1", "topic": ""}],
                    "blockers": [],
                },
                source_candidate_sha256="a" * 64,
            )

    def test_generated_seo_task_projects_natural_legacy_v1_shape(self) -> None:
        intake = _normalized_generated_seo_task_intake(
            {
                "schema_version": 1,
                "artifact_type": "generated_seo_task",
                "topic": "Как выбрать тепловой насос",
                "intent": "informational_choice_guide",
                "requirements": [
                    {
                        "requirement_id": "req-001",
                        "text": "Сравнить COP и SCOP в холодном климате",
                        "priority": "important",
                        "source_query_ids": ["q-001"],
                    }
                ],
                "blockers": [],
            },
            source_candidate_sha256="b" * 64,
        )

        self.assertEqual(1, len(intake["full_input_inventory"]))
        self.assertIn(
            "Сравнить COP и SCOP в холодном климате",
            intake["full_input_inventory"][0]["text"],
        )
        self.assertIn(
            "Intent: informational_choice_guide",
            intake["full_input_inventory"][0]["text"],
        )

    def test_no_tz_query_finalizer_uses_request_bootstrap_before_generated_tz(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root, declaration, draft = _managed_no_tz_query_run(workspace)

            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                result = finalize_semantic_query_step(
                    run_root,
                    declaration,
                    draft,
                    agent_verdict="pass",
                )

            candidate = read_data(result["candidate"])
            self.assertEqual("request_bootstrap", result["source_mode"])
            self.assertEqual("request_bootstrap", candidate["source_mode"])
            self.assertEqual(2, candidate["coverage"]["query_count"])
            self.assertEqual(0, candidate["coverage"]["projected_item_count"])
            self.assertTrue(
                candidate["coverage"]["all_projected_items_bound_exactly_once"]
            )
            self.assertTrue(all(
                not row["source_item_ids"] for row in candidate["query_set"]
            ))
            self.assertEqual("passed", result["attempt"]["decision"]["status"])
            self.assertEqual(
                "select-semantic-competitors",
                result["next_action"]["next_step"],
            )

    def test_no_tz_query_prepare_does_not_require_future_semantic_source(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root, _, _ = _managed_no_tz_query_run(workspace)

            projection = prepare_semantic_query_step(run_root)

            self.assertEqual("semantic_query_projection", projection["artifact_type"])
            self.assertEqual("no_seo_tz_supplied", projection["intake_status"])
            self.assertEqual([], projection["semantic_requirements"])
            self.assertEqual(0, projection["source_item_count"])
            self.assertEqual("no-tz-query", projection["material_id"])

    def test_no_tz_query_bootstrap_rejects_invented_semantic_inventory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root, declaration, draft = _managed_no_tz_query_run(workspace)
            payload = read_data(declaration)
            payload["semantic_requirements"] = ["invented-source-item"]
            write_json(declaration, payload)

            with self.assertRaisesRegex(
                ValueError,
                "semantic_query_bootstrap_declaration_invalid",
            ):
                finalize_semantic_query_step(
                    run_root,
                    declaration,
                    draft,
                    agent_verdict="pass",
                )

    def test_managed_reviewer_task_name_is_retry_stable_and_preparation_unique(self) -> None:
        first = {
            "execution_number": 1,
            "preparation_sha256": "a" * 64,
        }
        second = {
            "execution_number": 2,
            "preparation_sha256": "b" * 64,
        }

        self.assertEqual(
            _managed_reviewer_task_name("semantic_strategy_review", first),
            _managed_reviewer_task_name("semantic_strategy_review", first),
        )
        self.assertNotEqual(
            _managed_reviewer_task_name("semantic_strategy_review", first),
            _managed_reviewer_task_name("semantic_strategy_review", second),
        )
        self.assertEqual(
            "semantic_strategy_review_1_aaaaaaaaaa",
            _managed_reviewer_task_name("semantic_strategy_review", first),
        )

    def test_semantic_strategy_uses_deterministic_distribution_finalize(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root, candidate = _managed_strategy_run(workspace)
            prepared = prepare_semantic_strategy_review(run_root, candidate)

            self.assertEqual(
                "run_semantic_strategy_finalize",
                prepared["next_required_action"],
            )
            self.assertIsNone(prepared["required_host_recipient"])
            self.assertNotIn("spawn_agent_call", prepared)
            self.assertNotIn("accepted_spawn_receipt_fields", prepared)
            self.assertNotIn("wait_contract", prepared)
            self.assertNotIn("reviewer_recovery_contract", prepared)
            self.assertNotIn("subagent_prompt", prepared)
            self.assertEqual(
                "deterministic_distribution_validation",
                prepared["strategy_review_mode"],
            )

            state = read_data(
                run_root
                / "steps"
                / "design-semantic-strategy"
                / "working"
                / "review-preparation-1.json"
            )
            checker = state["checker"]
            producer = state["producer"]
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                with self.assertRaisesRegex(
                    PermissionError,
                    "manual_record_forbidden",
                ):
                    record_step_attempt(
                        run_root,
                        "design-semantic-strategy",
                        producer["execution_id"],
                        candidate,
                        {
                            "checker_run_id": checker["execution_id"],
                            "candidate_sha256": sha256_file(candidate),
                            "agent_verdict": "pass",
                            "independent": True,
                            "deterministic_verdict": "pass",
                            "unresolved_blockers": [],
                        },
                        producer_identity_token=producer["token"],
                        checker_identity_token=checker["token"],
                    )

            recovered = prepare_semantic_strategy_review(run_root, candidate)
            submitted = read_data(Path(prepared["review_submission"]))
            self.assertEqual("pass", submitted["semantic_status"])
            self.assertEqual(
                "run_semantic_strategy_finalize",
                recovered["next_required_action"],
            )
            self.assertNotIn("spawn_agent_call", recovered)
            self.assertFalse(recovered["spawn_receipt_required"])

            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ), patch(
                "super_uk_content.run_pack._writer_ready_semantic_pack_runtime_attestation",
                return_value={"status": "pass", "blockers": []},
            ), patch(
                "super_uk_content.run_pack.next_action",
                return_value={"action": "done", "terminal": True},
            ):
                finalized = finalize_semantic_strategy_step(run_root, candidate)
                duplicate = finalize_semantic_strategy_step(run_root, candidate)

            self.assertEqual("passed", finalized["attempt"]["decision"]["status"])
            self.assertTrue(duplicate["already_finalized"])
            self.assertEqual(
                finalized["attempt"]["attempt_sha256"],
                duplicate["attempt"]["attempt_sha256"],
            )
            self.assertFalse(
                finalized["attempt"]["checker"]["fresh_subagent_review_attested"]
            )
            self.assertEqual(
                "deterministic_distribution_validation",
                finalized["attempt"]["checker"]["strategy_review_mode"],
            )
            self.assertEqual(1, len(list(
                (run_root / "steps" / "design-semantic-strategy").glob(
                    "attempt-*.yaml"
                )
            )))

    def test_unchanged_research_candidate_does_not_consume_retry(self) -> None:
        attempts = [{
            "candidate_sha256": "a" * 64,
            "decision": {"status": "repair_required"},
            "checker": {
                "unresolved_blockers": [
                    "research_web_search_coverage_incomplete",
                    "research_unit:a1:official_domain_unjustified:nist.gov",
                ],
            },
        }]

        recheck = _unchanged_research_recheck(attempts, "a" * 64)

        self.assertIsNotNone(recheck)
        assert recheck is not None
        self.assertEqual("recheck_only", recheck["status"])
        self.assertEqual(1, recheck["execution_count"])
        self.assertEqual(
            "modify_research_draft_then_finalize",
            recheck["required_action"],
        )
        self.assertEqual(
            [
                "research_unit:a1:official_domain_unjustified:nist.gov",
                "research_web_search_coverage_incomplete",
            ],
            recheck["blocker_codes"],
        )
        self.assertIsNone(_unchanged_research_recheck(attempts, "b" * 64))

        host_attempts = [{
            "candidate_sha256": "c" * 64,
            "decision": {"status": "repair_required"},
            "checker": {
                "unresolved_blockers": [
                    "research_evidence:host_web_search:"
                    "query_not_observed:research-a1:general_web"
                ],
                "research_evidence_runtime_attestation": {
                    "host_web_search_telemetry": {
                        "telemetry_sha256": "d" * 64,
                    },
                },
            },
        }]
        host_recheck = _unchanged_research_recheck(
            host_attempts,
            "c" * 64,
            host_telemetry_sha256="d" * 64,
        )
        self.assertIsNotNone(host_recheck)
        assert host_recheck is not None
        self.assertEqual(
            "execute_missing_host_web_searches_then_finalize",
            host_recheck["required_action"],
        )
        self.assertIsNone(_unchanged_research_recheck(
            host_attempts,
            "c" * 64,
            host_telemetry_sha256="e" * 64,
        ))

    def test_host_web_search_attestation_matches_queries_and_source_urls(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            run_root = Path(directory) / "runs" / "research"
            telemetry_path = (
                run_root / "inputs" / "codex-web-search-telemetry.json"
            )
            candidate = {
                "research_query_plan": {
                    "research_units": [{
                        "unit_id": "research-a1",
                        "web_lanes": [
                            {
                                "lane_id": "general_web",
                                "status": "executed",
                                "query": "general evidence query",
                                "source_ids": ["source-general"],
                            },
                            {
                                "lane_id": "official_or_primary",
                                "status": "executed",
                                "query": "primary evidence query",
                                "source_ids": ["source-primary"],
                            },
                        ],
                    }],
                },
                "source_ledger": [
                    {
                        "source_id": "source-general",
                        "url": "https://example.com/general",
                    },
                    {
                        "source_id": "source-primary",
                        "url": "https://example.org/primary",
                    },
                ],
            }
            telemetry = {
                "schema_version": 1,
                "artifact_type": "codex_host_web_search_telemetry",
                "session_id": "thread-1",
                "run_root": "research",
                "events": [
                    {
                        "event_id": "web-1",
                        "queries": ["general evidence query"],
                        "results": [{"url": "https://example.com/general"}],
                    },
                    {
                        "event_id": "web-2",
                        "queries": ["primary evidence query"],
                        "results": [{"url": "https://example.org/primary"}],
                    },
                ],
                "event_count": 2,
                "query_count": 2,
            }
            telemetry["telemetry_sha256"] = stable_hash(telemetry)
            write_json(telemetry_path, telemetry)

            with patch.dict(os.environ, {"CODEX_SESSION_ID": "thread-1"}):
                passed = _host_web_search_runtime_attestation(
                    run_root,
                    candidate,
                )
            self.assertEqual("pass", passed["status"], passed["blockers"])
            self.assertEqual(2, passed["expected_query_count"])

            telemetry["events"] = telemetry["events"][:1]
            telemetry["event_count"] = 1
            telemetry["query_count"] = 1
            telemetry.pop("telemetry_sha256")
            telemetry["telemetry_sha256"] = stable_hash(telemetry)
            write_json(telemetry_path, telemetry)
            with patch.dict(os.environ, {"CODEX_SESSION_ID": "thread-1"}):
                failed = _host_web_search_runtime_attestation(
                    run_root,
                    candidate,
                )
            self.assertEqual("fail", failed["status"])
            self.assertIn(
                "query_not_observed:research-a1:official_or_primary",
                failed["blockers"],
            )
            self.assertIn(
                "source_url_not_observed:"
                "research-a1:official_or_primary:source-primary",
                failed["blockers"],
            )

    def test_writer_strategy_review_requires_every_compact_projection_item(self) -> None:
        intake = _intake()
        design = _design(intake)
        pack = build_writer_ready_semantic_pack(intake, design)
        projection = pack["strategy_review_projection"]
        review = {
            "schema_version": 1,
            "artifact_type": "writer_ready_strategy_review",
            "projection_sha256": projection["projection_sha256"],
            "reviewer_run_id": "fresh-strategy-checker",
            "independent": True,
            "active_items": [
                {
                    "item_id": row["item_id"],
                    "verdict": "REQUIRED",
                    "reason": "The concept directly serves the bound article task.",
                }
                for row in projection["active_items"]
            ],
            "existing_exclusions": [],
        }
        _seal(review, "review_sha256")

        passed = validate_writer_strategy_review(
            pack,
            review,
            checker_run_id="fresh-strategy-checker",
        )
        partial = dict(review)
        partial["active_items"] = []
        _seal(partial, "review_sha256")
        incomplete = validate_writer_strategy_review(
            pack,
            partial,
            checker_run_id="fresh-strategy-checker",
        )
        exclusion = dict(review)
        exclusion["active_items"] = [{
            "item_id": KEEP_ID,
            "verdict": "EXCLUDE",
            "category": "sibling_intent",
            "reason": "The phrase belongs to a different page intent.",
        }]
        exclusion.pop("review_sha256", None)
        _seal(exclusion, "review_sha256")
        repair = validate_writer_strategy_review(
            pack,
            exclusion,
            checker_run_id="fresh-strategy-checker",
        )

        self.assertEqual("pass", passed["status"], passed["blockers"])
        self.assertEqual(
            "Исключить рейтинги генераторов и интерфейсный шум.",
            projection["task_context"]["editorial_instructions"],
        )
        self.assertIn(
            "writer_strategy_review_active_coverage_incomplete",
            incomplete["blockers"],
        )
        self.assertIn(
            "writer_strategy_review_active_coverage_incomplete",
            _writer_strategy_review_shape_blockers(incomplete),
        )
        self.assertIn(
            f"writer_strategy_review_exclusion_required:{KEEP_ID}",
            repair["blockers"],
        )
        self.assertEqual(
            [{
                "item_id": KEEP_ID,
                "category": "sibling_intent",
                "reason": "The phrase belongs to a different page intent.",
            }],
            repair["requested_exclusions"],
        )
        self.assertEqual([], _writer_strategy_review_shape_blockers(repair))

    def test_writer_strategy_review_projection_is_bounded_and_risk_first(self) -> None:
        phrases = []
        for index in range(170):
            fitness_reason = (
                "contextually_recoverable_concept"
                if index < 27
                else "semantic_concept_recoverable"
                if index < 100
                else "topic_relevant"
            )
            phrases.append({
                "item_id": f"phrase-{index:03d}",
                "text": f"semantic phrase {index}",
                "item_type": "recommended_phrase",
                "semantic_concept": f"concept {index}",
                "target_blocks": [f"block-{index % 8}"],
                "semantic_role": "supporting",
                "optimization_tier": "high" if index in {50, 120} else "medium",
                "importance": 90 if index in {60, 130} else 40,
                "fitness_reason_codes": [fitness_reason],
            })

        projection = build_writer_strategy_review_projection(
            task_context={
                "family": "article",
                "topic": "AI visibility monitoring",
                "editorial_instructions": "Exclude generator ratings.",
            },
            semantic_design_sha256="a" * 64,
            phrases=phrases,
            strategy_exclusions=[],
        )
        repeated = build_writer_strategy_review_projection(
            task_context={
                "family": "article",
                "topic": "AI visibility monitoring",
                "editorial_instructions": "Exclude generator ratings.",
            },
            semantic_design_sha256="a" * 64,
            phrases=phrases,
            strategy_exclusions=[],
        )
        legacy_projection = build_writer_strategy_review_projection(
            task_context={
                "family": "article",
                "topic": "AI visibility monitoring",
                "editorial_instructions": "Exclude generator ratings.",
            },
            semantic_design_sha256="a" * 64,
            phrases=phrases,
            strategy_exclusions=[],
            review_policy=WRITER_STRATEGY_REVIEW_LEGACY_POLICY_V3,
        )
        selected_ids = {
            row["item_id"] for row in projection["active_items"]
        }

        self.assertEqual(projection, repeated)
        self.assertEqual(60, len(projection["active_items"]))
        self.assertEqual(32, len(legacy_projection["active_items"]))
        self.assertEqual(
            3,
            legacy_projection["review_policy"]["policy_version"],
        )
        self.assertEqual(
            {f"phrase-{index:03d}" for index in range(27)},
            selected_ids & {f"phrase-{index:03d}" for index in range(27)},
        )
        self.assertEqual(
            "bounded_risk_audit",
            projection["selection_summary"]["selection_mode"],
        )
        self.assertEqual(
            110,
            projection["selection_summary"][
                "omitted_previously_approved_item_count"
            ],
        )
        self.assertTrue(
            all(row["review_selection_reasons"] for row in projection["active_items"])
        )

    def test_writer_strategy_review_normalizes_checker_wrapper_drift(self) -> None:
        intake = _intake()
        pack = build_writer_ready_semantic_pack(intake, _design(intake))
        projection = pack["strategy_review_projection"]
        draft = {
            "schema_version": 1,
            "artifact_type": "writer_ready_strategy_review_projection",
            "semantic_design_sha256": pack["semantic_design_sha256"],
            "active_item_reviews": [{
                "item_id": row["item_id"],
                "verdict": "required",
                "rationale": "The concept directly supports the bound task.",
            } for row in projection["active_items"]],
            "existing_exclusion_reviews": [],
        }

        normalized = normalize_writer_strategy_review_draft(
            pack,
            draft,
            checker_run_id="fresh-strategy-checker",
        )
        validation = validate_writer_strategy_review(
            pack,
            normalized,
            checker_run_id="fresh-strategy-checker",
        )

        self.assertEqual("writer_ready_strategy_review", normalized["artifact_type"])
        self.assertEqual("REQUIRED", normalized["active_items"][0]["verdict"])
        self.assertEqual(
            "The concept directly supports the bound task.",
            normalized["active_items"][0]["reason"],
        )
        self.assertEqual("pass", validation["status"], validation["blockers"])

        exclusion_draft = {
            "active_item_reviews": [{
                "item_id": row["item_id"],
                "verdict": "exclude",
                "exclusion_category": "sibling_intent",
                "rationale": "The concept belongs to a different page intent.",
            } for row in projection["active_items"]],
            "existing_exclusion_reviews": [],
        }
        normalized_exclusion = normalize_writer_strategy_review_draft(
            pack,
            exclusion_draft,
            checker_run_id="fresh-strategy-checker",
        )
        self.assertEqual(
            "sibling_intent",
            normalized_exclusion["active_items"][0]["category"],
        )
        exclusion_validation = validate_writer_strategy_review(
            pack,
            normalized_exclusion,
            checker_run_id="fresh-strategy-checker",
        )
        self.assertEqual(
            [],
            _writer_strategy_review_shape_blockers(exclusion_validation),
        )

        active_reviews_draft = {
            "active_reviews": [{
                "item_id": row["item_id"],
                "verdict": "required",
                "rationale": "The concept directly supports the bound task.",
            } for row in projection["active_items"]],
            "existing_exclusion_reviews": [],
        }
        normalized_active_reviews = normalize_writer_strategy_review_draft(
            pack,
            active_reviews_draft,
            checker_run_id="fresh-strategy-checker",
        )
        self.assertEqual(
            len(projection["active_items"]),
            len(normalized_active_reviews["active_items"]),
        )
        self.assertEqual(
            "pass",
            validate_writer_strategy_review(
                pack,
                normalized_active_reviews,
                checker_run_id="fresh-strategy-checker",
            )["status"],
        )

    def test_unchanged_failed_strategy_repair_does_not_count_as_execution(self) -> None:
        attempts = [{
            "candidate_sha256": "a" * 64,
            "decision": {"status": "repair_required"},
        }]
        failed = {
            "agent_verdict": "fail",
            "deterministic_verdict": "pass",
            "unresolved_blockers": ["Remove rating intent."],
        }
        passed = {
            "agent_verdict": "pass",
            "deterministic_verdict": "pass",
            "unresolved_blockers": [],
        }

        self.assertTrue(_unchanged_failed_semantic_strategy_repair(
            "design-semantic-strategy",
            attempts,
            same_candidate=True,
            checker=failed,
        ))
        self.assertFalse(_unchanged_failed_semantic_strategy_repair(
            "design-semantic-strategy",
            attempts,
            same_candidate=True,
            checker=passed,
        ))
        candidate_change_attempts = [{
            "candidate_sha256": "a" * 64,
            "decision": {"status": "repair_required"},
            "checker": {
                "unresolved_blockers": [
                    "writer_strategy_review:"
                    f"writer_strategy_review_exclusion_required:{KEEP_ID}"
                ],
            },
        }]
        self.assertTrue(_unchanged_failed_semantic_strategy_repair(
            "design-semantic-strategy",
            candidate_change_attempts,
            same_candidate=True,
            checker=passed,
        ))

    def test_strategy_repair_contract_is_compiled_from_review(self) -> None:
        intake = _intake()
        design = _design(intake)
        pack = build_writer_ready_semantic_pack(intake, design)
        review = {
            "schema_version": 1,
            "artifact_type": "writer_ready_strategy_review",
            "projection_sha256": pack["strategy_review_projection"][
                "projection_sha256"
            ],
            "reviewer_run_id": "fresh-strategy-checker",
            "independent": True,
            "active_items": [{
                "item_id": KEEP_ID,
                "verdict": "EXCLUDE",
                "category": "sibling_intent",
                "reason": "The phrase belongs to a different page intent.",
            }],
            "existing_exclusions": [],
        }
        _seal(review, "review_sha256")

        contract = build_writer_strategy_exclusions_from_review(pack, review)

        self.assertEqual(
            pack["semantic_design_sha256"],
            contract["semantic_design_sha256"],
        )
        self.assertEqual(
            [KEEP_ID],
            [row["item_id"] for row in contract["items"]],
        )
        repaired = build_writer_ready_semantic_pack(
            intake,
            design,
            strategy_exclusions=contract,
        )
        self.assertNotEqual(pack["export_sha256"], repaired["export_sha256"])

        restore_review = {
            "schema_version": 1,
            "artifact_type": "writer_ready_strategy_review",
            "projection_sha256": repaired["strategy_review_projection"][
                "projection_sha256"
            ],
            "reviewer_run_id": "second-strategy-checker",
            "independent": True,
            "active_items": [],
            "existing_exclusions": [{
                "item_id": KEEP_ID,
                "verdict": "RESTORE",
                "reason": "The concept is required by the bound page task.",
            }],
        }
        _seal(restore_review, "review_sha256")
        restore_contract = build_writer_strategy_exclusions_from_review(
            repaired,
            restore_review,
        )
        self.assertEqual([], restore_contract["items"])
        restored = build_writer_ready_semantic_pack(
            intake,
            design,
            strategy_exclusions=restore_contract,
        )
        self.assertEqual(pack["export_sha256"], restored["export_sha256"])

    def test_writer_strategy_exclusion_changes_pack_and_removes_obligation(self) -> None:
        intake = _intake()
        design = _design(intake)
        original = build_writer_ready_semantic_pack(intake, design)
        exclusions = {
            "schema_version": 1,
            "artifact_type": "writer_ready_strategy_exclusions",
            "semantic_design_sha256": original["semantic_design_sha256"],
            "items": [{
                "item_id": KEEP_ID,
                "category": "sibling_intent",
                "reason": "The checker found this phrase belongs to another page intent.",
            }],
        }

        repaired = build_writer_ready_semantic_pack(
            intake,
            design,
            strategy_exclusions=exclusions,
        )

        self.assertNotEqual(original["export_sha256"], repaired["export_sha256"])
        self.assertEqual(1, repaired["keep_item_count"])
        self.assertEqual([], repaired["phrases"])
        self.assertEqual([], repaired["items"])
        self.assertEqual(
            [KEEP_ID],
            [row["item_id"] for row in repaired["strategy_exclusions"]],
        )
        self.assertNotIn(
            KEEP_ID,
            {
                row["item_id"]
                for row in writer_pack_coverage_requirements(repaired)
            },
        )
        validation = validate_writer_ready_semantic_pack(
            repaired,
            intake=intake,
            design=design,
        )
        self.assertEqual("pass", validation["status"], validation["blockers"])

    def test_semantic_design_planning_phrase_is_excluded_automatically(self) -> None:
        intake = _intake()
        design = _design(intake)
        keep_owner = next(
            row for row in design["ownership_map"] if row["item_id"] == KEEP_ID
        )
        keep_owner.update({
            "disposition": "exclude",
            "reason": "Useful only as planning context for a sibling intent.",
            "target_blocks": [],
        })
        design["coverage_contract"] = [
            row
            for row in design["coverage_contract"]
            if row["item_id"] != KEEP_ID
        ]

        pack = build_writer_ready_semantic_pack(intake, design)

        self.assertEqual([], pack["phrases"])
        self.assertEqual("semantic_design", pack["strategy_exclusions"][0]["origin"])
        self.assertEqual(
            "semantic_design_planning_only",
            pack["strategy_exclusions"][0]["category"],
        )
        validation = validate_writer_ready_semantic_pack(
            pack,
            intake=intake,
            design=design,
        )
        self.assertEqual("pass", validation["status"], validation["blockers"])

    def test_independent_result_requires_one_direct_host_spawn(self) -> None:
        root = Path("/tmp/semantic-spawn-contract")
        result = _semantic_fitness_independent_result(
            root,
            {
                "execution_number": 1,
                "independent_projection_ref": "working/projection.json",
                "independent_review_ref": "working/review.json",
            },
            {
                "projection_sha256": "a" * 64,
                "items": [{"item_id": "phrase-1"}],
            },
        )

        self.assertEqual(
            "call_functions.collaboration.spawn_agent",
            result["next_required_action"],
        )
        self.assertEqual(
            "functions.collaboration.spawn_agent",
            result["required_host_recipient"],
        )
        self.assertIs(True, result["spawn_receipt_required"])
        self.assertEqual(result["subagent_prompt"], result["spawn_agent_call"]["message"])
        self.assertEqual("none", result["spawn_agent_call"]["fork_turns"])
        self.assertRegex(
            result["spawn_agent_call"]["task_name"],
            r"^semantic_fitness_review_1_[0-9a-f]{10}$",
        )
        scope = result["subagent_scope_contract"]
        self.assertTrue(scope["sibling_run_reads_forbidden"])
        self.assertTrue(scope["prior_review_example_discovery_forbidden"])
        self.assertEqual(
            [result["independent_projection"]],
            scope["read_paths"],
        )
        self.assertEqual(
            [result["independent_review_output"]],
            scope["write_paths"],
        )
        self.assertIn("Do not run find, rg", result["subagent_prompt"])
        self.assertEqual(
            "KEEP|REJECT",
            result["independent_review_contract"]["items"][0]["verdict"],
        )
        self.assertNotIn(
            "REVIEW",
            result["independent_review_contract"][
                "allowed_reason_codes_by_verdict"
            ],
        )
        self.assertIn("REVIEW is forbidden", result["subagent_prompt"])
        self.assertIn("functions.exec", result["orchestration_instruction"])
        self.assertIn(
            "Do not call functions.collaboration.wait",
            result["orchestration_instruction"],
        )
        self.assertFalse(
            result["wait_contract"]["allowed_before_spawn_receipt"]
        )
        self.assertTrue(
            result["wait_contract"]["required_nonempty_reviewer_handle"]
        )
        self.assertEqual(
            ["task_name", "agent_path", "agent_thread_id", "thread_id"],
            result["accepted_spawn_receipt_fields"],
        )
        self.assertFalse(
            result["wait_contract"][
                "empty_exported_receiver_ids_are_conclusive"
            ]
        )
        self.assertEqual(
            120000,
            result["wait_contract"]["recommended_timeout_ms"],
        )
        self.assertTrue(
            result["wait_contract"][
                "repeat_wait_after_timeout_while_running"
            ]
        )
        self.assertTrue(
            result["wait_contract"][
                "parent_turn_must_remain_open_until_reviewer_terminal"
            ]
        )
        self.assertEqual(
            "functions.collaboration.followup_task",
            result["reviewer_recovery_contract"]["required_host_recipient"],
        )
        self.assertEqual(
            result["subagent_prompt"],
            result["reviewer_recovery_contract"]["message"],
        )
        self.assertEqual(
            "independent_reviewer_submission_missing",
            result["reviewer_recovery_contract"][
                "missing_submission_blocker"
            ],
        )
        self.assertIn("task_name", result["orchestration_instruction"])

    def test_large_primary_review_uses_closed_chunks_and_runtime_merge(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = _managed_fitness_run(workspace, item_count=425)
            with patch(
                "super_uk_content.semantic_design.validate_normalized_intake",
                return_value={"status": "pass", "blockers": []},
            ):
                prepared = prepare_semantic_fitness_step(run_root)

            orchestration = prepared["primary_review_orchestration"]
            self.assertTrue(prepared["main_agent_must_not_write_primary_draft"])
            self.assertEqual("fresh_subagent_chunks", orchestration["review_mode"])
            self.assertEqual(3, orchestration["max_concurrency"])
            self.assertEqual(
                [400, 25],
                [chunk["item_count"] for chunk in orchestration["chunks"]],
            )
            self.assertIn(
                "semantic-fitness-chunks-merge",
                orchestration["merge_command"],
            )
            for chunk in orchestration["chunks"]:
                self.assertIn(
                    "target that file only once",
                    chunk["spawn_agent_call"]["message"],
                )
                projection = read_data(chunk["projection"])
                self.assertEqual(
                    chunk["projection_sha256"],
                    projection["chunk_projection_sha256"],
                )
                contract = projection["draft_contract"]
                self.assertEqual(
                    [
                        "contextually_recoverable_concept",
                        "semantic_concept_recoverable",
                        "topic_relevant",
                    ],
                    contract["allowed_reason_codes_by_verdict"]["KEEP"],
                )
                self.assertTrue(
                    contract["reviewer_note_must_reference_this_item"]
                )
                self.assertTrue(
                    contract["decision_must_be_semantic_not_surface_form"]
                )
                write_json(
                    chunk["review_output"],
                    {"items": [
                        {
                            "item_id": item["item_id"],
                            "verdict": "KEEP",
                            "reason_codes": ["topic_relevant"],
                            "semantic_concept": item["text"],
                            "reviewer_note": (
                                f"Понятие «{item['text']}» уточняет отдельную "
                                "метрику видимости в задаче."
                            ),
                        }
                        for item in projection["items"]
                    ]},
                )

            merged = merge_semantic_fitness_review_chunks(run_root, "primary")
            merged_payload = read_data(merged["merged_review"])

            self.assertEqual(2, merged["chunk_count"])
            self.assertEqual(425, merged["item_count"])
            self.assertEqual(
                [f"phrase-{index}" for index in range(1, 426)],
                [item["item_id"] for item in merged_payload["items"]],
            )
            self.assertEqual(
                Path(prepared["primary_draft_output"]),
                Path(merged["merged_review"]),
            )

    def test_medium_primary_review_uses_one_bounded_parent_pass(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = _managed_fitness_run(workspace, item_count=300)
            with patch(
                "super_uk_content.semantic_design.validate_normalized_intake",
                return_value={"status": "pass", "blockers": []},
            ):
                prepared = prepare_semantic_fitness_step(run_root)

            self.assertNotIn("primary_review_orchestration", prepared)
            self.assertNotIn("spawn_agent_call", prepared)
            self.assertEqual(
                300,
                prepared["primary_item_count"],
            )
            self.assertEqual(
                "write_primary_draft_then_finalize",
                prepared["next_required_action"],
            )

    def test_large_independent_review_returns_chunk_orchestration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "run"
            projection = {
                "schema_version": 1,
                "artifact_type": "semantic_fitness_independent_projection",
                "projection_sha256": "a" * 64,
                "task_context": {"topic": "Видимость сайта"},
                "items": [
                    {
                        "item_id": f"phrase-{index}",
                        "text": f"метрика {index}",
                        "item_type": "recommended_phrase",
                        "primary_verdict": "REVIEW",
                    }
                    for index in range(1, 422)
                ],
            }
            result = _semantic_fitness_independent_result(
                root,
                {
                    "execution_number": 1,
                    "independent_projection_ref": "working/projection.json",
                    "independent_review_ref": "working/review.json",
                },
                projection,
            )

            orchestration = result["independent_review_orchestration"]
            self.assertEqual(2, len(orchestration["chunks"]))
            self.assertEqual(
                [400, 21],
                [chunk["item_count"] for chunk in orchestration["chunks"]],
            )
            self.assertEqual(
                "spawn_chunk_reviewers_wait_for_all_then_merge",
                result["next_required_action"],
            )
            self.assertNotIn("spawn_agent_call", result)
            self.assertIn(
                "no more than three",
                result["orchestration_instruction"],
            )
            for chunk in orchestration["chunks"]:
                chunk_projection = read_data(chunk["projection"])
                contract = chunk_projection["draft_contract"]
                self.assertEqual("KEEP|REJECT", contract["verdict"])
                self.assertNotIn(
                    "REVIEW",
                    contract["allowed_reason_codes_by_verdict"],
                )
                self.assertIn(
                    "REVIEW is forbidden",
                    chunk["spawn_agent_call"]["message"],
                )

    def test_integrity_recalculation_does_not_reenter_full_run_scan(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = _managed_fitness_run(workspace)
            route = read_data(run_root / "route-card.yaml")
            route["steps"].append({
                "id": "analyze-semantic-architecture",
                "status": "pending",
            })
            write_yaml(run_root / "route-card.yaml", route)
            candidate = (
                run_root
                / "steps"
                / "analyze-semantic-architecture"
                / "artifacts"
                / "candidate-1.json"
            )
            write_json(candidate, {})
            attempt = {
                "schema_version": 1,
                "step_id": "analyze-semantic-architecture",
                "execution_number": 1,
                "producer_run_id": "architecture-owner",
                "candidate_ref": candidate.relative_to(run_root).as_posix(),
                "candidate_sha256": sha256_file(candidate),
                "checker": {},
                "decision": {
                    "status": "repair_required",
                    "execution_count": 1,
                    "may_retry": True,
                    "blocker_codes": ["expected-test-blocker"],
                },
            }
            attempt["attempt_sha256"] = stable_hash(attempt)
            write_yaml(
                run_root
                / "steps"
                / "analyze-semantic-architecture"
                / "attempt-1.yaml",
                attempt,
            )

            with patch(
                "super_uk_content.semantic_design._validate_recorded_semantic_fitness",
                side_effect=AssertionError("recursive integrity scan"),
            ), patch(
                "super_uk_content.run_evidence._latest_upstream_bindings",
                side_effect=AssertionError("repeated upstream attempt scan"),
            ):
                integrity = verify_run_integrity(run_root)

            self.assertEqual(2, integrity["checked_attempts"])
            self.assertIn(
                "semantic_design_runtime_attestation_recalculation_mismatch",
                integrity["blockers"],
            )

    def test_writer_ready_attestation_uses_recorded_architecture(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = _managed_fitness_run(workspace)
            with patch(
                "super_uk_content.semantic_design.validate_normalized_intake",
                return_value={"status": "pass", "blockers": []},
            ), patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ), patch(
                "super_uk_content.run_pack.next_action",
                return_value={"action": "done", "terminal": True},
            ):
                prepared = prepare_semantic_fitness_step(run_root)
                projection = read_data(prepared["primary_projection"])
                primary_path = Path(prepared["primary_draft_output"])
                write_json(primary_path, {"items": [{
                    "item_id": projection["items"][0]["item_id"],
                    "verdict": "KEEP",
                    "reason_codes": ["topic_relevant"],
                    "semantic_concept": "видимость сайта",
                    "reviewer_note": (
                        "Видимость сайта задаёт центральную тему материала."
                    ),
                }]})
                fitness = finalize_semantic_fitness_step(run_root, primary_path)
                review = fitness["attempt"]["checker"]["semantic_fitness_review"]
                fitness_candidate = read_data(
                    run_root / fitness["attempt"]["candidate_ref"]
                )
                intake = read_data(
                    run_root
                    / "steps"
                    / "generate-seo-task"
                    / "artifacts"
                    / "candidate-1.json"
                )
                architecture_projection = build_semantic_architecture_projection(
                    intake,
                    review,
                    [{
                        "query_id": "q-001",
                        "text": "как измерить видимость сайта",
                        "intent": "measurement",
                        "source_item_ids": ["phrase-1"],
                    }],
                )
                design = build_semantic_design_from_draft(
                    intake,
                    review,
                    architecture_projection,
                    fitness_candidate["task_context"],
                    {"aspects": [{
                        "aspect_id": "measurement",
                        "title": "Измерение видимости",
                        "reader_job": "Понять состав метрики",
                        "main_claim": "Метрика должна опираться на события.",
                        "new_information": "Сигналы измеряются раздельно.",
                        "research_question": "Какие события подтверждают этапы?",
                        "query_ids": ["q-001"],
                    }]},
                )
                design_path = (
                    run_root
                    / "steps"
                    / "analyze-semantic-architecture"
                    / "artifacts"
                    / "candidate-1.json"
                )
                write_json(design_path, design)
                design_attempt = {
                    "schema_version": 1,
                    "step_id": "analyze-semantic-architecture",
                    "execution_number": 1,
                    "producer_run_id": "architecture-owner",
                    "candidate_ref": design_path.relative_to(run_root).as_posix(),
                    "candidate_sha256": sha256_file(design_path),
                    "decision": {
                        "status": "passed",
                        "execution_count": 1,
                        "may_retry": False,
                        "blocker_codes": [],
                    },
                }
                design_attempt["attempt_sha256"] = stable_hash(design_attempt)
                write_yaml(
                    run_root
                    / "steps"
                    / "analyze-semantic-architecture"
                    / "attempt-1.yaml",
                    design_attempt,
                )
                pack = build_writer_ready_semantic_pack(intake, design)
                pack_path = run_root / "writer-ready.json"
                write_json(pack_path, pack)
                legacy_pack = build_writer_ready_semantic_pack(
                    intake,
                    design,
                    strategy_review_policy=(
                        WRITER_STRATEGY_REVIEW_LEGACY_POLICY_V3
                    ),
                )
                legacy_pack_path = run_root / "writer-ready-v3.json"
                write_json(legacy_pack_path, legacy_pack)
                active_steps = [
                    "generate-seo-task",
                    "review-semantic-fitness",
                    "analyze-semantic-architecture",
                    "design-semantic-strategy",
                ]

                accepted = _writer_ready_semantic_pack_runtime_attestation(
                    run_root,
                    active_steps,
                    pack_path,
                )
                accepted_legacy = (
                    _writer_ready_semantic_pack_runtime_attestation(
                        run_root,
                        active_steps,
                        legacy_pack_path,
                    )
                )
                rejected = _writer_ready_semantic_pack_runtime_attestation(
                    run_root,
                    active_steps,
                    design_path,
                )

            self.assertEqual("pass", accepted["status"], accepted["blockers"])
            self.assertEqual(
                "pass",
                accepted_legacy["status"],
                accepted_legacy["blockers"],
            )
            self.assertEqual(
                3,
                legacy_pack["strategy_review_projection"]["review_policy"]
                ["policy_version"],
            )
            self.assertEqual(
                "Исключить рейтинги генераторов и интерфейсный шум.",
                design["task_context"]["editorial_instructions"],
            )
            self.assertEqual(
                design["task_context"]["editorial_instructions"],
                pack["strategy_review_projection"]["task_context"]
                ["editorial_instructions"],
            )
            self.assertEqual("short", pack["task_context"]["content_shape"])
            self.assertEqual("markdown", pack["task_context"]["delivery_shape"])
            self.assertEqual("ru", pack["task_context"]["language"])
            self.assertEqual("fail", rejected["status"])
            self.assertIn(
                "writer_ready_semantic_pack_artifact_type_invalid",
                rejected["blockers"],
            )

    def test_compact_architecture_draft_expands_complete_design(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = _managed_fitness_run(workspace)

            with patch(
                "super_uk_content.semantic_design.validate_normalized_intake",
                return_value={"status": "pass", "blockers": []},
            ):
                with patch(
                    "super_uk_content.run_pack.verify_run_integrity",
                    return_value={"status": "pass", "blockers": []},
                ), patch(
                    "super_uk_content.run_pack.next_action",
                    return_value={"action": "done", "terminal": True},
                ):
                    prepared = prepare_semantic_fitness_step(run_root)
                    primary_projection = read_data(prepared["primary_projection"])
                    primary_path = Path(prepared["primary_draft_output"])
                    write_json(primary_path, {"items": [{
                        "item_id": primary_projection["items"][0]["item_id"],
                        "verdict": "KEEP",
                        "reason_codes": ["topic_relevant"],
                        "semantic_concept": "видимость сайта",
                        "reviewer_note": (
                            "Видимость сайта задаёт центральную тему материала."
                        ),
                    }]})
                    result = finalize_semantic_fitness_step(
                        run_root,
                        primary_path,
                    )

                attempt = result["attempt"]
                review = attempt["checker"]["semantic_fitness_review"]
                fitness_candidate = read_data(
                    run_root / attempt["candidate_ref"]
                )
                intake = read_data(
                    run_root
                    / "steps"
                    / "generate-seo-task"
                    / "artifacts"
                    / "candidate-1.json"
                )
                query_set = [{
                    "query_id": "q-001",
                    "text": "как измерить видимость сайта",
                    "intent": "measurement",
                    "source_item_ids": ["phrase-1"],
                }]
                architecture_projection = build_semantic_architecture_projection(
                    intake,
                    review,
                    query_set,
                )
                architecture_draft = {
                    "aspects": [{
                        "aspect_id": "measurement",
                        "title": "Измерение видимости",
                        "reader_job": "Понять состав метрики",
                        "main_claim": "Метрика должна опираться на события.",
                        "new_information": "Обход, источник и переход различаются.",
                        "research_question": (
                            "Какие события подтверждают каждый этап?"
                        ),
                        "query_ids": ["q-001"],
                    }],
                }
                design = build_semantic_design_from_draft(
                    intake,
                    review,
                    architecture_projection,
                    fitness_candidate["task_context"],
                    architecture_draft,
                )
                validation = validate_semantic_design(intake, design)

            self.assertEqual("pass", validation["status"], validation["blockers"])
            self.assertEqual("Измерение видимости", design["aspect_map"][0]["name"])
            self.assertEqual(["phrase-1"], design["aspect_map"][0]["source_item_ids"])
            self.assertEqual(1, len(design["ownership_map"]))
            self.assertEqual(1, len(design["coverage_contract"]))
            self.assertEqual(1, len(design["semantic_strategy"]["research_units"]))
            self.assertNotIn(
                "source_item_ids",
                architecture_draft["aspects"][0],
            )

    def test_compact_architecture_draft_rejects_unknown_query(self) -> None:
        projection = {
            "schema_version": 2,
            "artifact_type": "semantic_architecture_projection",
            "source_intake_sha256": "a" * 64,
            "semantic_fitness_review_sha256": "b" * 64,
            "query_set_sha256": stable_hash([]),
            "competitor_semantic_pack_sha256": None,
            "semantic_items": [{
                "item_id": "item-1",
                "item_type": "recommended_phrase",
                "text": "видимость сайта",
            }],
            "query_set": [],
            "competitor_guidance": {},
            "projection_policy": {
                "semantic_sequence": [
                    "approved_phrases",
                    "trimmed_literal_intersection",
                    "residual_lemmas",
                ],
                "zone_directives_are_runtime_derived": True,
                "source_items_are_provenance_not_occurrence_quotas": True,
                "equivalent_requirements_may_share_one_realization": True,
                "item_count_alone_never_creates_density_blocker": True,
                "source_zonal_lemma_count": 0,
                "covered_by_approved_phrase_count": 0,
                "residual_lemma_count": 0,
                "planning_only_lemma_count": 0,
            },
            "auto_dispositions": [],
            "summarized_dispositions": [],
            "reconciliation": {
                "source_item_count": 1,
                "model_item_count": 1,
                "blocking_item_count": 0,
                "summarized_item_count": 0,
                "auto_disposed_item_count": 0,
                "reconciled_item_count": 1,
            },
        }
        _seal(projection, "projection_sha256")
        draft = {"aspects": [{
            "aspect_id": "measurement",
            "name": "Измерение",
            "reader_job": "Понять метрику",
            "main_claim": "Метрика требует событий.",
            "new_information": "События различаются.",
            "research_question": "Какие события различать?",
            "query_ids": ["missing-query"],
        }]}

        with patch(
            "super_uk_content.semantic_design.validate_semantic_stage_projection",
            return_value={"status": "pass", "blockers": []},
        ), patch(
            "super_uk_content.semantic_design._semantic_fitness_task_context",
            return_value=({
                "family": "article",
                "operation": "create",
                "topic": "Видимость",
                "primary_intent": "measurement",
                "reader_job": "Понять метрику",
                "audience": "",
                "target_url": "",
                "context_scope": "",
                "context_binding": {},
                "material_context": {},
                "source_context_items": [],
                "semantic_cluster_item_ids": ["item-1"],
            }, []),
        ), patch(
            "super_uk_content.semantic_design.validate_semantic_design",
            return_value={"status": "pass", "blockers": []},
        ):
            with self.assertRaisesRegex(
                ValueError,
                "semantic_architecture_draft_unknown_query:missing-query",
            ):
                build_semantic_design_from_draft(
                    {"contract_sha256": "a" * 64},
                    {"review_sha256": "b" * 64, "producer_run_id": "producer"},
                    projection,
                    {},
                    draft,
                )

    def test_compact_intent_groups_bind_every_projected_item_once(self) -> None:
        projection = {
            "schema_version": 2,
            "artifact_type": "semantic_query_projection",
            "source_intake_sha256": "a" * 64,
            "semantic_items": [
                {
                    "item_id": "item-1",
                    "item_type": "recommended_phrase",
                    "text": "видимость сайта",
                },
                {
                    "item_id": "item-2",
                    "item_type": "recommended_phrase",
                    "text": "упоминание бренда",
                },
                {
                    "item_id": "item-3",
                    "item_type": "zonal_lemma",
                    "text": "цитирование",
                },
                {
                    "item_id": "item-4",
                    "item_type": "recommended_phrase",
                    "text": "переходы из нейросетей",
                },
            ],
        }
        _seal(projection, "projection_sha256")
        draft = {
            "intent_groups": [
                {
                    "intent": "measurement",
                    "reader_job": "understand visibility metrics",
                    "queries": [
                        "как измерять видимость сайта и упоминание бренда",
                    ],
                },
                {
                    "intent": "analytics",
                    "reader_job": "separate citation from traffic",
                    "queries": [
                        "как различать цитирование и переходы из нейросетей",
                    ],
                },
            ],
        }

        result = build_bound_semantic_query_set(projection, draft)
        validation = validate_bound_semantic_query_set(projection, result)
        bound = [
            item_id
            for row in result["query_set"]
            for item_id in row["source_item_ids"]
        ]

        self.assertEqual("pass", validation["status"], validation["blockers"])
        self.assertEqual(
            {"item-1", "item-2", "item-3", "item-4"},
            set(bound),
        )
        self.assertEqual(len(bound), len(set(bound)))
        self.assertTrue(
            result["coverage"]["all_projected_items_bound_exactly_once"]
        )

    def test_compact_query_draft_rejects_unknown_explicit_item(self) -> None:
        projection = {
            "schema_version": 2,
            "artifact_type": "semantic_query_projection",
            "source_intake_sha256": "a" * 64,
            "semantic_items": [{
                "item_id": "item-1",
                "item_type": "recommended_phrase",
                "text": "видимость сайта",
            }],
        }
        _seal(projection, "projection_sha256")

        with self.assertRaisesRegex(
            ValueError,
            "semantic_query_binding_unknown_explicit_item:item-x",
        ):
            build_bound_semantic_query_set(
                projection,
                {"queries": [{
                    "query": "видимость сайта",
                    "intent": "measurement",
                    "source_item_ids": ["item-x"],
                }]},
            )

    def test_primary_fitness_draft_gets_runtime_owned_envelope(self) -> None:
        model_projection = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_projection",
            "producer_run_id": "producer-1",
            "items": [
                {
                    "item_id": "phrase-1",
                    "text": "видимость сайта",
                    "item_type": "recommended_phrase",
                },
                {
                    "item_id": "phrase-2",
                    "text": "купить слона",
                    "item_type": "recommended_phrase",
                },
            ],
        }
        _seal(model_projection, "projection_sha256")
        candidate = {
            "schema_version": 2,
            "artifact_type": "semantic_fitness_candidate",
            "producer_run_id": "producer-1",
            "deterministic_dispositions": [],
            "model_review_projection": model_projection,
        }
        _seal(candidate, "candidate_sha256")
        draft = {"items": [
            {
                "item_id": "phrase-1",
                "verdict": "KEEP",
                "reason_codes": ["topic_relevant"],
                "semantic_concept": "видимость сайта",
                "reviewer_note": (
                    "Видимость сайта является основной измеряемой сущностью."
                ),
            },
            {
                "item_id": "phrase-2",
                "verdict": "REJECT",
                "reason_codes": ["off_topic"],
                "semantic_concept": None,
                "reviewer_note": (
                    "Покупка слона не относится к измерению AI-видимости."
                ),
            },
        ]}

        review = build_semantic_fitness_model_review_from_draft(
            candidate,
            draft,
        )
        validation = validate_semantic_fitness_model_review(candidate, review)

        self.assertEqual("pass", validation["status"], validation["blockers"])
        self.assertEqual("producer-1", review["reviewer_run_id"])
        self.assertFalse(review["independent"])
        self.assertEqual(
            {"total": 2, "KEEP": 1, "REVIEW": 0, "REJECT": 1},
            review["summary"],
        )

    def test_primary_fitness_rejects_regex_minimum_rows(self) -> None:
        model_projection = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_projection",
            "producer_run_id": "producer-1",
            "items": [{
                "item_id": "phrase-1",
                "text": "промптов и ai",
                "item_type": "recommended_phrase",
            }],
        }
        _seal(model_projection, "projection_sha256")
        candidate = {
            "schema_version": 2,
            "artifact_type": "semantic_fitness_candidate",
            "producer_run_id": "producer-1",
            "deterministic_dispositions": [],
            "model_review_projection": model_projection,
        }
        _seal(candidate, "candidate_sha256")

        with self.assertRaises(ValueError) as raised:
            build_semantic_fitness_model_review_from_draft(
                candidate,
                {"items": [{
                    "item_id": "phrase-1",
                    "verdict": "KEEP",
                    "reason_codes": ["contextually_recoverable_concept"],
                    "semantic_concept": "промптов и ai",
                }]},
            )
        message = str(raised.exception)
        self.assertIn(
            "semantic_fitness_model_reviewer_note_required:phrase-1",
            message,
        )

    def test_primary_fitness_accepts_exact_spaced_acronym_reference(self) -> None:
        model_projection = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_projection",
            "producer_run_id": "producer-1",
            "items": [{
                "item_id": "phrase-1",
                "text": "e a t",
                "item_type": "recommended_phrase",
            }],
        }
        _seal(model_projection, "projection_sha256")
        candidate = {
            "schema_version": 2,
            "artifact_type": "semantic_fitness_candidate",
            "producer_run_id": "producer-1",
            "deterministic_dispositions": [],
            "model_review_projection": model_projection,
        }
        _seal(candidate, "candidate_sha256")
        review = build_semantic_fitness_model_review_from_draft(
            candidate,
            {"items": [{
                "item_id": "phrase-1",
                "verdict": "KEEP",
                "reason_codes": ["topic_relevant"],
                "semantic_concept": "e a t",
                "reviewer_note": (
                    "Понятие «e a t» нужно для разбора требований к источнику."
                ),
            }]},
        )

        validation = validate_semantic_fitness_model_review(candidate, review)

        self.assertEqual("pass", validation["status"], validation["blockers"])

    def test_primary_fitness_note_wording_does_not_reopen_decisions(self) -> None:
        model_projection = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_projection",
            "producer_run_id": "producer-1",
            "items": [
                {
                    "item_id": "phrase-1",
                    "text": "видимость сайта",
                    "item_type": "recommended_phrase",
                },
                {
                    "item_id": "phrase-2",
                    "text": "доля ответов с цитированием",
                    "item_type": "recommended_phrase",
                },
            ],
        }
        _seal(model_projection, "projection_sha256")
        candidate = {
            "schema_version": 2,
            "artifact_type": "semantic_fitness_candidate",
            "producer_run_id": "producer-1",
            "deterministic_dispositions": [],
            "model_review_projection": model_projection,
        }
        _seal(candidate, "candidate_sha256")
        repeated_note = "Смысл восстанавливается из общего контекста материала."
        review = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_review",
            "model_review_projection_sha256": model_projection["projection_sha256"],
            "reviewer_run_id": "producer-1",
            "reviewer_identity": "semantic step owner",
            "independent": False,
            "items": [
                {
                    **source,
                    "verdict": "KEEP",
                    "reason_codes": ["topic_relevant"],
                    "semantic_concept": concept,
                    "reviewer_note": repeated_note,
                }
                for source, concept in zip(
                    model_projection["items"],
                    ("видимость сайта", "доля цитирующих ответов"),
                )
            ],
            "summary": {"total": 2, "KEEP": 2, "REVIEW": 0, "REJECT": 0},
        }
        _seal(review, "model_review_sha256")

        validation = validate_semantic_fitness_model_review(candidate, review)

        self.assertEqual("pass", validation["status"])
        self.assertEqual([], validation["blockers"])

    def test_primary_fitness_identity_markers_in_notes_are_non_gating(self) -> None:
        phrases = (
            ("phrase-1", "видимость сайта", "видимость сайта"),
            ("phrase-2", "доля цитирования", "доля цитирования"),
            ("phrase-3", "упоминания бренда", "упоминания бренда"),
            ("phrase-4", "переходы из нейросетей", "AI-реферальные переходы"),
        )
        model_projection = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_projection",
            "producer_run_id": "producer-1",
            "items": [
                {
                    "item_id": item_id,
                    "text": text,
                    "item_type": "recommended_phrase",
                }
                for item_id, text, _ in phrases
            ],
        }
        _seal(model_projection, "projection_sha256")
        candidate = {
            "schema_version": 2,
            "artifact_type": "semantic_fitness_candidate",
            "producer_run_id": "producer-1",
            "deterministic_dispositions": [],
            "model_review_projection": model_projection,
        }
        _seal(candidate, "candidate_sha256")
        review = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_review",
            "model_review_projection_sha256": model_projection["projection_sha256"],
            "reviewer_run_id": "producer-1",
            "reviewer_identity": "semantic step owner",
            "independent": False,
            "items": [
                {
                    "item_id": item_id,
                    "text": text,
                    "item_type": "recommended_phrase",
                    "verdict": "KEEP",
                    "reason_codes": ["topic_relevant"],
                    "semantic_concept": concept,
                    "reviewer_note": (
                        f"Запись {item_id}: идея «{concept}» может быть "
                        "естественно раскрыта "
                        "в статье об AI-видимости. Контекстная роль в наборе: "
                        f"элемент {index}."
                    ),
                }
                for index, (item_id, text, concept) in enumerate(
                    phrases,
                    start=1,
                )
            ],
            "summary": {"total": 4, "KEEP": 4, "REVIEW": 0, "REJECT": 0},
        }
        _seal(review, "model_review_sha256")

        validation = validate_semantic_fitness_model_review(candidate, review)

        self.assertEqual("pass", validation["status"])
        self.assertEqual([], validation["blockers"])

    def test_primary_fitness_hash_markers_in_notes_are_non_gating(self) -> None:
        phrases = (
            ("phrase-1", "видимость сайта"),
            ("phrase-2", "доля цитирования"),
            ("phrase-3", "упоминания бренда"),
            ("phrase-4", "переходы из нейросетей"),
            ("phrase-5", "обход сайта ботами"),
            ("phrase-6", "источники ответа"),
            ("phrase-7", "мониторинг промптов"),
            ("phrase-8", "частота рекомендаций"),
        )
        model_projection = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_projection",
            "producer_run_id": "producer-1",
            "items": [
                {
                    "item_id": item_id,
                    "text": text,
                    "item_type": "recommended_phrase",
                }
                for item_id, text in phrases
            ],
        }
        _seal(model_projection, "projection_sha256")
        candidate = {
            "schema_version": 2,
            "artifact_type": "semantic_fitness_candidate",
            "producer_run_id": "producer-1",
            "deterministic_dispositions": [],
            "model_review_projection": model_projection,
        }
        _seal(candidate, "candidate_sha256")
        openers = (
            "Термин задаёт объект наблюдения в практическом протоколе.",
            "Понятие уточняет методику при разборе ограничений данных.",
            "Элемент нужен для различения сигналов в отчёте.",
            "Формулировка покрывает прикладной вопрос для аналитика.",
        )
        review = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_review",
            "model_review_projection_sha256": model_projection["projection_sha256"],
            "reviewer_run_id": "producer-1",
            "reviewer_identity": "semantic step owner",
            "independent": False,
            "items": [
                {
                    "item_id": item_id,
                    "text": text,
                    "item_type": "recommended_phrase",
                    "verdict": "KEEP",
                    "reason_codes": ["topic_relevant"],
                    "semantic_concept": text,
                    "reviewer_note": (
                        f"{openers[index % len(openers)]} "
                        "Такой ракурс не подменяет наблюдение обещанием "
                        f"результата. Контекстный маркер: {index + 10:08x}."
                    ),
                }
                for index, (item_id, text) in enumerate(phrases)
            ],
            "summary": {"total": 8, "KEEP": 8, "REVIEW": 0, "REJECT": 0},
        }
        _seal(review, "model_review_sha256")

        validation = validate_semantic_fitness_model_review(candidate, review)

        self.assertEqual("pass", validation["status"])
        self.assertEqual([], validation["blockers"])

    def test_primary_fitness_note_may_anchor_source_when_concept_is_translated(
        self,
    ) -> None:
        model_projection = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_projection",
            "producer_run_id": "producer-1",
            "items": [{
                "item_id": "phrase-1",
                "text": "языковых моделей",
                "item_type": "recommended_phrase",
            }],
        }
        _seal(model_projection, "projection_sha256")
        candidate = {
            "schema_version": 2,
            "artifact_type": "semantic_fitness_candidate",
            "producer_run_id": "producer-1",
            "deterministic_dispositions": [],
            "model_review_projection": model_projection,
        }
        _seal(candidate, "candidate_sha256")
        review = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_review",
            "model_review_projection_sha256": model_projection[
                "projection_sha256"
            ],
            "reviewer_run_id": "producer-1",
            "reviewer_identity": "semantic step owner",
            "independent": False,
            "items": [{
                "item_id": "phrase-1",
                "text": "языковых моделей",
                "item_type": "recommended_phrase",
                "verdict": "KEEP",
                "reason_codes": ["topic_relevant"],
                "semantic_concept": "language models",
                "reviewer_note": (
                    "Языковые модели являются средой измерения видимости "
                    "бренда."
                ),
            }],
            "summary": {"total": 1, "KEEP": 1, "REVIEW": 0, "REJECT": 0},
        }
        _seal(review, "model_review_sha256")

        validation = validate_semantic_fitness_model_review(candidate, review)

        self.assertEqual("pass", validation["status"], validation["blockers"])

    def test_primary_fitness_allows_mixed_category_scaffolding(self) -> None:
        phrases = (
            ("phrase-1", "видимость сайта", "KEEP"),
            ("phrase-2", "доля цитирования", "KEEP"),
            ("phrase-3", "упоминания бренда", "KEEP"),
            ("phrase-4", "переходы из нейросетей", "KEEP"),
            ("phrase-5", "кнопка регистрации", "REJECT"),
            ("phrase-6", "скачать шаблон", "REJECT"),
            ("phrase-7", "вход в кабинет", "REJECT"),
            ("phrase-8", "цена генератора", "REJECT"),
        )
        model_projection = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_projection",
            "producer_run_id": "producer-1",
            "items": [
                {
                    "item_id": item_id,
                    "text": text,
                    "item_type": "recommended_phrase",
                }
                for item_id, text, _ in phrases
            ],
        }
        _seal(model_projection, "projection_sha256")
        candidate = {
            "schema_version": 2,
            "artifact_type": "semantic_fitness_candidate",
            "producer_run_id": "producer-1",
            "deterministic_dispositions": [],
            "model_review_projection": model_projection,
        }
        _seal(candidate, "candidate_sha256")
        review = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_review",
            "model_review_projection_sha256": model_projection["projection_sha256"],
            "reviewer_run_id": "producer-1",
            "reviewer_identity": "semantic step owner",
            "independent": False,
            "items": [
                {
                    "item_id": item_id,
                    "text": text,
                    "item_type": "recommended_phrase",
                    "verdict": verdict,
                    "reason_codes": [
                        "topic_relevant" if verdict == "KEEP" else "off_topic"
                    ],
                    "semantic_concept": text if verdict == "KEEP" else None,
                    "reviewer_note": (
                        f"Понятие «{text}» раскрывает измеряемый сигнал "
                        "AI-видимости."
                        if verdict == "KEEP"
                        else f"Понятие «{text}» относится к интерфейсной или "
                        "сервисной задаче, а не к AI-видимости."
                    ),
                }
                for item_id, text, verdict in phrases
            ],
            "summary": {"total": 8, "KEEP": 4, "REVIEW": 0, "REJECT": 4},
        }
        _seal(review, "model_review_sha256")

        validation = validate_semantic_fitness_model_review(candidate, review)

        self.assertEqual("pass", validation["status"], validation["blockers"])

    def test_primary_fitness_rejects_large_template_note_bank(self) -> None:
        phrases = [
            (
                f"phrase-{index}",
                f"смысловая категория {index}",
                ("KEEP", "REVIEW", "REJECT")[(index - 1) % 3],
            )
            for index in range(1, 31)
        ]
        model_projection = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_projection",
            "producer_run_id": "producer-1",
            "items": [
                {
                    "item_id": item_id,
                    "text": text,
                    "item_type": "recommended_phrase",
                }
                for item_id, text, _ in phrases
            ],
        }
        _seal(model_projection, "projection_sha256")
        candidate = {
            "schema_version": 2,
            "artifact_type": "semantic_fitness_candidate",
            "producer_run_id": "producer-1",
            "deterministic_dispositions": [],
            "model_review_projection": model_projection,
        }
        _seal(candidate, "candidate_sha256")

        def item_row(item_id: str, text: str, verdict: str) -> dict:
            reason_code = {
                "KEEP": "topic_relevant",
                "REVIEW": "context_insufficient",
                "REJECT": "off_topic",
            }[verdict]
            note = {
                "KEEP": (
                    f"Понятие «{text}» описывает измеряемый сигнал материала."
                ),
                "REVIEW": (
                    f"Фрагмент «{text}» неоднозначен без дополнительного контекста."
                ),
                "REJECT": (
                    f"Фрагмент «{text}» относится к другой задаче материала."
                ),
            }[verdict]
            return {
                "item_id": item_id,
                "text": text,
                "item_type": "recommended_phrase",
                "verdict": verdict,
                "reason_codes": [reason_code],
                "semantic_concept": text if verdict == "KEEP" else None,
                "reviewer_note": note,
            }

        review = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_review",
            "model_review_projection_sha256": model_projection["projection_sha256"],
            "reviewer_run_id": "producer-1",
            "reviewer_identity": "semantic step owner",
            "independent": False,
            "items": [item_row(*phrase) for phrase in phrases],
            "summary": {"total": 30, "KEEP": 10, "REVIEW": 10, "REJECT": 10},
        }
        _seal(review, "model_review_sha256")

        validation = validate_semantic_fitness_model_review(candidate, review)

        self.assertEqual("fail", validation["status"])
        self.assertTrue(any(
            "semantic_fitness_primary_method_template_bank" in blocker
            for blocker in validation["blockers"]
        ), validation["blockers"])

    def test_primary_projection_compacts_material_context_and_item_shape(self) -> None:
        intake = {
            "schema_version": 1,
            "artifact_type": "normalized_semantic_intake",
            "full_input_inventory": [{
                "item_id": "phrase-1",
                "text": "видимость сайта",
                "item_type": "recommended_phrase",
                "source_sheet": "phrases",
                "source_row": 2,
                "source_column": "A",
                "source_line": 1,
                "source_order": 1,
            }],
        }
        _seal(intake, "contract_sha256")
        task_context = {
            "family": "article",
            "operation": "create",
            "topic": "Видимость сайта",
            "primary_intent": "измерить AI-видимость",
            "reader_job": "разобраться в метриках",
            "content_shape": "short",
            "editorial_instructions": (
                "Исключить рейтинги генераторов и интерфейсный шум."
            ),
            "delivery_shape": "markdown",
            "language": "ru",
            "constraints": {
                "word_count": {"min_words": 600, "max_words": 800},
            },
            "context_scope": "standalone",
            "context_binding": {"candidate_sha256": "b" * 64},
            "material_context": {
                "source_step_id": "resolve-standalone-context",
                "candidate_sha256": "c" * 64,
                "contract": {
                    "artifact_type": "standalone_context_contract",
                    "topic": "Видимость сайта",
                    "audience": "SEO-специалисты",
                    "applied_defaults": {"typography": ["x" * 1000]},
                    "typography_registry": {"rules": ["y" * 1000]},
                },
            },
        }
        with patch(
            "super_uk_content.semantic_design.validate_normalized_intake",
            return_value={"status": "pass", "blockers": []},
        ):
            candidate = build_semantic_fitness_candidate(
                intake,
                "producer-1",
                task_context,
            )
        projection = semantic_fitness_model_projection(candidate)
        projected_contract = projection["task_context"]["material_context"][
            "contract"
        ]

        self.assertEqual(1, projection["item_count"])
        self.assertEqual(
            "Исключить рейтинги генераторов и интерфейсный шум.",
            projection["task_context"]["editorial_instructions"],
        )
        self.assertEqual("short", projection["task_context"]["content_shape"])
        self.assertEqual("markdown", projection["task_context"]["delivery_shape"])
        self.assertEqual("ru", projection["task_context"]["language"])
        self.assertEqual(
            {"word_count": {"min_words": 600, "max_words": 800}},
            projection["task_context"]["constraints"],
        )
        self.assertEqual(
            {"item_id", "text", "item_type"},
            set(projection["items"][0]),
        )
        self.assertNotIn("applied_defaults", projected_contract)
        self.assertNotIn("typography_registry", projected_contract)
        self.assertEqual(
            candidate["task_context_sha256"],
            projection["bound_task_context_sha256"],
        )

    def test_completion_runtime_blockers_use_nested_summary_and_real_causes(self) -> None:
        blockers = _tz_completion_runtime_blockers({
            "status": "fail",
            "summary": {"unsatisfied_item_count": 149},
            "blockers": [
                "semantic_evidence_quote_missing:phrase-1",
                "seo_coverage_target_not_met:high",
            ],
        })

        self.assertIn(
            "tz_completion_report_failed:unsatisfied_item_count=149",
            blockers,
        )
        self.assertFalse(any("unsatisfied_item_count=0" in row for row in blockers))
        self.assertTrue(any("semantic_evidence_quote_missing" in row for row in blockers))
        self.assertTrue(any("seo_coverage_target_not_met" in row for row in blockers))

    def test_managed_fitness_low_path_records_candidate_not_review(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = _managed_fitness_run(workspace)

            with patch(
                "super_uk_content.semantic_design.validate_normalized_intake",
                return_value={"status": "pass", "blockers": []},
            ):
                with patch(
                    "super_uk_content.run_pack.verify_run_integrity",
                    return_value={"status": "pass", "blockers": []},
                ), patch(
                    "super_uk_content.run_pack.next_action",
                    return_value={"action": "done", "terminal": True},
                ):
                    prepared = prepare_semantic_fitness_step(run_root)
                    repeated = prepare_semantic_fitness_step(run_root)
                    projection = read_data(prepared["primary_projection"])
                    draft_path = Path(prepared["primary_draft_output"])
                    write_json(draft_path, {"items": [{
                        "item_id": projection["items"][0]["item_id"],
                        "verdict": "KEEP",
                        "reason_codes": ["topic_relevant"],
                        "semantic_concept": "видимость сайта",
                        "reviewer_note": (
                            "Видимость сайта задаёт центральную тему материала."
                        ),
                    }]})
                    result = finalize_semantic_fitness_step(
                        run_root,
                        draft_path,
                    )

            attempt = result["attempt"]
            self.assertEqual(1, prepared["primary_item_count"])
            self.assertFalse(prepared["already_prepared"])
            self.assertTrue(repeated["already_prepared"])
            self.assertIn(
                "do_not_prepare_again",
                repeated["next_required_action"],
            )
            self.assertIn(
                "KEEP",
                prepared["primary_draft_contract"]
                ["allowed_reason_codes_by_verdict"],
            )
            recorded_candidate = read_data(run_root / attempt["candidate_ref"])
            self.assertEqual(
                "semantic_fitness_candidate",
                recorded_candidate["artifact_type"],
            )
            self.assertEqual("passed", attempt["decision"]["status"])
            self.assertNotIn("checker_run_id", attempt["checker"])
            self.assertEqual(
                "semantic_fitness_review",
                attempt["checker"]["semantic_fitness_review"]["artifact_type"],
            )

    def test_managed_fitness_high_path_requires_fresh_review_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = _managed_fitness_run(workspace)
            with patch(
                "super_uk_content.semantic_design.validate_normalized_intake",
                return_value={"status": "pass", "blockers": []},
            ):
                with patch(
                    "super_uk_content.run_pack.verify_run_integrity",
                    return_value={"status": "pass", "blockers": []},
                ), patch(
                    "super_uk_content.run_pack.next_action",
                    return_value={"action": "done", "terminal": True},
                ):
                    prepared = prepare_semantic_fitness_step(run_root)
                    projection = read_data(prepared["primary_projection"])
                    primary_path = Path(prepared["primary_draft_output"])
                    write_json(primary_path, {"items": [{
                        "item_id": projection["items"][0]["item_id"],
                        "verdict": "REVIEW",
                        "reason_codes": ["topic_relevance_uncertain"],
                        "semantic_concept": None,
                        "reviewer_note": (
                            "Видимость сайта требует независимого разрешения "
                            "в полном контексте задачи."
                        ),
                    }]})
                    pending = finalize_semantic_fitness_step(
                        run_root,
                        primary_path,
                    )
                    self.assertEqual(
                        "independent_review_required",
                        pending["status"],
                    )
                    independent_projection = read_data(
                        pending["independent_projection"]
                    )
                    independent_path = Path(pending["independent_review_output"])
                    write_json(independent_path, {"items": [{
                        "item_id": independent_projection["items"][0]["item_id"],
                        "verdict": "REVIEW",
                        "reason_codes": ["topic_relevance_uncertain"],
                        "semantic_concept": None,
                        "reviewer_note": (
                            "Видимость сайта оставлена без окончательного "
                            "решения."
                        ),
                    }]})
                    with self.assertRaisesRegex(
                        ValueError,
                        "independent_review_terminal_verdict_required",
                    ):
                        finalize_semantic_fitness_step(
                            run_root,
                            primary_path,
                            independent_review_path=independent_path,
                        )
                    write_json(independent_path, {"items": [{
                        "item_id": independent_projection["items"][0]["item_id"],
                        "verdict": "KEEP",
                        "reason_codes": ["topic_relevant"],
                        "semantic_concept": "видимость сайта",
                        "reviewer_note": (
                            "В полном контексте видимость сайта является "
                            "центральной темой."
                        ),
                    }]})
                    result = finalize_semantic_fitness_step(
                        run_root,
                        primary_path,
                        independent_review_path=independent_path,
                    )

            attempt = result["attempt"]
            self.assertEqual("passed", attempt["decision"]["status"])
            self.assertTrue(attempt["checker"]["independent"])
            self.assertIn("checker_run_id", attempt["checker"])
            self.assertTrue(
                attempt["checker"]["semantic_fitness_review"]
                ["independent_review_gate"]
                ["independent_review_required"]
            )

    def test_managed_semantic_output_reviews_keep_and_finalizes_tz(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root, content = _managed_output_run(workspace)
            prepared = prepare_semantic_output_step(run_root, content)

            state = read_data(
                run_root
                / "steps"
                / "verify-semantic-output"
                / "working"
                / "managed-preparation-1.json"
            )
            normalized_intake = read_data(run_root / state["intake_ref"])
            self.assertEqual(
                "normalized_semantic_intake",
                normalized_intake["artifact_type"],
            )
            self.assertIn("normalized-intake-1.json", state["intake_ref"])

            orchestration = prepared["review_orchestration"]
            self.assertTrue(prepared["main_agent_must_not_write_chunk_reviews"])
            self.assertEqual("fresh_subagent_chunks", orchestration["review_mode"])
            self.assertEqual(1, len(orchestration["chunks"]))
            chunk = orchestration["chunks"][0]
            self.assertIn(
                "non-empty reviewer_note",
                chunk["spawn_agent_call"]["message"],
            )
            projection = read_data(chunk["projection"])
            self.assertEqual([KEEP_ID], [row["item_id"] for row in projection["items"]])
            self.assertNotIn("full_input_inventory", projection)
            write_json(chunk["review_output"], {
                "reviewer_run_id": projection["reviewer_run_id"],
                "items": [{
                    "item_id": KEEP_ID,
                    "verdict": "COVERED",
                    "evidence_quote": "Отслеживание бренда в ответах AI",
                    "reviewer_note": (
                        "Финальный текст прямо описывает мониторинг упоминаний бренда."
                    ),
                }],
            })

            merged = merge_semantic_output_review_chunks(run_root)
            reviewed = read_data(merged["reviewed_coverage"])
            phrase = next(
                row for row in reviewed["rows"] if row["item_id"] == KEEP_ID
            )
            self.assertEqual("COVERED", phrase["semantic_review_verdict"])
            self.assertTrue(phrase["semantic_review_independent"])

            with patch(
                "super_uk_content.run_pack.record_step_attempt",
                return_value={"decision": {"status": "passed"}},
            ) as record, patch(
                "super_uk_content.run_pack.next_action",
                return_value={"action": "done", "terminal": True},
            ):
                result = finalize_semantic_output_step(run_root, content)

            reconciliation = read_data(result["reconciliation"])
            completion = read_data(result["completion_report"])
            self.assertEqual("pass", reconciliation["status"])
            self.assertEqual("pass", completion["status"])
            self.assertEqual("done", result["next_action"]["action"])
            dependency_ref = record.call_args.args[4][
                "semantic_completion_dependencies"
            ]["intake_ref"]
            self.assertEqual(state["intake_ref"], dependency_ref)

    def test_sentence_lemma_phrase_is_not_sent_to_model_review(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root, content = _managed_output_run(
                workspace,
                content_text=(
                    "# Мониторинг бренда\n\n"
                    "Упоминания бренда специалисты сначала собирают из разных "
                    "источников, очищают, сравнивают и только после этого запускают "
                    "мониторинг; видимость бренда измеряется отдельно.\n"
                ),
            )

            prepared = prepare_semantic_output_step(run_root, content)

            self.assertEqual(1, prepared["deterministic_closed_item_count"])
            self.assertEqual(0, prepared["model_review_concept_count"])
            self.assertEqual(
                "not_applicable_no_keep_phrases",
                prepared["review_mode"],
            )
            self.assertNotIn("review_orchestration", prepared)

    def test_contract_v2_intake_materializes_ledgers_and_repairs_legacy_copy(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / "runs" / "contract-v2"
            source_root = root / "steps" / "normalize-seo-tz-contract" / "source"
            source_root.mkdir(parents=True)
            source_manifest, hydrated = _contract_v2_bundle(source_root)

            materialized = _materialize_semantic_output_intake(
                root,
                1,
                hydrated,
                source_manifest,
            )
            self.assertEqual(
                hydrated,
                load_seomeat_tz_bundle(materialized, hydrate=True),
            )
            for descriptor in hydrated["ledgers"].values():
                self.assertTrue(
                    (materialized.parent / descriptor["path"]).is_file()
                )

            for descriptor in hydrated["ledgers"].values():
                (materialized.parent / descriptor["path"]).unlink()
            write_json(materialized, hydrated)
            legacy_file_sha256 = sha256_file(materialized)
            repaired = _materialize_semantic_output_intake(
                root,
                1,
                hydrated,
                source_manifest,
            )
            self.assertNotEqual(materialized, repaired)
            self.assertEqual(
                legacy_file_sha256,
                sha256_file(materialized),
            )
            self.assertEqual(
                hydrated,
                load_seomeat_tz_bundle(repaired, hydrate=True),
            )

    def test_contract_v2_semantic_finalize_reuses_canonical_source(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root, content = _managed_output_run(workspace)
            source_root = (
                run_root
                / "steps"
                / "normalize-seo-tz-contract"
                / "artifacts"
                / "candidate-1-bundle"
            )
            source_root.mkdir(parents=True)
            source_manifest, intake = _contract_v2_bundle(source_root)
            design = _design(intake)
            writer_pack = build_writer_ready_semantic_pack(intake, design)
            design_path = (
                run_root / "work" / "contract-v2-design.json"
            ).resolve()
            writer_pack_path = (
                run_root / "work" / "contract-v2-writer-pack.json"
            ).resolve()
            write_json(design_path, design)
            write_json(writer_pack_path, writer_pack)
            dependencies = {
                "intake": intake,
                "intake_path": source_manifest,
                "intake_sha256": sha256_file(source_manifest),
                "design": design,
                "design_path": design_path,
                "design_sha256": sha256_file(design_path),
                "writer_pack": writer_pack,
                "writer_pack_path": writer_pack_path,
                "writer_pack_sha256": sha256_file(writer_pack_path),
            }

            with patch(
                "super_uk_content.run_pack._semantic_output_dependencies",
                return_value=dependencies,
            ):
                prepared = prepare_semantic_output_step(run_root, content)
                chunk = prepared["review_orchestration"]["chunks"][0]
                projection = read_data(chunk["projection"])
                write_json(chunk["review_output"], {
                    "reviewer_run_id": projection["reviewer_run_id"],
                    "items": [{
                        "item_id": KEEP_ID,
                        "verdict": "COVERED",
                        "evidence_quote": "Отслеживание бренда в ответах AI",
                        "reviewer_note": (
                            "Финальный текст прямо описывает мониторинг "
                            "упоминаний бренда."
                        ),
                    }],
                })
                merge_semantic_output_review_chunks(run_root)
                with patch(
                    "super_uk_content.run_pack.record_step_attempt",
                    return_value={"decision": {"status": "passed"}},
                ), patch(
                    "super_uk_content.run_pack.next_action",
                    return_value={"action": "done", "terminal": True},
                ):
                    result = finalize_semantic_output_step(run_root, content)

            state = read_data(
                run_root
                / "steps"
                / "verify-semantic-output"
                / "working"
                / "managed-preparation-1.json"
            )
            materialized = run_root / state["intake_ref"]
            self.assertEqual(
                intake,
                load_seomeat_tz_bundle(materialized, hydrate=True),
            )
            self.assertEqual(
                "pass",
                read_data(result["completion_report"])["status"],
            )

    def test_final_review_repairs_missing_contract_v2_intake_ledgers(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / "runs" / "contract-v2-final"
            source_root = root / "steps" / "normalize-seo-tz-contract" / "source"
            source_root.mkdir(parents=True)
            source_manifest, hydrated = _contract_v2_bundle(source_root)

            working = root / "steps" / "verify-semantic-output" / "working"
            broken = working / "normalized-intake-1.json"
            write_json(broken, hydrated)
            design = root / "steps" / "analyze-semantic-architecture" / "design.json"
            writer_pack = root / "steps" / "design-semantic-strategy" / "pack.json"
            write_json(design, {"artifact_type": "semantic_design"})
            write_json(writer_pack, {"artifact_type": "writer_ready_semantic_pack"})
            dependencies = {
                "intake_ref": broken.relative_to(root).as_posix(),
                "design_ref": design.relative_to(root).as_posix(),
                "writer_pack_ref": writer_pack.relative_to(root).as_posix(),
            }
            canonical = {
                "intake": hydrated,
                "intake_path": source_manifest,
                "design_path": design,
                "writer_pack_path": writer_pack,
            }

            with patch(
                "super_uk_content.run_pack._semantic_output_dependencies",
                return_value=canonical,
            ):
                repaired = _final_review_semantic_intake_dependency(
                    root,
                    {"execution_number": 1},
                    dependencies,
                )

            self.assertNotEqual(broken, repaired)
            self.assertEqual(
                "normalized-intake-1-bundle.json",
                repaired.name,
            )
            self.assertEqual(
                hydrated,
                load_seomeat_tz_bundle(repaired, hydrate=True),
            )

    def test_final_review_migrates_generated_task_intake_dependency(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / "runs" / "generated-series"
            source = root / "steps" / "generate-seo-task" / "candidate.json"
            design = root / "steps" / "analyze-semantic-architecture" / "candidate.json"
            writer_pack = root / "steps" / "design-semantic-strategy" / "candidate.json"
            generated_task = {
                "artifact_type": "generated_seo_task",
                "version": 1,
                "requirements": [{
                    "id": "article-1",
                    "topic": "AI-краулеры и AI-переходы",
                    "intent": "informational",
                    "constraints": ["separate crawler and referral signals"],
                }],
                "blockers": [],
            }
            write_json(source, generated_task)
            write_json(design, {"artifact_type": "semantic_design"})
            write_json(writer_pack, {"artifact_type": "writer_ready_semantic_pack"})
            canonical_intake = _normalized_generated_seo_task_intake(
                generated_task,
                source_candidate_sha256=sha256_file(source),
            )
            dependencies = {
                "intake_ref": source.relative_to(root).as_posix(),
                "design_ref": design.relative_to(root).as_posix(),
                "writer_pack_ref": writer_pack.relative_to(root).as_posix(),
            }
            canonical = {
                "intake": canonical_intake,
                "intake_path": source,
                "design_path": design,
                "writer_pack_path": writer_pack,
            }

            with patch(
                "super_uk_content.run_pack._semantic_output_dependencies",
                return_value=canonical,
            ):
                migrated = _final_review_semantic_intake_dependency(
                    root,
                    {"execution_number": 2},
                    dependencies,
                )

            self.assertEqual("normalized-intake-2.json", migrated.name)
            self.assertEqual(canonical_intake, read_data(migrated))

    def test_managed_semantic_output_rejects_nonliteral_evidence_quote(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root, content = _managed_output_run(workspace)
            prepared = prepare_semantic_output_step(run_root, content)
            chunk = prepared["review_orchestration"]["chunks"][0]
            projection = read_data(chunk["projection"])
            write_json(chunk["review_output"], {
                "reviewer_run_id": projection["reviewer_run_id"],
                "items": [{
                    "item_id": KEEP_ID,
                    "verdict": "COVERED",
                    "evidence_quote": "В тексте якобы есть этот пересказ",
                    "reviewer_note": "Перефразированное свидетельство нельзя принять.",
                }],
            })

            with self.assertRaisesRegex(
                ValueError,
                "semantic_output_review_batch_invalid",
            ):
                merge_semantic_output_review_chunks(run_root)
            report = read_data(
                run_root
                / "steps"
                / "verify-semantic-output"
                / "working"
                / "review-merge-errors-1.json"
            )
            self.assertEqual(
                [KEEP_ID],
                report["errors"]["invalid_evidence_quote"],
            )

    def test_managed_semantic_output_reports_missing_notes_in_one_batch(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root, content = _managed_output_run(workspace)
            prepared = prepare_semantic_output_step(run_root, content)
            chunk = prepared["review_orchestration"]["chunks"][0]
            projection = read_data(chunk["projection"])
            write_json(chunk["review_output"], {
                "reviewer_run_id": projection["reviewer_run_id"],
                "items": [{
                    "item_id": KEEP_ID,
                    "verdict": "COVERED",
                    "evidence_quote": "Отслеживание бренда в ответах AI",
                }],
            })

            with self.assertRaisesRegex(
                ValueError,
                "missing_reviewer_note=1",
            ):
                merge_semantic_output_review_chunks(run_root)
            report = read_data(
                run_root
                / "steps"
                / "verify-semantic-output"
                / "working"
                / "review-merge-errors-1.json"
            )
            self.assertEqual(
                [KEEP_ID],
                report["errors"]["missing_reviewer_note"],
            )


if __name__ == "__main__":
    unittest.main()

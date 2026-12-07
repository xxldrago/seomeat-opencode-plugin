from __future__ import annotations

from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SKILL_ROOT = Path(__file__).resolve().parents[3]
os.environ.setdefault("SUPER_UK_SYSTEM_ROOT", str(SKILL_ROOT / "references" / "system"))

from super_uk_content.project_pack import (  # noqa: E402
    create_run_pack,
    init_project,
    load_project_pack,
    save_project_brief,
    validate_editorial_intents,
)
from super_uk_content.routing import build_route_plan  # noqa: E402
from super_uk_content.run_pack import (  # noqa: E402
    _legacy_series_plan_matches_atomic_state,
    _migrate_writer_series_input,
    _series_atomic_state_review_retry,
    _series_pack_for_run,
    _series_plan_runtime_attestation,
    _series_final_quality_evidence_retry_required,
    _series_retry_uses_unchanged_writer_candidate,
    _writer_preparation_projection,
    _writer_required_inputs,
    finalize_series_final_quality,
    finalize_series_review,
    next_action,
    prepare_series_review,
    submit_series_review,
    verify_run_integrity,
)
from super_uk_content.series import (  # noqa: E402
    build_series_report_binding,
    diff_series_structure,
    normalize_series_item_request,
    persist_series_state_atomic,
    shared_structure_approval_sha256,
    shared_structure_sha256,
    validate_series_pack,
    verify_content_series,
    verify_series_structure,
)
from super_uk_content.utils import (  # noqa: E402
    read_data,
    sha256_file,
    stable_hash,
    write_json,
    write_yaml,
)


def _series_pack() -> dict:
    pack = {
        "series_id": "service-pages",
        "series_type": "thematic",
        "fact_core": ["Общие подтвержденные определения можно использовать повторно."],
        "reuse_policy": {
            "facts": "allowed_with_source",
            "structure": "shared_required",
            "block_types": "shared_required",
            "wording": "unique_per_item",
            "headings": "unique_per_item",
        },
        "shared_structure": {
            "structure_id": "service-page-v1",
            "version": 1,
            "blocks": [
                {
                    "block_id": "context",
                    "block_type": "introduction",
                    "purpose": "Обозначить задачу читателя",
                    "level": 2,
                    "required": True,
                },
                {
                    "block_id": "decision",
                    "block_type": "criteria",
                    "purpose": "Объяснить критерии решения",
                    "level": 2,
                    "required": True,
                },
            ],
        },
        "business_claims": [],
        "canonical_owners": {
            "medical_service_demand": "clinic",
            "catalog_product_demand": "store",
        },
        "items": [
            {
                "id": "clinic",
                "proposed_target_url": "/seo/clinic",
                "target_state": "new",
                "target_state_evidence": {
                    "source": "user",
                    "ref": "conversation:test-series",
                },
                "page_type": "article",
                "title": "Как клинике выстроить поиск пациентов",
                "intent": "choose",
                "reader_job": "понять путь пациента от симптома до записи",
                "query_cluster": ["поиск пациентов клиника"],
                "semantic_owners": ["медицинский спрос", "доверие к врачу"],
                "excluded_sibling_scopes": ["каталог товаров"],
                "angle": "решение для медицинской организации",
                "heading_plan": [
                    {"block_id": "context", "heading": "Где клиника теряет обращения из поиска"},
                    {"block_id": "decision", "heading": "Как оценить путь пациента до записи"},
                ],
                "producer_run_id": "producer-clinic",
            },
            {
                "id": "store",
                "proposed_target_url": "/seo/store",
                "target_state": "new",
                "target_state_evidence": {
                    "source": "user",
                    "ref": "conversation:test-series",
                },
                "page_type": "article",
                "title": "Как магазину развивать органические продажи",
                "intent": "choose",
                "reader_job": "выбрать категории с потенциалом роста продаж",
                "query_cluster": ["органические продажи магазин"],
                "semantic_owners": ["категорийный спрос", "карточка товара"],
                "excluded_sibling_scopes": ["медицинские услуги"],
                "angle": "решение для товарного каталога",
                "heading_plan": [
                    {"block_id": "context", "heading": "Почему каталог не собирает товарный спрос"},
                    {"block_id": "decision", "heading": "Какие категории развивать в первую очередь"},
                ],
                "producer_run_id": "producer-store",
            },
        ],
    }
    pack["approved_structure_sha256"] = shared_structure_sha256(pack)
    pack["approved_structure_approval_sha256"] = shared_structure_approval_sha256(pack)
    return pack


def _contents() -> dict[str, str]:
    return {
        "clinic": """# Как клинике выстроить поиск пациентов

## Где клиника теряет обращения из поиска

Пациент формулирует проблему иначе, чем врач. Страница проводит его от симптома к выбору специалиста.

## Как оценить путь пациента до записи

Сопоставьте спрос с направлениями врачей, затем проверьте доверие, навигацию и форму записи.
""",
        "store": """# Как магазину развивать органические продажи

## Почему каталог не собирает товарный спрос

Покупатель начинает с характеристик и сценария использования. Фильтры должны собирать маршрут выбора.

## Какие категории развивать в первую очередь

Сравните ассортимент, маржинальность и остатки, затем соберите приоритет товарных разделов.
""",
    }


def _passing_review(candidate: dict) -> dict:
    within = []
    for index, pair in enumerate(candidate["within_page_h2_pairs"], start=1):
        within.append({
            "pair_id": pair["pair_id"],
            "left_id": pair["left_id"],
            "right_id": pair["right_id"],
            "classification": "distinct",
            "pair_specific_note": f"Внутренняя пара {index} решает разные этапы задачи читателя этой страницы.",
        })
    cross = []
    for index, pair in enumerate(candidate["cross_page_differentiation_pairs"], start=1):
        cross.append({
            "pair_id": pair["pair_id"],
            "left_id": pair["left_id"],
            "right_id": pair["right_id"],
            "classification": "distinct",
            "pair_specific_note": f"Межстраничная пара {index} различается reader job, отраслевым углом и смыслом текста.",
        })
    return {
        "checker_run_id": "portfolio-checker",
        "candidate_sha256": candidate["final_portfolio_candidate_sha256"],
        "independent": True,
        "unresolved_blockers": [],
        "reviewed_item_ids": ["clinic", "store"],
        "producer_run_ids": ["producer-clinic", "producer-store"],
        "within_page_judgments": within,
        "cross_page_judgments": cross,
        "agent_verdict": "pass",
    }


class CanonicalSeriesV15Test(unittest.TestCase):
    def test_series_plan_must_match_current_atomic_revision(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            root = workspace / "runs" / "series-plan"
            root.mkdir(parents=True)
            pack = _series_pack()
            persist_series_state_atomic(
                workspace / "series" / pack["series_id"],
                pack,
            )
            candidate = workspace / "series-pack.json"
            write_json(candidate, pack)

            attestation = _series_plan_runtime_attestation(root, candidate)

            self.assertEqual("pass", attestation["status"])
            self.assertEqual([], attestation["blockers"])
            drifted = deepcopy(pack)
            drifted["canonical_owners"] = {
                "external_scope": "outside-series-page"
            }
            write_json(candidate, drifted)
            rejected = _series_plan_runtime_attestation(root, candidate)
            self.assertEqual("fail", rejected["status"])
            self.assertIn(
                "series_pack:canonical_owner_registry_invalid:"
                "external_scope:outside-series-page",
                rejected["blockers"],
            )
            self.assertIn(
                "series_pack_not_current_atomic_revision",
                rejected["blockers"],
            )

    def test_legacy_series_plan_recovers_only_from_matching_atomic_state(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            root = workspace / "runs" / "legacy-series"
            root.mkdir(parents=True)
            current = _series_pack()
            persist_series_state_atomic(
                workspace / "series" / current["series_id"],
                current,
            )
            legacy = deepcopy(current)
            legacy.setdefault("canonical_owners", {})[
                "external_scope"
            ] = "outside-series-page"
            for item in legacy["items"]:
                item.pop("producer_run_id", None)
            self.assertTrue(
                _legacy_series_plan_matches_atomic_state(legacy, current)
            )
            candidate = (
                root
                / "steps"
                / "plan-content-series"
                / "artifacts"
                / "candidate-1.json"
            )
            write_json(candidate, legacy)
            write_yaml(
                root / "steps" / "plan-content-series" / "attempt-1.yaml",
                {
                    "execution_number": 1,
                    "candidate_ref": candidate.relative_to(root).as_posix(),
                    "candidate_sha256": sha256_file(candidate),
                    "decision": {"status": "passed"},
                },
            )

            resolved, resolved_path, _, binding = _series_pack_for_run(root)

            self.assertEqual(stable_hash(current), stable_hash(resolved))
            self.assertTrue(binding["recovered_legacy_plan"])
            self.assertEqual("recovered", binding["status"])
            self.assertIn("checks/series-state", resolved_path.as_posix())
            changed = deepcopy(legacy)
            changed["items"][0]["title"] = "Unexpected changed title"
            write_json(candidate, changed)
            write_yaml(
                root / "steps" / "plan-content-series" / "attempt-1.yaml",
                {
                    "execution_number": 1,
                    "candidate_ref": candidate.relative_to(root).as_posix(),
                    "candidate_sha256": sha256_file(candidate),
                    "decision": {"status": "passed"},
                },
            )
            with self.assertRaisesRegex(
                ValueError,
                "series_plan_atomic_state_mismatch",
            ):
                _series_pack_for_run(root)

    def test_atomic_series_recovery_reopens_review_without_text_change(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            root = workspace / "runs" / "series-retry"
            root.mkdir(parents=True)
            candidate = workspace / "portfolio.md"
            candidate.write_text("# Portfolio\n", encoding="utf-8")
            candidate_sha256 = sha256_file(candidate)
            attempt = {
                "decision": {"status": "repair_required"},
                "checker": {
                    "portfolio_document_sha256": candidate_sha256,
                    "unresolved_blockers": [
                        "canonical_owner_registry_invalid:external:outside",
                        "series_report_binding:"
                        "series_final_portfolio_report_not_pass",
                    ],
                },
            }
            binding = {
                "status": "recovered",
                "state_sha256": "a" * 64,
            }
            writer_attempt = {"candidate_sha256": candidate_sha256}
            with patch(
                "super_uk_content.run_pack._series_pack_for_run",
                return_value=(_series_pack(), candidate, {}, binding),
            ), patch(
                "super_uk_content.run_pack._latest_writer_source_candidate",
                return_value=(writer_attempt, candidate),
            ), patch(
                "super_uk_content.run_pack._candidate_objective_report",
                return_value={"status": "pass", "blockers": []},
            ), patch(
                "super_uk_content.run_pack._series_portfolio_sections",
                return_value=(_contents(), []),
            ), patch(
                "super_uk_content.run_pack.verify_content_series",
                return_value={
                    "status": "needs_independent_review",
                    "blockers": [],
                },
            ):
                retry = _series_atomic_state_review_retry(root, attempt)

            self.assertIsNotNone(retry)
            self.assertFalse(retry["candidate_change_required"])
            self.assertTrue(retry["portfolio_reviewer_relaunch_required"])
            unrelated = deepcopy(attempt)
            unrelated["checker"]["unresolved_blockers"].append(
                "cross_page_duplicate:clinic:store"
            )
            self.assertIsNone(
                _series_atomic_state_review_retry(root, unrelated)
            )

    def test_series_final_quality_evidence_failure_retries_without_text_repair(
        self,
    ) -> None:
        attempt = {
            "execution_number": 1,
            "candidate_sha256": "a" * 64,
            "checker": {
                "agent_verdict": "pass",
                "deterministic_verdict": "pass",
                "full_material_verdict": "pass",
                "full_material_blockers": [],
                "series_portfolio_reuse_attested": True,
                "unresolved_blockers": [
                    "evidence:semantic_completion:"
                    "tz_completion_report_rebuild_failed:"
                    "tz_completion_writer_pack_blocked"
                ],
            },
            "decision": {
                "status": "repair_required",
                "blocker_codes": ["unresolved_checker_blockers"],
            },
        }
        self.assertTrue(_series_final_quality_evidence_retry_required(attempt))
        exhausted_contract_v2 = deepcopy(attempt)
        exhausted_contract_v2["decision"] = {
            "status": "blocked",
            "blocker_codes": ["unresolved_checker_blockers"],
        }
        exhausted_contract_v2["checker"]["unresolved_blockers"] = [
            "evidence:semantic_completion:"
            "tz_completion_report_rebuild_failed:"
            "tz_completion_full_semantic_dependencies_required",
            "evidence:semantic_completion_contract_v2_bundle_invalid:"
            "semantic_completion.intake_ref:FileNotFoundError",
            "evidence:semantic_completion_dependency_missing:intake_ref",
        ]
        self.assertTrue(
            _series_final_quality_evidence_retry_required(
                exhausted_contract_v2
            )
        )
        unrelated_evidence = deepcopy(exhausted_contract_v2)
        unrelated_evidence["checker"]["unresolved_blockers"].append(
            "evidence:semantic_completion_dependency_missing:design_ref"
        )
        self.assertFalse(
            _series_final_quality_evidence_retry_required(unrelated_evidence)
        )
        unchanged_series_attempt = deepcopy(attempt)
        unchanged_series_attempt["checker"]["portfolio_document_sha256"] = (
            "b" * 64
        )
        self.assertTrue(
            _series_retry_uses_unchanged_writer_candidate(
                [unchanged_series_attempt],
                "b" * 64,
            )
        )

        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            root = workspace / "runs" / "series-retry"
            candidate = workspace / "portfolio.md"
            candidate.parent.mkdir(parents=True)
            candidate.write_text("# Portfolio\n", encoding="utf-8")
            write_yaml(root / "route-card.yaml", {"steps": [
                {"id": "verify-content-series", "status": "pending"},
                {"id": "final-quality-check", "status": "pending"},
            ]})
            write_yaml(root / "status.yaml", {
                "status": "in_progress",
                "current_step": "final-quality-check",
                "blocked_steps": [],
            })
            attempt_path = root / "steps" / "final-quality-check" / "attempt-1.yaml"
            write_yaml(attempt_path, attempt)

            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ), patch(
                "super_uk_content.run_pack._repair_legacy_content_revision_invalidation",
                return_value=None,
            ), patch(
                "super_uk_content.run_pack._latest_writer_source_candidate",
                return_value=(attempt, candidate),
            ):
                action = next_action(root)

            self.assertEqual("execute_step", action["action"])
            self.assertFalse(
                action["runtime_evidence_retry"]["candidate_change_required"]
            )
            self.assertIn(
                "series-final-quality-finalize",
                action["step_guide"]["recording"]["recommended_command"],
            )

    def test_writer_receives_exact_series_pack_and_migrates_open_preparation(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            write_yaml(root / "route-card.yaml", {"steps": [
                {"id": "plan-content-series", "status": "pending"},
                {"id": "write-content", "status": "pending"},
                {"id": "edit-content", "status": "pending"},
            ]})
            step_ids = [
                "build-content-blueprint",
                "apply-standalone-context",
                "research-evidence",
                "compile-writer-policy-bundle",
                "plan-content-series",
                "design-semantic-strategy",
            ]
            bindings: dict[str, tuple[dict, Path]] = {}
            for index, step_id in enumerate(step_ids, start=1):
                path = root / "artifacts" / f"{step_id}.json"
                payload = (
                    {"bundle_sha256": "b" * 64}
                    if step_id == "compile-writer-policy-bundle"
                    else {"step": step_id}
                )
                write_json(path, payload)
                bindings[step_id] = ({
                    "candidate_sha256": sha256_file(path),
                    "decision": {"status": "passed"},
                }, path)

            def latest(_root: Path, candidates: tuple[str, ...]):
                return next(
                    (bindings[step] for step in candidates if step in bindings),
                    None,
                )

            with patch(
                "super_uk_content.run_pack._latest_passed_candidate_info",
                side_effect=latest,
            ), patch(
                "super_uk_content.run_pack._semantic_strategy_runtime_binding",
                return_value=("s" * 64, None, []),
            ), patch(
                "super_uk_content.run_pack.validate_writer_policy_bundle",
                return_value={"status": "pass", "blockers": []},
            ):
                paths, hashes = _writer_required_inputs(root)

            series_path = bindings["plan-content-series"][1]
            self.assertEqual(str(series_path), paths["series_pack"])
            self.assertEqual(sha256_file(series_path), hashes["series_pack"])

            preparation = {
                "schema_version": 1,
                "artifact_type": "writer_generation_preparation",
                "step_id": "write-content",
                "execution_number": 1,
                "candidate": str(root / "draft.md"),
                "input_paths": {key: value for key, value in paths.items()
                                if key != "series_pack"},
                "input_hashes": {key: value for key, value in hashes.items()
                                 if key != "series_pack"},
            }
            preparation["preparation_sha256"] = stable_hash(preparation)
            with patch(
                "super_uk_content.run_pack._writer_required_inputs",
                return_value=(paths, hashes),
            ):
                migrated, changed = _migrate_writer_series_input(
                    root, preparation
                )

            self.assertTrue(changed)
            self.assertEqual(str(series_path), migrated["input_paths"]["series_pack"])
            self.assertEqual(
                sha256_file(series_path), migrated["input_hashes"]["series_pack"]
            )
            projection = _writer_preparation_projection(migrated)
            self.assertEqual(
                "series_pack.items order",
                projection["series_candidate_contract"]["member_order"],
            )
            self.assertTrue(projection["series_candidate_contract"]["one_h1_per_item"])

    def test_one_shared_structure_and_unique_heading_wording(self) -> None:
        pack = _series_pack()
        self.assertEqual([], validate_series_pack(pack))
        self.assertEqual("pass", verify_series_structure(pack)["status"])
        changed = deepcopy(pack)
        changed["items"][0]["blocks"] = [{"block_type": "special"}]
        self.assertIn("item_specific_structure_forbidden:clinic:blocks", validate_series_pack(changed))
        changed = deepcopy(pack)
        changed["items"][1]["heading_plan"][0]["heading"] = changed["items"][0]["heading_plan"][0]["heading"]
        self.assertIn("duplicate_heading_wording:context:clinic:store", validate_series_pack(changed))

    def test_user_requested_shared_headings_preserve_pair_review(self) -> None:
        pack = _series_pack()
        old = pack["items"][1]["heading_plan"][0]["heading"]
        shared = pack["items"][0]["heading_plan"][0]["heading"]
        pack["items"][1]["heading_plan"][0]["heading"] = shared
        pack["reuse_policy"]["headings"] = "shared_by_request"
        self.assertTrue(any("duplicate_heading_wording" in b for b in validate_series_pack(pack)))
        pack["reuse_policy"]["heading_request_ref"] = "inputs/request.md#same-headings"
        self.assertEqual([], validate_series_pack(pack))
        contents = _contents()
        contents["store"] = contents["store"].replace(old, shared)
        candidate = verify_content_series(pack, contents)
        self.assertEqual("needs_independent_review", candidate["status"])
        self.assertEqual(2, candidate["expected_within_page_h2_pair_count"])
        self.assertEqual(1, candidate["expected_cross_page_pair_count"])
        self.assertFalse(any("duplicate_heading_wording" in b for b in candidate["blockers"]))
        final = verify_content_series(pack, contents, independent_review=_passing_review(candidate))
        self.assertEqual("pass", final["status"])
        changed = deepcopy(pack)
        changed["items"][1]["title"] = changed["items"][0]["title"]
        self.assertTrue(any("duplicate_series_title" in b for b in validate_series_pack(changed)))

    def test_final_report_combines_all_within_h2_and_cross_page_pairs(self) -> None:
        pack = _series_pack()
        candidate = verify_content_series(pack, _contents())
        self.assertEqual("series_final_portfolio_report", candidate["artifact_type"])
        self.assertEqual("needs_independent_review", candidate["status"])
        self.assertEqual(2, candidate["expected_within_page_h2_pair_count"])
        self.assertEqual(2, len(candidate["within_page_h2_pairs"]))
        self.assertEqual(1, candidate["expected_cross_page_pair_count"])
        self.assertEqual(1, len(candidate["cross_page_differentiation_pairs"]))
        final = verify_content_series(pack, _contents(), independent_review=_passing_review(candidate))
        self.assertEqual("pass", final["status"])
        self.assertEqual(2, final["checked_within_page_h2_pair_count"])
        self.assertEqual(1, final["checked_cross_page_pair_count"])
        self.assertTrue(final["report_topology"]["within_and_cross_page_checks_combined_in_report_2"])

    def test_english_semantic_owner_ids_do_not_collapse_to_empty_collision(self) -> None:
        pack = _series_pack()
        pack["items"][0]["semantic_owners"] = ["event_meaning", "referrer_signal"]
        pack["items"][1]["semantic_owners"] = ["access_control", "waf_validation"]

        report = verify_content_series(pack, _contents())

        cross_pair = report["cross_page_differentiation_pairs"][0]
        self.assertEqual(0.0, cross_pair["scores"]["semantic"])
        self.assertNotIn("semantic", cross_pair["blockers"])

    def test_matching_english_semantic_owner_ids_remain_a_collision(self) -> None:
        pack = _series_pack()
        pack["items"][0]["semantic_owners"] = ["shared_owner"]
        pack["items"][1]["semantic_owners"] = ["SHARED_OWNER"]

        report = verify_content_series(pack, _contents())

        cross_pair = report["cross_page_differentiation_pairs"][0]
        self.assertEqual(1.0, cross_pair["scores"]["semantic"])
        self.assertIn("semantic", cross_pair["blockers"])

    def test_incomplete_writer_portfolio_opens_managed_series_repair(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            root = workspace / "runs" / "incomplete-series"
            root.mkdir(parents=True)
            write_json(root / "request.yaml", {
                "operation": "series",
                "language": "ru",
            })
            pack = _series_pack()
            pack_path = (
                root
                / "steps"
                / "plan-content-series"
                / "artifacts"
                / "candidate-1.json"
            )
            write_json(pack_path, pack)
            write_yaml(
                root / "steps" / "plan-content-series" / "attempt-1.yaml",
                {
                    "execution_number": 1,
                    "candidate_ref": pack_path.relative_to(root).as_posix(),
                    "candidate_sha256": sha256_file(pack_path),
                    "decision": {"status": "passed"},
                },
            )
            candidate = workspace / "portfolio.md"
            candidate.write_text(_contents()["clinic"], encoding="utf-8")
            writer_artifact = (
                root
                / "steps"
                / "write-content"
                / "artifacts"
                / "candidate-1.md"
            )
            writer_artifact.parent.mkdir(parents=True)
            writer_artifact.write_bytes(candidate.read_bytes())
            write_yaml(
                root / "steps" / "write-content" / "attempt-1.yaml",
                {
                    "execution_number": 1,
                    "candidate_ref": writer_artifact.relative_to(root).as_posix(),
                    "candidate_sha256": sha256_file(writer_artifact),
                    "decision": {"status": "passed"},
                },
            )
            write_yaml(root / "status.yaml", {
                "status": "in_progress",
                "current_step": "verify-content-series",
                "blocked_steps": [],
            })
            identities = [
                {"execution_id": "series-producer", "token": "producer-token"},
                {"execution_id": "series-checker", "token": "checker-token"},
            ]
            with patch(
                "super_uk_content.run_pack._issue_automatic_execution_identity",
                side_effect=identities,
            ):
                prepared = prepare_series_review(root, candidate)

            self.assertEqual("fail", prepared["deterministic_status"])
            self.assertEqual(
                "run_series_finalize",
                prepared["next_required_action"],
            )
            self.assertIn(
                "series_objective_member_missing:store",
                prepared["deterministic_blockers"],
            )
            self.assertIsNone(prepared["required_host_recipient"])

            with patch(
                "super_uk_content.run_pack.record_step_attempt",
                return_value={"decision": {"status": "repair_required"}},
            ) as record, patch(
                "super_uk_content.run_pack.next_action",
                return_value={"next_step": "verify-content-series"},
            ):
                finalized = finalize_series_review(root, candidate)

            self.assertEqual("fail", finalized["portfolio_status"])
            checker_payload = record.call_args.args[4]
            self.assertIn(
                "series_objective_member_missing:store",
                checker_payload["unresolved_blockers"],
            )

    def test_managed_portfolio_review_is_reused_by_final_quality(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            root = workspace / "runs" / "series-material"
            root.mkdir(parents=True)
            write_json(root / "request.yaml", {
                "operation": "series",
                "language": "ru",
            })
            pack = _series_pack()
            pack_path = (
                root
                / "steps"
                / "plan-content-series"
                / "artifacts"
                / "candidate-1.json"
            )
            write_json(pack_path, pack)
            write_yaml(
                root / "steps" / "plan-content-series" / "attempt-1.yaml",
                {
                    "execution_number": 1,
                    "candidate_ref": pack_path.relative_to(root).as_posix(),
                    "candidate_sha256": sha256_file(pack_path),
                    "decision": {"status": "passed"},
                },
            )
            candidate = workspace / "portfolio.md"
            candidate.write_text(
                _contents()["clinic"].strip()
                + "\n\n"
                + _contents()["store"].strip()
                + "\n",
                encoding="utf-8",
            )
            writer_artifact = (
                root
                / "steps"
                / "write-content"
                / "artifacts"
                / "candidate-1.md"
            )
            writer_artifact.parent.mkdir(parents=True)
            writer_artifact.write_bytes(candidate.read_bytes())
            write_yaml(
                root / "steps" / "write-content" / "attempt-1.yaml",
                {
                    "execution_number": 1,
                    "candidate_ref": writer_artifact.relative_to(root).as_posix(),
                    "candidate_sha256": sha256_file(writer_artifact),
                    "decision": {"status": "passed"},
                },
            )
            write_yaml(root / "status.yaml", {
                "status": "in_progress",
                "current_step": "verify-content-series",
                "blocked_steps": [],
            })
            identities = [
                {"execution_id": "series-producer", "token": "producer-token"},
                {"execution_id": "series-checker", "token": "checker-token"},
            ]
            with patch(
                "super_uk_content.run_pack._issue_automatic_execution_identity",
                side_effect=identities,
            ):
                prepared = prepare_series_review(root, candidate)

            self.assertEqual(
                "call_functions.collaboration.spawn_agent",
                prepared["next_required_action"],
            )
            matrix = read_data(Path(prepared["portfolio_candidate"]))
            review = _passing_review(matrix)
            review["checker_run_id"] = "series-checker"
            write_json(Path(prepared["review_output"]), review)
            submission = submit_series_review(root, prepared["review_output"])
            self.assertEqual("pass", submission["portfolio_status"])

            with patch(
                "super_uk_content.run_pack.record_step_attempt",
                return_value={"decision": {"status": "passed"}},
            ) as record, patch(
                "super_uk_content.run_pack.next_action",
                return_value={"next_step": "final-quality-check"},
            ):
                finalized = finalize_series_review(root, candidate)
            self.assertEqual("pass", finalized["portfolio_status"])
            checker_payload = record.call_args.args[4]
            self.assertTrue(checker_payload["fresh_subagent_review_attested"])
            self.assertEqual(
                "pass",
                checker_payload["series_report_binding"]["status"],
            )

            report_path = Path(finalized["portfolio_report"])
            write_yaml(
                root / "steps" / "verify-content-series" / "attempt-1.yaml",
                {
                    "execution_number": 1,
                    "candidate_ref": report_path.relative_to(root.resolve()).as_posix(),
                    "candidate_sha256": sha256_file(report_path),
                    "checker": {"checker_run_id": "series-checker"},
                    "decision": {"status": "passed"},
                },
            )
            write_yaml(root / "route-card.yaml", {"steps": [
                {"id": "write-content", "status": "pending"},
                {"id": "verify-semantic-output", "status": "pending"},
                {"id": "verify-content-series", "status": "pending"},
                {"id": "final-quality-check", "status": "pending"},
            ]})
            write_yaml(root / "status.yaml", {
                "status": "in_progress",
                "current_step": "final-quality-check",
                "blocked_steps": [],
            })
            final_identities = [
                {"execution_id": "final-producer", "token": "producer-token"},
                {"execution_id": "final-checker", "token": "checker-token"},
            ]
            with patch(
                "super_uk_content.run_pack._final_review_evidence_inputs",
                return_value={
                    "structure_report": str(Path(finalized["structure_report"])),
                    "semantic_completion_report": str(report_path),
                },
            ), patch(
                "super_uk_content.run_pack._issue_automatic_execution_identity",
                side_effect=final_identities,
            ), patch(
                "super_uk_content.run_pack.record_step_attempt",
                return_value={"decision": {"status": "passed"}},
            ) as final_record, patch(
                "super_uk_content.run_pack.next_action",
                return_value={"action": "done"},
            ):
                final_quality = finalize_series_final_quality(root, candidate)

            self.assertFalse(
                final_quality["second_independent_content_reviewer_launched"]
            )
            final_checker = final_record.call_args.args[4]
            self.assertTrue(final_checker["series_portfolio_reuse_attested"])
            self.assertEqual(
                "series-checker",
                final_checker["series_portfolio_checker_run_id"],
            )

    def test_final_review_rejects_missing_pair_and_generic_fallback_note(self) -> None:
        pack = _series_pack()
        candidate = verify_content_series(pack, _contents())
        review = _passing_review(candidate)
        review["within_page_judgments"] = review["within_page_judgments"][:1]
        checked = verify_content_series(pack, _contents(), independent_review=review)
        self.assertTrue(any("within_page_pair_coverage_incomplete" in value for value in checked["independent_review"]["validation_blockers"]))

        review = _passing_review(candidate)
        review["cross_page_judgments"][0]["pair_specific_note"] = "всё остальное KEEP"
        checked = verify_content_series(pack, _contents(), independent_review=review)
        self.assertTrue(any("cross_page_pair_specific_note_missing" in value for value in checked["independent_review"]["validation_blockers"]))

    def test_two_physical_reports_are_shared_by_all_member_runs(self) -> None:
        pack = _series_pack()
        structure = verify_series_structure(pack)
        candidate = verify_content_series(pack, _contents())
        final = verify_content_series(pack, _contents(), independent_review=_passing_review(candidate))
        binding = build_series_report_binding(pack, structure, final)
        self.assertEqual("pass", binding["status"])
        self.assertEqual(2, binding["actual_report_count"])
        self.assertEqual(0, binding["individual_member_report_count"])
        self.assertEqual(4, binding["suppressed_member_report_count"])
        self.assertEqual(6, binding["would_be_report_count_without_shared_scope"])
        self.assertEqual(1, len({row["shared_structure_report_sha256"] for row in binding["member_bindings"].values()}))
        self.assertEqual(1, len({row["shared_final_portfolio_report_sha256"] for row in binding["member_bindings"].values()}))

        for item in pack["items"]:
            request = normalize_series_item_request(pack, item)
            plan = build_route_plan(request)
            self.assertEqual(0, plan["series_redundancy"]["local_report_count"])
            gated = {
                step["id"]: step
                for step in plan["steps"]
                if step["id"] in {"build-content-blueprint", "final-quality-check"}
            }
            self.assertTrue(all(step["local_redundancy_gate_suppressed"] for step in gated.values()))
            self.assertTrue(all(not step["dedicated_subagent_required"] for step in gated.values()))

        with tempfile.TemporaryDirectory() as directory:
            run_root = Path(directory) / "standalone-series"
            request = normalize_series_item_request(pack, pack["items"][0])
            plan = build_route_plan(request, project_root=run_root)
            created = create_run_pack(run_root, "producer-clinic", request, plan)
            integrity = verify_run_integrity(created["run_root"])
            self.assertEqual("pass", integrity["status"], integrity.get("blockers"))
            resolution = read_data(Path(created["run_root"]) / "inputs" / "route-resolution.json")
            self.assertEqual(0, resolution["series_redundancy"]["local_report_count"])

        coordinator = build_route_plan({
            "family": "article",
            "operation": "series",
            "series_id": pack["series_id"],
            "topic": "Серия сервисных страниц",
        })
        self.assertEqual(2, coordinator["series_redundancy"]["actual_report_count"])

    def test_create_update_and_scoped_business_claims(self) -> None:
        pack = _series_pack()
        pack["series_type"] = "commercial"
        pack["items"][0].update({
            "target_state": "existing",
            "current_content_snapshot_ref": "inputs/current-clinic.md",
            "cta": "Оставить заявку",
        })
        pack["items"][1].update({"cta": "Запросить расчет"})
        pack["business_claims"] = [{
            "claim_id": "clinic-price",
            "claim_type": "price",
            "value": "от 60 000 рублей",
            "scope": "items",
            "applies_to_item_ids": ["clinic"],
            "evidence_refs": ["evidence:clinic-offer"],
        }]
        request = normalize_series_item_request(pack, pack["items"][0])
        self.assertEqual("update", request["operation"])
        self.assertTrue(request["business_claims_required"])
        self.assertEqual(["clinic-price"], [claim["claim_id"] for claim in request["resolved_business_claims"]])
        self.assertEqual([], normalize_series_item_request(pack, pack["items"][1])["resolved_business_claims"])
        pack["fact_core"].append("Стоимость начинается от 60 000 рублей.")
        self.assertIn("unscoped_price_in_fact_core:2", validate_series_pack(pack))

    def test_unknown_target_never_silently_defaults_to_create(self) -> None:
        pack = _series_pack()
        item = deepcopy(pack["items"][0])
        item["target_state"] = "unknown"
        with self.assertRaisesRegex(ValueError, "operation is unresolved"):
            normalize_series_item_request(pack, item)
        item["operation"] = "create"
        self.assertEqual("create", normalize_series_item_request(pack, item)["operation"])
        item.pop("operation")
        item["current_content_snapshot_ref"] = "inputs/existing.md"
        self.assertEqual("update", normalize_series_item_request(pack, item)["operation"])

    def test_target_urls_and_new_state_require_real_provenance(self) -> None:
        pack = _series_pack()
        item = pack["items"][0]
        item["target_url"] = item.pop("proposed_target_url")
        blockers = validate_series_pack(pack)
        self.assertIn(
            "target_url_provenance_missing:clinic",
            blockers,
        )
        self.assertIn(
            "new_target_uses_target_url_instead_of_proposal:clinic",
            blockers,
        )

        pack = _series_pack()
        pack["items"][0].pop("target_state_evidence")
        self.assertIn(
            "new_target_confirmation_missing:clinic",
            validate_series_pack(pack),
        )

    def test_planning_rejects_items_without_query_job_or_angle_difference(self) -> None:
        pack = _series_pack()
        left, right = pack["items"]
        right["reader_job"] = left["reader_job"]
        right["angle"] = left["angle"]
        right["query_cluster"] = list(left["query_cluster"])
        self.assertIn(
            "insufficient_item_differentiation:clinic:store",
            validate_series_pack(pack),
        )

    def test_planning_rejects_query_collision_before_member_generation(self) -> None:
        pack = _series_pack()
        left, right = pack["items"]
        right["reader_job"] = "Другая задача читателя"
        right["angle"] = "Другой угол подачи"
        right["query_cluster"] = list(left["query_cluster"])
        self.assertIn(
            "query_cluster_collision:clinic:store",
            validate_series_pack(pack),
        )

    def test_structure_diff_reapproves_only_material_changes_and_commit_is_atomic(self) -> None:
        pack = _series_pack()
        editorial = deepcopy(pack)
        editorial["shared_structure"]["blocks"][0]["purpose"] = "Уточнить задачу читателя человеческим языком"
        editorial["items"][0]["heading_plan"][0]["heading"] = "Где клиника упускает поисковые обращения"
        diff = diff_series_structure(pack, editorial)
        self.assertTrue(diff["editorial_only_change"])
        self.assertFalse(diff["reapproval_required"])

        material = deepcopy(pack)
        material["items"][0]["intent"] = "compare"
        diff = diff_series_structure(pack, material)
        self.assertTrue(diff["reapproval_required"])
        self.assertIn("intent_changed", diff["reapproval_reasons"])

        with tempfile.TemporaryDirectory() as directory:
            state_root = Path(directory) / "series-state"
            first = persist_series_state_atomic(state_root, pack)
            first_pointer = read_data(state_root / "current.json")
            second = persist_series_state_atomic(state_root, editorial)
            second_pointer = read_data(state_root / "current.json")
            self.assertNotEqual(first_pointer["state_sha256"], second_pointer["state_sha256"])
            revision = state_root / second_pointer["state_ref"]
            self.assertTrue((revision / "series-pack.yaml").is_file())
            self.assertTrue((revision / "SHARED_STRUCTURE.md").is_file())
            self.assertEqual(2, len(list((revision / "run-pack-bindings").glob("*.json"))))
            self.assertFalse(second["manifest"]["structure_diff"]["reapproval_required"])

            with self.assertRaisesRegex(ValueError, "reapproval required"):
                persist_series_state_atomic(state_root, material)
            self.assertEqual(second_pointer, read_data(state_root / "current.json"))
            self.assertEqual("committed", first["status"])

    def test_common_fact_core_is_checked_once_and_excluded_from_cross_page_score(self) -> None:
        pack = _series_pack()
        common_fact = "Поисковая система сопоставляет запрос пользователя с содержанием страницы."
        pack["fact_core"] = [common_fact]
        structure = verify_series_structure(pack)
        self.assertTrue(structure["fact_core_review"]["checked_once"])
        contents = _contents()
        contents["clinic"] = contents["clinic"].replace(
            "Пациент формулирует проблему иначе, чем врач.", common_fact
        )
        contents["store"] = contents["store"].replace(
            "Покупатель начинает с характеристик и сценария использования.", common_fact
        )
        candidate = verify_content_series(pack, contents)
        self.assertTrue(candidate["common_fact_core_excluded_from_cross_page_scoring"])
        self.assertNotIn("full", candidate["cross_page_differentiation_pairs"][0]["blockers"])

    def test_direct_speech_is_flexible_intent_and_project_snapshot_keeps_kb(self) -> None:
        intent = {
            "id": "author-opening",
            "instruction": "Начинать статью с прямой речи автора",
            "intent_type": "presentation",
            "execution_policy": "adapt_flexibly",
            "evidence_policy": "verify_factual_payload_only",
            "blocking_policy": "facts_safety_or_impossibility_only",
            "status": "active",
        }
        self.assertEqual([], validate_editorial_intents([intent]))
        invalid = deepcopy(intent)
        invalid["evidence_policy"] = "verbatim_source_required"
        self.assertIn("editorial_intent_evidence_policy_invalid:author-opening", validate_editorial_intents([invalid]))

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            init_project(root, "Demo")
            save_project_brief(
                root,
                {"schema_version": 1, "business": {"editorial_intents": [intent]}},
                expected_revision=0,
                source_ref="conversation:test-turn",
            )
            loaded = load_project_pack(root)
            self.assertEqual([intent], loaded["business"]["editorial_intents"])
            self.assertEqual("project_knowledge_index", loaded["knowledge_index"]["artifact_type"])
            request = {"family": "article", "operation": "create", "topic": "Тестовый материал"}
            route = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "editorial-intent-test", request, route)
            run_root = Path(created["run_root"])
            snapshot = read_data(run_root / "inputs" / "editorial-intents.yaml")
            self.assertEqual([intent], snapshot["intents"])
            self.assertEqual("pass", verify_run_integrity(run_root)["status"])


if __name__ == "__main__":
    unittest.main()

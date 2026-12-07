from __future__ import annotations

from copy import deepcopy
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


SKILL_ROOT = Path(__file__).resolve().parents[3]
SKILLS_ROOT = SKILL_ROOT.parent
RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))
os.environ.setdefault("SUPER_UK_SYSTEM_ROOT", str(SKILL_ROOT / "references" / "system"))

from super_uk_content.project_pack import create_run_pack  # noqa: E402
from super_uk_content.routing import build_route_plan  # noqa: E402
from super_uk_content.execution_identity import issue_execution_identity  # noqa: E402
from super_uk_content.run_pack import (  # noqa: E402
    SEMANTIC_REPAIR_BUDGET_REF,
    SEMANTIC_REPAIR_MAX_CYCLES,
    _agent_step_guide,
    _apply_semantic_output_repair_handoff,
    _apply_series_repair_handoff,
    _candidate_objective_report,
    _explicit_word_count_constraints,
    _managed_preparation_candidate,
    _matching_semantic_repair_revision,
    _semantic_repair_budget_projection,
    _semantic_fitness_preparation_result,
    bootstrap_standalone_run,
    finalize_blueprint_step,
    finalize_final_review,
    finalize_noop_visual_plan,
    finalize_research_step,
    finalize_semantic_output_step,
    finalize_writer_step,
    load_attempts,
    next_action,
    prepare_blueprint_review,
    prepare_final_repair,
    prepare_final_review,
    prepare_writer_step,
    record_step_attempt,
    register_content_revision,
    register_final_repair,
    _write_semantic_repair_budget,
    submit_blueprint_review,
    submit_final_review,
)
from super_uk_content.contracts import load_skill_contracts  # noqa: E402
from super_uk_content.semantic_redundancy import (  # noqa: E402
    prepare_redundancy_task,
    verify_redundancy_review,
)
from super_uk_content.run_evidence import (  # noqa: E402
    build_recovery_package,
    snapshot_and_validate_step_evidence,
)
from super_uk_content.utils import (  # noqa: E402
    read_data,
    sha256_file,
    stable_hash,
    write_json,
    write_yaml,
)


class AgentExecutionSpineV1514Test(unittest.TestCase):
    @staticmethod
    def _write_archived_semantic_repair_attempt(
        run_root: Path,
        cycle: int,
    ) -> dict:
        attempt = {
            "schema_version": 1,
            "step_id": "verify-semantic-output",
            "execution_number": 1,
            "recorded_at": f"2026-08-31T12:{cycle:02d}:00+00:00",
            "candidate_sha256": f"{cycle:064x}",
            "checker": {
                "unresolved_blockers": [
                    "tz_completion_report_failed:unsatisfied_item_count="
                    + str(10 - cycle)
                ],
            },
            "decision": {
                "status": "repair_required",
                "execution_count": 1,
                "may_retry": True,
                "blocker_codes": ["checker_failed"],
            },
        }
        attempt["attempt_sha256"] = stable_hash(attempt)
        path = (
            run_root
            / "steps"
            / "_invalidated"
            / f"content-revision-{cycle + 1:04d}"
            / "verify-semantic-output"
            / "attempt-1.yaml"
        )
        write_yaml(path, attempt)
        return attempt

    def _record_minimal_semantic_failure(
        self,
        run_root: Path,
        candidate: Path,
    ) -> dict:
        write_yaml(run_root / "route-card.yaml", {"steps": [{
            "id": "verify-semantic-output",
            "status": "pending",
        }]})
        write_yaml(run_root / "status.yaml", {
            "status": "in_progress",
            "current_step": "verify-semantic-output",
            "blocked_steps": [],
        })
        evidence = {
            "blockers": [],
            "evidence_manifest_ref": (
                "steps/verify-semantic-output/artifacts/evidence-1/"
                "evidence-manifest.json"
            ),
            "evidence_manifest_sha256": "a" * 64,
            "evidence_manifest_content_sha256": "b" * 64,
            "upstream_candidate_sha256": {},
        }
        with patch(
            "super_uk_content.run_pack.verify_run_integrity",
            return_value={"status": "pass", "blockers": []},
        ), patch(
            "super_uk_content.run_pack.snapshot_and_validate_step_evidence",
            return_value=evidence,
        ), patch(
            "super_uk_content.reports.build_material_report",
        ), patch(
            "super_uk_content.reports.reflect_on_run",
        ):
            return record_step_attempt(
                run_root,
                "verify-semantic-output",
                "semantic-producer",
                candidate,
                {
                    "checker_run_id": "semantic-checker",
                    "candidate_sha256": sha256_file(candidate),
                    "agent_verdict": "fail",
                    "independent": True,
                    "deterministic_verdict": "fail",
                    "unresolved_blockers": [
                        "tz_completion_report_failed:unsatisfied_item_count=2"
                    ],
                },
            )

    def test_semantic_repair_budget_survives_content_revision_archive(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = workspace / "runs" / "semantic-budget"
            candidate = workspace / "article.md"
            candidate.parent.mkdir(parents=True)
            candidate.write_text("Первоначальный текст.", encoding="utf-8")
            write_yaml(run_root / "route-card.yaml", {"steps": [
                {"id": "write-content", "status": "pending"},
                {"id": "verify-semantic-output", "status": "pending"},
            ]})
            register_content_revision(run_root, candidate)

            semantic_dir = run_root / "steps" / "verify-semantic-output"
            attempt = {
                "schema_version": 1,
                "step_id": "verify-semantic-output",
                "execution_number": 1,
                "recorded_at": "2026-08-31T12:00:00+00:00",
                "candidate_sha256": sha256_file(candidate),
                "checker": {"unresolved_blockers": [
                    "tz_completion_report_failed:unsatisfied_item_count=3"
                ]},
                "decision": {
                    "status": "repair_required",
                    "execution_count": 1,
                    "may_retry": True,
                    "blocker_codes": ["checker_failed"],
                },
            }
            attempt["attempt_sha256"] = stable_hash(attempt)
            write_yaml(semantic_dir / "attempt-1.yaml", attempt)
            write_yaml(semantic_dir / "status.yaml", attempt["decision"])
            before = _write_semantic_repair_budget(run_root)

            candidate.write_text(
                "Исправленный текст с новым смысловым блоком.",
                encoding="utf-8",
            )
            with patch("super_uk_content.run_pack._refresh_run_status"):
                registered = register_content_revision(run_root, candidate)

            self.assertEqual("registered", registered["status"])
            after = _semantic_repair_budget_projection(run_root)
            self.assertEqual(before, after)
            self.assertEqual(1, after["used_repair_cycles"])
            self.assertEqual(
                SEMANTIC_REPAIR_MAX_CYCLES - 1,
                after["remaining_repair_cycles"],
            )
            self.assertEqual(
                after,
                read_data(run_root / SEMANTIC_REPAIR_BUDGET_REF),
            )

    def test_second_cross_revision_semantic_repair_reaches_limit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = workspace / "runs" / "semantic-budget"
            candidate = workspace / "article.md"
            candidate.parent.mkdir(parents=True)
            candidate.write_text("Текст третьей проверки.", encoding="utf-8")
            for cycle in range(1, SEMANTIC_REPAIR_MAX_CYCLES):
                self._write_archived_semantic_repair_attempt(run_root, cycle)

            attempt = self._record_minimal_semantic_failure(run_root, candidate)

            self.assertEqual("repair_required", attempt["decision"]["status"])
            budget = read_data(run_root / SEMANTIC_REPAIR_BUDGET_REF)
            self.assertEqual(SEMANTIC_REPAIR_MAX_CYCLES, budget["used_repair_cycles"])
            self.assertEqual(0, budget["remaining_repair_cycles"])
            self.assertEqual("limit_reached_handoff_granted", budget["status"])
            self.assertTrue(budget["next_failed_evaluation_will_block"])

    def test_third_total_semantic_failure_blocks_run(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = workspace / "runs" / "semantic-budget"
            candidate = workspace / "article.md"
            candidate.parent.mkdir(parents=True)
            candidate.write_text("Текст четвёртой проверки.", encoding="utf-8")
            for cycle in range(1, SEMANTIC_REPAIR_MAX_CYCLES + 1):
                self._write_archived_semantic_repair_attempt(run_root, cycle)

            attempt = self._record_minimal_semantic_failure(run_root, candidate)

            self.assertEqual("blocked", attempt["decision"]["status"])
            self.assertFalse(attempt["decision"]["may_retry"])
            self.assertIn(
                "semantic_repair_budget_exhausted",
                attempt["decision"]["blocker_codes"],
            )
            budget = read_data(run_root / SEMANTIC_REPAIR_BUDGET_REF)
            self.assertEqual("exhausted", budget["status"])
            self.assertEqual(SEMANTIC_REPAIR_MAX_CYCLES, budget["used_repair_cycles"])
            self.assertEqual(
                attempt["attempt_sha256"],
                budget["terminal_failure"]["attempt_sha256"],
            )
            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                navigation = next_action(run_root)
            self.assertTrue(navigation["terminal"])
            self.assertEqual("blocked", navigation["action"])
            self.assertEqual([], navigation["can_continue_steps"])
            self.assertIn(
                "semantic_repair_budget_exhausted",
                navigation["blocking_now"],
            )
            self.assertIn("semantic_repair_budget", navigation)

    def test_legacy_excess_semantic_history_is_stopped_on_navigation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = workspace / "runs" / "legacy-semantic-budget"
            write_yaml(run_root / "route-card.yaml", {"steps": [{
                "id": "verify-semantic-output",
                "status": "pending",
            }]})
            write_yaml(run_root / "status.yaml", {
                "status": "in_progress",
                "current_step": "verify-semantic-output",
                "blocked_steps": [],
            })
            for cycle in range(1, SEMANTIC_REPAIR_MAX_CYCLES + 2):
                self._write_archived_semantic_repair_attempt(run_root, cycle)

            with patch(
                "super_uk_content.run_pack.verify_run_integrity",
                return_value={"status": "pass", "blockers": []},
            ):
                navigation = next_action(run_root)

            self.assertEqual("blocked", navigation["action"])
            self.assertTrue(navigation["terminal"])
            self.assertEqual([], navigation["can_continue_steps"])
            budget = read_data(run_root / SEMANTIC_REPAIR_BUDGET_REF)
            self.assertEqual("exhausted", budget["status"])
            self.assertEqual(1, budget["excess_legacy_attempt_count"])

    def test_registered_semantic_repair_finalizes_without_another_edit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = workspace / "runs" / "semantic-repair"
            candidate = workspace / "article.md"
            candidate.parent.mkdir(parents=True)
            candidate.write_text(
                "# Draft\n\nInitial text before semantic repair.\n",
                encoding="utf-8",
            )
            write_yaml(run_root / "route-card.yaml", {"steps": [
                {"id": "write-content", "status": "pending"},
                {"id": "verify-semantic-output", "status": "pending"},
            ]})
            write_yaml(run_root / "status.yaml", {
                "status": "in_progress",
                "current_step": "verify-semantic-output",
                "blocked_steps": [],
            })
            baseline = register_content_revision(run_root, candidate)
            self.assertEqual("baseline_registered", baseline["status"])

            semantic_step = run_root / "steps" / "verify-semantic-output"
            write_yaml(semantic_step / "status.yaml", {
                "status": "repair_required",
                "execution_count": 1,
                "may_retry": True,
                "blocker_codes": ["checker_failed"],
            })
            semantic_candidate = (
                semantic_step / "artifacts" / "candidate-1.md"
            )
            semantic_candidate.parent.mkdir(parents=True)
            semantic_candidate.write_bytes(candidate.read_bytes())
            candidate.write_text(
                "# Draft\n\nRepaired text now covers the missing semantic "
                "concept and keeps the requested structure.\n",
                encoding="utf-8",
            )
            with patch("super_uk_content.run_pack._refresh_run_status"):
                registered = register_content_revision(run_root, candidate)
            self.assertEqual("registered", registered["status"])
            self.assertIn("write-content", registered["invalidated_steps"])
            self.assertIn(
                "verify-semantic-output",
                registered["invalidated_steps"],
            )
            write_yaml(run_root / "status.yaml", {
                "status": "in_progress",
                "current_step": "write-content",
                "blocked_steps": [],
            })

            recovered = _matching_semantic_repair_revision(run_root, candidate)
            self.assertIsNotNone(recovered)
            self.assertEqual(
                sha256_file(candidate),
                recovered["candidate_sha256"],
            )
            input_paths = {
                "content_blueprint": "/tmp/blueprint.json",
                "task_business_context": "/tmp/context.json",
                "research_evidence": "/tmp/research.json",
                "writer_policy_bundle": "/tmp/policy.json",
                "semantic_strategy": "/tmp/semantic.json",
            }
            input_hashes = {key: "a" * 64 for key in input_paths}
            identity = {"execution_id": "writer-repair", "token": "token"}
            with patch(
                "super_uk_content.run_pack._writer_required_inputs",
                return_value=(input_paths, input_hashes),
            ), patch(
                "super_uk_content.run_pack._issue_automatic_execution_identity",
                return_value=identity,
            ), patch(
                "super_uk_content.run_pack._explicit_word_count_constraints",
                return_value=None,
            ):
                prepared = prepare_writer_step(run_root, candidate)
            self.assertTrue(prepared["registered_semantic_repair"])
            self.assertEqual(
                "finalize_registered_repair_candidate",
                prepared["next_required_action"],
            )

            with patch(
                "super_uk_content.run_pack._candidate_objective_report",
                return_value={"status": "pass"},
            ), patch(
                "super_uk_content.run_pack._raise_objective_failure",
            ), patch(
                "super_uk_content.run_pack._issue_automatic_execution_identity",
                return_value={"execution_id": "writer-checker", "token": "token"},
            ), patch(
                "super_uk_content.run_pack.record_step_attempt",
                return_value={"decision": {"status": "passed"}},
            ), patch(
                "super_uk_content.run_pack.next_action",
                return_value={"next_step": "verify-semantic-output"},
            ):
                finalized = finalize_writer_step(run_root, candidate)

            self.assertEqual("unchanged", finalized["content_revision"]["status"])
            self.assertEqual(
                "verify-semantic-output",
                finalized["next_action"]["next_step"],
            )

    def test_semantic_repair_handoff_returns_exact_candidate_to_writer(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = workspace / "runs" / "semantic-repair"
            candidate = workspace / "article.md"
            candidate.parent.mkdir(parents=True)
            candidate.write_text("Текст до семантического ремонта.", encoding="utf-8")
            immutable = (
                run_root
                / "steps"
                / "write-content"
                / "artifacts"
                / "candidate-1.md"
            )
            immutable.parent.mkdir(parents=True)
            immutable.write_bytes(candidate.read_bytes())
            write_json(
                run_root
                / "steps"
                / "write-content"
                / "working"
                / "writer-preparation-1.json",
                {"candidate": str(candidate)},
            )
            write_json(
                run_root / "steps" / "write-content" / "attempt-1.yaml",
                {
                    "execution_number": 1,
                    "candidate_ref": immutable.relative_to(run_root).as_posix(),
                    "candidate_sha256": sha256_file(immutable),
                    "decision": {"status": "passed"},
                },
            )
            guide = {"recording": {}, "scope_guard": {}}

            with patch(
                "super_uk_content.run_pack._prepared_writer_repair_candidate",
                return_value=(candidate.resolve(), immutable.resolve()),
            ):
                _apply_semantic_output_repair_handoff(
                    run_root,
                    "repair_required",
                    guide,
                )
                candidate.write_text(
                    "Редактор уже изменил mutable-кандидат.",
                    encoding="utf-8",
                )
                changed_guide = {"recording": {}, "scope_guard": {}}
                _apply_semantic_output_repair_handoff(
                    run_root,
                    "repair_required",
                    changed_guide,
                )

            handoff = guide["runtime_repair_handoff"]
            self.assertEqual("ready", handoff["status"], handoff)
            self.assertEqual("content-writing", handoff["repair_owner_skill"])
            self.assertEqual("accepted_baseline", handoff["candidate_state"])
            self.assertEqual(str(candidate.resolve()), handoff["locked_candidate"])
            self.assertIn("content-register", handoff["baseline_command"])
            self.assertIn("Do not resubmit", guide["recording_rule"])
            self.assertTrue(guide["scope_guard"]["repair_handoff_only"])
            self.assertEqual(4, len(guide["recording"]["command_sequence"]))
            changed_handoff = changed_guide["runtime_repair_handoff"]
            self.assertEqual("ready", changed_handoff["status"], changed_handoff)
            self.assertEqual(
                "unregistered_change",
                changed_handoff["candidate_state"],
            )
            self.assertIsNone(changed_handoff["baseline_command"])
            self.assertEqual(
                str(immutable.resolve()),
                changed_handoff["accepted_immutable_candidate"],
            )
            self.assertEqual(
                sha256_file(candidate),
                changed_handoff["current_candidate_sha256"],
            )
            self.assertEqual(
                3,
                len(changed_guide["recording"]["command_sequence"]),
            )

    def test_writer_prepare_mismatch_reports_bound_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / "workspace"
            run_root = workspace / "runs" / "material"
            expected = workspace / "artifacts" / "draft.md"
            provided = workspace / "guessed.md"
            write_yaml(run_root / "status.yaml", {
                "status": "in_progress",
                "current_step": "write-content",
                "blocked_steps": [],
            })
            preparation = {
                "schema_version": 1,
                "artifact_type": "writer_generation_preparation",
                "step_id": "write-content",
                "execution_number": 1,
                "candidate": str(expected),
            }
            preparation["preparation_sha256"] = stable_hash(preparation)
            write_json(
                run_root
                / "steps"
                / "write-content"
                / "working"
                / "writer-preparation-1.json",
                preparation,
            )

            with self.assertRaises(ValueError) as raised:
                prepare_writer_step(run_root, provided)

            message = str(raised.exception)
            self.assertIn("writer_preparation_candidate_mismatch", message)
            self.assertIn(f"expected_candidate={expected}", message)
            self.assertIn(f"provided_candidate={provided.resolve()}", message)

    def test_tz_semantic_step_uses_managed_independent_review_finalizer(self) -> None:
        contract = load_skill_contracts()["verify-semantic-output"]

        guide = _agent_step_guide(
            contract,
            {"execution_policy": "run"},
            seo_tz_active=True,
        )

        self.assertEqual("seo_tz_bound", guide["semantic_output_mode"])
        self.assertIn("fresh closed child chunk", guide["recording_rule"])
        self.assertIn("must not author or repair", guide["recording_rule"])
        self.assertIn("records exactly one pass or fail attempt", guide["recording_rule"])
        self.assertTrue(guide["recording"]["managed_by_runtime"])
        self.assertTrue(guide["recording"]["fresh_subagent_required"])
        self.assertEqual(
            "functions.collaboration.spawn_agent",
            guide["recording"]["required_host_recipient"],
        )
        self.assertTrue(
            guide["recording"]["recommended_command"].startswith(
                "semantic-output-run-prepare "
            )
        )
        commands = guide["recording"]["command_sequence"]
        self.assertEqual(4, len(commands))
        self.assertTrue(commands[0].startswith("semantic-output-run-prepare "))
        self.assertEqual(
            "SPAWN_AND_WAIT_FOR_EVERY_RETURNED_REVIEW_CHUNK",
            commands[1],
        )
        self.assertTrue(commands[2].startswith("semantic-output-chunks-merge "))
        self.assertTrue(commands[3].startswith("semantic-finalize "))
        self.assertIsNone(guide["recording"]["checker_template"])

    def test_managed_preparation_candidate_relocates_with_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            old_workspace = base / "old" / "workspace"
            new_workspace = base / "new" / "workspace"
            relative = Path(
                "runs/material/steps/build-content-blueprint/working/blueprint.json"
            )
            old_candidate = old_workspace / relative
            new_candidate = new_workspace / relative
            old_candidate.parent.mkdir(parents=True)
            new_candidate.parent.mkdir(parents=True)
            old_candidate.write_text('{"blocks": []}', encoding="utf-8")
            new_candidate.write_bytes(old_candidate.read_bytes())
            run_root = new_workspace / "runs" / "material"

            resolved = _managed_preparation_candidate(
                run_root,
                {
                    "candidate_ref": str(old_candidate),
                    "candidate_sha256": sha256_file(old_candidate),
                },
                role="blueprint_review",
            )

            self.assertEqual(new_candidate.resolve(), resolved)

    def test_runtime_uses_one_word_counter_for_explicit_request_range(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_json(root / "request.yaml", {
                "language": "ru",
                "constraints": {"word_count": "350-500 слов"},
            })
            candidate = root / "candidate.md"
            candidate.write_text(" ".join(["слово"] * 349), encoding="utf-8")

            constraints = _explicit_word_count_constraints(root)
            report = _candidate_objective_report(root, candidate)

            self.assertEqual(350, constraints["min_words"])
            self.assertEqual(500, constraints["max_words"])
            self.assertEqual(349, report["actual_words"])
            self.assertEqual(["word_count_below_minimum"], report["blockers"])
            candidate.write_text(" ".join(["слово"] * 350), encoding="utf-8")
            self.assertEqual(
                "pass",
                _candidate_objective_report(root, candidate)["status"],
            )

    def test_runtime_recovers_labeled_word_range_from_editorial_text(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_json(root / "request.yaml", {
                "language": "ru",
                "editorial_instructions": (
                    "Короткая заметка, объём 350–500 слов, с чек-листом."
                ),
            })
            candidate = root / "candidate.md"
            candidate.write_text(" ".join(["слово"] * 349), encoding="utf-8")

            constraints = _explicit_word_count_constraints(root)
            report = _candidate_objective_report(root, candidate)

            self.assertEqual("request.editorial_instructions", constraints["source"])
            self.assertEqual(350, constraints["min_words"])
            self.assertEqual(500, constraints["max_words"])
            self.assertEqual(["word_count_below_minimum"], report["blockers"])

    def test_series_word_range_is_enforced_for_each_member(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_json(root / "request.yaml", {
                "operation": "series",
                "language": "ru",
                "constraints": {
                    "word_count": {"min_words": 4, "max_words": 6},
                },
            })
            series_path = (
                root
                / "steps"
                / "plan-content-series"
                / "artifacts"
                / "candidate-1.json"
            )
            write_json(series_path, {
                "series_id": "two-pages",
                "items": [
                    {"id": "first", "title": "Первая статья"},
                    {"id": "second", "title": "Вторая статья"},
                ],
            })
            write_yaml(
                root / "steps" / "plan-content-series" / "attempt-1.yaml",
                {
                    "candidate_ref": series_path.relative_to(root).as_posix(),
                    "candidate_sha256": sha256_file(series_path),
                    "decision": {"status": "passed"},
                },
            )
            candidate = root / "candidate.md"
            candidate.write_text(
                "# Первая статья\n\nОдин два\n\n"
                "# Вторая статья\n\nОдин\n",
                encoding="utf-8",
            )

            report = _candidate_objective_report(root, candidate)

            self.assertEqual("each_series_member", report["constraint_scope"])
            self.assertEqual(
                {"first": 4, "second": 3},
                {
                    row["item_id"]: row["actual_words"]
                    for row in report["series_members"]
                },
            )
            self.assertEqual("fail", report["status"])
            self.assertTrue(any(
                blocker.startswith(
                    "series_member_word_count_below_minimum:second:"
                )
                for blocker in report["blockers"]
            ))

            candidate.write_text(
                "# Первая статья\n\nОдин два\n\n"
                "# Вторая статья\n\nОдин два\n",
                encoding="utf-8",
            )
            self.assertEqual(
                "pass",
                _candidate_objective_report(root, candidate)["status"],
            )

    def test_series_final_evidence_accepts_portfolio_report_without_third_review(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            candidate = root / "portfolio.md"
            candidate.write_text("# Первая статья\n\nТекст.\n", encoding="utf-8")
            report = {
                "schema_version": 3,
                "artifact_type": "series_final_portfolio_report",
                "report_ordinal": 2,
                "report_scope": "shared_series",
                "series_id": "series-1",
                "expected_within_page_h2_pair_count": 0,
                "checked_within_page_h2_pair_count": 0,
                "within_page_h2_pairs": [],
                "within_page_judgments": [],
                "expected_cross_page_pair_count": 0,
                "checked_cross_page_pair_count": 0,
                "cross_page_differentiation_pairs": [],
                "cross_page_judgments": [],
                "final_portfolio_candidate_sha256": "a" * 64,
                "portfolio_document_sha256": sha256_file(candidate),
                "report_topology": {
                    "actual_series_report_count": 2,
                    "individual_member_report_count": 0,
                    "within_and_cross_page_checks_combined_in_report_2": True,
                },
                "series_state": {
                    "status_source": "runtime",
                    "computed_final_status": "pass",
                },
                "independent_review": {
                    "accepted": True,
                    "validation_blockers": [],
                    "checker_run_id": "portfolio-checker",
                },
                "blockers": [],
                "status": "pass",
            }
            report["report_sha256"] = stable_hash(report)
            report_path = root / "portfolio-report.json"
            write_json(report_path, report)

            evidence = snapshot_and_validate_step_evidence(
                root,
                "final-quality-check",
                1,
                {
                    "schema_version": 1,
                    "artifact_type": "step_evidence_manifest",
                    "accepted_content_ref": str(candidate),
                    "accepted_content_sha256": sha256_file(candidate),
                    "redundancy_reports": {},
                    "series_portfolio_report": {
                        "ref": str(report_path),
                        "portfolio_document_sha256": sha256_file(candidate),
                    },
                },
                candidate_sha256=sha256_file(candidate),
                active_steps=["verify-content-series", "final-quality-check"],
                candidate_path=candidate,
                final_checker_run_id="final-checker",
                current_producer_run_id="final-producer",
            )

            manifest = read_data(root / evidence["evidence_manifest_ref"])
            self.assertIn("series_portfolio_report", manifest)
            self.assertFalse(any(
                blocker.startswith("series_portfolio")
                for blocker in evidence["blockers"]
            ), evidence["blockers"])
            self.assertNotIn(
                "step_evidence_redundancy_report_missing:final",
                evidence["blockers"],
            )

    def test_series_release_recovery_requires_portfolio_not_third_review(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            write_yaml(root / "route-card.yaml", {
                "delivery_target": "release_ready",
            })
            candidate = root / "portfolio.md"
            candidate.write_text("# Первая статья\n\nТекст.\n", encoding="utf-8")
            package = root / "recovery-package.zip"
            build_recovery_package(package, root.name, [{
                "role": "final_content",
                "source_ref": str(candidate),
            }])

            evidence = snapshot_and_validate_step_evidence(
                root,
                "final-quality-check",
                1,
                {
                    "schema_version": 1,
                    "artifact_type": "step_evidence_manifest",
                    "accepted_content_ref": str(candidate),
                    "accepted_content_sha256": sha256_file(candidate),
                    "redundancy_reports": {},
                    "persistence": {
                        "recovery_package_ref": str(package),
                    },
                },
                candidate_sha256=sha256_file(candidate),
                active_steps=["verify-content-series", "final-quality-check"],
                candidate_path=candidate,
                final_checker_run_id="final-checker",
                current_producer_run_id="final-producer",
            )

            self.assertIn(
                "recovery_manifest_required_role_missing:series_portfolio_report",
                evidence["blockers"],
            )
            self.assertNotIn(
                "recovery_manifest_required_role_missing:redundancy_final",
                evidence["blockers"],
            )

    def test_series_repair_handoff_recomputes_current_blockers(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "workspace" / "runs" / "series-run"
            root.mkdir(parents=True)
            candidate = root.parent.parent / "portfolio.md"
            candidate.write_text("# Первая статья\n\nТекст.\n", encoding="utf-8")
            immutable = root / "steps" / "write-content" / "artifacts" / "candidate-1.md"
            immutable.parent.mkdir(parents=True)
            immutable.write_bytes(candidate.read_bytes())
            writer_attempt = {
                "execution_number": 1,
                "candidate_ref": immutable.relative_to(root).as_posix(),
                "candidate_sha256": sha256_file(candidate),
            }
            step_guide = {}

            with patch(
                "super_uk_content.run_pack._latest_passed_candidate_info",
                return_value=(writer_attempt, immutable),
            ), patch(
                "super_uk_content.run_pack._prepared_writer_repair_candidate",
                return_value=(candidate, immutable),
            ), patch(
                "super_uk_content.run_pack._candidate_objective_report",
                return_value={"status": "pass", "blockers": []},
            ), patch(
                "super_uk_content.run_pack._series_pack_for_run",
                return_value=({}, root / "series.json", {}, {}),
            ), patch(
                "super_uk_content.run_pack._series_portfolio_sections",
                return_value=({"first": "# Первая статья\n\nТекст.\n"}, []),
            ), patch(
                "super_uk_content.run_pack.verify_content_series",
                return_value={
                    "status": "fail",
                    "blockers": ["current_pair_collision"],
                },
            ):
                _apply_series_repair_handoff(
                    root,
                    "repair_required",
                    step_guide,
                )
                candidate.unlink()
                missing_guide = {}
                _apply_series_repair_handoff(
                    root,
                    "repair_required",
                    missing_guide,
                )

            handoff = step_guide["runtime_repair_handoff"]
            self.assertEqual(
                ["current_pair_collision"],
                handoff["series_blockers"],
            )
            self.assertEqual("accepted_baseline", handoff["candidate_state"])
            self.assertNotIn("stale_pair_collision", handoff["series_blockers"])
            missing_handoff = missing_guide["runtime_repair_handoff"]
            self.assertEqual("missing", missing_handoff["candidate_state"])
            self.assertEqual(str(candidate), missing_handoff["locked_candidate"])
            self.assertIsNone(missing_handoff["baseline_command"])

    def test_router_starts_with_runtime_loop(self) -> None:
        entry = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("../../director/references/director-contract.md", entry)
        contract = SKILL_ROOT.parents[1] / "director/references/director-contract.md"
        self.assertTrue(contract.is_file())
        text = contract.read_text(encoding="utf-8")
        for command in ("director_runtime.py", "init", "plan-template", "plan-custom", "prepare", "mark-spawned", "complete", "checkpoint", "finish", "finalization"):
            self.assertIn(command, text)
        self.assertIn("They do not create material", text)
        self.assertIn("scope-specific", entry)

    def test_explicit_blind_pair_routes_to_administrative_ab(self) -> None:
        router = (SKILL_ROOT.parents[1] / "director/references/director-contract.md").read_text(encoding="utf-8")
        training = (
            SKILLS_ROOT / "content-training" / "references" / "blind-ab.md"
        ).read_text(encoding="utf-8")
        entry = (SKILLS_ROOT / "content-training" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("references/blind-ab.md", entry)

        self.assertIn("two variants for a blind A/B comparison", router)
        self.assertIn("route directly to `content-training`", router)
        self.assertIn("They do not create material", router)
        self.assertIn("administrative A/B test assets", training)
        self.assertIn("must not be routed through `request.yaml`", training)
        self.assertIn("`ab-environment`", training)
        self.assertIn("closed variant specifications", training)
        self.assertIn("`ab-prepare`", training)
        self.assertIn("every equality condition", training)
        self.assertIn("exact measured word count", training)
        self.assertIn("one-way commit boundary", training)
        self.assertIn("call it exactly once", training)
        self.assertIn("Never leave two public packs", training)

    def test_project_administration_owners_do_not_require_material_run(self) -> None:
        skill_names = (
            "content-change-management",
            "content-project-onboarding",
            "content-training",
            "content-visuals",
        )
        for skill_name in skill_names:
            skill_text = (
                SKILLS_ROOT / skill_name / "SKILL.md"
            ).read_text(encoding="utf-8")
            if skill_name == "content-visuals":
                self.assertIn("references/profile-administration.md", skill_text)
                skill_text += (SKILLS_ROOT / skill_name / "references/profile-administration.md").read_text(encoding="utf-8")
            instruction_text = (
                SKILL_ROOT
                / "references"
                / "system"
                / "skills"
                / skill_name
                / "instructions.md"
            ).read_text(encoding="utf-8")
            with self.subTest(skill=skill_name):
                self.assertIn("without a production Run Pack", skill_text)
                self.assertIn(
                    "must not create a material Run Pack",
                    instruction_text,
                )
        change_skill = (
            SKILLS_ROOT / "content-change-management" / "SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertIn("research_project_policy_required", change_skill)
        self.assertIn("run `migrate-project` immediately", change_skill)
        self.assertIn("needs no separate user consent", change_skill)
        visual_skill = (
            SKILLS_ROOT / "content-visuals" / "references/profile-administration.md"
        ).read_text(encoding="utf-8")
        self.assertIn("separate `change-preview` proposal", visual_skill)
        self.assertIn("natural-language list of rules is not", visual_skill)
        self.assertIn("never submit a now-stale proposal", visual_skill)
        self.assertIn("byte-for-byte unchanged", visual_skill)
        router_text = (SKILL_ROOT.parents[1] / "director/references/director-contract.md").read_text(encoding="utf-8")
        self.assertIn("`project-learning-prepare`", router_text)
        router_contract = " ".join(router_text.split())
        self.assertIn("The parent must not run `training-review-record`", router_contract)
        self.assertIn("Neither preview nor a passing review supplies activation consent", router_contract)
        self.assertIn("only through `change-apply` after the required consent", router_contract)

    def test_semantic_fitness_preparation_keeps_model_contract_compact(self) -> None:
        result = _semantic_fitness_preparation_result(
            Path("/tmp/example-run"),
            {
                "execution_number": 1,
                "primary_projection_ref": "working/primary-projection.json",
                "primary_projection_sha256": "1" * 64,
                "primary_item_count": 20,
                "primary_draft_ref": "working/primary-draft.json",
            },
        )

        contract = result["primary_draft_contract"]
        self.assertTrue(contract["verdict_distribution_must_follow_semantics"])
        self.assertTrue(contract["independent_review_gate_is_valid_not_failure"])
        self.assertTrue(contract["runtime_may_normalize_wrapper_shape"])
        self.assertTrue(contract["runtime_does_not_fill_model_fields"])
        self.assertIn("Every row requires item_id", result["instruction"])
        self.assertIn("item-specific reviewer_note", result["instruction"])

    def test_router_forbids_raw_semantic_ledgers_in_model_context(self) -> None:
        text = (SKILL_ROOT.parents[1] / "director/references/director-contract.md").read_text(encoding="utf-8")

        self.assertIn("Never open `*.rows.jsonl`, `*.items.jsonl`", text)
        self.assertIn("semantic_projection_path", text)
        self.assertIn("stable item IDs", text)

    def test_independent_semantic_review_documents_terminal_verdicts(self) -> None:
        texts = [
            (SKILL_ROOT.parents[1] / "director/references/director-contract.md").read_text(encoding="utf-8"),
            (SKILLS_ROOT / "content-semantic-analysis" / "SKILL.md").read_text(
                encoding="utf-8"
            ),
            (
                SKILL_ROOT
                / "references"
                / "system"
                / "skills"
                / "content-semantic-analysis"
                / "instructions.md"
            ).read_text(encoding="utf-8"),
        ]
        reviewer = (SKILL_ROOT.parents[1] / "director/references/modules/publication-reviewer.md").read_text(encoding="utf-8")
        self.assertIn("`covered_by_meaning` or `missing`", reviewer)
        for text in texts[1:]:
            self.assertIn("`REVIEW` is forbidden in the independent pass", text)

    def test_final_handoff_forbids_padded_local_links(self) -> None:
        texts = [
            (SKILL_ROOT.parents[1] / "director/references/director-contract.md").read_text(encoding="utf-8"),
            (
                SKILL_ROOT
                / "references"
                / "system"
                / "skills"
                / "content-system-router"
                / "instructions.md"
            ).read_text(encoding="utf-8"),
            (SKILLS_ROOT / "content-reporting-learning" / "SKILL.md").read_text(
                encoding="utf-8"
            ),
            (
                SKILL_ROOT
                / "references"
                / "system"
                / "skills"
                / "content-reporting-learning"
                / "instructions.md"
            ).read_text(encoding="utf-8"),
        ]
        for text in texts:
            self.assertIn("no padding", text)
            self.assertIn("contains spaces", text)

    def test_research_owner_documents_exact_knowledge_skip_mapping(self) -> None:
        texts = [
            (SKILLS_ROOT / "content-research" / "SKILL.md").read_text(
                encoding="utf-8"
            ),
            (
                SKILL_ROOT
                / "references"
                / "system"
                / "skills"
                / "content-research"
                / "instructions.md"
            ).read_text(encoding="utf-8"),
        ]
        for text in texts:
            self.assertIn("knowledge_base_missing", text)
            self.assertIn("knowledge_base_insufficient", text)
            self.assertIn("standalone_scope", text)
            self.assertIn("parallel with it or before it completes", text)
            self.assertIn("rating_research", text)
            self.assertIn("availability, capabilities, and pricing", text)
            self.assertIn("Do not seal an incomplete pool", text)

    def test_owner_skills_use_embedded_current_contract(self) -> None:
        for skill_path in sorted(SKILLS_ROOT.glob("*/SKILL.md")):
            text = skill_path.read_text(encoding="utf-8")
            with self.subTest(skill=skill_path.parent.name):
                self.assertNotIn(
                    "Before executing an owned step, read its exact contract in",
                    text,
                )
                if skill_path.parent.name == "content-system-router":
                    self.assertIn("director-contract.md", text)
                    self.assertTrue((SKILL_ROOT.parents[1] / "director/references/director-contract.md").is_file())
                elif skill_path.parent.name == "content-series-batch":
                    self.assertIn("director-contract.md", text)
                    self.assertIn("references/legacy-series-owner.md", text)
                    legacy_owner = skill_path.parent / "references" / "legacy-series-owner.md"
                    self.assertIn("next-action", legacy_owner.read_text(encoding="utf-8"))
                else:
                    self.assertIn("next-action", text)

        owner_instructions = SKILL_ROOT / "references" / "system" / "skills"
        for instruction_path in sorted(owner_instructions.glob("*/instructions.md")):
            text = instruction_path.read_text(encoding="utf-8")
            with self.subTest(owner_instruction=instruction_path.parent.name):
                self.assertNotIn(
                    "Before executing an owned step, read its exact contract in",
                    text,
                )

    def test_standalone_plan_bootstraps_generated_context_and_route(self) -> None:
        request = {
            "family": "article",
            "operation": "create",
            "mode": "simple",
            "context_scope": "standalone",
            "content_shape": "short",
            "topic": "Как отличить AI-бота от перехода человека",
            "language": "ru",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "short-note", request, plan)
            run_root = Path(created["run_root"])

            result = bootstrap_standalone_run(run_root)

            self.assertEqual("pass", result["status"])
            self.assertEqual(
                ["apply-standalone-context", "classify-and-route"],
                [row["step_id"] for row in result["completed_steps"]],
            )
            self.assertEqual(
                "research-evidence",
                result["next_action"]["next_step"],
            )
            self.assertIn(
                "research-finalize",
                result["next_action"]["step_guide"]["recording"][
                    "recommended_command"
                ],
            )
            self.assertIn(
                "one complete file operation",
                result["next_action"]["step_guide"]["recording_rule"],
            )
            self.assertIn(
                "multiple Add File or Update File operations",
                result["next_action"]["step_guide"]["recording_rule"],
            )
            for step_id in ("apply-standalone-context", "classify-and-route"):
                attempt = load_attempts(run_root, step_id)[-1]
                self.assertEqual("passed", attempt["decision"]["status"])
                self.assertTrue(attempt["checker"]["runtime_generated"])

    def test_research_finalize_seals_compact_bindings_and_advances(self) -> None:
        request = {
            "family": "article",
            "operation": "create",
            "mode": "simple",
            "context_scope": "standalone",
            "content_shape": "short",
            "topic": "Как отличить AI-бота от перехода человека",
            "language": "ru",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "research-seal", request, plan)
            run_root = Path(created["run_root"])
            bootstrap_standalone_run(run_root)
            draft = run_root / "artifacts" / "research-draft.json"
            draft.parent.mkdir(parents=True, exist_ok=True)
            zero = "0" * 64
            draft_payload = {
                "schema_version": 1,
                "artifact_type": "research_evidence_bundle",
                "research_query_plan": {
                    "schema_version": 2,
                    "artifact_type": "research_query_plan",
                    "topic": request["topic"],
                    "context_scope": "standalone",
                    "context_binding_sha256": zero,
                    "semantic_strategy_sha256": zero,
                    "research_profile_sha256": zero,
                    "source_selection_priority": [],
                    "knowledge_assessment": {
                        "status": "not_applicable",
                        "entry_count": 0,
                        "rationale": "standalone scope",
                    },
                    "research_units": [{
                        "unit_id": "block-001",
                        "block_title": "Различия трафика",
                        "research_question": "Как различать классы трафика?",
                        "web_lanes": [{
                            "lane_id": "general_web",
                            "status": "executed",
                            "query": "AI crawler versus referral traffic",
                            "rationale": "general discovery",
                            "domain_filters": [],
                            "source_ids": ["source-general"],
                        }, {
                            "lane_id": "official_or_primary",
                            "status": "executed",
                            "query": "AI crawler official primary documentation",
                            "rationale": "primary-source verification",
                            "domain_filters": [],
                            "source_ids": ["source-official"],
                        }],
                        "knowledge_lane": {
                            "status": "not_applicable",
                            "skip_reason": "standalone_scope",
                        },
                    }],
                    "coverage_counts": {
                        "research_units": 0,
                        "web_searches_executed": 0,
                        "knowledge_searches_executed": 0,
                    },
                    "public_projection": {
                        "enabled": True,
                        "format": "section_source_list",
                    },
                    "plan_sha256": zero,
                },
                "source_ledger": [{
                    "source_id": "source-general",
                    "title": "Independent traffic analysis",
                    "url": "https://example.net/traffic-analysis",
                    "retrieved_at": "2026-08-31",
                    "source_class": "independent_review",
                }, {
                    "source_id": "source-official",
                    "title": "Primary crawler documentation",
                    "url": "https://example.org/crawler-documentation",
                    "retrieved_at": "2026-08-31",
                    "source_class": "official_documentation",
                }],
                "claim_map": [],
                "contradiction_log": [],
                "writer_research_handoff": {
                    "semantic_strategy_sha256": zero,
                    "business_context_sha256": zero,
                    "research_plan_sha256": zero,
                    "blocks": [{
                        "unit_id": "block-001",
                        "web_source_ids": ["source-general", "source-official"],
                        "knowledge_chunk_ids": [],
                        "facts": [{"claim": "Трафик различается по сигналам."}],
                    }],
                    "handoff_sha256": zero,
                },
                "bundle_sha256": zero,
            }
            sealed_path = run_root / "artifacts" / "research-sealed.json"

            incomplete_payload = deepcopy(draft_payload)
            incomplete_payload["research_query_plan"]["research_units"] = []
            write_json(draft, incomplete_payload)
            preflight = finalize_research_step(
                run_root,
                draft,
                sealed_path,
                agent_verdict="pass",
            )

            self.assertEqual("recheck_only", preflight["attempt"]["status"])
            self.assertEqual(0, preflight["attempt"]["execution_count"])
            self.assertEqual([], load_attempts(run_root, "research-evidence"))
            self.assertIn(
                "research_evidence:plan:research_query_plan_units_required",
                preflight["attempt"]["blocker_codes"],
            )

            write_json(draft, draft_payload)

            result = finalize_research_step(
                run_root,
                draft,
                sealed_path,
                agent_verdict="pass",
            )
            sealed = read_data(sealed_path)
            status = read_data(run_root / "status.yaml")
            research_plan = sealed["research_query_plan"]

            self.assertEqual("passed", result["attempt"]["decision"]["status"])
            self.assertEqual("fact-check-claims", result["next_action"]["next_step"])
            self.assertEqual(
                "token",
                result["next_action"]["step_guide"]["recording"][
                    "identity_response_fields"
                ]["identity_token"],
            )
            self.assertEqual(
                status["route_plan_sha256"],
                research_plan["semantic_strategy_sha256"],
            )
            self.assertEqual(
                {"enabled": False, "format": "none"},
                research_plan["public_projection"],
            )
            self.assertEqual(2, research_plan["coverage_counts"]["web_searches_executed"])
            self.assertNotEqual(zero, research_plan["plan_sha256"])
            self.assertNotEqual(zero, sealed["writer_research_handoff"]["handoff_sha256"])
            self.assertNotEqual(zero, sealed["bundle_sha256"])

            fact_candidate = run_root / "artifacts" / "fact-check.json"
            write_json(fact_candidate, {
                "claim_ledger": [],
                "corrections": [],
                "unresolved_claims": [],
            })
            ledger_path = run_root / "inputs" / "execution-identities.json"
            ledger = read_data(ledger_path)
            ledger, producer = issue_execution_identity(
                ledger, "producer", label="fact-check:producer"
            )
            write_json(ledger_path, ledger)
            ledger, checker = issue_execution_identity(
                ledger, "checker", label="fact-check:checker"
            )
            write_json(ledger_path, ledger)
            fact_sha256 = sha256_file(fact_candidate)
            fact_attempt = record_step_attempt(
                run_root,
                "fact-check-claims",
                producer["execution_id"],
                fact_candidate,
                {
                    "checker_run_id": checker["execution_id"],
                    "candidate_sha256": fact_sha256,
                    "agent_verdict": "pass",
                    "independent": True,
                    "deterministic_verdict": "pass",
                    "unresolved_blockers": [],
                },
                producer_identity_token=producer["token"],
                checker_identity_token=checker["token"],
            )
            self.assertEqual("passed", fact_attempt["decision"]["status"])

            navigation = next_action(run_root)

            self.assertEqual("build-content-blueprint", navigation["next_step"])
            self.assertEqual(
                "passed",
                navigation["runtime_auto_completed"][0]["decision"],
            )
            self.assertIn(
                "blueprint-review-prepare",
                navigation["step_guide"]["recording"]["recommended_command"],
            )
            self.assertIn(
                "content_blueprint",
                navigation["step_guide"]["unregistered_outputs"],
            )
            self.assertTrue(
                navigation["step_guide"]["schema_paths"][
                    "structure_semantic_redundancy_report"
                ].endswith("semantic-redundancy-report.schema.json")
            )
            self.assertTrue(
                navigation["step_guide"]["schema_policy"][
                    "do_not_search_for_unregistered_schemas"
                ]
            )
            self.assertTrue(
                navigation["step_guide"]["recording"][
                    "fresh_subagent_required"
                ]
            )
            self.assertEqual(
                "functions.collaboration.spawn_agent",
                navigation["step_guide"]["recording"][
                    "required_host_recipient"
                ],
            )
            self.assertTrue(
                navigation["step_guide"]["recording"]["spawn_receipt_required"]
            )
            self.assertEqual(
                "none",
                navigation["step_guide"]["recording"][
                    "spawn_agent_call_from_prepare"
                ]["fork_turns"],
            )
            self.assertIn(
                "functions.collaboration.spawn_agent",
                navigation["step_guide"]["recording"][
                    "orchestration_instruction"
                ],
            )
            writer_attempt = load_attempts(
                run_root, "compile-writer-policy-bundle"
            )[-1]
            self.assertEqual("passed", writer_attempt["decision"]["status"])

            blueprint = root / "blueprint.json"
            write_json(blueprint, {
                "schema_version": 1,
                "artifact_type": "content_blueprint",
                "blocks": [{
                    "block_id": "signals",
                    "title": "Сигналы автоматического обращения",
                    "reader_job": "Отличить запрос бота",
                    "main_claim": "Автоматический запрос оставляет технические признаки",
                    "new_information": "Набор признаков надёжнее одного user-agent",
                    "recap_allowed": False,
                }, {
                    "block_id": "decision",
                    "title": "Как принять решение",
                    "reader_job": "Классифицировать визит",
                    "main_claim": "Решение требует сопоставить несколько сигналов",
                    "new_information": "Порядок проверки снижает ложные срабатывания",
                    "recap_allowed": False,
                }],
            })
            prepared = prepare_blueprint_review(run_root, blueprint)
            self.assertEqual(
                "call_functions.collaboration.spawn_agent",
                prepared["next_required_action"],
            )
            self.assertTrue(prepared["main_agent_must_not_write_review"])
            self.assertEqual(
                "functions.collaboration.spawn_agent",
                prepared["required_host_recipient"],
            )
            self.assertTrue(prepared["spawn_receipt_required"])
            self.assertEqual(prepared["subagent_prompt"], prepared["spawn_agent_call"]["message"])
            self.assertEqual("none", prepared["spawn_agent_call"]["fork_turns"])
            self.assertRegex(
                prepared["spawn_agent_call"]["task_name"],
                r"^blueprint_review_1_[0-9a-f]{10}$",
            )
            scope = prepared["subagent_scope_contract"]
            self.assertTrue(scope["sibling_run_reads_forbidden"])
            self.assertTrue(scope["prior_review_example_discovery_forbidden"])
            self.assertEqual(
                [prepared["review_output"], prepared["review_submission"]],
                scope["write_paths"],
            )
            self.assertIn(prepared["review_task"], scope["read_paths"])
            self.assertIn("Do not run find, rg", prepared["subagent_prompt"])
            self.assertIn("sibling runs", prepared["subagent_prompt"])
            self.assertIn("blueprint-review-submit", prepared["subagent_prompt"])
            self.assertIn("one complete file operation", prepared["subagent_prompt"])
            self.assertEqual(
                prepared["candidate_sha256"],
                sha256_file(Path(prepared["candidate_snapshot"])),
            )
            self.assertIn(
                "functions.collaboration.spawn_agent",
                prepared["orchestration_instruction"],
            )
            self.assertIn(
                "Do not call functions.collaboration.wait",
                prepared["orchestration_instruction"],
            )
            self.assertFalse(
                prepared["wait_contract"]["allowed_before_spawn_receipt"]
            )
            self.assertTrue(
                prepared["wait_contract"]["required_nonempty_reviewer_handle"]
            )
            self.assertEqual(
                ["task_name", "agent_path", "agent_thread_id", "thread_id"],
                prepared["accepted_spawn_receipt_fields"],
            )
            self.assertFalse(
                prepared["wait_contract"][
                    "empty_exported_receiver_ids_are_conclusive"
                ]
            )
            self.assertEqual(
                120000,
                prepared["wait_contract"]["recommended_timeout_ms"],
            )
            self.assertTrue(
                prepared["wait_contract"][
                    "parent_turn_must_remain_open_until_reviewer_terminal"
                ]
            )
            self.assertEqual(
                "functions.collaboration.followup_task",
                prepared["reviewer_recovery_contract"][
                    "required_host_recipient"
                ],
            )
            self.assertEqual(
                prepared["subagent_prompt"],
                prepared["reviewer_recovery_contract"]["message"],
            )
            managed_resume = next_action(run_root)["step_guide"]
            self.assertEqual(
                "prepared_review_requires_spawn_or_known_handle",
                managed_resume["runtime_managed_resume"]["phase"],
            )
            self.assertEqual(
                str(blueprint.resolve()),
                managed_resume["runtime_managed_resume"]["locked_candidate"],
            )
            self.assertFalse(
                managed_resume["runtime_managed_resume"][
                    "reviewer_spawn_evidence_present"
                ]
            )
            self.assertFalse(
                managed_resume["runtime_managed_resume"]["wait_allowed"]
            )
            self.assertTrue(
                managed_resume["runtime_managed_resume"][
                    "wait_allowed_with_known_host_handle"
                ]
            )
            self.assertTrue(
                managed_resume["runtime_managed_resume"][
                    "required_nonempty_reviewer_handle_before_wait"
                ]
            )
            self.assertEqual(
                120000,
                managed_resume["runtime_managed_resume"][
                    "recommended_wait_timeout_ms"
                ],
            )
            self.assertEqual(
                "functions.collaboration.followup_task",
                managed_resume["runtime_managed_resume"][
                    "terminal_known_handle_recovery"
                ],
            )
            self.assertEqual(
                "independent_reviewer_submission_missing",
                managed_resume["runtime_managed_resume"][
                    "missing_submission_blocker"
                ],
            )
            self.assertIn(
                str(blueprint.resolve()),
                managed_resume["recording"]["recommended_command"],
            )
            with patch(
                "super_uk_content.run_pack.time.sleep"
            ) as sleeper, self.assertRaisesRegex(
                ValueError,
                "blueprint_review_submission_missing:blueprint_review_protocol_invalid",
            ):
                finalize_blueprint_step(
                    run_root,
                    blueprint,
                    agent_verdict="pass",
                )
            sleeper.assert_not_called()
            alternate_blueprint = root / "alternate-blueprint.json"
            write_json(alternate_blueprint, {
                "schema_version": 1,
                "artifact_type": "content_blueprint",
                "blocks": [{
                    "block_id": "alternate",
                    "title": "Alternate",
                    "reader_job": "Test the preparation lock",
                    "main_claim": "A prepared review keeps its candidate",
                    "new_information": "A second path cannot replace it",
                }],
            })
            reused = prepare_blueprint_review(run_root, alternate_blueprint)
            self.assertEqual(str(blueprint.resolve()), reused["candidate"])
            self.assertEqual(prepared["candidate_sha256"], reused["candidate_sha256"])
            task = read_data(Path(prepared["review_task"]))
            self.assertEqual(1, task["pair_inventory_count"])
            review = {
                "artifact_type": "semantic_redundancy_review",
                "task_sha256": task["task_sha256"],
                "candidate_sha256": task["candidate_sha256"],
                "execution_mode": "dedicated_host_subagent",
                "reviewer_role": "semantic_redundancy_reviewer",
                "fresh_context": True,
                "full_candidate_received": True,
                "reviewer_run_id": prepared["reviewer_run_id"],
                "independent": True,
                "global_review": {
                    "all_units_reviewed": True,
                    "shortlist_only": False,
                    "missed_pair_scan_performed": True,
                },
                "judgments": [{
                    "pair_id": task["required_pairs"][0]["pair_id"],
                    "left_id": task["required_pairs"][0]["left_id"],
                    "right_id": task["required_pairs"][0]["right_id"],
                    "classification": "distinct",
                    "rationale": "The first block identifies signals; the second applies them.",
                }],
                "repair_lineage": [],
            }
            write_json(Path(prepared["review_output"]), review)
            changed_blueprint = read_data(blueprint)
            changed_blueprint["blocks"].append({
                "block_id": "premature-repair",
                "title": "Premature repair",
                "reader_job": "Exercise the immutable preparation",
                "main_claim": "The source may change while review finalizes",
                "new_information": "Only prepared bytes may be accepted",
                "recap_allowed": False,
            })
            write_json(blueprint, changed_blueprint)
            recovered = prepare_blueprint_review(
                run_root,
                alternate_blueprint,
            )
            submitted = read_data(Path(prepared["review_submission"]))
            self.assertEqual("pass", submitted["protocol_status"])
            self.assertEqual(
                "run_blueprint_finalize",
                recovered["next_required_action"],
            )
            self.assertNotIn("spawn_agent_call", recovered)
            self.assertFalse(recovered["spawn_receipt_required"])
            submitted_resume = next_action(run_root)["step_guide"]
            self.assertEqual(
                "submitted_review_ready_to_finalize",
                submitted_resume["runtime_managed_resume"]["phase"],
            )
            self.assertFalse(
                submitted_resume["recording"]["fresh_subagent_required"]
            )
            self.assertIn(
                "blueprint-finalize",
                submitted_resume["recording"]["recommended_command"],
            )

            finalized = finalize_blueprint_step(
                run_root,
                blueprint,
                agent_verdict="pass",
            )

            self.assertEqual("pass", finalized["report_status"])
            self.assertEqual("passed", finalized["attempt"]["decision"]["status"])
            self.assertEqual(
                prepared["candidate_sha256"],
                finalized["attempt"]["candidate_sha256"],
            )
            self.assertNotEqual(
                sha256_file(blueprint),
                finalized["attempt"]["candidate_sha256"],
            )
            self.assertEqual("write-content", finalized["next_action"]["next_step"])
            self.assertTrue(
                finalized["attempt"]["checker"][
                    "fresh_subagent_review_attested"
                ]
            )

            writer_candidate = root / "accepted-note.md"
            writer_prepared = prepare_writer_step(run_root, writer_candidate)
            self.assertEqual(
                "write_candidate_from_exact_inputs",
                writer_prepared["next_required_action"],
            )
            self.assertEqual(
                {
                    "content_blueprint",
                    "research_evidence",
                    "semantic_strategy",
                    "task_business_context",
                    "writer_policy_bundle",
                },
                set(writer_prepared["input_paths"]),
            )
            writer_candidate.write_text(
                "## Сигналы\n\n"
                "Описание доступно [в источнике](https://example.com/study).",
                encoding="utf-8",
            )
            rejected_writer = finalize_writer_step(
                run_root,
                writer_candidate,
            )
            self.assertEqual(
                "repair_required",
                rejected_writer["attempt"]["decision"]["status"],
            )
            self.assertEqual(
                {
                    "status": "not_registered",
                    "reason": "writer_attempt_not_passed",
                    "candidate_sha256": sha256_file(writer_candidate),
                },
                rejected_writer["content_revision"],
            )
            self.assertFalse(
                (run_root / "inputs" / "content-revision-state.json").exists()
            )
            writer_prepared = prepare_writer_step(run_root, writer_candidate)
            self.assertEqual(
                "write_candidate_from_exact_inputs",
                writer_prepared["next_required_action"],
            )
            writer_candidate.write_text(
                "## Сигналы\n\n"
                "Автоматический запрос и переход человека оставляют разные "
                "технические признаки.\n\n"
                "## Проверка\n\n"
                "Сопоставьте user-agent, referrer и параметры кампании.",
                encoding="utf-8",
            )
            writer_finalized = finalize_writer_step(
                run_root,
                writer_candidate,
            )
            self.assertEqual(
                "passed",
                writer_finalized["attempt"]["decision"]["status"],
            )
            self.assertEqual(
                "baseline_registered",
                writer_finalized["content_revision"]["status"],
            )
            self.assertEqual(
                "pass",
                writer_finalized["attempt"]["checker"][
                    "writer_policy_consumption_attestation"
                ]["status"],
            )
            self.assertEqual(
                "verify-semantic-output",
                writer_finalized["next_action"]["next_step"],
            )
            self.assertIn(
                "semantic-finalize",
                writer_finalized["next_action"]["step_guide"]["recording"][
                    "recommended_command"
                ],
            )

            semantic_finalized = finalize_semantic_output_step(
                run_root,
                writer_candidate,
            )
            completion_report = read_data(
                Path(semantic_finalized["completion_report"])
            )
            self.assertEqual("no_tz", completion_report["mode"])
            self.assertEqual("pass", completion_report["status"])
            self.assertEqual(
                sha256_file(writer_candidate),
                completion_report["final_content_sha256"],
            )
            self.assertEqual(
                "passed",
                semantic_finalized["attempt"]["decision"]["status"],
            )
            self.assertEqual(
                sha256_file(writer_candidate),
                semantic_finalized["attempt"]["candidate_sha256"],
            )
            completion_binding = semantic_finalized["attempt"]["checker"][
                "tz_completion_report"
            ]
            self.assertEqual("pass", completion_binding["status"])
            self.assertEqual(
                completion_report["report_sha256"],
                completion_binding["report_sha256"],
            )
            self.assertEqual(
                "plan-content-visuals",
                semantic_finalized["next_action"]["next_step"],
            )
            self.assertIn(
                "visual-plan-finalize",
                semantic_finalized["next_action"]["step_guide"]["recording"][
                    "recommended_command"
                ],
            )
            visual_result = finalize_noop_visual_plan(
                run_root,
                decision_reason="The short note needs no explanatory visual.",
            )
            self.assertEqual(
                "passed",
                visual_result["attempt"]["decision"]["status"],
            )
            self.assertEqual(
                "final-quality-check",
                visual_result["next_action"]["next_step"],
            )
            self.assertTrue(
                visual_result["next_action"]["step_guide"]["recording"][
                    "fresh_subagent_required"
                ]
            )
            self.assertEqual(
                "functions.collaboration.spawn_agent",
                visual_result["next_action"]["step_guide"]["recording"][
                    "required_host_recipient"
                ],
            )
            self.assertTrue(
                visual_result["next_action"]["step_guide"]["recording"][
                    "spawn_receipt_required"
                ]
            )

            final_prepared = prepare_final_review(run_root, writer_candidate)
            self.assertEqual(
                "call_functions.collaboration.spawn_agent",
                final_prepared["next_required_action"],
            )
            self.assertEqual(
                "functions.collaboration.spawn_agent",
                final_prepared["required_host_recipient"],
            )
            self.assertTrue(final_prepared["spawn_receipt_required"])
            self.assertEqual(
                final_prepared["subagent_prompt"],
                final_prepared["spawn_agent_call"]["message"],
            )
            self.assertRegex(
                final_prepared["spawn_agent_call"]["task_name"],
                r"^final_review_1_[0-9a-f]{10}$",
            )
            final_scope = final_prepared["subagent_scope_contract"]
            self.assertTrue(final_scope["sibling_run_reads_forbidden"])
            self.assertIn(
                final_prepared["candidate_snapshot"],
                final_scope["read_paths"],
            )
            self.assertEqual(
                final_prepared["candidate_sha256"],
                sha256_file(Path(final_prepared["candidate_snapshot"])),
            )
            self.assertEqual(
                [
                    final_prepared["review_output"],
                    final_prepared["review_submission"],
                ],
                final_scope["write_paths"],
            )
            self.assertIn("Do not run find, rg", final_prepared["subagent_prompt"])
            self.assertIn("final-review-submit", final_prepared["subagent_prompt"])
            self.assertIn(
                "one complete file operation",
                final_prepared["subagent_prompt"],
            )
            self.assertIn(
                "functions.collaboration.spawn_agent",
                final_prepared["orchestration_instruction"],
            )
            self.assertIn(
                "Do not call functions.collaboration.wait",
                final_prepared["orchestration_instruction"],
            )
            final_resume = next_action(run_root)["step_guide"]
            self.assertEqual(
                "prepared_review_requires_spawn_or_known_handle",
                final_resume["runtime_managed_resume"]["phase"],
            )
            self.assertEqual(
                str(writer_candidate.resolve()),
                final_resume["runtime_managed_resume"]["locked_candidate"],
            )
            final_task = read_data(Path(final_prepared["review_task"]))
            final_review = read_data(Path(final_prepared["review_output"]))
            original_candidate = writer_candidate.read_text(encoding="utf-8")
            writer_candidate.write_text(
                original_candidate + "\n\nИзменение после подготовки.",
                encoding="utf-8",
            )

            final_review["reviewer_run_id"] = "parent-agent"
            write_json(Path(final_prepared["review_output"]), final_review)
            with self.assertRaisesRegex(
                ValueError, "final_reviewer_identity_mismatch"
            ):
                submit_final_review(
                    run_root,
                    Path(final_prepared["review_output"]),
                )
            final_review["reviewer_run_id"] = final_prepared["reviewer_run_id"]
            for row in final_review["judgments"]:
                row["classification"] = "distinct"
                row["rationale"] = "Sections have different reader jobs."
                for optional in (
                    "semantic_delta",
                    "recap_policy_ref",
                    "repair_action",
                ):
                    row.pop(optional, None)
            final_review["full_material_verdict"] = "fail"
            final_review["full_material_rationale"] = (
                "The complete candidate needs one concrete closing instruction."
            )
            final_review["unresolved_blockers"] = [
                "missing_concrete_closing_instruction"
            ]
            snapshot_text = Path(final_prepared["candidate_snapshot"]).read_text(
                encoding="utf-8"
            )
            evidence_quote = next(
                line.strip()
                for line in snapshot_text.splitlines()
                if line.strip() and not line.lstrip().startswith("#")
            )
            for row in final_review.get("obligation_reviews", []):
                row["status"] = "pass"
                row["evidence_quote"] = evidence_quote
                row["rationale"] = "The candidate shows the required instruction."
            conversion_review = final_review.get("conversion_action_review")
            if isinstance(conversion_review, dict):
                conversion_review["status"] = "pass"
                conversion_review["rationale"] = (
                    "The candidate does not invent an unsupported conversion path."
                )
            write_json(Path(final_prepared["review_output"]), final_review)
            final_recovered = prepare_final_review(run_root, writer_candidate)
            final_submitted = read_data(Path(final_prepared["review_submission"]))
            self.assertEqual("fail", final_submitted["full_material_verdict"])
            self.assertEqual(
                "run_final_finalize",
                final_recovered["next_required_action"],
            )
            self.assertNotIn("spawn_agent_call", final_recovered)
            self.assertFalse(final_recovered["spawn_receipt_required"])
            submitted_final_resume = next_action(run_root)["step_guide"]
            self.assertEqual(
                "submitted_review_ready_to_finalize",
                submitted_final_resume["runtime_managed_resume"]["phase"],
            )
            self.assertFalse(
                submitted_final_resume["recording"]["spawn_receipt_required"]
            )
            self.assertIn(
                "final-finalize",
                submitted_final_resume["recording"]["recommended_command"],
            )
            self.assertEqual(
                final_task["pair_inventory_count"],
                len(final_review["judgments"]),
            )

            final_result = finalize_final_review(run_root, writer_candidate)
            self.assertEqual(
                "repair_required",
                final_result["attempt"]["decision"]["status"],
            )
            self.assertEqual(
                final_prepared["candidate_sha256"],
                final_result["attempt"]["candidate_sha256"],
            )
            self.assertNotEqual(
                sha256_file(writer_candidate),
                final_result["attempt"]["candidate_sha256"],
            )
            self.assertEqual("repair_step", final_result["next_action"]["action"])
            self.assertIn(
                "final-repair-prepare",
                final_result["next_action"]["step_guide"]["recording"][
                    "recommended_command"
                ],
            )
            writer_candidate.write_text(original_candidate, encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError, "final_review_repair_prepare_required"
            ):
                prepare_final_review(run_root, writer_candidate)

            repair = prepare_final_repair(run_root, writer_candidate)
            self.assertEqual(
                ["missing_concrete_closing_instruction"],
                repair["full_material_blockers"],
            )
            writer_candidate.write_text(
                writer_candidate.read_text(encoding="utf-8")
                + "\n\nЗафиксируйте итоговую классификацию в журнале проверки.",
                encoding="utf-8",
            )
            registered = register_final_repair(run_root, writer_candidate)
            self.assertEqual(
                "write-content",
                registered["next_action"]["next_step"],
                registered["next_action"],
            )
            self.assertIn("write-content", registered["invalidated_steps"])
            self.assertIn("verify-semantic-output", registered["invalidated_steps"])

            repaired_writer_prepared = prepare_writer_step(
                run_root,
                writer_candidate,
            )
            self.assertTrue(repaired_writer_prepared["registered_final_repair"])
            self.assertEqual(
                "finalize_registered_repair_candidate",
                repaired_writer_prepared["next_required_action"],
            )
            repaired_writer = finalize_writer_step(run_root, writer_candidate)
            self.assertEqual("passed", repaired_writer["attempt"]["decision"]["status"])
            repaired_semantic = finalize_semantic_output_step(
                run_root,
                writer_candidate,
            )
            self.assertEqual(
                "passed",
                repaired_semantic["attempt"]["decision"]["status"],
            )
            self.assertEqual(
                "plan-content-visuals",
                repaired_semantic["next_action"]["next_step"],
            )
            repaired_visual = finalize_noop_visual_plan(
                run_root,
                decision_reason="The repaired short note still needs no visual.",
            )
            self.assertEqual(
                "final-quality-check",
                repaired_visual["next_action"]["next_step"],
            )

            repaired_final_prepared = prepare_final_review(
                run_root,
                writer_candidate,
            )
            repaired_final_review = read_data(
                Path(repaired_final_prepared["review_output"])
            )
            for row in repaired_final_review["judgments"]:
                row["classification"] = "distinct"
                row["rationale"] = "Sections have different reader jobs."
                for optional in (
                    "semantic_delta",
                    "recap_policy_ref",
                    "repair_action",
                ):
                    row.pop(optional, None)
            repaired_final_review["full_material_verdict"] = "pass"
            repaired_final_review["full_material_rationale"] = (
                "The repaired candidate is coherent and all bound evidence passes."
            )
            repaired_snapshot_text = Path(
                repaired_final_prepared["candidate_snapshot"]
            ).read_text(encoding="utf-8")
            repaired_evidence_quote = next(
                line.strip()
                for line in repaired_snapshot_text.splitlines()
                if line.strip() and not line.lstrip().startswith("#")
            )
            for row in repaired_final_review.get("obligation_reviews", []):
                row["status"] = "pass"
                row["evidence_quote"] = repaired_evidence_quote
                row["rationale"] = "The repaired candidate follows the instruction."
            repaired_conversion_review = repaired_final_review.get(
                "conversion_action_review"
            )
            if isinstance(repaired_conversion_review, dict):
                repaired_conversion_review["status"] = "pass"
                repaired_conversion_review["rationale"] = (
                    "The repaired candidate follows the supplied conversion policy."
                )
            write_json(
                Path(repaired_final_prepared["review_output"]),
                repaired_final_review,
            )
            submit_final_review(
                run_root,
                Path(repaired_final_prepared["review_output"]),
            )
            repaired_final_result = finalize_final_review(
                run_root,
                writer_candidate,
            )
            self.assertEqual(
                "passed",
                repaired_final_result["attempt"]["decision"]["status"],
            )
            self.assertEqual("done", repaired_final_result["next_action"]["action"])
            self.assertTrue(
                (run_root / "reports" / "material-report.md").is_file()
            )

    def test_blueprint_finalize_rejects_unissued_reviewer_identity(self) -> None:
        request = {
            "family": "article",
            "operation": "create",
            "mode": "simple",
            "context_scope": "standalone",
            "content_shape": "short",
            "topic": "Тест",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "identity-bound-blueprint", request, plan)
            run_root = Path(created["run_root"])
            bootstrap_standalone_run(run_root)
            status = read_data(run_root / "status.yaml")
            status["current_step"] = "build-content-blueprint"
            write_json(run_root / "status.yaml", status)
            blueprint = root / "blueprint.json"
            write_json(blueprint, {
                "blocks": [{
                    "block_id": "single",
                    "title": "Один блок",
                    "reader_job": "Получить ответ",
                    "main_claim": "Ответ краткий",
                    "new_information": "Одна мысль",
                    "recap_allowed": False,
                }, {
                    "block_id": "second",
                    "title": "Второй блок",
                    "reader_job": "Применить ответ",
                    "main_claim": "Ответ применим",
                    "new_information": "Порядок действий",
                    "recap_allowed": False,
                }],
            })
            prepared = prepare_blueprint_review(run_root, blueprint)
            task = read_data(Path(prepared["review_task"]))
            write_json(Path(prepared["review_output"]), {
                "artifact_type": "semantic_redundancy_review",
                "task_sha256": task["task_sha256"],
                "candidate_sha256": task["candidate_sha256"],
                "execution_mode": "dedicated_host_subagent",
                "reviewer_role": "semantic_redundancy_reviewer",
                "fresh_context": True,
                "full_candidate_received": True,
                "reviewer_run_id": "main-agent-self-review",
                "independent": True,
                "global_review": {
                    "all_units_reviewed": True,
                    "shortlist_only": False,
                    "missed_pair_scan_performed": True,
                },
                "judgments": [{
                    "pair_id": task["required_pairs"][0]["pair_id"],
                    "left_id": task["required_pairs"][0]["left_id"],
                    "right_id": task["required_pairs"][0]["right_id"],
                    "verdict": "complementary",
                    "rationale": "Different reader jobs.",
                }],
                "repair_lineage": [],
            })

            with self.assertRaisesRegex(ValueError, "blueprint_reviewer_identity_mismatch"):
                submit_blueprint_review(
                    run_root,
                    Path(prepared["review_output"]),
                )
            invalid_review = read_data(Path(prepared["review_output"]))
            invalid_review["reviewer_run_id"] = prepared["reviewer_run_id"]
            write_json(Path(prepared["review_output"]), invalid_review)
            with self.assertRaisesRegex(
                ValueError, "blueprint_review_protocol_invalid"
            ):
                submit_blueprint_review(
                    run_root,
                    Path(prepared["review_output"]),
                )
            self.assertEqual([], load_attempts(run_root, "build-content-blueprint"))

    def test_blueprint_repair_prepare_prefills_exact_lineage_rows(self) -> None:
        request = {
            "family": "article",
            "operation": "create",
            "mode": "simple",
            "context_scope": "standalone",
            "content_shape": "short",
            "topic": "Тест repair lineage",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "lineage-blueprint", request, plan)
            run_root = Path(created["run_root"])
            bootstrap_standalone_run(run_root)
            status = read_data(run_root / "status.yaml")
            status["current_step"] = "build-content-blueprint"
            write_yaml(run_root / "status.yaml", status)

            rejected_blueprint = {
                "artifact_type": "content_blueprint",
                "blocks": [{
                    "block_id": "overview",
                    "title": "Обзор",
                    "reader_job": "Понять подход",
                    "main_claim": "Подход использует несколько сигналов",
                    "new_information": "Сигналы проверяются вместе",
                }, {
                    "block_id": "duplicate",
                    "title": "Тот же обзор",
                    "reader_job": "Понять подход повторно",
                    "main_claim": "Подход использует несколько сигналов",
                    "new_information": "Сигналы снова проверяются вместе",
                }],
            }
            task = prepare_redundancy_task(
                phase="blueprint",
                producer_run_id="previous-producer",
                raw_units=rejected_blueprint,
            )
            pair = task["required_pairs"][0]
            report = verify_redundancy_review(task, {
                "artifact_type": "semantic_redundancy_review",
                "task_sha256": task["task_sha256"],
                "candidate_sha256": task["candidate_sha256"],
                "execution_mode": "dedicated_host_subagent",
                "reviewer_role": "semantic_redundancy_reviewer",
                "fresh_context": True,
                "full_candidate_received": True,
                "reviewer_run_id": "previous-reviewer",
                "independent": True,
                "global_review": {
                    "all_units_reviewed": True,
                    "shortlist_only": False,
                    "missed_pair_scan_performed": True,
                },
                "judgments": [{
                    "pair_id": pair["pair_id"],
                    "left_id": pair["left_id"],
                    "right_id": pair["right_id"],
                    "classification": "partial_overlap",
                    "rationale": "The blocks repeat the same reader decision.",
                    "repair_action": "Differentiate the second block.",
                }],
                "repair_lineage": [],
            })
            self.assertEqual("fail", report["status"])
            step_root = run_root / "steps" / "build-content-blueprint"
            report_path = step_root / "working" / "redundancy-report-1.json"
            manifest_path = step_root / "working" / "evidence-manifest-1.json"
            write_json(report_path, report)
            write_json(manifest_path, {
                "redundancy_reports": {
                    "structure": {
                        "ref": report_path.relative_to(run_root).as_posix(),
                    },
                },
            })
            write_yaml(step_root / "attempt-1.yaml", {
                "step_id": "build-content-blueprint",
                "execution_number": 1,
                "evidence_manifest_ref": manifest_path.relative_to(
                    run_root
                ).as_posix(),
                "decision": {"status": "repair_required"},
            })

            repaired_blueprint = root / "repaired-blueprint.json"
            write_json(repaired_blueprint, {
                "artifact_type": "content_blueprint",
                "blocks": [{
                    "block_id": "overview",
                    "title": "Обзор",
                    "reader_job": "Понять подход",
                    "main_claim": "Подход использует несколько сигналов",
                    "new_information": "Сигналы проверяются вместе",
                }, {
                    "block_id": "workflow",
                    "title": "Порядок проверки",
                    "reader_job": "Применить подход",
                    "main_claim": "Проверка идёт по шагам",
                    "new_information": "Порядок снижает ложные срабатывания",
                }],
            })
            prepared = prepare_blueprint_review(run_root, repaired_blueprint)
            scaffold = read_data(Path(prepared["review_output"]))
            self.assertEqual([{
                "previous_pair_id": pair["pair_id"],
                "resolution": None,
                "explanation": None,
                "current_unit_ids": [],
            }], scaffold["repair_lineage"])
            self.assertIn(
                "prefilled repair_lineage.previous_pair_id",
                prepared["subagent_prompt"],
            )
            self.assertIn("one complete file operation", prepared["subagent_prompt"])

    def test_corrected_checker_can_recheck_same_candidate(self) -> None:
        request = {
            "family": "article",
            "operation": "create",
            "mode": "simple",
            "context_scope": "standalone",
            "content_shape": "short",
            "topic": "Тест",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plan = build_route_plan(request, project_root=root)
            created = create_run_pack(root, "checker-retry", request, plan)
            run_root = Path(created["run_root"])
            candidate = run_root / "inputs" / "standalone-context.yaml"
            candidate_sha256 = sha256_file(candidate)
            ledger_path = run_root / "inputs" / "execution-identities.json"

            def identities(label: str) -> tuple[dict, dict]:
                ledger = read_data(ledger_path)
                ledger, producer = issue_execution_identity(
                    ledger, "producer", label=f"{label}:producer"
                )
                write_json(ledger_path, ledger)
                ledger, checker = issue_execution_identity(
                    ledger, "checker", label=f"{label}:checker"
                )
                write_json(ledger_path, ledger)
                return producer, checker

            producer, checker = identities("invalid")
            first = record_step_attempt(
                run_root,
                "apply-standalone-context",
                producer["execution_id"],
                candidate,
                {
                    "checker_run_id": checker["execution_id"],
                    "candidate_sha256": candidate_sha256,
                    "unresolved_blockers": [],
                },
                producer_identity_token=producer["token"],
                checker_identity_token=checker["token"],
            )
            self.assertEqual("recheck_only", first["status"])
            self.assertEqual(0, first["execution_count"])
            self.assertEqual(
                ["deterministic_verdict_missing"],
                first["blocker_codes"],
            )
            self.assertEqual(
                [],
                load_attempts(run_root, "apply-standalone-context"),
            )

            producer, checker = identities("corrected")
            second = record_step_attempt(
                run_root,
                "apply-standalone-context",
                producer["execution_id"],
                candidate,
                {
                    "checker_run_id": checker["execution_id"],
                    "candidate_sha256": candidate_sha256,
                    "deterministic_verdict": "pass",
                    "unresolved_blockers": [],
                },
                producer_identity_token=producer["token"],
                checker_identity_token=checker["token"],
            )

            self.assertEqual(1, second["execution_number"])
            self.assertEqual("passed", second["decision"]["status"])


if __name__ == "__main__":
    unittest.main()

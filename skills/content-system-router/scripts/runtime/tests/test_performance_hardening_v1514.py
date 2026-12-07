from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
os.environ.setdefault("SUPER_UK_SYSTEM_ROOT", str(SKILL_ROOT / "references" / "system"))

from super_uk_content.cli import (  # noqa: E402
    _compact_finalize_result,
    _compact_navigation,
)
from super_uk_content.morphology import check_semantic_coverage  # noqa: E402
from super_uk_content.run_pack import (  # noqa: E402
    SEMANTIC_EVALUATION_MAX_TOTAL,
    SEMANTIC_REPAIR_MAX_CYCLES,
    _apply_deterministic_phrase_closures,
    _persist_agent_step_guide,
    _refresh_run_status,
    _reusable_semantic_output_reviews,
    _semantic_output_review_groups,
)
from super_uk_content.utils import (  # noqa: E402
    read_data,
    stable_hash,
    write_json,
    write_yaml,
)


class PerformanceHardeningV1514Test(unittest.TestCase):
    def test_semantic_budget_is_three_total_evaluations(self) -> None:
        self.assertEqual(2, SEMANTIC_REPAIR_MAX_CYCLES)
        self.assertEqual(3, SEMANTIC_EVALUATION_MAX_TOTAL)

    def test_morphology_and_lemma_reordering_close_deterministically(self) -> None:
        requirements = [
            {
                "item_id": "phrase-morphology",
                "item_type": "recommended_phrase",
                "text": "анализ конкурентов",
                "planned_action": "add_naturally",
            },
            {
                "item_id": "phrase-reordered",
                "item_type": "thematic_phrase",
                "text": "проверка текста",
                "planned_action": "add_naturally",
            },
            {
                "item_id": "phrase-missing",
                "item_type": "recommended_phrase",
                "text": "редакционная политика",
                "planned_action": "add_naturally",
            },
        ]
        coverage = check_semantic_coverage(
            "Анализ конкурента завершён. Затем выполнена текста проверка.",
            requirements,
            "ru",
        )

        closed = _apply_deterministic_phrase_closures(coverage)

        self.assertEqual(
            {"phrase-morphology", "phrase-reordered"},
            closed,
        )
        missing = next(
            row for row in coverage["rows"] if row["item_id"] == "phrase-missing"
        )
        self.assertEqual("needs_semantic_review", missing["status"])
        self.assertNotIn("deterministic_phrase_closure", missing)

    def test_sentence_lemma_match_closes_phrase_without_model_review(self) -> None:
        coverage = check_semantic_coverage(
            (
                "Конкурентов в этом подробном материале сначала сравнивают по "
                "множеству критериев и лишь затем завершают анализ."
            ),
            [{
                "item_id": "phrase-sentence-lemmas",
                "item_type": "recommended_phrase",
                "text": "анализ конкурента",
                "planned_action": "add_naturally",
            }],
            "ru",
        )

        closed = _apply_deterministic_phrase_closures(coverage)

        self.assertEqual({"phrase-sentence-lemmas"}, closed)
        row = coverage["rows"][0]
        self.assertEqual("covered", row["status"])
        self.assertEqual(
            "sentence_lemma_unordered",
            row["deterministic_phrase_closure"]["method"],
        )

    def test_equal_semantic_concepts_share_one_model_decision(self) -> None:
        groups = _semantic_output_review_groups([
            {
                "item_id": "p1",
                "text": "мониторинг бренда",
                "semantic_concept": "Отслеживание бренда",
            },
            {
                "item_id": "p2",
                "text": "контроль упоминаний",
                "semantic_concept": "отслеживание   бренда",
            },
            {
                "item_id": "p3",
                "text": "отчётность",
                "semantic_concept": "Регулярная отчётность",
            },
        ])

        self.assertEqual(2, len(groups))
        self.assertEqual(
            ["p1", "p2"],
            [row["item_id"] for row in groups[0]["members"]],
        )

    def test_passed_review_is_reused_only_while_quote_survives(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            working = (
                root
                / "steps"
                / "_invalidated"
                / "content-revision-0002"
                / "verify-semantic-output"
                / "working"
            )
            state = {
                "schema_version": 1,
                "artifact_type": "semantic_output_managed_preparation",
                "execution_number": 1,
                "writer_pack_sha256": "a" * 64,
            }
            state["preparation_sha256"] = stable_hash(state)
            write_json(working / "managed-preparation-1.json", state)
            write_json(working / "reviewed-coverage-1.json", {"rows": [{
                "item_id": "p1",
                "semantic_review_verdict": "COVERED",
                "semantic_review_independent": True,
                "semantic_reviewer_run_id": "reviewer-1",
                "semantic_evidence_quote": "подтверждённый смысл",
            }]})

            reused = _reusable_semantic_output_reviews(
                root,
                text="В тексте остался подтверждённый смысл.",
                writer_pack_sha256="a" * 64,
            )
            removed = _reusable_semantic_output_reviews(
                root,
                text="Фрагмент полностью переписан.",
                writer_pack_sha256="a" * 64,
            )

            self.assertEqual({"p1"}, set(reused))
            self.assertEqual({}, removed)

    def test_compact_navigation_keeps_command_and_hash_bound_contract(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            guide = {
                "title": "Проверка",
                "acceptance": [f"large-rule-{index}" for index in range(100)],
                "owner_instruction_ref": "references/system/skills/check/instructions.md",
                "recording": {
                    "recommended_command": "check-finalize --run-root RUN_ROOT",
                    "managed_by_runtime": True,
                },
                "runtime_required_inputs": {
                    "candidate_path": str(root / "candidate.json"),
                    "candidate_sha256": "a" * 64,
                },
            }
            contract = _persist_agent_step_guide(root, "check", 1, guide)
            compact = _compact_navigation({
                "action": "execute_step",
                "step_guide": guide,
                "step_contract": contract,
            })

            self.assertNotIn("acceptance", compact["step_guide"])
            self.assertEqual(
                "check-finalize --run-root RUN_ROOT",
                compact["step_guide"]["recording"]["recommended_command"],
            )
            self.assertIsNone(compact["step_guide"]["owner_instruction_ref"])
            self.assertFalse(
                compact["step_guide"]["owner_instruction_read_required"]
            )
            self.assertTrue(Path(contract["contract_path"]).is_file())

    def test_terminal_navigation_compacts_semantic_repair_budget(self) -> None:
        compact = _compact_navigation({
            "action": "blocked",
            "terminal": True,
            "semantic_repair_budget": {
                "status": "exhausted",
                "used_repair_cycles": 2,
                "remaining_repair_cycles": 0,
                "max_repair_cycles": 2,
                "automatic_retry_allowed": False,
                "next_failed_evaluation_number": 3,
                "attempt_history": [f"large-{index}" for index in range(100)],
            },
        })

        self.assertNotIn(
            "attempt_history", compact["semantic_repair_budget"]
        )
        self.assertEqual(
            0, compact["semantic_repair_budget"]["remaining_repair_cycles"]
        )

    def test_semantic_finalize_returns_bounded_repair_summary(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            report_path = Path(directory) / "completion.json"
            write_json(report_path, {
                "status": "fail",
                "actual_volume": {"word_count": 700},
                "blockers": ["seo_density_target_not_met:medium"],
                "optimization_summary": {
                    "coverage_groups": [{"group": "medium"}],
                    "density_groups": [{"group": "medium"}],
                },
                "items": [
                    {
                        "item_id": f"item-{index}",
                        "text": "x" * 300,
                        "item_type": "recommended_phrase",
                        "final_status": "missing",
                        "closure_proven": False,
                    }
                    for index in range(20)
                ],
            })
            compact = _compact_finalize_result(
                {
                    "attempt": {},
                    "next_action": {"action": "repair"},
                    "completion_report": str(report_path),
                },
                artifact_type="semantic_finalize_result",
            )

            summary = compact["repair_summary"]
            self.assertEqual(20, summary["unresolved_item_count"])
            self.assertEqual(12, len(summary["unresolved_items"]))
            self.assertTrue(summary["unresolved_items_truncated"])
            self.assertEqual(160, len(summary["unresolved_items"][0]["text"]))

    def test_blocked_step_remains_current_even_when_later_step_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_yaml(root / "status.yaml", {
                "status": "in_progress",
                "blocked_steps": [],
                "current_step": "semantic",
            })
            write_yaml(root / "route-card.yaml", {"steps": [
                {"id": "semantic", "status": "required"},
                {"id": "quality", "status": "required"},
            ]})
            write_yaml(root / "steps" / "semantic" / "status.yaml", {
                "status": "blocked",
            })

            _refresh_run_status(root)
            status = read_data(root / "status.yaml")

            self.assertEqual("blocked", status["status"])
            self.assertEqual("semantic", status["current_step"])
            self.assertEqual(["semantic"], status["blocked_steps"])


if __name__ == "__main__":
    unittest.main()

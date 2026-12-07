from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.context import (  # noqa: E402
    infer_business_claim_policy,
    resolve_context_scope,
)
from super_uk_content.routing import (  # noqa: E402
    build_route_plan,
    resolve_deferred_visual_branch,
)
from super_uk_content.run_evidence import _validate_report_payload  # noqa: E402
from super_uk_content.semantic_design import (  # noqa: E402
    build_resolved_semantic_fitness_review,
    build_semantic_fitness_candidate,
    build_semantic_fitness_review_gate,
    semantic_fitness_model_projection,
    semantic_fitness_independent_review_projection,
    validate_semantic_fitness_model_review,
    validate_semantic_fitness_review,
)
from super_uk_content.semantic_redundancy import (  # noqa: E402
    prepare_redundancy_task,
    validate_redundancy_report,
    verify_redundancy_review,
)
from super_uk_content.utils import stable_hash  # noqa: E402


def _active(plan: dict) -> list[str]:
    return [
        row["id"] for row in plan["steps"]
        if row.get("status") == "pending"
    ]


def _steps(plan: dict) -> dict[str, dict]:
    return {row["id"]: row for row in plan["steps"]}


def _seal(payload: dict, field: str) -> dict:
    payload.pop(field, None)
    payload[field] = stable_hash(payload)
    return payload


def _intake(phrases: list[str]) -> dict:
    inventory = []
    source_rows = []
    dispositions = []
    for index, text in enumerate(phrases, start=1):
        item_id = f"tz-{index:024x}"
        row = {
            "item_id": item_id,
            "source_sheet": "Recommended phrases",
            "source_row": index + 1,
            "source_column": "phrase",
            "source_line": 1,
            "source_order": index,
            "item_type": "recommended_phrase",
            "text": text,
            "priority": "important",
            "raw_delta": None,
            "planned_action": "implement_or_improve",
            "reason": "source phrase",
            "raw_value": text,
        }
        inventory.append(row)
        source_rows.append({
            "sheet": row["source_sheet"],
            "row": row["source_row"],
            "classification": "data",
            "raw_values": [text],
            "atom_ids": [item_id],
            "atom_count": 1,
        })
        dispositions.append({
            "item_id": item_id,
            "source_sheet": row["source_sheet"],
            "source_row": row["source_row"],
            "source_column": row["source_column"],
            "source_line": row["source_line"],
            "source_order": row["source_order"],
            "item_type": row["item_type"],
            "text": text,
            "raw_delta": None,
            "priority": "important",
            "planned_action": "implement_or_improve",
            "reason": "source phrase",
            "target_blocks": [],
            "final_status": "pending",
        })
    payload = {
        "schema_version": 1,
        "artifact_type": "normalized_semantic_intake",
        "source_row_inventory": source_rows,
        "full_input_inventory": inventory,
        "term_disposition_seed": dispositions,
        "inventory_is_truncated": False,
        "reconciliation": {
            "non_header_source_rows": len(source_rows),
            "raw_atoms": len(inventory),
            "normalized_items": len(inventory),
            "disposition_rows": len(dispositions),
            "unaccounted_rows": [],
            "duplicate_item_ids": 0,
        },
        "blockers": [],
    }
    return _seal(payload, "contract_sha256")


TASK_CONTEXT = {
    "family": "commercial",
    "operation": "create",
    "topic": "Мониторинг бренда",
    "primary_intent": "выбрать мониторинг бренда",
    "reader_job": "понять пользу мониторинга",
}


class CompactRouteTests(unittest.TestCase):
    def test_simple_route_is_compact_and_has_only_two_repetition_owners(self) -> None:
        plan = build_route_plan({
            "family": "article",
            "operation": "create",
            "mode": "simple",
            "topic": "Короткое определение",
            "context_scope": "standalone",
            "requires_visuals": False,
        })
        active = _active(plan)
        self.assertEqual("compact", plan["route_profile"])
        self.assertIn("compile-writer-policy-bundle", active)
        self.assertIn("build-content-blueprint", active)
        self.assertIn("write-content", active)
        self.assertIn("verify-semantic-output", active)
        self.assertIn("final-quality-check", active)
        for omitted in (
            "select-semantic-competitors",
            "research-semantic-competitors",
            "validate-keyword-demand",
            "generate-seo-task",
            "edit-content",
            "verify-commercial-page",
            "reflect-on-run",
        ):
            self.assertNotIn(omitted, active)
        self.assertEqual(
            ["build-content-blueprint", "verify-semantic-output"],
            [
                step
                for step in active
                if step in {"build-content-blueprint", "verify-semantic-output"}
            ],
        )

    def test_explicit_short_shape_uses_compact_route_in_standard_mode(self) -> None:
        plan = build_route_plan({
            "family": "article",
            "operation": "create",
            "mode": "standard",
            "content_shape": "glossary",
            "topic": "Краулинговый бюджет",
            "context_scope": "standalone",
        })
        self.assertEqual("compact", plan["route_profile"])
        self.assertNotIn("edit-content", _active(plan))

    def test_single_unit_material_still_yields_two_zero_pair_reports(self) -> None:
        review_common = {
            "artifact_type": "semantic_redundancy_review",
            "execution_mode": "dedicated_host_subagent",
            "reviewer_role": "semantic_redundancy_reviewer",
            "fresh_context": True,
            "full_candidate_received": True,
            "reviewer_run_id": "reviewer-2",
            "independent": True,
            "global_review": {
                "all_units_reviewed": True,
                "shortlist_only": False,
                "missed_pair_scan_performed": True,
            },
            "judgments": [],
            "repair_lineage": [],
        }
        blueprint_task = prepare_redundancy_task(
            phase="blueprint",
            producer_run_id="writer-1",
            raw_units={"blocks": [{
                "block_id": "definition",
                "title": "Определение",
                "reader_job": "Понять термин",
                "main_claim": "Термин обозначает процесс",
                "new_information": "Короткая предметная граница",
            }]},
        )
        blueprint_review = {
            **review_common,
            "task_sha256": blueprint_task["task_sha256"],
            "candidate_sha256": blueprint_task["candidate_sha256"],
        }
        blueprint_report = verify_redundancy_review(
            blueprint_task,
            blueprint_review,
        )

        with tempfile.TemporaryDirectory() as temporary:
            text_path = Path(temporary) / "short.md"
            text_path.write_text(
                "# Краулинговый бюджет\n\nЭто лимит ресурсов поискового робота.",
                encoding="utf-8",
            )
            final_task = prepare_redundancy_task(
                phase="final",
                producer_run_id="writer-1",
                text_path=text_path,
            )
            final_review = {
                **review_common,
                "task_sha256": final_task["task_sha256"],
                "candidate_sha256": final_task["candidate_sha256"],
            }
            final_report = verify_redundancy_review(final_task, final_review)

        for task, report, phase in (
            (blueprint_task, blueprint_report, "blueprint"),
            (final_task, final_report, "final"),
        ):
            self.assertEqual("pass", report["status"], report["blockers"])
            self.assertEqual(1, report["unit_count"])
            self.assertEqual(0, report["pair_inventory_count"])
            self.assertEqual([], validate_redundancy_report(
                report,
                expected_phase=phase,
                expected_candidate_sha256=task["candidate_sha256"],
                expected_units=task["units"],
            ))
            self.assertEqual([], _validate_report_payload(
                "structure" if phase == "blueprint" else "final",
                report,
                expected_candidate_sha256=task["candidate_sha256"],
                expected_units=task["units"],
            ))

    def test_blueprint_accepts_common_id_and_heading_aliases(self) -> None:
        task = prepare_redundancy_task(
            phase="blueprint",
            producer_run_id="writer-aliases",
            raw_units={"blocks": [
                {
                    "id": "intro",
                    "heading": "Введение",
                    "reader_job": "Понять различие",
                    "main_claim": "События различаются",
                    "new_information": "Источники данных тоже различаются",
                },
                {
                    "unit_id": "checklist",
                    "title": "Проверка",
                    "reader_job": "Проверить событие",
                    "main_claim": "Нужны два сигнала",
                    "new_information": "Один признак недостаточен",
                },
            ]},
        )

        self.assertEqual(
            ["intro", "checklist"],
            [unit["unit_id"] for unit in task["units"]],
        )
        self.assertEqual(
            ["Введение", "Проверка"],
            [unit["heading"] for unit in task["units"]],
        )


class BusinessClaimTests(unittest.TestCase):
    def test_false_flag_cannot_disable_price_guarantee_and_cta(self) -> None:
        request = {
            "family": "commercial",
            "operation": "create",
            "mode": "simple",
            "topic": "SEO-аудит за 50 000 ₽ с гарантией — оставьте заявку",
            "business_claims_required": False,
            "context_scope": "standalone",
        }
        policy = infer_business_claim_policy(request)
        resolution = resolve_context_scope(request)
        plan = build_route_plan(request, context_resolution=resolution)
        self.assertTrue(policy["business_claims_required"])
        self.assertFalse(policy["caller_false_can_disable"])
        self.assertTrue({"commercial_family", "price", "guarantee", "cta"} <= set(policy["signals"]))
        self.assertTrue(plan["business_claims_required"])
        self.assertIn("proof_for_business_claims", plan["minimal_context_gaps"])

    def test_article_with_commercial_content_also_enables_claim_checks(self) -> None:
        policy = infer_business_claim_policy({
            "family": "article",
            "operation": "create",
            "topic": "Результат услуги за 30 дней",
            "cta": "Заказать консультацию",
            "business_claims_required": False,
        })
        self.assertTrue(policy["business_claims_required"])
        self.assertTrue({"result", "cta"} <= set(policy["signals"]))


class VisualBranchRoutingTests(unittest.TestCase):
    VISUAL_PRODUCTION_STEPS = (
        "select-visual-format",
        "generate-raster-visuals",
        "create-svg-or-chart",
        "verify-content-visuals",
    )

    def _request(self, **overrides: object) -> dict:
        request = {
            "family": "article",
            "operation": "create",
            "mode": "standard",
            "topic": "Как выбрать сервис мониторинга",
            "context_scope": "standalone",
        }
        request.update(overrides)
        return request

    def test_unspecified_visuals_are_deferred_but_decision_step_stays_active(self) -> None:
        plan = build_route_plan(self._request())
        steps = _steps(plan)

        self.assertEqual("deferred", plan["visual_branch_state"])
        self.assertEqual([], plan["resolved_visual_formats"])
        self.assertEqual("pending", steps["plan-content-visuals"]["status"])
        self.assertEqual(
            {"deferred"},
            {steps[step_id]["status"] for step_id in self.VISUAL_PRODUCTION_STEPS},
        )
        self.assertEqual(4, plan["deferred_step_count"])
        self.assertEqual(
            sum(row["status"] == "pending" for row in plan["steps"]),
            plan["active_step_count"],
        )
        self.assertNotIn("select-visual-format", _active(plan))

    def test_explicit_or_required_visuals_activate_even_in_simple_mode(self) -> None:
        for activation in (
            {"visuals_requested": True},
            {"requires_visuals": True},
        ):
            with self.subTest(activation=activation):
                plan = build_route_plan(self._request(mode="simple", **activation))
                steps = _steps(plan)
                self.assertEqual("required", plan["visual_branch_state"])
                self.assertEqual(["svg"], plan["resolved_visual_formats"])
                self.assertEqual(0, plan["deferred_step_count"])
                for step_id in (
                    "plan-content-visuals",
                    "select-visual-format",
                    "create-svg-or-chart",
                    "verify-content-visuals",
                ):
                    self.assertEqual("pending", steps[step_id]["status"])

    def test_post_blueprint_resolver_is_pure_hash_bound_and_recounts(self) -> None:
        original = build_route_plan(self._request())
        original_snapshot = dict(original)
        original_steps_snapshot = [dict(row) for row in original["steps"]]
        original_hash = original["plan_sha256"]
        blueprint_hash = "a" * 64

        resolved = resolve_deferred_visual_branch(
            original,
            blueprint_sha256=blueprint_hash,
            decision="useful",
            visual_formats=["chart"],
            decision_reason="Blueprint contains a numeric comparison.",
        )
        steps = _steps(resolved)
        decision = resolved["visual_branch_decision"]

        self.assertEqual(original_snapshot, original)
        self.assertEqual(original_steps_snapshot, original["steps"])
        self.assertEqual("useful", resolved["visual_branch_state"])
        self.assertEqual(["deterministic_chart"], resolved["resolved_visual_formats"])
        self.assertEqual(original_hash, decision["previous_plan_sha256"])
        self.assertEqual(blueprint_hash, decision["blueprint_sha256"])
        unhashed_decision = dict(decision)
        decision_hash = unhashed_decision.pop("decision_sha256")
        self.assertEqual(decision_hash, stable_hash(unhashed_decision))
        unhashed_plan = dict(resolved)
        plan_hash = unhashed_plan.pop("plan_sha256")
        self.assertEqual(plan_hash, stable_hash(unhashed_plan))
        self.assertEqual("pending", steps["select-visual-format"]["status"])
        self.assertEqual("pending", steps["create-svg-or-chart"]["status"])
        self.assertEqual("pending", steps["verify-content-visuals"]["status"])
        self.assertEqual("not_applicable", steps["generate-raster-visuals"]["status"])
        self.assertEqual(0, resolved["deferred_step_count"])
        self.assertEqual(
            sum(row["status"] == "pending" for row in resolved["steps"]),
            resolved["active_step_count"],
        )

    def test_resolver_can_close_branch_and_rejects_tampered_plan(self) -> None:
        original = build_route_plan(self._request())
        resolved = resolve_deferred_visual_branch(
            original,
            blueprint_sha256="b" * 64,
            decision="not_applicable",
            decision_reason="Blueprint has no information that benefits from a visual.",
        )
        steps = _steps(resolved)
        self.assertEqual("pending", steps["plan-content-visuals"]["status"])
        self.assertEqual(
            {"not_applicable"},
            {steps[step_id]["status"] for step_id in self.VISUAL_PRODUCTION_STEPS},
        )

        tampered = dict(original)
        tampered["route"] = "article:update"
        with self.assertRaisesRegex(ValueError, "route_plan_hash_mismatch"):
            resolve_deferred_visual_branch(
                tampered,
                blueprint_sha256="c" * 64,
                decision="useful",
                decision_reason="A visual is useful.",
            )

    def test_explicit_opt_out_is_not_deferred(self) -> None:
        plan = build_route_plan(self._request(visuals_requested=False))
        steps = _steps(plan)
        self.assertEqual("not_applicable", plan["visual_branch_state"])
        self.assertEqual("not_applicable", steps["plan-content-visuals"]["status"])
        self.assertEqual(
            {"not_applicable"},
            {steps[step_id]["status"] for step_id in self.VISUAL_PRODUCTION_STEPS},
        )


class SemanticShortlistTests(unittest.TestCase):
    def _model_review(self, candidate: dict, concept: str = "мониторинг бренда") -> dict:
        projection = semantic_fitness_model_projection(candidate)
        payload = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_model_review",
            "model_review_projection_sha256": projection["projection_sha256"],
            "reviewer_run_id": candidate["producer_run_id"],
            "reviewer_identity": "semantic step owner",
            "independent": False,
            "items": [{
                "item_id": row["item_id"],
                "text": row["text"],
                "item_type": row["item_type"],
                "verdict": "KEEP",
                "reason_codes": ["semantic_concept_recoverable", "topic_relevant"],
                "semantic_concept": concept,
                "reviewer_note": (
                    f"Концепт «{concept}» выражает предметную идею задачи."
                ),
            } for row in projection["items"]],
            "summary": {
                "total": len(projection["items"]),
                "KEEP": len(projection["items"]),
                "REVIEW": 0,
                "REJECT": 0,
            },
        }
        return _seal(payload, "model_review_sha256")

    def _independent_review(self, candidate: dict, primary: dict) -> dict:
        projection = semantic_fitness_independent_review_projection(
            candidate,
            primary,
        )
        payload = {
            "schema_version": 1,
            "artifact_type": "semantic_fitness_independent_review",
            "independent_review_projection_sha256": projection[
                "projection_sha256"
            ],
            "reviewer_run_id": "reviewer-2",
            "reviewer_identity": "independent semantic reviewer",
            "independent": True,
            "items": [{
                "item_id": row["item_id"],
                "text": row["text"],
                "item_type": row["item_type"],
                "primary_verdict": row["primary_verdict"],
                "verdict": "REJECT",
                "reason_codes": list(row["primary_reason_codes"]),
                "semantic_concept": None,
                "reviewer_note": (
                    f"Фраза «{row['text']}» не связана с намерением задачи."
                ),
            } for row in projection["items"]],
            "summary": {
                "total": len(projection["items"]),
                "KEEP": 0,
                "REVIEW": 0,
                "REJECT": len(projection["items"]),
            },
        }
        return _seal(payload, "independent_review_sha256")

    def test_model_gets_only_residual_unique_shortlist(self) -> None:
        intake = _intake([
            "мониторинг бренда",
            "Мониторинг бренда!",
            "сайт топе",
            "магазина seo",
            "URL",
        ])
        candidate = build_semantic_fitness_candidate(
            intake,
            "producer-1",
            TASK_CONTEXT,
        )
        projection = semantic_fitness_model_projection(candidate)
        self.assertEqual(
            ["мониторинг бренда"],
            [row["text"] for row in projection["items"]],
        )
        self.assertEqual(4, candidate["reconciliation"]["deterministic_item_count"])
        model_review = self._model_review(candidate)
        self.assertEqual(
            "pass",
            validate_semantic_fitness_model_review(candidate, model_review)["status"],
        )
        resolved = build_resolved_semantic_fitness_review(
            candidate,
            model_review,
            None,
        )
        validation = validate_semantic_fitness_review(
            intake,
            "producer-1",
            resolved,
            TASK_CONTEXT,
        )
        self.assertEqual("pass", validation["status"], validation["blockers"])
        self.assertEqual(5, validation["reviewed_item_count"])
        self.assertEqual("KEEP", resolved["items"][1]["verdict"])
        self.assertEqual("REJECT", resolved["items"][2]["verdict"])
        self.assertEqual("REJECT", resolved["items"][3]["verdict"])
        self.assertEqual("REJECT", resolved["items"][4]["verdict"])

    def test_note_repetition_does_not_reopen_residual_shortlist(self) -> None:
        intake = _intake(["мониторинг бренда", "поиск упоминаний"])
        candidate = build_semantic_fitness_candidate(
            intake,
            "producer-1",
            TASK_CONTEXT,
        )
        model_review = self._model_review(candidate, concept="релевантная идея")
        for row in model_review["items"]:
            row["reviewer_note"] = "Соответствует теме."
        _seal(model_review, "model_review_sha256")
        validation = validate_semantic_fitness_model_review(candidate, model_review)
        self.assertEqual("pass", validation["status"])
        self.assertEqual([], validation["blockers"])


if __name__ == "__main__":
    unittest.main()

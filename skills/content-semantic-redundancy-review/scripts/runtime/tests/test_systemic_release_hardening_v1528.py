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

from super_uk_content.morphology import MorphologyEngine, check_term  # noqa: E402
from super_uk_content.objective import objective_text_check  # noqa: E402
from super_uk_content.reports import (  # noqa: E402
    build_material_report,
    build_text_handoff,
    reflect_on_run,
)
from super_uk_content.routing import build_route_plan  # noqa: E402
from super_uk_content.run_pack import (  # noqa: E402
    _semantic_repair_budget_projection,
)
from super_uk_content.semantic_optimization import (  # noqa: E402
    compile_semantic_optimization_policy,
    evaluate_semantic_optimization,
)
from super_uk_content.utils import (  # noqa: E402
    read_data,
    sha256_file,
    stable_hash,
    write_json,
    write_yaml,
)
from super_uk_content.workflow_runtime import (  # noqa: E402
    build_term_lock_manifest,
    validate_term_lock_transition,
)


class SystemicReleaseHardeningV1528Test(unittest.TestCase):
    def _write_terminal_binding(self, root: Path) -> None:
        write_yaml(root / "route-card.yaml", {
            "mode": "standard",
            "steps": [{"id": "final-quality-check", "status": "pending"}],
        })
        attempt = {
            "step_id": "final-quality-check",
            "decision": {"status": "passed"},
            "terminal_reason": "final_quality_passed",
        }
        attempt["attempt_sha256"] = stable_hash(attempt)
        write_yaml(
            root / "steps" / "final-quality-check" / "attempt-1.yaml",
            attempt,
        )
        write_yaml(root / "status.yaml", {"material_id": root.name})

    def test_terminal_reports_are_read_only_on_public_repeat(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._write_terminal_binding(root)
            material = {"artifact_type": "material_report", "generated_at": "frozen"}
            material["report_sha256"] = stable_hash(material)
            write_json(root / "reports" / "material-report.json", material)
            reflection = {
                "artifact_type": "run_reflection",
                "user_interventions": [],
            }
            reflection["reflection_sha256"] = stable_hash(reflection)
            write_yaml(root / "reports" / "reflection.yaml", reflection)

            with patch(
                "super_uk_content.reports.verify_run_integrity",
                side_effect=AssertionError("terminal report must not be rebuilt"),
            ):
                self.assertEqual(material, build_material_report(root))
            self.assertEqual(reflection, reflect_on_run(root))

    def test_legacy_terminal_handoff_receipt_gains_generation_binding_once(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self._write_terminal_binding(root)
            candidate = root / "work" / "candidate.md"
            candidate.parent.mkdir(parents=True)
            candidate.write_text("# Принятый текст\n", encoding="utf-8")
            attempt_path = root / "steps" / "final-quality-check" / "attempt-1.yaml"
            attempt = {
                **read_data(attempt_path),
                "candidate_ref": candidate.relative_to(root).as_posix(),
                "candidate_sha256": sha256_file(candidate),
                "recorded_at": "2026-09-04T00:00:00+00:00",
            }
            attempt.pop("attempt_sha256", None)
            attempt["attempt_sha256"] = stable_hash(attempt)
            write_yaml(attempt_path, attempt)
            report = root / "reports" / "material-report.md"
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text("Отчёт\n", encoding="utf-8")
            legacy = {
                "schema_version": 1,
                "artifact_type": "text_handoff_receipt",
                "run_id": root.name,
                "run_status": None,
                "text_status": "latest_recorded_candidate",
                "candidate_ref": candidate.relative_to(root).as_posix(),
                "candidate_sha256": sha256_file(candidate),
                "candidate_bytes": candidate.stat().st_size,
                "material_report_sha256": sha256_file(report),
                "delivery_contract": "full_text_loaded_into_host_context_for_inline_response",
                "loaded_at": "2026-09-04T00:01:00+00:00",
            }
            legacy["receipt_sha256"] = stable_hash(legacy)
            receipt_path = root / "reports" / "text-handoff-receipt.json"
            write_json(receipt_path, legacy)

            first = build_text_handoff(root)
            migrated = read_data(receipt_path)
            second = build_text_handoff(root)

            self.assertEqual(first, second)
            self.assertEqual(
                attempt["attempt_sha256"],
                migrated["terminal_source_attempt_sha256"],
            )
            self.assertEqual(legacy["loaded_at"], migrated["loaded_at"])
            self.assertTrue(
                (
                    root
                    / "reports"
                    / "_legacy"
                    / f"text-handoff-receipt-{legacy['receipt_sha256']}.json"
                ).is_file()
            )

    def test_builtin_russian_backend_conflates_regular_and_alternating_verbs(self) -> None:
        engine = MorphologyEngine("ru")
        self.assertEqual(engine.normalize("знать"), engine.normalize("знает"))
        self.assertEqual(engine.normalize("хотеть"), engine.normalize("хочет"))
        self.assertEqual(engine.normalize("написать"), engine.normalize("напиши"))

    def test_phrase_lemmas_may_be_split_and_reordered_inside_one_sentence(self) -> None:
        result = check_term(
            "Если ученик уже знает основы, он хочет быстрее писать тексты.",
            "хотеть писать знать",
            MorphologyEngine("ru"),
        )
        self.assertTrue(result["covered"])
        self.assertIn(
            result["match_method"],
            {"bounded_morphology_unordered", "sentence_lemma_unordered"},
        )

    def test_density_deduplicates_equivalent_concepts_and_scales_to_text(self) -> None:
        items = [
            {
                "item_id": f"item-{index}",
                "item_type": "recommended_phrase",
                "text": f"термин {index}",
                "semantic_concept": f"концепт {index // 2}",
                "importance": 90,
                "delta": 8,
            }
            for index in range(120)
        ]
        policy = compile_semantic_optimization_policy([], items, [], {})
        report = [
            {
                "item_id": item["item_id"],
                "closure_proven": True,
                "lexical_evidence": {"count": 1},
            }
            for item in items
        ]
        result = evaluate_semantic_optimization(
            policy,
            report,
            text_word_count=1000,
        )
        capacity = result["density_capacity"]
        self.assertGreater(capacity["raw_required_occurrences"], 120)
        self.assertEqual(120, capacity["max_required_occurrences"])
        self.assertLess(capacity["applied_scale"], 1.0)
        self.assertEqual(60, result["density_groups"][0]["concept_count"])

    def test_semantic_pass_closes_old_repair_lineage(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            semantic = root / "steps" / "verify-semantic-output"
            decisions = ["repair_required", "passed", "repair_required"]
            for index, decision in enumerate(decisions, start=1):
                attempt = {
                    "step_id": "verify-semantic-output",
                    "execution_number": index,
                    "recorded_at": f"2026-09-04T00:00:0{index}+00:00",
                    "candidate_sha256": str(index) * 64,
                    "checker": {"unresolved_blockers": []},
                    "decision": {
                        "status": decision,
                        "blocker_codes": [],
                    },
                }
                attempt["attempt_sha256"] = stable_hash(attempt)
                write_yaml(semantic / f"attempt-{index}.yaml", attempt)

            budget = _semantic_repair_budget_projection(root)

            self.assertEqual(1, budget["used_repair_cycles"])
            self.assertEqual(1, budget["remaining_repair_cycles"])
            self.assertEqual(
                stable_hash({
                    key: value
                    for key, value in {
                        **{
                            "step_id": "verify-semantic-output",
                            "execution_number": 2,
                            "recorded_at": "2026-09-04T00:00:02+00:00",
                            "candidate_sha256": "2" * 64,
                            "checker": {"unresolved_blockers": []},
                            "decision": {"status": "passed", "blocker_codes": []},
                        }
                    }.items()
                }),
                budget["lineage"]["accepted_baseline_attempt_sha256"],
            )

    def test_semantic_only_verified_span_becomes_a_term_lock(self) -> None:
        text = "Платформа помогает увидеть, как бренд представлен в ответах ИИ."
        requirements = [{
            "item_id": "brand-monitoring",
            "item_type": "recommended_phrase",
            "text": "мониторинг упоминаний бренда",
            "planned_action": "implement_or_improve",
        }]
        accepted_rows = [{
            **requirements[0],
            "final_status": "covered",
            "closure_proven": True,
            "semantic_review": {
                "evidence_quote": "как бренд представлен в ответах ИИ",
                "evidence_location": None,
            },
        }]
        manifest = build_term_lock_manifest(
            text,
            requirements,
            accepted_semantic_rows=accepted_rows,
        )

        self.assertEqual(1, manifest["lock_count"])
        self.assertEqual("semantic_verified_span", manifest["locks"][0]["closure_basis"])
        self.assertEqual("pass", validate_term_lock_transition(manifest, text)["status"])
        self.assertEqual(
            "fail",
            validate_term_lock_transition(manifest, "Платформа показывает отчёт.")["status"],
        )

    def test_builtin_morphology_does_not_confuse_dat_date_with_give(self) -> None:
        engine = MorphologyEngine("ru")
        engine._analyzer = None

        self.assertEqual("дать", engine.normalize("дать"))
        self.assertNotEqual(engine.normalize("дать"), engine.normalize("дату"))
        self.assertFalse(check_term("Укажите дату запуска.", "дать", engine)["covered"])

    def test_editorial_cta_placeholder_is_an_objective_blocker(self) -> None:
        report = objective_text_check(
            "Начните мониторинг. [CTA: добавить подтвержденный URL]",
            {},
        )
        self.assertEqual("fail", report["status"])
        self.assertIn("unresolved_placeholders", report["blockers"])

    def test_objective_volume_counts_reader_visible_code_examples(self) -> None:
        report = objective_text_check(
            "Ввод.\n\n```text\nпервое слово\n```\n\n`ещё пример`",
            {"max_words": 4},
        )

        self.assertEqual(5, report["findings"]["word_count"])
        self.assertIn("word_count_above_maximum", report["blockers"])

    def test_requires_visuals_false_is_an_explicit_route_opt_out(self) -> None:
        plan = build_route_plan({
            "family": "article",
            "operation": "create",
            "topic": "Тестовая статья",
            "context_scope": "standalone",
            "requires_visuals": False,
        })
        self.assertEqual("not_applicable", plan["visual_branch_state"])


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

from pathlib import Path
import sys
import unittest


TEST_ROOT = Path(__file__).resolve().parent
RUNTIME_ROOT = TEST_ROOT.parent
for import_root in (TEST_ROOT, RUNTIME_ROOT):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))

from super_uk_content.semantic_optimization import (
    compile_semantic_optimization_policy,
    evaluate_semantic_optimization,
)
from super_uk_content.semantic_design import build_writer_ready_semantic_pack
from super_uk_content.utils import stable_hash
from test_semantic_handoff_v2 import KEEP_ID, LEMMA_ID, _design, _intake


def _requirement(
    item_id: str,
    *,
    item_type: str = "zonal_lemma",
    importance: float | None = None,
    delta: float | None = None,
    zone: str | None = None,
) -> dict:
    row = {"item_id": item_id, "item_type": item_type, "text": item_id}
    if importance is not None:
        row["importance"] = importance
    if delta is not None:
        row["delta"] = delta
    if zone is not None:
        row["zone"] = zone
    return row


def _report_row(item_id: str, count: int) -> dict:
    return {
        "item_id": item_id,
        "closure_proven": count > 0,
        "lexical_evidence": {"count": count},
    }


class SemanticOptimizationPolicyTests(unittest.TestCase):
    def test_high_requires_every_item_and_eighty_percent_density(self) -> None:
        items = [_requirement(f"high-{index}", importance=80 + index) for index in range(5)]
        policy = compile_semantic_optimization_policy(items, [], [], {})

        failed = evaluate_semantic_optimization(
            policy,
            [_report_row(item["item_id"], 1 if index < 4 else 0) for index, item in enumerate(items)],
        )
        self.assertEqual("fail", failed["status"])
        self.assertIn("seo_coverage_target_not_met:high", failed["blockers"])

        passed = evaluate_semantic_optimization(
            policy,
            [_report_row(item["item_id"], 1) for item in items],
        )
        self.assertEqual("pass", passed["status"])

    def test_medium_residual_lemmas_require_coverage_without_density(self) -> None:
        items = [_requirement(f"medium-{index}", importance=41 + index) for index in range(10)]
        policy = compile_semantic_optimization_policy(items, [], [], {})
        report = [_report_row(item["item_id"], 1 if index < 8 else 0) for index, item in enumerate(items)]
        result = evaluate_semantic_optimization(policy, report)

        self.assertEqual("pass", result["status"], result["blockers"])
        coverage = result["coverage_groups"][0]
        self.assertEqual(8, coverage["required_covered_item_count"])
        self.assertEqual([], result["density_groups"])

    def test_low_is_not_an_automatic_insertion_gate(self) -> None:
        items = [_requirement(f"low-{index}", importance=10) for index in range(4)]
        policy = compile_semantic_optimization_policy(items, [], [], {})
        result = evaluate_semantic_optimization(
            policy,
            [_report_row(item["item_id"], 0) for item in items],
        )

        self.assertEqual("pass", result["status"])
        self.assertEqual([], result["coverage_groups"])
        self.assertEqual([], result["density_groups"])

    def test_unscored_uses_separate_lemma_phrase_coverage_and_one_density_pool(self) -> None:
        lemmas = [_requirement(f"lemma-{index}") for index in range(10)]
        phrases = [
            _requirement(f"phrase-{index}", item_type="recommended_phrase")
            for index in range(10)
        ]
        policy = compile_semantic_optimization_policy(lemmas, phrases, [], {})
        report = [
            *[_report_row(item["item_id"], 1 if index < 8 else 0) for index, item in enumerate(lemmas)],
            *[_report_row(item["item_id"], 1 if index < 7 else 0) for index, item in enumerate(phrases)],
        ]
        result = evaluate_semantic_optimization(policy, report)

        self.assertEqual("pass", result["status"], result["blockers"])
        self.assertEqual(
            {"unscored_lemmas": 8, "unscored_phrases": 7},
            {row["group"]: row["required_covered_item_count"] for row in result["coverage_groups"]},
        )
        self.assertEqual("unscored_all", result["density_groups"][0]["group"])
        self.assertEqual(5, result["density_groups"][0]["required_occurrence_count"])

    def test_main_reaches_full_target_even_when_importance_is_low(self) -> None:
        item = _requirement("core", importance=20, delta=3)
        policy = compile_semantic_optimization_policy(
            [item], [], [], {"main_semantic_item_ids": ["core"]}
        )
        failed = evaluate_semantic_optimization(policy, [_report_row("core", 2)])
        passed = evaluate_semantic_optimization(policy, [_report_row("core", 3)])

        self.assertIn("seo_main_density_not_met:core", failed["blockers"])
        self.assertEqual("pass", passed["status"])

    def test_raw_delta_is_capped_before_writer_handoff(self) -> None:
        phrase = _requirement(
            "phrase", item_type="recommended_phrase", importance=90, delta=20
        )
        lemma = _requirement("lemma", importance=90, delta=20)
        main = _requirement(
            "main", item_type="recommended_phrase", importance=90, delta=20
        )

        policy = compile_semantic_optimization_policy(
            [lemma], [phrase, main], [], {"main_semantic_item_ids": ["main"]}
        )
        by_id = {row["item_id"]: row for row in policy["items"]}

        self.assertEqual(1, by_id["lemma"]["recommended_occurrences"])
        self.assertEqual(3, by_id["phrase"]["recommended_occurrences"])
        self.assertEqual(5, by_id["main"]["recommended_occurrences"])

    def test_a_and_ui_are_excluded_for_writer_and_checker(self) -> None:
        direct_ui = _requirement("ui-direct", importance=100, zone="UI")
        parent = _requirement("parent", importance=100)
        directive = {
            "item_id": "directive",
            "item_type": "zone_directive",
            "parent_item_id": "parent",
            "zone": "A",
            "delta": 5,
        }
        policy = compile_semantic_optimization_policy(
            [direct_ui, parent], [], [directive], {}
        )
        result = evaluate_semantic_optimization(
            policy, [_report_row("ui-direct", 0), _report_row("parent", 0)]
        )

        self.assertTrue(all(
            row["copywriting_scope"] == "ignored_noncopy_zone"
            for row in policy["items"]
        ))
        self.assertEqual("pass", result["status"])

    def test_writer_pack_receives_policy_and_main_role_before_writing(self) -> None:
        intake = _intake()
        for item in intake["full_input_inventory"]:
            if item["item_id"] == LEMMA_ID:
                item["importance"] = 90
            elif item["item_id"] == KEEP_ID:
                item["importance"] = 50
        intake["contract_sha256"] = stable_hash({
            key: value for key, value in intake.items() if key != "contract_sha256"
        })
        design = _design(intake)
        design["semantic_strategy"]["optimization_policy_version"] = 1
        design["semantic_strategy"]["main_semantic_item_ids"] = [KEEP_ID]
        design["design_sha256"] = stable_hash({
            key: value for key, value in design.items() if key != "design_sha256"
        })

        pack = build_writer_ready_semantic_pack(intake, design)
        by_id = {
            row["item_id"]: row
            for row in [*pack["zonal_lemmas"], *pack["phrases"]]
        }
        self.assertEqual("high", by_id[LEMMA_ID]["optimization_tier"])
        self.assertEqual("advisory_lemmas", by_id[LEMMA_ID]["density_group"])
        self.assertEqual(0.0, by_id[LEMMA_ID]["density_target_ratio"])
        self.assertEqual("main", by_id[KEEP_ID]["semantic_role"])
        self.assertEqual(1.0, by_id[KEEP_ID]["density_target_ratio"])
        self.assertEqual(
            "seo-phrase-first-residual-lemmas-v4",
            pack["optimization_policy"]["policy_version"],
        )


if __name__ == "__main__":
    unittest.main()

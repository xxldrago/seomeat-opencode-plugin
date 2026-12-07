from __future__ import annotations

import json
import unittest

import test_director_runtime as fixtures

runtime = fixtures.runtime


class StatusScorecardContractTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli
    init_run = fixtures.DirectorRuntimeTests.init_run

    def test_status_before_plan_is_read_only_and_plan_install_still_works(self):
        root = self.init_run()
        state_path = root / "state.json"
        before = state_path.read_bytes()
        self.assertIsNone(json.loads(before)["current_plan"])
        status = self.cli("status", "--run-root", str(root))
        self.assertIsNone(status["route_id"])
        self.assertIsNone(status["goal"])
        self.assertEqual(status["nodes"], [])
        self.assertEqual(status["ready_nodes"], [])
        self.assertEqual(state_path.read_bytes(), before)

        self.cli("plan-template", "--run-root", str(root), "--route", "partial-architecture")
        planned = self.cli("status", "--run-root", str(root))
        self.assertEqual(planned["route_id"], "partial-architecture")
        self.assertTrue(planned["nodes"])
        self.assertTrue(planned["ready_nodes"])

    def test_project_criterion_can_be_changed_to_na_with_explicit_reason(self):
        root = self.init_run()
        state = runtime.load_state(root)
        path = runtime.ensure_scorecard_draft(
            root, state, {"nodes": [{"module": "project-context"}]}, "draft_content"
        )
        card = runtime.read_json(path)
        author = card["criteria"]["author_eeat"]
        self.assertTrue(author["applicable"])
        self.assertEqual(author["reason"], "")
        self.assertIn("non-empty reason", card["completion_contract"]["not_applicable_rule"])
        card.pop("template")
        card.update(summary="Synthetic unit-only assessment.", delivery_status="publication_ready")
        for row in card["criteria"].values():
            if row.get("applicable"):
                row.update(score=100, target=100, status="achieved", evidence=["Synthetic unit evidence"])
        author.update(applicable=False, status="not_applicable", evidence=["No author experience is requested or supplied."])
        runtime.write_json(path, card)
        with self.assertRaisesRegex(runtime.RuntimeErrorWithCode, "author_eeat needs an N/A reason"):
            runtime.validate_scorecard(path, "publication_ready", "draft_content", "create")

        author["reason"] = "The task requests neutral guidance and supplies no validated author experience."
        runtime.write_json(path, card)
        accepted, _ = runtime.validate_scorecard(path, "publication_ready", "draft_content", "create")
        result = next(row for row in accepted["criteria"] if row["id"] == "author_eeat")
        self.assertFalse(result["applicable"])
        self.assertEqual(result["reason"], author["reason"])
        self.assertIsNone(result["score"])

        card["criteria"]["publication_readiness"].update(applicable=False, reason="Cannot waive publication acceptance.")
        runtime.write_json(path, card)
        with self.assertRaisesRegex(runtime.RuntimeErrorWithCode, "Publication acceptance must assess publication_readiness"):
            runtime.validate_scorecard(path, "publication_ready", "draft_content", "create")


if __name__ == "__main__":
    unittest.main()

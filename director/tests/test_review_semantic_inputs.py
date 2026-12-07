from __future__ import annotations

import json
from pathlib import Path
import unittest

import test_director_runtime as fixtures

runtime = fixtures.runtime


class ReviewSemanticInputsTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli
    init_run = fixtures.DirectorRuntimeTests.init_run
    complete_json_node = fixtures.DirectorRuntimeTests.complete_json_node
    complete_text_node = fixtures.DirectorRuntimeTests.complete_text_node
    scorecard_path = fixtures.DirectorRuntimeTests.scorecard_path

    def custom_writer_review(self):
        root = self.init_run()
        brief_path = self.workspace / "brief.json"
        brief_path.write_text(json.dumps({"artifact_type": "semantic_brief", "schema_version": 1,
            "summary": "Synthetic accepted numeric requirement", "concepts": [{"id": "search",
            "phrases": [{"item_id": "p1", "text": "умный поиск", "numeric_required": True, "target_count": 3}]}]}))
        self.cli("import-artifact", "--run-root", str(root), "--artifact-type", "semantic_brief",
                 "--path", str(brief_path), "--reason", "Synthetic unit-only accepted requirement")
        plan_path = self.workspace / "plan.json"
        plan_path.write_text(json.dumps({"schema_version": 1, "route_id": "writer-review", "operation": "create",
            "goal": "Custom route with no editor", "nodes": [
                {"id": "write", "module": "writer", "depends_on": [], "objective": "Write the scoped content"},
                {"id": "review", "module": "publication-reviewer", "depends_on": ["write"],
                 "input_types": ["user_request", "draft_content", "language_scan"],
                 "objective": "Independently review the candidate"}]}))
        self.cli("plan-custom", "--run-root", str(root), "--plan", str(plan_path), "--reason", "Synthetic custom route")
        self.complete_text_node(root, "write", "# Проверка\n\nУмный поиск помогает читателю.")
        return root

    def test_custom_review_binds_current_semantics_before_spawn_and_reuses_same_observations(self):
        root = self.custom_writer_review()
        before = runtime.latest_artifacts(runtime.load_state(root))
        self.assertNotIn("lexical_scan", before)
        self.assertNotIn("term_locks", before)
        packet = self.cli("prepare", "--run-root", str(root), "--node", "review")
        invocation = runtime.read_json(Path(packet["expected_output"]).parent / "invocation.json")
        inputs = invocation["input_artifacts"]
        self.assertTrue({"semantic_brief", "term_locks", "lexical_scan"} <= set(inputs))
        scan = runtime.read_json(Path(inputs["lexical_scan"]["path"]))
        self.assertEqual(scan["text_sha256"], inputs["draft_content"]["sha256"])
        self.assertEqual(scan["semantic_brief_sha256"], inputs["semantic_brief"]["sha256"])
        self.assertEqual(scan["term_locks_sha256"], inputs["term_locks"]["sha256"])
        self.assertFalse(scan["rows"][0]["numeric_satisfied"])
        state = runtime.load_state(root)
        files_before = {str(path): path.read_bytes() for path in (root / "artifacts").rglob("*") if path.is_file()}
        repeated = runtime.prepare_review_semantics(root, state, inputs)
        self.assertEqual(repeated["lexical_scan"], inputs["lexical_scan"])
        replay = self.cli("prepare", "--run-root", str(root), "--node", "review")
        self.assertTrue(replay["replayed"])
        self.assertEqual(files_before, {str(path): path.read_bytes() for path in (root / "artifacts").rglob("*") if path.is_file()})

    def test_content_brief_and_lock_changes_rescan_without_relocking_lost_terms(self):
        root = self.custom_writer_review()
        packet = self.cli("prepare", "--run-root", str(root), "--node", "review")
        inputs = runtime.read_json(Path(packet["expected_output"]).parent / "invocation.json")["input_artifacts"]
        state = runtime.load_state(root)
        original_locks = Path(inputs["term_locks"]["path"]).read_bytes()
        original_scan = inputs["lexical_scan"]["sha256"]
        changed_text = self.workspace / "changed.md"
        changed_text.write_text("# Проверка\n\nПрежний термин случайно исчез.", encoding="utf-8")
        inputs["draft_content"] = runtime.artifact_record("draft_content", changed_text, producer="write", summary="Changed synthetic content")
        inputs = runtime.prepare_review_semantics(root, state, inputs)
        scan = runtime.read_json(Path(inputs["lexical_scan"]["path"]))
        self.assertNotEqual(inputs["lexical_scan"]["sha256"], original_scan)
        self.assertEqual(scan["rows"][0]["deficit"], 3)
        self.assertEqual(scan["lost_locks"][0]["accepted_count"], 1)
        self.assertEqual(Path(inputs["term_locks"]["path"]).read_bytes(), original_locks)

        changed_brief = self.workspace / "changed-brief.json"
        brief = runtime.read_json(Path(inputs["semantic_brief"]["path"]))
        brief["concepts"][0]["phrases"][0]["target_count"] = 4
        runtime.write_json(changed_brief, brief)
        inputs["semantic_brief"] = runtime.artifact_record("semantic_brief", changed_brief, producer="runtime:import", summary="New accepted quantity")
        inputs = runtime.prepare_review_semantics(root, state, inputs)
        scan = runtime.read_json(Path(inputs["lexical_scan"]["path"]))
        self.assertEqual(scan["rows"][0]["deficit"], 4)

        changed_locks = self.workspace / "changed-locks.json"
        locks = json.loads(original_locks)
        locks["locks"][0]["accepted_count"] = 2
        runtime.write_json(changed_locks, locks)
        inputs["term_locks"] = runtime.artifact_record("term_locks", changed_locks, producer="runtime:import", summary="Explicitly supplied locks")
        inputs = runtime.prepare_review_semantics(root, state, inputs)
        scan = runtime.read_json(Path(inputs["lexical_scan"]["path"]))
        self.assertEqual(scan["lost_locks"][0]["accepted_count"], 2)
        self.assertEqual(scan["term_locks_sha256"], inputs["term_locks"]["sha256"])
        self.assertEqual(Path(inputs["term_locks"]["path"]).read_bytes(), changed_locks.read_bytes())

    def test_no_editor_numeric_missing_cannot_be_waived_by_review_blocking_false(self):
        root = self.custom_writer_review()
        content = runtime.latest_artifacts(runtime.load_state(root))["draft_content"]
        self.complete_json_node(root, "review", {"artifact_type": "quality_review", "schema_version": 1,
            "summary": "Synthetic review with an invalid nonblocking quantity claim", "verdict": "pass_with_warnings",
            "reviewed_content_sha256": content["sha256"], "issues": [],
            "semantic_coverage": {"residual_reviews": [{"item_id": "p1", "verdict": "missing", "blocking": False,
                "severity": "minor", "evidence": "Only one of three required occurrences is present."}]}})
        state = runtime.load_state(root)
        self.assertEqual(state["issues"]["checkpoint-review-numeric-seo"]["severity"], "major")
        self.assertEqual(state["issues"]["checkpoint-review-numeric-seo"]["status"], "open")
        self.assertEqual(state["issues"]["checkpoint-review-semantic-residual-missing"]["severity"], "major")
        rejected = self.cli("finish", "--run-root", str(root), "--final-artifact-type", "draft_content",
            "--scorecard", str(self.scorecard_path()), "--decision", "publication_ready", expected=2)
        self.assertIn("critical and major issues", rejected["error"])
        self.assertEqual(runtime.load_state(root)["status"], "active")


if __name__ == "__main__":
    unittest.main()

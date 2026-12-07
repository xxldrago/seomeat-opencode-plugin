from __future__ import annotations

import json
from pathlib import Path
import unittest

import test_director_runtime as fixtures
from source_adapters import project_reference_paths, valid_project_reference

runtime = fixtures.runtime


class RequestEvidenceTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown
    cli = fixtures.DirectorRuntimeTests.cli
    init_run = fixtures.DirectorRuntimeTests.init_run
    complete_json_node = fixtures.DirectorRuntimeTests.complete_json_node

    def test_research_accepts_declared_request_project_fact_without_public_url(self):
        self.request.write_text("Synthetic unit fact: the training school offers introductory courses.", encoding="utf-8")
        root = self.init_run()
        plan = self.workspace / "plan.json"
        plan.write_text(json.dumps({"schema_version": 1, "route_id": "request-evidence",
            "operation": "research", "goal": "Research only the supplied project fact",
            "nodes": [{"id": "research", "module": "researcher", "depends_on": [],
                       "input_types": ["user_request"], "objective": "Attribute the supplied project fact"}]}))
        self.cli("plan-custom", "--run-root", str(root), "--plan", str(plan), "--reason", "Synthetic unit scope")
        request = runtime.latest_artifacts(runtime.load_state(root))["user_request"]
        self.assertNotEqual(request["path"], str(self.request))
        self.complete_json_node(root, "research", {
            "artifact_type": "evidence_pack", "schema_version": 1, "summary": "Attributed project fact",
            "sources": [], "project_evidence": [{"id": "P1", "source_ref": request["path"]}],
            "claims": [{"id": "C1", "source_refs": ["P1"], "claim_type": "project_fact",
                        "evidence_excerpt": "The supplied request says the training school offers introductory courses.",
                        "uncertainty": "User-supplied project information; not an independent performance claim."}],
        })
        state = runtime.load_state(root)
        self.assertEqual(state["nodes"]["research"]["checkpoint_status"], "accepted")
        findings, metrics = runtime._checkpoint_findings(root, state, "research", runtime.load_modules()["researcher"])
        self.assertEqual(metrics["supported_claim_count"], 1)
        self.assertEqual(findings, [])

        # A declared source is not a blanket pass: each claim still needs evidence.
        artifact_path = Path(state["nodes"]["research"]["artifact_ref"]["path"])
        value = runtime.read_json(artifact_path)
        value["claims"][0].pop("evidence_excerpt")
        runtime.write_json(artifact_path, value)
        findings, metrics = runtime._checkpoint_findings(root, state, "research", runtime.load_modules()["researcher"])
        self.assertEqual(metrics["supported_claim_count"], 0)
        self.assertIn("checkpoint-research-research-claim-evidence", {row["id"] for row in findings})

    def test_request_alias_requires_current_hash_and_never_adds_undeclared_original(self):
        root = self.init_run()
        record = runtime.latest_artifacts(runtime.load_state(root))["user_request"]
        aliases = project_reference_paths({"user_request": record})
        self.assertTrue(valid_project_reference(record["path"], aliases))
        self.assertTrue(valid_project_reference(Path(record["path"]).name + "#project-facts", aliases))
        self.assertFalse(valid_project_reference(str(self.request), aliases))
        self.assertFalse(valid_project_reference("https://unrelated.example/fact", aliases))
        self.assertEqual(project_reference_paths({"user_request": {"path": record["path"]}}), {})
        Path(record["path"]).write_text("Changed synthetic request bytes", encoding="utf-8")
        self.assertEqual(project_reference_paths({"user_request": record}), {})


if __name__ == "__main__":
    unittest.main()

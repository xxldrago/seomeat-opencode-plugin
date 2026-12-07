from __future__ import annotations

import copy
from pathlib import Path
import unittest

import test_director_runtime as fixtures
from delivery_reports import write_seo_report

runtime = fixtures.runtime


class OptionalResidualScopeTests(unittest.TestCase):
    setUp = fixtures.DirectorRuntimeTests.setUp
    tearDown = fixtures.DirectorRuntimeTests.tearDown

    def inputs(self):
        content = self.workspace / "content.md"
        content.write_text("# Примеры\n\nПервый пример показывает подход к выбору.", encoding="utf-8")
        brief = {"concepts": [{"id": "examples", "decision": "accept_semantic_group", "numeric_required": False,
            "lexical_obligation": {"mode": "optional_illustrative_examples"},
            "phrases": [{"item_id": "a", "text": "первый пример"}, {"item_id": "b", "text": "другой вариант"}]}]}
        brief_path = self.workspace / "brief.json"
        runtime.write_json(brief_path, brief)
        scan = runtime.semantic_scan(content, brief_path)
        review = {"artifact_type": "quality_review", "schema_version": 1, "summary": "Synthetic independent judgment",
            "reviewed_content_sha256": scan["text_sha256"], "verdict": "pass_with_warnings", "issues": [],
            "semantic_coverage": {"residual_reviews": [{"item_id": "b", "verdict": "missing", "blocking": False,
                "reason": "The accepted illustrative purpose is realized by the first example; this alternative is optional.",
                "evidence": "The first example shows how the reader can choose an approach."}]}}
        return content, brief, scan, review

    def checkpoint(self, content, brief, scan, review):
        records = {}
        for kind, value in (("semantic_brief", brief), ("lexical_scan", scan), ("quality_review", review)):
            path = self.workspace / (kind + ".json")
            runtime.write_json(path, value)
            records[kind] = runtime.artifact_record(kind, path, producer="runtime:unit", summary="Synthetic fixture")
        records["draft_content"] = runtime.artifact_record("draft_content", content, producer="write", summary="Synthetic content")
        state = {"operation": "create", "nodes": {"review": {"artifact_ref": records["quality_review"]}},
                 "artifacts": {kind: [record] for kind, record in records.items()}}
        return runtime._checkpoint_findings(self.workspace, state, "review", runtime.load_modules()["publication-reviewer"])

    def test_explicit_optional_alternative_is_minor_and_stays_missing_in_seo_report(self):
        content, brief, scan, review = self.inputs()
        original = copy.deepcopy(review)
        findings, metrics = self.checkpoint(content, brief, scan, review)
        self.assertEqual([(row["id"], row["severity"]) for row in findings], [("checkpoint-review-semantic-residual-advisory", "minor")])
        self.assertEqual(metrics["advisory_semantic_residual_count"], 1)
        self.assertEqual(metrics["blocking_semantic_residual_count"], 0)
        write_seo_report(self.workspace, scan, brief, review)
        report = runtime.read_json(self.workspace / "seo-coverage.json")
        missing = next(row for row in report["rows"] if row["item_id"] == "b")
        self.assertEqual(missing["semantic_review_status"], "missing")
        self.assertEqual(missing["semantic_review"]["reason"], original["semantic_coverage"]["residual_reviews"][0]["reason"])
        self.assertIn("missing", (self.workspace / "seo-report.md").read_text())
        self.assertEqual(review, original)

    def test_all_missing_concept_or_unsubstantiated_nonblocking_stays_major(self):
        content, brief, scan, review = self.inputs()
        missing = review["semantic_coverage"]["residual_reviews"][0]
        for field, value in (("blocking", None), ("blocking", "false"), ("reason", ""), ("evidence", " ")):
            changed = copy.deepcopy(review)
            changed["semantic_coverage"]["residual_reviews"][0][field] = value
            findings, _ = self.checkpoint(content, brief, scan, changed)
            self.assertIn(("checkpoint-review-semantic-residual-missing", "major"), [(row["id"], row["severity"]) for row in findings])
        scan["rows"][0]["covered"] = False
        review["semantic_coverage"]["residual_reviews"].append({**missing, "item_id": "a"})
        findings, metrics = self.checkpoint(content, brief, scan, review)
        self.assertEqual(metrics["advisory_semantic_residual_count"], 0)
        self.assertEqual(metrics["blocking_semantic_residual_count"], 2)
        self.assertIn("checkpoint-review-semantic-residual-missing", {row["id"] for row in findings})

    def test_mandatory_unknown_modes_and_numeric_quantities_stay_major(self):
        content, brief, scan, review = self.inputs()
        for mode in ("natural_semantic_coverage", "unknown_optional_mode"):
            changed = copy.deepcopy(brief)
            changed["concepts"][0].update(decision="accept_illustrative_context", lexical_obligation={"mode": mode})
            self.assertEqual(runtime.advisory_residual_ids(changed, scan, review["semantic_coverage"]["residual_reviews"]), set())
        for field in ("numeric_required", "exact_match_required"):
            changed = copy.deepcopy(brief)
            target = changed["concepts"][0] if field == "numeric_required" else changed["concepts"][0]["lexical_obligation"]
            target[field] = True
            self.assertEqual(runtime.advisory_residual_ids(changed, scan, review["semantic_coverage"]["residual_reviews"]), set())
        scan["rows"][1].update(numeric_required=True, target_count=2, numeric_satisfied=False, deficit=2)
        findings, metrics = self.checkpoint(content, brief, scan, review)
        self.assertEqual(metrics["advisory_semantic_residual_count"], 0)
        self.assertIn(("checkpoint-review-numeric-seo", "major"), [(row["id"], row["severity"]) for row in findings])

    def test_legacy_explicit_decision_and_evidence_backed_meaning_support(self):
        _, brief, scan, review = self.inputs()
        brief["concepts"][0].pop("lexical_obligation")
        brief["concepts"][0]["decision"] = "accept_illustrative_context"
        scan["rows"][0]["covered"] = False
        rows = review["semantic_coverage"]["residual_reviews"]
        rows.append({"item_id": "a", "verdict": "covered_by_meaning", "evidence": "The opening explains the accepted example's function in different words."})
        self.assertEqual(runtime.advisory_residual_ids(brief, scan, rows), {"b"})
        rows[-1]["evidence"] = ""
        self.assertEqual(runtime.advisory_residual_ids(brief, scan, rows), set())


if __name__ == "__main__":
    unittest.main()

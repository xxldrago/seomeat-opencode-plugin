from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest

SKILL_ROOT = Path(__file__).resolve().parents[3]
SYSTEM_ROOT = SKILL_ROOT / "references" / "system"
os.environ.setdefault("SUPER_UK_SYSTEM_ROOT", str(SYSTEM_ROOT))

from super_uk_content.routing import build_route_plan  # noqa: E402
from super_uk_content.contracts import (  # noqa: E402
    CONTENT_POLICY_STEPS as CONTRACT_CONTENT_POLICY_STEPS,
)
from super_uk_content.run_pack import (  # noqa: E402
    CONTENT_POLICY_STEPS as RUNTIME_CONTENT_POLICY_STEPS,
    _writer_policy_consumption_attestation,
)
from super_uk_content.run_evidence import (  # noqa: E402
    _final_checker_coordination_blockers,
)
from super_uk_content.style import EDITORIAL_RECOMMENDATION_POLICY  # noqa: E402
from super_uk_content.utils import read_data, sha256_file, stable_hash, write_json, write_yaml  # noqa: E402
from super_uk_content.validation import validate_system  # noqa: E402
from super_uk_content.writer_policy import (  # noqa: E402
    build_writer_policy_bundle,
    validate_writer_policy_bundle,
)


class WriterControlsV15Test(unittest.TestCase):
    def test_empty_mandatory_writer_components_fail_closed(self) -> None:
        bundle = build_writer_policy_bundle({}, {}, {}, {}, {})
        result = validate_writer_policy_bundle(bundle)
        self.assertEqual("fail", result["status"])
        self.assertEqual(
            {
                "writer_policy_component_empty:style",
                "writer_policy_component_empty:language",
                "writer_policy_component_empty:humanization",
                "writer_policy_component_empty:author",
            },
            set(result["blockers"]),
        )

    def test_writer_bundle_is_complete_hash_bound_and_tamper_evident(self) -> None:
        bundle = build_writer_policy_bundle(
            {"profile": "style-v2"},
            {"policy": "ru-minimal-dash-quotes-v1"},
            {"profile": "humanization-default"},
            {"voice": "author"},
            {
                "direct_user_instructions": [
                    "Начни с прямой речи автора от первого лица.",
                    {
                        "text": "Сохрани эту формулировку дословно",
                        "exact": True,
                    },
                ],
                "project_instructions": ["Пиши спокойно и предметно."],
                "verbatim_constraints": [
                    "Формулировка без explicit exact остаётся гибкой."
                ],
            },
        )

        self.assertEqual("pass", validate_writer_policy_bundle(bundle)["status"])
        self.assertEqual(
            {"style", "language", "humanization", "author",
             "direct_user_and_project_instructions"},
            set(bundle["components"]),
        )
        self.assertEqual(
            [
                "Начни с прямой речи автора от первого лица.",
                "Пиши спокойно и предметно.",
                "Формулировка без explicit exact остаётся гибкой.",
            ],
            [row["text"] for row in bundle["editorial_instructions"]],
        )
        self.assertEqual(
            ["Сохрани эту формулировку дословно"],
            [row["text"] for row in bundle["verbatim_constraints"]],
        )

        tampered = deepcopy(bundle)
        tampered["components"]["language"]["payload"]["policy"] = "changed"
        result = validate_writer_policy_bundle(tampered)
        self.assertEqual("fail", result["status"])
        self.assertIn(
            "writer_policy_component_hash_mismatch:language",
            result["blockers"],
        )

    def test_style_selection_calibration_reaches_writer_as_advisory_text(self) -> None:
        style_pack = {
            "editorial_recommendation_policy": deepcopy(
                EDITORIAL_RECOMMENDATION_POLICY
            )
        }
        bundle = build_writer_policy_bundle(
            style_pack,
            {"language": "ru"},
            {"profile": "humanization-default"},
            {"voice": "author"},
            {"editorial_instructions": ["Сохранить ясность объяснения."]},
        )
        self.assertEqual("pass", validate_writer_policy_bundle(bundle)["status"])
        rows = bundle["editorial_instructions"]
        punctuation_rows = [
            row for row in rows
            if row["source"] == "language:punctuation-usage:strict"
        ]
        style_rows = [
            row for row in rows
            if row["source"] == "style:natural-editorial-variation-v2"
        ]
        self.assertEqual(
            1 + len(EDITORIAL_RECOMMENDATION_POLICY["recommendations"]) + 3,
            len(rows),
        )
        self.assertTrue(style_rows)
        self.assertEqual(3, len(punctuation_rows))
        self.assertTrue(all(row["exact"] is False for row in style_rows))
        self.assertTrue(
            all(
                row["source"] == "style:natural-editorial-variation-v2"
                for row in style_rows
            )
        )
        self.assertEqual(
            {"build-content-blueprint", "write-content"},
            set(bundle["application"]["required_before"]),
        )
        self.assertNotIn("score", json.dumps(rows, ensure_ascii=False).lower())

    def test_first_draft_receipt_binds_consumed_policy_before_generation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            policy_dir = root / "steps" / "compile-writer-policy-bundle"
            artifact_dir = policy_dir / "artifacts"
            artifact_dir.mkdir(parents=True)
            bundle = build_writer_policy_bundle(
                {"style": "calm"},
                {"language": "ru"},
                {"humanization": "natural"},
                {"author": "confirmed"},
                {"direct_user_instructions": ["Без двоеточий в заголовках"]},
            )
            bundle_path = artifact_dir / "candidate-1.json"
            write_json(bundle_path, bundle)
            attempt = {
                "candidate_ref": bundle_path.relative_to(root).as_posix(),
                "candidate_sha256": sha256_file(bundle_path),
                "decision": {"status": "passed"},
            }
            attempt["attempt_sha256"] = stable_hash(attempt)
            write_yaml(policy_dir / "attempt-0.yaml", attempt)
            upstream_hashes = {
                "apply-business-context": "1" * 64,
                "design-semantic-strategy": "2" * 64,
                "research-evidence": "3" * 64,
            }
            for step_id, candidate_sha in upstream_hashes.items():
                step_dir = root / "steps" / step_id
                step_dir.mkdir(parents=True, exist_ok=True)
                write_yaml(step_dir / "attempt-0.yaml", {
                    "candidate_sha256": candidate_sha,
                    "decision": {"status": "passed"},
                })
            draft = root / "draft.md"
            draft.write_text("# Естественный заголовок\n\nТекст.", encoding="utf-8")
            receipt = {
                "schema_version": 2,
                "artifact_type": "writer_policy_consumption_receipt",
                "producer_run_id": "writer-1",
                "task_business_contract_sha256": upstream_hashes[
                    "apply-business-context"
                ],
                "semantic_strategy_sha256": upstream_hashes[
                    "design-semantic-strategy"
                ],
                "research_evidence_sha256": upstream_hashes["research-evidence"],
                "writer_policy_bundle_sha256": bundle["bundle_sha256"],
                "draft_candidate_sha256": sha256_file(draft),
                "consumed_before_generation": True,
            }
            attestation = _writer_policy_consumption_attestation(
                root,
                producer_run_id="writer-1",
                candidate_path=draft,
                receipt=receipt,
            )
            self.assertEqual("pass", attestation["status"])
            bad = dict(receipt)
            bad["writer_policy_bundle_sha256"] = "0" * 64
            blocked = _writer_policy_consumption_attestation(
                root,
                producer_run_id="writer-1",
                candidate_path=draft,
                receipt=bad,
            )
            self.assertIn(
                "writer_policy_consumption_bundle_mismatch",
                blocked["blockers"],
            )

    def test_default_route_has_one_rewrite_pass_and_exactly_two_repeat_gates(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            request = {
                "family": "article",
                "operation": "create",
                "context_scope": "standalone",
            }
            plan = build_route_plan(request, project_root=directory)
            active = [
                row["id"]
                for row in plan["steps"]
                if row["status"] != "not_applicable"
            ]

        self.assertEqual("review_ready", plan["delivery_target"])
        self.assertNotIn("humanize-content", active)
        self.assertNotIn("check-language-naturalness", active)
        self.assertNotIn("optimize-semantic-coverage", active)
        expected_order = [
            "compile-writer-policy-bundle",
            "build-content-blueprint",
            "write-content",
            "edit-content",
            "verify-semantic-output",
            "final-quality-check",
        ]
        self.assertEqual(
            sorted(active.index(step) for step in expected_order),
            [active.index(step) for step in expected_order],
        )
        repeat_policy = plan["semantic_redundancy_policy"]
        self.assertEqual(2, repeat_policy["exact_gate_count"])
        self.assertEqual(
            ["blueprint", "final_after_editorial_semantic_pass"],
            repeat_policy["gates"],
        )

    def test_release_ready_must_be_explicit_and_verifiers_are_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plan = build_route_plan(
                {
                    "family": "article",
                    "operation": "create",
                    "context_scope": "standalone",
                    "delivery_target": "release_ready",
                },
                project_root=directory,
            )
        self.assertEqual("release_ready", plan["delivery_target"])

        contracts = {
            row["id"]: row
            for row in read_data(
                SYSTEM_ROOT / "registry" / "skill-contracts.yaml"
            )["skills"]
        }
        editorial = contracts["edit-content"]
        self.assertIn("final_content", editorial["outputs"])
        self.assertIn("writer_ready_semantic_pack", editorial["inputs"])
        self.assertEqual("deterministic", contracts["write-content"]["verifier"]["type"])
        self.assertEqual("deterministic", editorial["verifier"]["type"])
        self.assertFalse(
            any(
                "independent" in check
                for step in (contracts["write-content"], editorial)
                for check in step["verifier"]["checks"]
            )
        )
        self.assertEqual(
            "hybrid", contracts["final-quality-check"]["verifier"]["type"]
        )
        verifier = contracts["verify-semantic-output"]
        self.assertIn("read_only_no_content_rewrite", verifier["acceptance"])
        self.assertIn(
            "no_separate_post_writer_semantic_acceptance_outside_final_quality_check",
            verifier["verifier"]["checks"],
        )
        self.assertFalse(any(
            "independent_semantic_idea" in check
            or "independent_natural_coverage" in check
            for check in verifier["verifier"]["checks"]
        ))
        self.assertFalse(
            {"draft", "edited_content", "semantic_candidate", "final_content"}
            & set(verifier["outputs"])
        )
        self.assertEqual(
            "deterministic",
            contracts["verify-commercial-page"]["verifier"]["type"],
        )
        self.assertIn(
            "final_repetition_review_and_full_material_acceptance_are_one_coordinated_final_check",
            contracts["final-quality-check"]["acceptance"],
        )

    def test_simple_integrates_self_edit_and_bundle_promises_at_most_one_pass(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            plan = build_route_plan(
                {
                    "family": "article",
                    "operation": "create",
                    "context_scope": "standalone",
                    "mode": "simple",
                    "content_shape": "short",
                },
                project_root=directory,
            )
        active = {
            row["id"]
            for row in plan["steps"]
            if row["status"] not in {"not_applicable", "deferred"}
        }
        self.assertIn("write-content", active)
        self.assertNotIn("edit-content", active)

        bundle = build_writer_policy_bundle(
            {"profile": "style"},
            {"policy": "ru"},
            {"profile": "humanization"},
            {"policy": "author"},
            {"editorial_instructions": ["Писать естественно"]},
        )
        self.assertTrue(
            bundle["application"][
                "at_most_one_post_writer_editorial_semantic_pass"
            ]
        )
        self.assertEqual("pass", validate_writer_policy_bundle(bundle)["status"])

    def test_final_repeat_review_is_coordinated_by_the_same_final_checker(self) -> None:
        report = {"reviewer_run_id": "final-checker-1"}
        self.assertEqual(
            [],
            _final_checker_coordination_blockers(
                "final-quality-check",
                "final",
                report,
                "final-checker-1",
            ),
        )
        self.assertEqual(
            ["final_repetition_reviewer_not_final_quality_checker"],
            _final_checker_coordination_blockers(
                "final-quality-check",
                "final",
                report,
                "another-checker",
            ),
        )
        self.assertEqual(
            [],
            _final_checker_coordination_blockers(
                "build-content-blueprint",
                "structure",
                report,
                "another-checker",
            ),
        )

    def test_language_and_citation_hard_attestation_runs_at_writer_and_final_qc(self) -> None:
        expected = {"write-content", "final-quality-check"}
        self.assertEqual(expected, CONTRACT_CONTENT_POLICY_STEPS)
        self.assertEqual(expected, RUNTIME_CONTENT_POLICY_STEPS)
        schema = json.loads(
            (SYSTEM_ROOT / "schemas" / "runtime-content-policy-attestation.schema.json")
            .read_text(encoding="utf-8")
        )
        self.assertEqual(
            ["write-content", "final-quality-check"],
            schema["properties"]["step_id"]["enum"],
        )

    def test_heading_rule_is_narrow_and_repeat_schema_has_only_two_phases(self) -> None:
        language_registry = read_data(
            SYSTEM_ROOT / "registry" / "language-policies.yaml"
        )
        heading = language_registry["policies"][
            "ru-minimal-dash-quotes-v1"
        ]["writer_behavior"]["heading_style"]
        self.assertEqual(["h1", "h2", "h3", "h4", "h5", "h6"], heading["applies_to"])
        self.assertTrue(heading["avoid_topic_colon_explanation_template"])
        self.assertTrue(heading["ordinary_prose_colons_allowed"])

        schema = json.loads(
            (SYSTEM_ROOT / "schemas" / "semantic-redundancy-report.schema.json")
            .read_text(encoding="utf-8")
        )
        self.assertEqual(
            ["blueprint", "final"],
            schema["properties"]["phase"]["enum"],
        )

    def test_canonical_registry_validation_passes_without_installation_hash_check(self) -> None:
        result = validate_system(
            SYSTEM_ROOT,
            validate_active_installation=False,
        )
        self.assertEqual([], result["blockers"])
        self.assertEqual("pass", result["status"])


if __name__ == "__main__":
    unittest.main()

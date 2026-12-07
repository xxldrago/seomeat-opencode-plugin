from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[3]
RUNTIME_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_ROOT = SKILL_ROOT / "references" / "system" / "schemas"
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.learning import (  # noqa: E402
    apply_project_correction,
    import_training_reference,
    prepare_project_learning_intake,
    prepare_training_review_receipt,
    preview_project_correction,
    rollback_project_correction,
    validate_training_review_receipt,
)
from super_uk_content.project_pack import (  # noqa: E402
    init_project,
    load_project_pack,
    verify_project_manifest,
)
from super_uk_content.utils import (  # noqa: E402
    read_data,
    sha256_file,
    stable_hash,
)


def _validate_schema(name: str, instance: dict) -> None:
    try:
        from jsonschema import Draft202012Validator
        from referencing import Registry, Resource
    except ImportError:  # pragma: no cover - clean runtime may omit QA extras
        return
    schema = json.loads((SCHEMA_ROOT / name).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    registry = Registry()
    if name == "project-learning-intake.schema.json":
        change_schema = json.loads(
            (SCHEMA_ROOT / "change-proposal.schema.json").read_text(
                encoding="utf-8"
            )
        )
        registry = registry.with_resource(
            "https://super-uk.local/schemas/change-proposal.schema.json",
            Resource.from_contents(change_schema),
        )
    errors = list(
        Draft202012Validator(schema, registry=registry).iter_errors(instance)
    )
    if errors:
        raise AssertionError("; ".join(error.message for error in errors))


def _assert_relative_refs(test: unittest.TestCase, value: object) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key.endswith("_ref") and isinstance(item, str):
                path_part = item.split("#", 1)[0]
                test.assertFalse(Path(path_part).is_absolute(), item)
                test.assertFalse(
                    len(path_part) >= 2
                    and path_part[0].isalpha()
                    and path_part[1] == ":",
                    item,
                )
            _assert_relative_refs(test, item)
    elif isinstance(value, list):
        for item in value:
            _assert_relative_refs(test, item)


class LearningGovernanceV1511Tests(unittest.TestCase):
    def test_router_exposes_fail_closed_training_spawn_contract(self) -> None:
        router_skill = (SKILL_ROOT.parents[1] / "director/references/director-contract.md").read_text(encoding="utf-8")
        training_skill = (
            SKILL_ROOT.parent / "content-training" / "references" / "profile-training.md"
        ).read_text(encoding="utf-8")
        self.assertIn("references/profile-training.md", (SKILL_ROOT.parent / "content-training" / "SKILL.md").read_text(encoding="utf-8"))

        for required_text in (
            "project-learning-prepare",
            "review_orchestration",
            "The parent must not run",
            "training-review-record",
            "change-apply",
        ):
            self.assertIn(required_text, router_skill)

        for required_text in (
            "project-learning-prepare",
            "review_orchestration",
            "functions.collaboration.spawn_agent",
            "non-empty reviewer handle in `task_name`",
            "`agent_thread_id` or `thread_id`",
            "telemetry alone is not proof",
            "independent_reviewer_spawn_unavailable",
            "repeat it in the same parent turn",
            "functions.collaboration.followup_task",
            "independent_reviewer_submission_missing",
        ):
            self.assertIn(required_text, training_skill)

    def test_external_reference_import_is_content_addressed_and_manifest_bound(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "project"
            source = base / "external-reference.md"
            source.write_text(
                "A general editorial reference with a concrete example.",
                encoding="utf-8",
            )
            init_project(root, "Training reference import")
            manifest_path = root / "project-pack/manifest.json"
            initial_manifest_sha256 = sha256_file(manifest_path)

            imported = import_training_reference(
                root,
                "style",
                source,
                expected_manifest_sha256=initial_manifest_sha256,
            )
            self.assertEqual("imported", imported["status"])
            self.assertTrue(
                imported["source_ref"].startswith(
                    "training/style-sources/" + imported["content_sha256"]
                )
            )
            self.assertNotIn(str(source.resolve()), json.dumps(imported))
            _assert_relative_refs(self, imported)
            managed = root / "project-pack" / imported["source_ref"]
            self.assertEqual(source.read_bytes(), managed.read_bytes())
            verification = verify_project_manifest(root)
            self.assertEqual("pass", verification["status"])
            entry = next(
                row
                for row in verification["canonical_files"]
                if row["path"] == imported["source_ref"]
            )
            self.assertEqual(imported["content_sha256"], entry["sha256"])
            self.assertEqual(imported["size_bytes"], entry["size"])
            self.assertEqual(
                stable_hash(entry), imported["manifest_entry_sha256"]
            )
            _validate_schema("training-reference-import.schema.json", imported)

            with self.assertRaisesRegex(ValueError, "CAS conflict"):
                import_training_reference(
                    root,
                    "style",
                    source,
                    expected_manifest_sha256=initial_manifest_sha256,
                )
            current_manifest_sha256 = sha256_file(manifest_path)
            repeated = import_training_reference(
                root,
                "style",
                source,
                expected_manifest_sha256=current_manifest_sha256,
            )
            self.assertEqual("already_present", repeated["status"])
            self.assertEqual(
                current_manifest_sha256,
                sha256_file(manifest_path),
            )
            with self.assertRaisesRegex(ValueError, "already inside"):
                import_training_reference(
                    root,
                    "style",
                    managed,
                    expected_manifest_sha256=current_manifest_sha256,
                )

    def test_independent_review_receipt_binds_all_training_inputs(self) -> None:
        candidate = "1" * 64
        source_hashes = ["3" * 64, "2" * 64]
        profile = "4" * 64
        proposal = "5" * 64
        receipt = prepare_training_review_receipt(
            training_scope="humanization",
            producer_id="producer:training-agent",
            reviewer_id="reviewer:independent-agent",
            reviewed_at="2026-08-29T12:00:00+00:00",
            verdict="pass",
            candidate_sha256=candidate,
            source_sha256s=source_hashes,
            profile_sha256=profile,
            proposal_sha256=proposal,
            findings=["Candidate stays inside the approved field scope."],
        )
        self.assertEqual(sorted(source_hashes), receipt["source_sha256s"])
        self.assertEqual(
            [],
            validate_training_review_receipt(
                receipt,
                candidate_sha256=candidate,
                source_sha256s=source_hashes,
                profile_sha256=profile,
                proposal_sha256=proposal,
                producer_id="producer:training-agent",
            ),
        )
        _validate_schema("training-review-receipt.schema.json", receipt)

        tampered = deepcopy(receipt)
        tampered["candidate_sha256"] = "6" * 64
        blockers = validate_training_review_receipt(
            tampered,
            candidate_sha256=candidate,
        )
        self.assertIn("training_review_candidate_sha256_mismatch", blockers)
        self.assertIn("training_review_receipt_hash_mismatch", blockers)
        with self.assertRaisesRegex(ValueError, "independent"):
            prepare_training_review_receipt(
                training_scope="humanization",
                producer_id="same-agent",
                reviewer_id="SAME-AGENT",
                reviewed_at="2026-08-29T12:00:00+00:00",
                verdict="pass",
                candidate_sha256=candidate,
                source_sha256s=source_hashes,
                profile_sha256=profile,
                proposal_sha256=proposal,
            )
        malformed = deepcopy(receipt)
        malformed["source_sha256s"] = [{}]
        self.assertIn(
            "training_review_source_sha256s_invalid",
            validate_training_review_receipt(malformed),
        )

    def test_project_only_learning_intake_persists_preview_without_activation(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Project-only learning")
            manifest_path = root / "project-pack/manifest.json"
            expected_manifest_sha256 = sha256_file(manifest_path)
            before = load_project_pack(root, read_only=True)[
                "humanization_profiles"
            ]["default"]

            result = prepare_project_learning_intake(
                root,
                target_file="profiles/humanization/default.yaml",
                field="watchlist",
                new_value=["empty framing before the useful answer"],
                behavior_preview={
                    "subjective_change": True,
                    "example": "Lead with the useful answer, then explain it.",
                },
                feedback_kind="user_correction",
                feedback_text=(
                    "The useful answer should appear before generic framing."
                ),
                producer_id="producer:project-learning",
                expected_manifest_sha256=expected_manifest_sha256,
            )
            self.assertEqual("prepared", result["status"])
            self.assertFalse(result["activation_performed"])
            self.assertEqual(
                "awaiting_consent", result["proposal"]["status"]
            )
            self.assertEqual(
                "humanization", result["review_bindings"]["training_scope"]
            )
            orchestration = result["review_orchestration"]
            self.assertEqual(
                "functions.collaboration.spawn_agent",
                orchestration["required_host_recipient"],
            )
            scope = orchestration["subagent_scope_contract"]
            self.assertTrue(scope["sibling_run_reads_forbidden"])
            self.assertTrue(scope["prior_review_example_discovery_forbidden"])
            self.assertEqual(
                [orchestration["review_receipt_ref"]],
                scope["write_paths"],
            )
            self.assertIn("Do not run find, rg", orchestration["spawn_agent_call"]["message"])
            self.assertIn(
                "training-review-record",
                orchestration["spawn_agent_call"]["message"],
            )
            self.assertEqual(
                "not_spawned_until_nonempty_reviewer_handle",
                orchestration["reviewer_spawn_state"],
            )
            self.assertEqual(
                ["task_name", "agent_path", "agent_thread_id", "thread_id"],
                orchestration["accepted_spawn_receipt_fields"],
            )
            self.assertFalse(
                orchestration["wait_contract"]["allowed_before_spawn_receipt"]
            )
            self.assertTrue(
                orchestration["wait_contract"][
                    "required_nonempty_reviewer_handle"
                ]
            )
            self.assertFalse(
                orchestration["wait_contract"][
                    "empty_exported_receiver_ids_are_conclusive"
                ]
            )
            self.assertEqual(
                120000,
                orchestration["wait_contract"]["recommended_timeout_ms"],
            )
            self.assertTrue(
                orchestration["wait_contract"][
                    "repeat_wait_after_timeout_while_running"
                ]
            )
            self.assertTrue(
                orchestration["wait_contract"][
                    "parent_turn_must_remain_open_until_reviewer_terminal"
                ]
            )
            recovery = orchestration["reviewer_recovery_contract"]
            self.assertEqual(
                "functions.collaboration.followup_task",
                recovery["required_host_recipient"],
            )
            self.assertEqual(1, recovery["max_followup_attempts_per_terminal_event"])
            self.assertEqual(
                orchestration["spawn_agent_call"]["message"],
                recovery["message"],
            )
            self.assertEqual(
                "independent_reviewer_submission_missing",
                recovery["missing_submission_blocker"],
            )
            self.assertIn(
                "run_training_review_record",
                orchestration["parent_forbidden_actions"],
            )
            self.assertIn(
                "independent_reviewer_spawn_unavailable",
                orchestration["orchestration_instruction"],
            )
            persisted_result = {key: value for key, value in result.items()
                                if key != "review_orchestration"}
            _assert_relative_refs(self, persisted_result)
            self.assertNotIn(str(root.resolve()), json.dumps(persisted_result))

            intake_path = root / "project-pack" / result["intake_ref"]
            intake = read_data(intake_path)
            _assert_relative_refs(self, intake)
            self.assertNotIn(str(root.resolve()), json.dumps(intake))
            self.assertEqual(
                result["intake_sha256"], stable_hash({
                    key: value
                    for key, value in intake.items()
                    if key != "intake_sha256"
                })
            )
            self.assertFalse(
                intake["activation_policy"]["automatic_activation"]
            )
            self.assertTrue(
                intake["activation_policy"]["independent_pass_required"]
            )
            self.assertTrue(
                intake["activation_policy"]["explicit_consent_required"]
            )
            self.assertEqual(1, len(intake["source_bindings"]))
            self.assertEqual(
                "user_correction",
                intake["source_bindings"][0]["source_type"],
            )
            _validate_schema("project-learning-intake.schema.json", intake)

            after = load_project_pack(root, read_only=True)[
                "humanization_profiles"
            ]["default"]
            self.assertEqual(before, after)
            self.assertEqual("pass", verify_project_manifest(root)["status"])

            bindings = result["review_bindings"]
            review = prepare_training_review_receipt(
                **bindings,
                reviewer_id="reviewer:project-learning",
                reviewed_at="2026-08-29T12:30:00+00:00",
                verdict="pass",
                findings=["The candidate reflects only the explicit correction."],
            )
            self.assertEqual(
                [],
                validate_training_review_receipt(
                    review,
                    candidate_sha256=bindings["candidate_sha256"],
                    source_sha256s=bindings["source_sha256s"],
                    profile_sha256=bindings["profile_sha256"],
                    proposal_sha256=bindings["proposal_sha256"],
                    producer_id=bindings["producer_id"],
                ),
            )
            apply_kwargs = {
                "consent_actor": "user:project-owner",
                "consent_at": "2026-08-29T12:35:00+00:00",
                "consent_receipt": "conversation:approve-learning-intake",
            }
            with self.assertRaisesRegex(ValueError, "learning_intake_ref"):
                apply_project_correction(
                    root,
                    result["proposal"],
                    True,
                    "none",
                    **apply_kwargs,
                )
            mismatched_bindings = dict(bindings)
            mismatched_bindings["candidate_sha256"] = "6" * 64
            mismatched_review = prepare_training_review_receipt(
                **mismatched_bindings,
                reviewer_id="reviewer:project-learning",
                reviewed_at="2026-08-29T12:30:30+00:00",
                verdict="pass",
            )
            with self.assertRaisesRegex(ValueError, "candidate_sha256_mismatch"):
                apply_project_correction(
                    root,
                    result["proposal"],
                    True,
                    "none",
                    learning_intake_ref=result["intake_ref"],
                    training_review_receipt=mismatched_review,
                    **apply_kwargs,
                )
            failed_review = prepare_training_review_receipt(
                **bindings,
                reviewer_id="reviewer:project-learning",
                reviewed_at="2026-08-29T12:31:00+00:00",
                verdict="fail",
                blockers=["Candidate needs another independent pass."],
            )
            with self.assertRaisesRegex(ValueError, "pass_required"):
                apply_project_correction(
                    root,
                    result["proposal"],
                    True,
                    "none",
                    learning_intake_ref=result["intake_ref"],
                    training_review_receipt=failed_review,
                    **apply_kwargs,
                )
            self.assertEqual(
                before,
                load_project_pack(root, read_only=True)[
                    "humanization_profiles"
                ]["default"],
            )

            applied = apply_project_correction(
                root,
                result["proposal"],
                True,
                "none",
                learning_intake_ref=result["intake_ref"],
                training_review_receipt=review,
                **apply_kwargs,
            )
            self.assertEqual("applied", applied["status"])
            self.assertEqual(
                result["intake_sha256"],
                applied["learning_intake_sha256"],
            )
            self.assertEqual(
                review["receipt_sha256"],
                applied["training_review_receipt_sha256"],
            )
            trained = load_project_pack(root, read_only=True)[
                "humanization_profiles"
            ]["default"]
            self.assertEqual("trained", trained["status"])
            self.assertEqual(
                ["empty framing before the useful answer"],
                trained["watchlist"],
            )
            self.assertEqual(1, len(trained["training_sources"]))
            lineage = trained["training_sources"][0]
            self.assertEqual(result["intake_ref"], lineage["learning_intake_ref"])
            self.assertEqual(
                review["receipt_sha256"],
                lineage["review_receipt_sha256"],
            )
            _assert_relative_refs(self, lineage)
            history = (
                root
                / "project-pack/changes"
                / result["proposal"]["proposal_id"]
            )
            self.assertEqual(
                intake,
                read_data(history / "learning-intake.json"),
            )
            self.assertEqual(
                review,
                read_data(history / "training-review.json"),
            )
            self.assertEqual("pass", verify_project_manifest(root)["status"])

            rolled_back = rollback_project_correction(
                root,
                result["proposal"]["proposal_id"],
                consent_actor="user:project-owner",
                consent_at="2026-08-29T12:40:00+00:00",
                consent_receipt="conversation:rollback-learning-intake",
                rerun_scope="none",
            )
            self.assertEqual("rolled_back", rolled_back["status"])
            restored = load_project_pack(root, read_only=True)[
                "humanization_profiles"
            ]["default"]
            self.assertEqual("neutral", restored["status"])
            self.assertEqual([], restored["watchlist"])
            self.assertEqual([], restored["training_sources"])
            self.assertEqual(3, restored["profile_version"])
            with self.assertRaisesRegex(ValueError, "CAS conflict"):
                prepare_project_learning_intake(
                    root,
                    target_file="profiles/humanization/default.yaml",
                    field="watchlist",
                    new_value=["another explicit correction"],
                    behavior_preview={"summary": "Another preview"},
                    feedback_kind="user_feedback",
                    feedback_text="This is a second explicit observation.",
                    producer_id="producer:project-learning",
                    expected_manifest_sha256=expected_manifest_sha256,
                )

    def test_learning_intake_accepts_only_same_scope_managed_references(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "project"
            source = base / "reference.txt"
            source.write_text(
                "Rejected framing followed by a direct corrected example.",
                encoding="utf-8",
            )
            init_project(root, "Scoped learning references")
            manifest_path = root / "project-pack/manifest.json"
            humanization_reference = import_training_reference(
                root,
                "humanization",
                source,
                expected_manifest_sha256=sha256_file(manifest_path),
            )
            style_reference = import_training_reference(
                root,
                "style",
                source,
                expected_manifest_sha256=sha256_file(manifest_path),
            )
            current_manifest_sha256 = sha256_file(manifest_path)
            with self.assertRaisesRegex(ValueError, "another training scope"):
                prepare_project_learning_intake(
                    root,
                    target_file="profiles/humanization/default.yaml",
                    field="watchlist",
                    new_value=["generic framing before the answer"],
                    behavior_preview={"summary": "A scoped preview"},
                    feedback_kind="user_feedback",
                    feedback_text="Prefer the direct corrected example.",
                    producer_id="producer:scoped-learning",
                    expected_manifest_sha256=current_manifest_sha256,
                    training_references=[style_reference],
                )
            result = prepare_project_learning_intake(
                root,
                target_file="profiles/humanization/default.yaml",
                field="watchlist",
                new_value=["generic framing before the answer"],
                behavior_preview={"summary": "A scoped preview"},
                feedback_kind="user_feedback",
                feedback_text="Prefer the direct corrected example.",
                producer_id="producer:scoped-learning",
                expected_manifest_sha256=current_manifest_sha256,
                training_references=[humanization_reference],
            )
            intake = read_data(root / "project-pack" / result["intake_ref"])
            self.assertEqual(
                ["user_feedback", "managed_reference"],
                [row["source_type"] for row in intake["source_bindings"]],
            )
            self.assertEqual(
                humanization_reference["content_sha256"],
                intake["source_bindings"][1]["content_sha256"],
            )
            self.assertFalse(result["activation_performed"])

    def test_configurable_correction_does_not_require_training_governance(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Configurable correction")
            profile = load_project_pack(root, read_only=True)[
                "language_profiles"
            ]["default"]
            proposal = preview_project_correction(
                profile,
                "profiles/language/default.yaml",
                "approved_brands",
                ["Example Brand"],
                {"summary": "Keep the confirmed brand spelling."},
            )
            self.assertEqual("configurable", proposal["field_class"])
            applied = apply_project_correction(
                root,
                proposal,
                True,
                "none",
                consent_actor="user:project-owner",
                consent_at="2026-08-29T13:00:00+00:00",
                consent_receipt="conversation:approve-brand-spelling",
            )
            self.assertEqual("applied", applied["status"])
            updated = load_project_pack(root, read_only=True)[
                "language_profiles"
            ]["default"]
            self.assertEqual(["Example Brand"], updated["approved_brands"])
            self.assertNotIn("learning_intake_sha256", applied)
            self.assertEqual("pass", verify_project_manifest(root)["status"])

    def test_explicit_language_and_citation_choices_apply_as_separate_configurations(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Same-turn configuration")

            language = load_project_pack(root, read_only=True)[
                "language_profiles"
            ]["default"]
            punctuation_proposal = preview_project_correction(
                language,
                "profiles/language/default.yaml",
                "punctuation_usage",
                {
                    "mode": "strict",
                    "selection_status": "explicit_user_choice",
                },
                {"summary": "Use the strict punctuation preset."},
            )
            punctuation_result = apply_project_correction(
                root,
                punctuation_proposal,
                True,
                "none",
                consent_actor="user:project-owner",
                consent_at="2026-08-31T01:00:00+00:00",
                consent_receipt="conversation:explicit-punctuation-choice",
            )

            research = load_project_pack(root, read_only=True)["research_profile"]
            projection_proposal = preview_project_correction(
                research,
                "profiles/research/default.yaml",
                "public_projection",
                {
                    "enabled": True,
                    "format": "numbered_footnotes",
                    "selection_status": "explicit_user_choice",
                    "scope": "material_claims_only",
                    "presentation_rules": [
                        "Use numbered footnotes and one source list at the end."
                    ],
                },
                {"summary": "Show numbered footnotes and one final source list."},
            )
            projection_result = apply_project_correction(
                root,
                projection_proposal,
                True,
                "none",
                consent_actor="user:project-owner",
                consent_at="2026-08-31T01:01:00+00:00",
                consent_receipt="conversation:explicit-citation-choice",
            )

            updated = load_project_pack(root, read_only=True)
            self.assertEqual("applied", punctuation_result["status"])
            self.assertEqual("applied", projection_result["status"])
            self.assertNotIn("learning_intake_sha256", punctuation_result)
            self.assertNotIn("learning_intake_sha256", projection_result)
            self.assertEqual(
                {
                    "mode": "strict",
                    "selection_status": "explicit_user_choice",
                },
                updated["language_profiles"]["default"]["punctuation_usage"],
            )
            self.assertEqual(
                "numbered_footnotes",
                updated["research_profile"]["public_projection"]["format"],
            )
            self.assertTrue(
                updated["research_profile"]["public_projection"]["enabled"]
            )
            self.assertEqual("pass", verify_project_manifest(root)["status"])

    def test_training_contract_persists_explicit_configuration_choice_same_turn(
        self,
    ) -> None:
        instructions = (
            SKILL_ROOT
            / "references"
            / "system"
            / "skills"
            / "content-training"
            / "profile-training.md"
        ).read_text(encoding="utf-8")
        change_management = (
            SKILL_ROOT
            / "references"
            / "system"
            / "skills"
            / "content-change-management"
            / "instructions.md"
        ).read_text(encoding="utf-8")
        public_skill = (
            SKILL_ROOT.parent / "content-training" / "references" / "profile-training.md"
        ).read_text(encoding="utf-8")

        for contract in (instructions, change_management, public_skill):
            normalized = " ".join(contract.split())
            self.assertIn("explicit consent for exactly that", normalized)
            self.assertIn("same turn", contract)
            self.assertIn("rerun: none", contract)
        self.assertIn("Do not ask a second confirmation", change_management)
        self.assertIn(
            "neither transaction needs a training reviewer",
            " ".join(instructions.split()),
        )


if __name__ == "__main__":
    unittest.main()

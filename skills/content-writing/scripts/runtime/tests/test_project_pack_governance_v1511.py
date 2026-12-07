from __future__ import annotations

from copy import deepcopy
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


SKILL_ROOT = Path(__file__).resolve().parents[3]
RUNTIME_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))
os.environ.setdefault(
    "SUPER_UK_SYSTEM_ROOT",
    str(SKILL_ROOT / "references" / "system"),
)

from super_uk_content.context import resolve_context_scope  # noqa: E402
from super_uk_content import project_pack as project_pack_module  # noqa: E402
from super_uk_content.onboarding_state import (  # noqa: E402
    validate_onboarding_state,
)
from super_uk_content.project_pack import (  # noqa: E402
    diagnose_project_pack,
    init_project,
    load_project_pack,
    migrate_project_pack,
    repair_project_pack,
    refresh_project_manifest,
    save_project_brief,
    verify_project_manifest,
)
from super_uk_content.style import (  # noqa: E402
    STYLE_POLICY_SEMANTIC_MIGRATION_EPOCH,
    style_policy_content_sha256,
    validate_style_policy,
)
from super_uk_content.utils import (  # noqa: E402
    read_data,
    sha256_file,
    stable_hash,
    write_json,
    write_yaml,
)


def _legacy_manifest(root: Path) -> tuple[dict, str]:
    manifest_path = root / "project-pack/manifest.json"
    manifest = read_data(manifest_path)
    legacy_files = list(reversed(deepcopy(manifest["files"])))
    for entry in legacy_files:
        entry["path"] = entry["path"].replace("/", "\\")
    manifest["files"] = legacy_files
    manifest["pack_sha256"] = stable_hash(legacy_files)
    write_json(manifest_path, manifest)
    return manifest, sha256_file(manifest_path)


def _ready_onboarding_fixture() -> dict:
    state = read_data(FIXTURES / "legacy-onboarding-profile-choices.yaml")
    state["state_sha256"] = stable_hash({
        key: value for key, value in state.items() if key != "state_sha256"
    })
    return state


class ProjectPackGovernanceV1511Tests(unittest.TestCase):
    def test_corrupt_pack_preflight_has_no_false_can_continue_steps(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Blocked preflight")
            (root / "project-pack/manifest.json").write_text(
                "{}\n", encoding="utf-8"
            )
            resolution = resolve_context_scope(
                {"context_scope": "auto", "family": "article", "topic": "x"},
                root,
            )
            self.assertEqual("blocked", resolution["route_status"])
            self.assertEqual(
                [], resolution["context_gap_scope"]["can_continue_steps"]
            )
            self.assertEqual(
                ["route-planning", "run-pack-initialization"],
                resolution["context_gap_scope"]["blocked_steps"],
            )

    def test_aggregate_only_legacy_mismatch_is_warning_not_corruption(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Aggregate compatibility")
            manifest_path = root / "project-pack/manifest.json"
            manifest = read_data(manifest_path)
            manifest["pack_sha256"] = "0" * 64
            write_json(manifest_path, manifest)

            verification = verify_project_manifest(root)
            self.assertEqual("pass", verification["status"])
            self.assertTrue(verification["inventory_matches"])
            self.assertEqual(
                ["project_pack_legacy_aggregate_hash_mismatch"],
                verification["warnings"],
            )
            self.assertEqual([], verification["inventory_diff"]["changed_files"])
            self.assertEqual("repairable", diagnose_project_pack(root)["status"])

    def test_confirmed_profile_choice_cannot_have_null_value(self) -> None:
        state = _ready_onboarding_fixture()
        state["facts"][0]["value"] = None
        state["state_sha256"] = stable_hash({
            key: value for key, value in state.items() if key != "state_sha256"
        })
        self.assertIn(
            "onboarding_language_choices_object_required",
            validate_onboarding_state(state),
        )

    def test_manifest_inventory_is_order_and_separator_independent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Manifest compatibility")
            legacy, manifest_sha256 = _legacy_manifest(root)

            verification = verify_project_manifest(root)
            self.assertEqual("pass", verification["status"])
            self.assertTrue(verification["inventory_matches"])
            self.assertTrue(verification["needs_reseal"])
            self.assertIn(
                "project_pack_legacy_inventory_normalization_required",
                verification["warnings"],
            )
            self.assertIn(
                "project_pack_legacy_aggregate_hash_mismatch",
                verification["warnings"],
            )
            self.assertNotEqual(
                legacy["pack_sha256"], verification["canonical_pack_sha256"]
            )

            loaded = load_project_pack(root, read_only=True)
            self.assertEqual(
                verification["canonical_pack_sha256"],
                loaded["manifest"]["pack_sha256"],
            )
            resolution = resolve_context_scope(
                {"context_scope": "auto", "family": "article", "topic": "x"},
                root,
            )
            self.assertNotEqual("blocked", resolution["route_status"])
            self.assertIn(
                "project_pack_legacy_aggregate_hash_mismatch",
                resolution["project_pack_warnings"],
            )

            before_diagnosis_sha = sha256_file(root / "project-pack/manifest.json")
            diagnosis = diagnose_project_pack(root)
            self.assertEqual("repairable", diagnosis["status"])
            self.assertEqual(
                before_diagnosis_sha,
                sha256_file(root / "project-pack/manifest.json"),
            )
            dry_run = repair_project_pack(
                root,
                expected_manifest_sha256=manifest_sha256,
                dry_run=True,
            )
            self.assertFalse(dry_run["applied"])
            self.assertFalse((root / ".super-uk-project-pack-repair-backups").exists())
            self.assertEqual(
                manifest_sha256, sha256_file(root / "project-pack/manifest.json")
            )

            repaired = repair_project_pack(
                root,
                expected_manifest_sha256=manifest_sha256,
                dry_run=False,
            )
            self.assertTrue(repaired["applied"])
            self.assertEqual([], verify_project_manifest(root)["warnings"])
            self.assertTrue(Path(repaired["backup_ref"]).is_dir())
            self.assertNotIn(
                (root / "project-pack").resolve(),
                Path(repaired["backup_ref"]).resolve().parents,
            )
            self.assertFalse(
                any(
                    path.name.startswith("backup")
                    for path in (root / "project-pack").rglob("*")
                )
            )
            with self.assertRaisesRegex(ValueError, "CAS conflict"):
                repair_project_pack(
                    root,
                    expected_manifest_sha256=manifest_sha256,
                    dry_run=False,
                )

    def test_changed_inventory_requires_explicit_validated_reseal(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Validated reseal")
            manifest_sha256 = sha256_file(root / "project-pack/manifest.json")
            (root / "project-pack/notes.txt").write_text(
                "General project note", encoding="utf-8"
            )
            verification = verify_project_manifest(root)
            self.assertEqual("blocked", verification["status"])
            self.assertEqual(["notes.txt"], verification["inventory_diff"]["unlisted_files"])
            with self.assertRaisesRegex(ValueError, "allow_inventory_changes"):
                repair_project_pack(
                    root,
                    expected_manifest_sha256=manifest_sha256,
                    dry_run=True,
                )
            preview = repair_project_pack(
                root,
                expected_manifest_sha256=manifest_sha256,
                dry_run=True,
                allow_inventory_changes=True,
            )
            self.assertEqual("dry_run", preview["status"])
            repair_project_pack(
                root,
                expected_manifest_sha256=manifest_sha256,
                dry_run=False,
                allow_inventory_changes=True,
            )
            self.assertEqual("pass", verify_project_manifest(root)["status"])

    def test_repair_rolls_back_manifest_and_cleans_transaction_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Repair rollback")
            _, manifest_sha256 = _legacy_manifest(root)

            def fail_after_manifest_copy(project_root: Path, stage_root: Path) -> None:
                write_json(
                    project_root / "project-pack/manifest.json",
                    read_data(stage_root / "project-pack/manifest.json"),
                )
                raise RuntimeError("fixture commit failure")

            with mock.patch.object(
                project_pack_module,
                "_copy_staged_pack_unlocked",
                side_effect=fail_after_manifest_copy,
            ):
                with self.assertRaisesRegex(RuntimeError, "fixture commit failure"):
                    repair_project_pack(
                        root,
                        expected_manifest_sha256=manifest_sha256,
                        dry_run=False,
                    )
            self.assertEqual(
                manifest_sha256, sha256_file(root / "project-pack/manifest.json")
            )
            self.assertFalse((root / ".super-uk-brief-transaction.json").exists())
            self.assertFalse((root / ".super-uk-brief-stage").exists())
            self.assertEqual("pass", verify_project_manifest(root)["status"])
            self.assertTrue(
                (root / ".super-uk-project-pack-repair-backups").is_dir()
            )

    def test_legacy_style_v2_semantics_migrate_once_with_lineage(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Style semantic migration")
            pack_root = root / "project-pack"
            legacy = read_data(FIXTURES / "legacy-style-policy-v2-semantic.yaml")
            legacy["activation"]["approved_policy_sha256"] = (
                style_policy_content_sha256(legacy)
            )
            source = pack_root / "training/style-sources/legacy-reference.md"
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text(
                "Keep explanations concrete and calm.", encoding="utf-8"
            )
            write_yaml(pack_root / "profiles/style/default.yaml", legacy)
            refresh_project_manifest(root)

            migrated = load_project_pack(root)["style_profiles"]["default"]
            self.assertEqual(
                STYLE_POLICY_SEMANTIC_MIGRATION_EPOCH,
                migrated["semantic_migration_epoch"],
            )
            self.assertEqual(3, migrated["profile_version"])
            check = migrated["style_policy"]["style_core"]["quality_checks"][0]
            self.assertEqual("advisory", check["severity"])
            self.assertEqual(
                style_policy_content_sha256(migrated),
                migrated["activation"]["approved_policy_sha256"],
            )
            self.assertEqual([], validate_style_policy(migrated))
            audits = list(
                (pack_root / "changes").glob(
                    "migration-*-style-v2-semantic-default.yaml"
                )
            )
            self.assertEqual(1, len(audits))
            audit = read_data(audits[0])
            self.assertEqual(
                "style_policy_semantic_migration", audit["artifact_type"]
            )
            self.assertEqual("major", audit["changed_quality_checks"][0]["previous_severity"])
            self.assertEqual("advisory", audit["changed_quality_checks"][0]["next_severity"])
            self.assertEqual(
                audit["lineage"]["migrated_policy_sha256"],
                migrated["activation"]["approved_policy_sha256"],
            )
            self.assertEqual(
                audit["lineage_sha256"],
                stable_hash({
                    key: value
                    for key, value in audit.items()
                    if key != "lineage_sha256"
                }),
            )

            second = migrate_project_pack(root)
            self.assertFalse(second["migrated"])
            self.assertEqual(1, len(list(
                (pack_root / "changes").glob(
                    "migration-*-style-v2-semantic-default.yaml"
                )
            )))

    def test_ready_onboarding_projects_profiles_atomically_and_gates_drift(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            init_project(root, "Onboarding projection")
            fixture = _ready_onboarding_fixture()
            onboarding_update = {
                key: deepcopy(fixture[key])
                for key in (
                    "status",
                    "facts",
                    "pending_question_groups",
                    "blocking_unknown_ids",
                    "last_completed_batch",
                    "paused_reason",
                )
            }
            saved = save_project_brief(
                root,
                {
                    "schema_version": 1,
                    "onboarding": onboarding_update,
                    "brief_status": "ready",
                },
                expected_revision=0,
                source_ref="fixture:onboarding-checkpoint",
            )
            self.assertEqual("ready", saved["project_status"])
            loaded = load_project_pack(root, read_only=True)
            research = loaded["research_profile"]
            language = loaded["language_profiles"]["default"]
            self.assertEqual("configured", research["status"])
            self.assertEqual(720, research["project_preferences"]["max_age_days"])
            self.assertEqual(24, research["project_preferences"]["max_age_months"])
            self.assertEqual(["ru", "en"], research["project_preferences"]["search_languages"])
            self.assertTrue(research["public_projection"]["enabled"])
            self.assertEqual(
                "explicit_user_choice",
                research["public_projection"]["selection_status"],
            )
            self.assertIn("ExampleBrand", language["approved_brands"])
            self.assertEqual(["AI", "GEO"], language["first_use_explanation_terms"])
            self.assertEqual(
                {"mode": "soft", "selection_status": "explicit_user_choice"},
                language["punctuation_usage"],
            )
            self.assertEqual("pass", verify_project_manifest(root)["status"])

            research_path = root / "project-pack/profiles/research/default.yaml"
            drifted = read_data(research_path)
            drifted["project_preferences"]["max_age_days"] = 30
            write_yaml(research_path, drifted)
            refresh_project_manifest(root)
            with self.assertRaisesRegex(ValueError, "not projected"):
                load_project_pack(root, read_only=True)

            repaired = load_project_pack(root)
            self.assertEqual(
                720,
                repaired["research_profile"]["project_preferences"]["max_age_days"],
            )
            self.assertEqual("ready", repaired["project"]["status"])


if __name__ == "__main__":
    unittest.main()
